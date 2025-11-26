"""LiveKit bridge for connecting websocket to LiveKit rooms."""

import asyncio
import base64
import logging
import os
from typing import AsyncIterator, Optional

import numpy as np
from livekit import api, rtc
from scipy import signal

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
        text_only: bool = False,
    ):
        """Initialize the LiveKit bridge.

        Args:
            livekit_url: LiveKit server URL
            api_key: LiveKit API key
            api_secret: LiveKit API secret
            room_name: Optional room name (generated if not provided)
            text_only: If True, create a text-only room (no audio tracks)
        """
        self.livekit_url = livekit_url
        self.api_key = api_key
        self.api_secret = api_secret
        self.text_only = text_only
        
        # Generate room name with text-only prefix if needed
        if room_name:
            self.room_name = room_name
        elif text_only:
            self.room_name = f"bluejay-text-{os.urandom(8).hex()}"
        else:
            self.room_name = f"bluejay-{os.urandom(8).hex()}"

        # LiveKit components
        self.room: Optional[rtc.Room] = None
        self.audio_source: Optional[rtc.AudioSource] = None
        self.audio_track: Optional[rtc.LocalAudioTrack] = None

        # Audio parameters
        # Bluejay sends/receives at 16kHz mono PCM
        self.bluejay_sample_rate = 16000
        # LiveKit expects 48kHz
        self.livekit_sample_rate = 48000
        self.num_channels = 1
        # Frame size for Bluejay (30ms frames at 16kHz)
        self.bluejay_samples_per_channel = 480
        # Frame size for LiveKit (30ms frames at 48kHz)
        self.livekit_samples_per_channel = 1440

        # Message queues for outbound messages
        self._outbound_queue: asyncio.Queue[ChirpMessage] = asyncio.Queue()
        self._connected = False
        self._tasks: list[asyncio.Task] = []
        self._agent_joined_event: Optional[asyncio.Event] = None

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
        
        # Create event to signal when agent joins
        self._agent_joined_event = asyncio.Event()

        # Set up event handlers
        self.room.on("participant_connected")(self._on_participant_connected)
        self.room.on("track_published")(self._on_track_published)
        self.room.on("track_subscribed")(self._on_track_subscribed)
        self.room.on("track_unsubscribed")(self._on_track_unsubscribed)
        
        # Register text stream handler for agent responses (lk.transcription topic)
        self.room.register_text_stream_handler(
            "lk.transcription",
            self._handle_text_stream
        )

        await self.room.connect(self.livekit_url, token)
        logger.info(f"Connected to room {self.room_name}")
        
        # Check if agent is already in the room
        if self.room.remote_participants:
            logger.info("Agent already in room")
            self._agent_joined_event.set()

        # Only create and publish audio tracks if not in text-only mode
        if not self.text_only:
            # Create audio source and track for publishing at LiveKit's sample rate
            self.audio_source = rtc.AudioSource(self.livekit_sample_rate, self.num_channels)
            self.audio_track = rtc.LocalAudioTrack.create_audio_track(
                "bluejay-audio", self.audio_source
            )

            # Publish audio track
            options = rtc.TrackPublishOptions(
                source=rtc.TrackSource.SOURCE_MICROPHONE
            )
            await self.room.local_participant.publish_track(self.audio_track, options)
            logger.info("Published audio track to room")
        else:
            logger.info("Text-only mode: skipping audio track creation")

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
        self._agent_joined_event = None
        logger.info("Disconnected from LiveKit room")

    async def wait_for_agent(self, timeout: float = 10.0) -> bool:
        """Wait for agent to join the room.
        
        Args:
            timeout: Maximum time to wait in seconds
            
        Returns:
            True if agent joined, False if timeout
        """
        if not self._agent_joined_event:
            return False
        
        try:
            await asyncio.wait_for(self._agent_joined_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            logger.warning(f"Timeout waiting for agent to join after {timeout}s")
            return False

    def _resample_audio(
        self, audio_data: np.ndarray, from_rate: int, to_rate: int
    ) -> np.ndarray:
        """Resample audio data from one sample rate to another.

        Args:
            audio_data: Input audio samples as int16 array
            from_rate: Source sample rate
            to_rate: Target sample rate

        Returns:
            Resampled audio data as int16 array
        """
        if from_rate == to_rate:
            return audio_data

        # Convert to float32 for resampling
        audio_float = audio_data.astype(np.float32) / 32768.0

        # Calculate number of output samples
        num_output_samples = int(len(audio_float) * to_rate / from_rate)

        # Resample using scipy
        resampled_float = signal.resample(audio_float, num_output_samples)

        # Convert back to int16
        resampled_int16 = (resampled_float * 32768.0).astype(np.int16)

        return resampled_int16

    async def publish_audio_from_chirp(self, chirp_message: ChirpMessage) -> None:
        """Publish audio from a CHIRP audio message to the LiveKit room.

        Args:
            chirp_message: CHIRP audio message with base64-encoded PCM data
        """
        if self.text_only:
            logger.warning("[AUDIO_PUBLISH] Cannot publish audio: session is text-only")
            return
        
        if not self._connected or not self.audio_source:
            logger.warning("[AUDIO_PUBLISH] Cannot publish audio: not connected to LiveKit room")
            return

        try:
            # Decode base64 audio
            audio_bytes = base64.b64decode(chirp_message.payload)
            logger.debug(
                f"[AUDIO_PUBLISH] Received audio chunk: {len(audio_bytes)} bytes "
                f"(message_id: {chirp_message.id})"
            )

            # Get sample rate from metadata (Bluejay may send at different rates)
            metadata = chirp_message.metadata or {}
            source_sample_rate = metadata.get('sample_rate') or metadata.get('sampleRateHz') or self.bluejay_sample_rate
            
            logger.info(
                f"[AUDIO_PUBLISH] Audio metadata - sample_rate: {source_sample_rate}Hz, "
                f"channels: {metadata.get('channels', 'unknown')}, "
                f"format: {metadata.get('format', 'unknown')}"
            )

            # Convert to numpy array (16-bit PCM)
            audio_data_source = np.frombuffer(audio_bytes, dtype=np.int16)
            logger.debug(
                f"[AUDIO_PUBLISH] Decoded to {len(audio_data_source)} samples at {source_sample_rate}Hz"
            )

            # Resample to LiveKit's expected rate (48kHz) if needed
            if source_sample_rate != self.livekit_sample_rate:
                audio_data_48k = self._resample_audio(
                    audio_data_source, source_sample_rate, self.livekit_sample_rate
                )
                logger.debug(
                    f"[AUDIO_PUBLISH] Resampled from {source_sample_rate}Hz to {self.livekit_sample_rate}Hz"
                )
            else:
                audio_data_48k = audio_data_source

            # Create AudioFrame and publish
            # Split into frames if necessary
            num_samples = len(audio_data_48k)
            frames_published = 0
            for i in range(0, num_samples, self.livekit_samples_per_channel):
                frame_data = audio_data_48k[i : i + self.livekit_samples_per_channel]
                if len(frame_data) == 0:
                    break

                # Pad last frame if needed
                if len(frame_data) < self.livekit_samples_per_channel:
                    frame_data = np.pad(
                        frame_data,
                        (0, self.livekit_samples_per_channel - len(frame_data)),
                        mode="constant",
                    )

                audio_frame = rtc.AudioFrame(
                    data=frame_data.tobytes(),
                    sample_rate=self.livekit_sample_rate,
                    num_channels=self.num_channels,
                    samples_per_channel=len(frame_data),
                )

                await self.audio_source.capture_frame(audio_frame)
                frames_published += 1

            logger.info(
                f"[AUDIO_PUBLISH] Published {frames_published} audio frames to room: "
                f"{len(audio_data_source)} samples ({source_sample_rate}Hz) -> {num_samples} samples (48kHz)"
            )

        except Exception as e:
            logger.error(f"[AUDIO_PUBLISH] Error publishing audio to room: {e}", exc_info=True)

    async def publish_text(self, text: str) -> None:
        """Publish text data to the LiveKit room.

        Args:
            text: Text to publish
        """
        if not self._connected or not self.room:
            logger.warning("Cannot publish text: not connected to LiveKit room")
            return

        try:
            await self.room.local_participant.send_text(text, topic="lk.chat")
            # await self.room.local_participant.publish_data(
            #     text.encode("utf-8"),
            #     reliable=True,
            #     topic="lk.chat",  # AgentSession listens on lk.chat for text input
            # )
            logger.info(f"Published text to room on lk.chat topic: {text}")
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
        
        # Signal that agent has joined (assuming first remote participant is the agent)
        if self._agent_joined_event and not self._agent_joined_event.is_set():
            self._agent_joined_event.set()
            logger.info("Agent joined event signaled")
        
        # Subscribe to any already-published audio tracks
        for publication in participant.track_publications.values():
            if publication.kind == rtc.TrackKind.KIND_AUDIO and not publication.subscribed:
                logger.info(
                    f"Subscribing to existing audio track {publication.sid} "
                    f"from {participant.identity}"
                )
                publication.set_subscribed(True)

    def _on_track_published(
        self,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        """Handle track published event - subscribe to audio tracks."""
        logger.info(
            f"Track published: {publication.kind} from {participant.identity} "
            f"(sid: {publication.sid})"
        )
        
        # Automatically subscribe to audio tracks from the agent
        if publication.kind == rtc.TrackKind.KIND_AUDIO:
            logger.info(
                f"Auto-subscribing to audio track {publication.sid} "
                f"from {participant.identity}"
            )
            # Use the publication's set_subscribed method
            publication.set_subscribed(True)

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

        # If it's an audio track, start consuming it (skip in text-only mode)
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            if self.text_only:
                logger.warning(
                    f"[AUDIO_CONSUME] Audio track subscribed in text-only session, ignoring"
                )
                return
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

    def _handle_text_stream(self, reader, participant_identity: str) -> None:
        """Handle incoming text stream from agent.
        
        Args:
            reader: Text stream reader
            participant_identity: Identity of the participant sending the stream
        """

        # Create async task to handle the stream
        task = asyncio.create_task(
            self._async_handle_text_stream(reader, participant_identity)
        )
        self._tasks.append(task)
        task.add_done_callback(lambda t: self._tasks.remove(t))

    async def _async_handle_text_stream(
        self, reader, participant_identity: str
    ) -> None:
        """Async handler for text stream.
        
        Args:
            reader: Text stream reader
            participant_identity: Identity of the participant sending the stream
        """
        try:
            info = reader.info
            
            # Check if this is a final transcription
            # is_final = info.attributes.get("lk.transcription_final", "false") == "true"
            is_final = True  # is_final is always true since text-only mode's interim transcripts are always final
            is_transcription = info.attributes.get("lk.transcribed_track_id") is not None
            segment_id = info.attributes.get("lk.segment_id")

            logger.info(f"INFO: {info}")
            
            logger.info(
                f"📥 Text stream received from {participant_identity}\n"
                f"  Topic: {info.topic}\n"
                f"  Final: {is_final}\n"
                f"  Is transcription: {is_transcription}\n"
                f"  Segment ID: {segment_id}"
            )
            
            # Read the entire text after the stream completes
            text = await reader.read_all()
            
            # Only forward final messages to avoid duplicates
            # (interim messages are for live typing updates)
            if is_final:
                logger.info(
                    f"✅ Received final text response ({len(text)} chars): "
                    f"{text}"
                )
                
                # Create CHIRP text message and queue it
                message = create_text_message(
                    text=text, sender=participant_identity
                )
                self._outbound_queue.put_nowait(message)
                logger.info(f"✅ Queued text message for Bluejay")
            else:
                logger.info(
                    f"Received interim text (not forwarding): {text}"
                )

        except Exception as e:
            logger.error(f"Error handling text stream: {e}", exc_info=True)

    async def _consume_audio_track(self, track: rtc.AudioTrack) -> None:
        """Consume audio from an agent track and convert to CHIRP messages.

        Args:
            track: Audio track to consume (48kHz from LiveKit)
        """
        logger.info(f"[AUDIO_CONSUME] Starting to consume audio track: {track.sid}")

        try:
            audio_stream = rtc.AudioStream(track)
            frame_count = 0

            async for event in audio_stream:
                if not self._connected:
                    break

                audio_frame = event.frame
                frame_count += 1

                # Log periodically (every 100 frames to avoid spam)
                if frame_count % 100 == 0:
                    logger.info(
                        f"[AUDIO_CONSUME] Consumed {frame_count} audio frames from agent "
                        f"(track: {track.sid}, sample_rate: {audio_frame.sample_rate}Hz)"
                    )

                # Convert AudioFrame to numpy array (16-bit PCM)
                audio_data_source = np.frombuffer(audio_frame.data, dtype=np.int16)

                # Resample to Bluejay's expected rate (16kHz)
                # Agent TTS might output at 24kHz (default) or 48kHz
                if audio_frame.sample_rate != self.bluejay_sample_rate:
                    logger.debug(
                        f"[AUDIO_CONSUME] Resampling from {audio_frame.sample_rate}Hz "
                        f"to {self.bluejay_sample_rate}Hz"
                    )
                    audio_data_16k = self._resample_audio(
                        audio_data_source,
                        audio_frame.sample_rate,
                        self.bluejay_sample_rate,
                    )
                    output_sample_rate = self.bluejay_sample_rate
                else:
                    audio_data_16k = audio_data_source
                    output_sample_rate = self.bluejay_sample_rate

                # Encode to base64
                base64_audio = base64.b64encode(audio_data_16k.tobytes()).decode("utf-8")

                # Create CHIRP audio message with Bluejay's sample rate
                message = create_audio_message(
                    base64_audio=base64_audio,
                    sender="client",
                    sample_rate=output_sample_rate,
                    channels=audio_frame.num_channels,
                )

                # Queue for transmission
                await self._outbound_queue.put(message)

                # Log periodically when queuing (every 50 frames)
                if frame_count % 50 == 0:
                    logger.info(
                        f"[AUDIO_CONSUME] Queued audio frame #{frame_count} for Bluejay: "
                        f"{len(audio_data_source)} samples ({audio_frame.sample_rate}Hz) -> "
                        f"{len(audio_data_16k)} samples ({output_sample_rate}Hz)"
                    )
                else:
                    logger.debug(
                        f"[AUDIO_CONSUME] Queued audio frame #{frame_count}: "
                        f"{len(audio_data_source)} samples ({audio_frame.sample_rate}Hz) -> "
                        f"{len(audio_data_16k)} samples ({output_sample_rate}Hz)"
                    )

            logger.info(
                f"[AUDIO_CONSUME] Finished consuming audio track: {track.sid} "
                f"(total frames: {frame_count})"
            )

        except Exception as e:
            logger.error(f"[AUDIO_CONSUME] Error consuming audio track: {e}", exc_info=True)
        finally:
            logger.info(f"[AUDIO_CONSUME] Stopped consuming audio track: {track.sid}")

