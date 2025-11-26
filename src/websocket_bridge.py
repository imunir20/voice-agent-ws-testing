"""WebSocket bridge server for Bluejay integration.

This module implements a WebSocket server that:
1. Accepts connections from Bluejay
2. Handles CHIRP protocol messages
3. Bridges communication to/from LiveKit rooms
"""

import asyncio
import base64
import logging
import os
from typing import Optional

import websockets
from websockets.server import WebSocketServerProtocol

from chirp_protocol import (
    ChirpMessage,
    ChirpMessageType,
    create_control_message,
    create_status_message,
)
from livekit_bridge import LiveKitBridge

logger = logging.getLogger(__name__)


class WebSocketBridge:
    """WebSocket server that bridges Bluejay CHIRP protocol to LiveKit."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8080,
        livekit_url: Optional[str] = None,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
    ):
        """Initialize the WebSocket bridge.

        Args:
            host: Host to bind the WebSocket server to
            port: Port to bind the WebSocket server to
            livekit_url: LiveKit server URL (or from LIVEKIT_URL env var)
            api_key: LiveKit API key (or from LIVEKIT_API_KEY env var)
            api_secret: LiveKit API secret (or from LIVEKIT_API_SECRET env var)
        """
        self.host = host
        self.port = port

        # Get LiveKit credentials from environment if not provided
        self.livekit_url = livekit_url or os.environ.get("LIVEKIT_URL")
        self.api_key = api_key or os.environ.get("LIVEKIT_API_KEY")
        self.api_secret = api_secret or os.environ.get("LIVEKIT_API_SECRET")

        if not all([self.livekit_url, self.api_key, self.api_secret]):
            raise ValueError(
                "LiveKit credentials must be provided or set in environment variables: "
                "LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET"
            )

        logger.info(
            f"WebSocket bridge initialized on {self.host}:{self.port}, "
            f"connecting to LiveKit: {self.livekit_url}"
        )

    async def start(self) -> None:
        """Start the WebSocket server."""
        logger.info(f"Starting WebSocket server on {self.host}:{self.port}")

        async with websockets.serve(
            self._handle_connection,
            self.host,
            self.port,
            ping_interval=20,
            ping_timeout=20,
        ):
            logger.info(f"WebSocket server listening on ws://{self.host}:{self.port}")
            # Keep server running
            await asyncio.Future()

    async def _handle_connection(self, websocket: WebSocketServerProtocol) -> None:
        """Handle a WebSocket connection from Bluejay.

        Args:
            websocket: WebSocket connection
        """
        client_addr = websocket.remote_address
        logger.info(f"New connection from {client_addr}")

        # Create LiveKit bridge for this session
        livekit_bridge = LiveKitBridge(
            livekit_url=self.livekit_url,
            api_key=self.api_key,
            api_secret=self.api_secret,
        )

        try:
            # Connect to LiveKit room
            await livekit_bridge.connect(participant_identity=f"bluejay-{os.urandom(4).hex()}")

            # Wait for agent to join before sending session ready
            logger.info("Waiting for agent to join room...")
            agent_joined = await livekit_bridge.wait_for_agent(timeout=10.0)
            if agent_joined:
                logger.info("Agent joined, sending session ready")
            else:
                logger.warning("Agent did not join within timeout, sending session ready anyway")

            # Send session ready status
            ready_message = create_status_message(
                status="ready",
                sender="livekit-bridge",
                code="session.ready",
            )
            await websocket.send(ready_message.to_json())
            logger.info(f"Sent session ready to {client_addr}")

            # Start bidirectional message handling
            receive_task = asyncio.create_task(
                self._receive_from_bluejay(websocket, livekit_bridge)
            )
            send_task = asyncio.create_task(
                self._send_to_bluejay(websocket, livekit_bridge)
            )

            # Wait for either task to complete (or fail)
            done, pending = await asyncio.wait(
                [receive_task, send_task], return_when=asyncio.FIRST_COMPLETED
            )

            # Cancel remaining tasks
            for task in pending:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

            # Check if any task raised an exception
            for task in done:
                if task.exception():
                    logger.error(
                        f"Task failed: {task.exception()}", exc_info=task.exception()
                    )

        except Exception as e:
            logger.error(f"Error handling connection from {client_addr}: {e}", exc_info=True)

            # Try to send error message
            try:
                error_message = create_control_message(
                    message=f"Error: {str(e)}",
                    sender="livekit-bridge",
                    code="error",
                )
                await websocket.send(error_message.to_json())
            except Exception:
                pass

        finally:
            # Clean up LiveKit connection
            await livekit_bridge.disconnect()
            logger.info(f"Connection closed from {client_addr}")

    async def _receive_from_bluejay(
        self, websocket: WebSocketServerProtocol, livekit_bridge: LiveKitBridge
    ) -> None:
        """Receive messages from Bluejay and forward to LiveKit.

        Args:
            websocket: WebSocket connection
            livekit_bridge: LiveKit bridge instance
        """
        try:
            async for message in websocket:
                try:
                    # Log raw packet details
                    if isinstance(message, str):
                        packet_size = len(message.encode('utf-8'))
                        packet_type = "text"
                    elif isinstance(message, bytes):
                        packet_size = len(message)
                        packet_type = "binary"
                    else:
                        packet_size = len(str(message))
                        packet_type = "unknown"
                    
                    logger.info(
                        f"Received packet from Bluejay: "
                        f"size={packet_size} bytes, "
                        f"type={packet_type}, "
                        f"raw_length={len(message) if isinstance(message, (str, bytes)) else 'N/A'}"
                    )
                    
                    # Parse CHIRP message
                    chirp_message = ChirpMessage.from_json(message)
                    
                    # Calculate payload size
                    payload_size = len(chirp_message.payload.encode('utf-8')) if isinstance(chirp_message.payload, str) else len(chirp_message.payload)
                    
                    # Log parsed message details
                    logger.info(
                        f"Parsed CHIRP message from Bluejay: "
                        f"id={chirp_message.id}, "
                        f"type={chirp_message.type.value}, "
                        f"sender={chirp_message.sender}, "
                        f"timestamp={chirp_message.timestamp}, "
                        f"payload_size={payload_size} bytes, "
                        f"metadata={chirp_message.metadata}"
                    )
                    
                    logger.debug(
                        f"Received {chirp_message.type} message from Bluejay: "
                        f"{chirp_message.id}"
                    )

                    # Handle different message types
                    if chirp_message.type == ChirpMessageType.TEXT:
                        # Forward text to LiveKit room
                        await livekit_bridge.publish_text(chirp_message.payload)
                        logger.debug(f"Forwarded text to LiveKit: {chirp_message.payload}")

                    elif chirp_message.type == ChirpMessageType.AUDIO:
                        # Log audio-specific details
                        try:
                            decoded_audio_size = len(base64.b64decode(chirp_message.payload))
                            audio_metadata = chirp_message.metadata or {}
                            sample_rate = audio_metadata.get('sample_rate') or audio_metadata.get('sampleRateHz', 'unknown')
                            logger.info(
                                f"[AUDIO_RX] Audio message from Bluejay: "
                                f"encoded_payload_size={payload_size} bytes, "
                                f"decoded_audio_size={decoded_audio_size} bytes, "
                                f"sample_rate={sample_rate} Hz, "
                                f"channels={audio_metadata.get('channels', 'unknown')}, "
                                f"format={audio_metadata.get('format', 'unknown')}, "
                                f"duration={audio_metadata.get('duration', 'unknown')}s"
                            )
                        except Exception as e:
                            logger.warning(f"Could not decode audio payload for size calculation: {e}")
                        
                        # Forward audio to LiveKit room
                        await livekit_bridge.publish_audio_from_chirp(chirp_message)
                        logger.debug("[AUDIO_RX] Forwarded audio to LiveKit")

                    elif chirp_message.type == ChirpMessageType.STATUS:
                        # Handle status messages
                        logger.info(f"Status from Bluejay: {chirp_message.payload}")

                    elif chirp_message.type == ChirpMessageType.CONTROL:
                        # Handle control messages
                        logger.info(
                            f"Control message from Bluejay: {chirp_message.payload}"
                        )

                        # Check for session end signals
                        if chirp_message.metadata and chirp_message.metadata.get(
                            "code"
                        ) in ["session.end", "stop"]:
                            logger.info("Received session end signal")
                            break

                        # Send acknowledgement
                        ack_message = create_control_message(
                            message="ack",
                            sender="livekit-bridge",
                            code="control.ack",
                        )
                        await websocket.send(ack_message.to_json())

                except Exception as e:
                    logger.error(f"Error processing message from Bluejay: {e}", exc_info=True)

                    # Send error response
                    try:
                        error_message = create_control_message(
                            message="invalid or unsupported payload",
                            sender="livekit-bridge",
                            code="bad_request",
                        )
                        await websocket.send(error_message.to_json())
                    except Exception:
                        pass

        except websockets.exceptions.ConnectionClosed:
            logger.info("WebSocket connection closed by Bluejay")
        except Exception as e:
            logger.error(f"Error receiving from Bluejay: {e}", exc_info=True)
            raise

    async def _send_to_bluejay(
        self, websocket: WebSocketServerProtocol, livekit_bridge: LiveKitBridge
    ) -> None:
        """Send messages from LiveKit to Bluejay.

        Args:
            websocket: WebSocket connection
            livekit_bridge: LiveKit bridge instance
        """
        try:
            message_count = 0
            async for message in livekit_bridge.get_outbound_messages():
                try:
                    await websocket.send(message.to_json())
                    message_count += 1
                    
                    # Log audio messages being sent back to Bluejay
                    if message.type == ChirpMessageType.AUDIO:
                        payload_size = len(message.payload.encode('utf-8')) if isinstance(message.payload, str) else len(message.payload)
                        logger.info(
                            f"[AUDIO_TX] Sent audio message #{message_count} to Bluejay: "
                            f"id={message.id}, payload_size={payload_size} bytes, "
                            f"sample_rate={message.metadata.get('sampleRateHz', 'unknown') if message.metadata else 'unknown'}Hz"
                        )
                    else:
                        logger.debug(
                            f"Sent {message.type} message to Bluejay: {message.id}"
                        )
                except Exception as e:
                    logger.error(f"Error sending message to Bluejay: {e}", exc_info=True)
                    break

        except Exception as e:
            logger.error(f"Error in send loop: {e}", exc_info=True)
            raise


async def run_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    livekit_url: Optional[str] = None,
    api_key: Optional[str] = None,
    api_secret: Optional[str] = None,
) -> None:
    """Run the WebSocket bridge server.

    Args:
        host: Host to bind to (default: 0.0.0.0)
        port: Port to bind to (default: 8080)
        livekit_url: LiveKit server URL (optional, uses LIVEKIT_URL env var)
        api_key: LiveKit API key (optional, uses LIVEKIT_API_KEY env var)
        api_secret: LiveKit API secret (optional, uses LIVEKIT_API_SECRET env var)
    """
    bridge = WebSocketBridge(
        host=host,
        port=port,
        livekit_url=livekit_url,
        api_key=api_key,
        api_secret=api_secret,
    )
    await bridge.start()

