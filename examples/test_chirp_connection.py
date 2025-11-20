"""Simple test script to verify CHIRP WebSocket connection.

This script simulates a basic Bluejay connection to test the WebSocket bridge.
Run this to verify your bridge is working before connecting Bluejay.

Usage:
    # In one terminal, start the WebSocket bridge:
    uv run python -m src.websocket_entrypoint

    # In another terminal, run this test:
    uv run python examples/test_chirp_connection.py
"""

import asyncio
import base64
import json
import logging

import numpy as np
import websockets

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def test_connection(url: str = "ws://localhost:8080"):
    """Test connection to the Bluejay WebSocket bridge.

    Args:
        url: WebSocket URL to connect to
    """
    logger.info(f"Connecting to {url}...")

    try:
        async with websockets.connect(url) as websocket:
            logger.info("Connected successfully!")

            # Wait for session ready message
            message = await websocket.recv()
            data = json.loads(message)
            logger.info(f"Received: {data['type']} - {data.get('payload', 'N/A')}")

            if data.get("type") == "status" and data.get("payload") == "ready":
                logger.info("✓ Session ready!")
            else:
                logger.warning("Unexpected initial message")

            # Send a text message
            text_message = {
                "type": "text",
                "payload": "Hello, I would like to schedule an appointment for tomorrow at 10 AM",
                "sender": "test-client",
            }
            await websocket.send(json.dumps(text_message))
            logger.info("✓ Sent text message")

            # Send a test audio message (1 second of silence)
            sample_rate = 16000
            duration_seconds = 1
            audio_data = np.zeros(sample_rate * duration_seconds, dtype=np.int16)
            base64_audio = base64.b64encode(audio_data.tobytes()).decode("utf-8")

            audio_message = {
                "type": "audio",
                "payload": base64_audio,
                "sender": "test-client",
                "metadata": {
                    "mime": "audio/wav",
                    "sampleRateHz": sample_rate,
                    "channels": 1,
                },
            }
            await websocket.send(json.dumps(audio_message))
            logger.info("✓ Sent audio message (1 second of silence)")

            # Listen for responses for a few seconds
            logger.info("Listening for responses...")
            try:
                for _ in range(10):  # Listen for up to 10 messages
                    message = await asyncio.wait_for(websocket.recv(), timeout=2.0)
                    data = json.loads(message)
                    logger.info(
                        f"Received: {data['type']} from {data.get('sender', 'unknown')}"
                    )

                    if data["type"] == "text":
                        logger.info(f"  Text: {data['payload'][:100]}...")
                    elif data["type"] == "audio":
                        audio_bytes = base64.b64decode(data["payload"])
                        num_samples = len(audio_bytes) // 2
                        logger.info(f"  Audio: {num_samples} samples")

            except asyncio.TimeoutError:
                logger.info("No more messages (timeout)")

            logger.info("\n✓ Test completed successfully!")

    except websockets.exceptions.WebSocketException as e:
        logger.error(f"WebSocket error: {e}")
        logger.error("Make sure the WebSocket bridge is running!")
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)


if __name__ == "__main__":
    print("=" * 60)
    print("CHIRP WebSocket Bridge Test")
    print("=" * 60)
    print()
    print("This script will:")
    print("  1. Connect to the WebSocket bridge")
    print("  2. Send a text message")
    print("  3. Send a test audio message")
    print("  4. Listen for responses")
    print()
    print("Make sure the bridge is running first:")
    print("  uv run python -m src.websocket_entrypoint")
    print()
    print("=" * 60)
    print()

    asyncio.run(test_connection())

