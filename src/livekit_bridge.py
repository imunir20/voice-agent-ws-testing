"""LiveKit bridge for connecting websocket to LiveKit rooms."""

import asyncio
import base64
import logging
import os
from typing import AsyncIterator, Optional

import numpy as np
from livekit import api, rtc

from chirp_protocol import ChirpMessage, create_audio_message, create_text_message

logger = logging.getLogger(__name__)


class LiveKitBridge:
    """Bridge between WebSocket (CHIRP) and LiveKit room.

    This class manages:
    - Creating/joining LiveKit rooms
    - Publishing audio from websocket to room
    - Subscribing to agent audio responses
    - Converting between CHIRP format and LiveKit AudioFrames
    """

    def __init__(
        self,
        livekit_url: str,
        api_key: str,
        api_secret: str,
        room_name: Optional[str] = None,
    ):
        """Initialize the LiveKit bridge.

        Args:
            livekit_url: LiveKit server URL
            api_key: LiveKit API key
            api_secret: LiveKit API secret
            room_name: Optional room name (generated if not provided)
        """
        self.livekit_url = livekit_url
        self.api_key = api_key
        self.api_secret = api_secret
        self.room_name = room_name or f"bluejay-{os.urandom(8).hex()}"

        # LiveKit components
        self.room: Optional[rtc.Room] = None
        self.audio_source: Optional[rtc.AudioSource] = None
        self.audio_track: Optional[rtc.LocalAudioTrack] = None

        # Audio parameters (Bluejay uses 16kHz mono PCM)
        self.sample_rate = 16000
        self.num_channels = 1
        self.samples_per_channel = 480  # 30ms frames at 16kHz

        # Message queues for outbound messages
        self._outbound_queue: asyncio.Queue[ChirpMessage] = asyncio.Queue()
        self._connected = False
        self._tasks: list[asyncio.Task] = []

    async def connect(self, participant_identity: str = "bluejay-bridge") -> None:
        """Connect to LiveKit room as a participant.

        Args:
            participant_identity: Identity for this participant
        """
        logger.info(f"Connecting to LiveKit room: {self.room_name}")

        # Generate access token
        token = (
            api.AccessToken(self.api_key, self.api_secret)
            .with_identity(participant_identity)
            .with_name("Bluejay Bridge")
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=self.room_name,
                    can_publish=True,
                    can_subscribe=True,
                )
            )
            .to_jwt()
        )

        # Create and connect room
        self.room = rtc.Room()

        # Set up event handlers
        self.room.on("participant_connected")(self._on_participant_connected)
        self.room.on("track_subscribed")(self._on_track_subscribed)
        self.room.on("track_unsubscribed")(self._on_track_unsubscribed)
        self.room.on("data_received")(self._on_data_received)

        await self.room.connect(self.livekit_url, token)
        logger.info(f"Connected to room {self.room_name}")

        # Create audio source and track for publishing
        self.audio_source = rtc.AudioSource(self.sample_rate, self.num_channels)
        self.audio_track = rtc.LocalAudioTrack.create_audio_track(
            "bluejay-audio", self.audio_source
        )

        # Publish audio track
        options = rtc.TrackPublishOptions(
            source=rtc.TrackSource.SOURCE_MICROPHONE
        )
        await self.room.local_participant.publish_track(self.audio_track, options)
        logger.info("Published audio track to room")

        self._connected = True

    async def disconnect(self) -> None:
        """Disconnect from LiveKit room and cleanup."""
        logger.info("Disconnecting from LiveKit room")
        self._connected = False

        # Cancel all background tasks
        for task in self._tasks:
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

        # Disconnect room
        if self.room:
            await self.room.disconnect()
            self.room = None

        self.audio_source = None
        self.audio_track = None
        logger.info("Disconnected from LiveKit room")

    async def publish_audio_from_chirp(self, chirp_message: ChirpMessage) -> None:
        """Publish audio from a CHIRP audio message to the LiveKit room.

        Args:
            chirp_message: CHIRP audio message with base64-encoded PCM data
        """
        if not self._connected or not self.audio_source:
            logger.warning("Cannot publish audio: not connected to LiveKit room")
            return

        try:
            # Decode base64 audio
            audio_bytes = base64.b64decode(chirp_message.payload)

            # Convert to numpy array (16-bit PCM)
            audio_data = np.frombuffer(audio_bytes, dtype=np.int16)

            # Create AudioFrame and publish
            # Split into frames if necessary
            num_samples = len(audio_data)
            for i in range(0, num_samples, self.samples_per_channel):
                frame_data = audio_data[i : i + self.samples_per_channel]
                if len(frame_data) == 0:
                    break

                # Pad last frame if needed
                if len(frame_data) < self.samples_per_channel:
                    frame_data = np.pad(
                        frame_data,
                        (0, self.samples_per_channel - len(frame_data)),
                        mode="constant",
                    )

                audio_frame = rtc.AudioFrame(
                    data=frame_data.tobytes(),
                    sample_rate=self.sample_rate,
                    num_channels=self.num_channels,
                    samples_per_channel=len(frame_data),
                )

                await self.audio_source.capture_frame(audio_frame)

            logger.debug(f"Published {num_samples} audio samples to room")

        except Exception as e:
            logger.error(f"Error publishing audio to room: {e}", exc_info=True)

    async def publish_text(self, text: str) -> None:
        """Publish text data to the LiveKit room.

        Args:
            text: Text to publish
        """
        if not self._connected or not self.room:
            logger.warning("Cannot publish text: not connected to LiveKit room")
            return

        try:
            await self.room.local_participant.publish_data(
                text.encode("utf-8"), reliable=True
            )
            logger.debug(f"Published text to room: {text}")
        except Exception as e:
            logger.error(f"Error publishing text to room: {e}", exc_info=True)

    async def get_outbound_messages(self) -> AsyncIterator[ChirpMessage]:
        """Get outbound CHIRP messages (agent responses).

        Yields:
            ChirpMessage objects for transmission to Bluejay
        """
        while self._connected:
            try:
                message = await asyncio.wait_for(
                    self._outbound_queue.get(), timeout=0.1
                )
                yield message
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Error getting outbound message: {e}", exc_info=True)
                break

    def _on_participant_connected(self, participant: rtc.RemoteParticipant) -> None:
        """Handle participant connected event."""
        logger.info(
            f"Participant connected: {participant.identity} ({participant.name})"
        )

    def _on_track_subscribed(
        self,
        track: rtc.Track,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        """Handle track subscribed event."""
        logger.info(
            f"Track subscribed: {track.kind} from {participant.identity}"
        )

        # If it's an audio track, start consuming it
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            task = asyncio.create_task(self._consume_audio_track(track))
            self._tasks.append(task)

    def _on_track_unsubscribed(
        self,
        track: rtc.Track,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        """Handle track unsubscribed event."""
        logger.info(
            f"Track unsubscribed: {track.kind} from {participant.identity}"
        )

    def _on_data_received(
        self, data: rtc.DataPacket, participant: Optional[rtc.Participant]
    ) -> None:
        """Handle data received event (text messages/transcriptions)."""
        try:
            text = data.data.decode("utf-8")
            logger.info(f"Received text from {participant.identity if participant else 'unknown'}: {text}")

            # Create CHIRP text message and queue it
            message = create_text_message(
                text=text, sender=participant.identity if participant else "agent"
            )
            self._outbound_queue.put_nowait(message)

        except Exception as e:
            logger.error(f"Error handling data packet: {e}", exc_info=True)

    async def _consume_audio_track(self, track: rtc.AudioTrack) -> None:
        """Consume audio from an agent track and convert to CHIRP messages.

        Args:
            track: Audio track to consume
        """
        logger.info(f"Starting to consume audio track: {track.sid}")

        try:
            audio_stream = rtc.AudioStream(track)

            async for event in audio_stream:
                if not self._connected:
                    break

                audio_frame = event.frame

                # Convert AudioFrame to base64-encoded PCM
                audio_data = np.frombuffer(audio_frame.data, dtype=np.int16)

                # Resample if necessary
                if audio_frame.sample_rate != self.sample_rate:
                    logger.warning(
                        f"Audio resampling needed: {audio_frame.sample_rate} -> {self.sample_rate}"
                    )
                    # For now, just use the data as-is
                    # In production, you'd want proper resampling

                # Encode to base64
                base64_audio = base64.b64encode(audio_data.tobytes()).decode("utf-8")

                # Create CHIRP audio message
                message = create_audio_message(
                    base64_audio=base64_audio,
                    sender="agent",
                    sample_rate=audio_frame.sample_rate,
                    channels=audio_frame.num_channels,
                )

                # Queue for transmission
                await self._outbound_queue.put(message)

                logger.debug(
                    f"Queued audio frame: {len(audio_data)} samples at {audio_frame.sample_rate}Hz"
                )

        except Exception as e:
            logger.error(f"Error consuming audio track: {e}", exc_info=True)
        finally:
            logger.info("Stopped consuming audio track")

