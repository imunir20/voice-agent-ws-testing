# TTS Audio Lifecycle: From Synthesis to Bluejay via CHIRP

This document explains the complete lifecycle of synthesized audio from the agent's TTS system, tracing every step from when the agent generates speech to when it's transmitted to Bluejay using the CHIRP protocol.

## Overview

The audio flow follows this path:

1. **TTS Synthesis** - Agent generates speech from text
2. **LiveKit Room Publishing** - Audio is published as a track in the LiveKit room
3. **Track Subscription** - LiveKitBridge subscribes to the agent's audio track
4. **Audio Consumption** - Audio frames are consumed and processed
5. **Resampling** - Audio is resampled from LiveKit's rate (48kHz) to Bluejay's rate (16kHz)
6. **CHIRP Encoding** - Audio is base64-encoded and wrapped in CHIRP format
7. **WebSocket Transmission** - CHIRP messages are sent to Bluejay over WebSocket

---

## Phase 1: TTS Synthesis Initiation

**Location:** `src/agent.py`

### 1.1 Agent Session Configuration

The TTS model is configured when creating the `AgentSession`:

```397:399:src/agent.py
        tts=inference.TTS(
            model="cartesia/sonic-3", voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"
        ),
```

- **Model**: Cartesia Sonic-3
- **Voice ID**: `9626c31c-bec5-4cca-baa8-f8ba9e84c8bc`
- **Default Sample Rate**: Typically 24kHz (Cartesia default) or 48kHz depending on model configuration

### 1.2 Speech Creation Event

When the LLM generates text that needs to be spoken, the TTS system synthesizes audio and fires a `speech_created` event:

```458:466:src/agent.py
    # Listen for speech creation (TTS generation)
    @session.on("speech_created")
    def on_speech_created(event: SpeechCreatedEvent):
        logger.info(
            f"[TTS] Speech created - source: {event.source}, "
            f"user_initiated: {event.user_initiated}, "
            f"speech_handle: {event.speech_handle}"
        )
        print(f"[TTS] Speech created from {event.source}")
```

**Event Properties:**

- `source`: Where the speech originated (e.g., "llm", "user")
- `user_initiated`: Whether the user triggered this speech
- `speech_handle`: Handle to the speech object

### 1.3 Automatic Publishing to LiveKit Room

The `AgentSession` automatically publishes the synthesized audio to the LiveKit room as an audio track. This happens internally within the LiveKit Agents framework - the TTS output is streamed directly into the room as a `LocalAudioTrack` published by the agent participant.

**Key Details:**

- The audio track is published automatically by `AgentSession.start()`
- The track becomes available to all participants subscribed to the room
- Sample rate: Typically 24kHz (Cartesia default) or 48kHz, which LiveKit then handles

---

## Phase 2: LiveKit Room Audio Track Publishing

**Location:** `src/agent.py` (AgentSession) → LiveKit SDK (internal)

### 2.1 Track Publication

When the agent's TTS audio track is published, LiveKit fires a `track_published` event:

```503:511:src/agent.py
    @ctx.room.on("track_published")
    def on_track_published(
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ):
        logger.info(
            f"[ROOM] Track published - kind: {publication.kind}, "
            f"participant: {participant.identity} ({participant.name})"
        )
```

**Track Properties:**

- `kind`: `TrackKind.KIND_AUDIO`
- `participant`: The agent participant publishing the track
- `publication.sid`: Unique track identifier

### 2.2 LiveKit Audio Processing

LiveKit internally:

- Receives audio frames from the TTS system
- May resample to its internal processing rate (typically 48kHz)
- Buffers and manages the audio stream
- Makes the track available for subscription

---

## Phase 3: Track Subscription by LiveKitBridge

**Location:** `src/livekit_bridge.py`

### 3.1 Automatic Subscription

The `LiveKitBridge` automatically subscribes to audio tracks from the agent participant:

```304:322:src/livekit_bridge.py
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
```

**Process:**

1. When a track is published, `_on_track_published` is called
2. If it's an audio track, the bridge automatically subscribes
3. This enables receiving audio frames from the agent

### 3.2 Track Subscribed Event

Once subscribed, LiveKit fires a `track_subscribed` event:

```324:338:src/livekit_bridge.py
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
```

**Key Action:**

- Creates an async task to consume the audio track
- The task runs `_consume_audio_track()` which processes audio frames

---

## Phase 4: Audio Frame Consumption

**Location:** `src/livekit_bridge.py` - `_consume_audio_track()`

### 4.1 Audio Stream Creation

The consumption process starts by creating an `AudioStream` from the track:

```368:378:src/livekit_bridge.py
    async def _consume_audio_track(self, track: rtc.AudioTrack) -> None:
        """Consume audio from an agent track and convert to CHIRP messages.

        Args:
            track: Audio track to consume (48kHz from LiveKit)
        """
        logger.info(f"[AUDIO_CONSUME] Starting to consume audio track: {track.sid}")

        try:
            audio_stream = rtc.AudioStream(track)
            frame_count = 0
```

**AudioStream:**

- Provides an async iterator over audio events
- Each event contains an `AudioFrame` with audio data

### 4.2 Frame Iteration

The code iterates over audio frames as they arrive:

```380:392:src/livekit_bridge.py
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
```

**Frame Properties:**

- `audio_frame.data`: Raw PCM audio bytes (16-bit signed integers)
- `audio_frame.sample_rate`: Sample rate in Hz (typically 48kHz from LiveKit)
- `audio_frame.num_channels`: Number of channels (typically 1 for mono)
- `audio_frame.samples_per_channel`: Number of samples per channel in this frame

**Frame Size:**

- At 48kHz, a 30ms frame contains ~1440 samples per channel
- Frames arrive continuously as the TTS generates audio

---

## Phase 5: Audio Processing and Resampling

**Location:** `src/livekit_bridge.py` - `_consume_audio_track()`

### 5.1 Convert to NumPy Array

The raw audio bytes are converted to a NumPy array:

```394:395:src/livekit_bridge.py
                # Convert AudioFrame to numpy array (16-bit PCM)
                audio_data_source = np.frombuffer(audio_frame.data, dtype=np.int16)
```

**Data Format:**

- **Type**: `int16` (16-bit signed integers)
- **Range**: -32768 to 32767
- **Layout**: Linear PCM, little-endian

### 5.2 Resample to Bluejay's Sample Rate

Bluejay expects audio at 16kHz, but LiveKit provides it at 48kHz. The audio is resampled:

```397:412:src/livekit_bridge.py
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
```

**Resampling Process:**

The `_resample_audio()` method handles the conversion:

```143:171:src/livekit_bridge.py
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
```

**Resampling Steps:**

1. **Normalize**: Convert int16 (-32768 to 32767) to float32 (-1.0 to 1.0)
2. **Calculate Output Size**: `output_samples = input_samples * (to_rate / from_rate)`
3. **Resample**: Use SciPy's `signal.resample()` (Fourier method)
4. **Denormalize**: Convert back to int16 range

**Example:**

- Input: 1440 samples at 48kHz (30ms)
- Output: 480 samples at 16kHz (30ms)
- Ratio: 48kHz / 16kHz = 3:1 reduction

---

## Phase 6: CHIRP Message Creation

**Location:** `src/livekit_bridge.py` → `src/chirp_protocol.py`

### 6.1 Base64 Encoding

The resampled audio is base64-encoded:

```414:415:src/livekit_bridge.py
                # Encode to base64
                base64_audio = base64.b64encode(audio_data_16k.tobytes()).decode("utf-8")
```

**Process:**

- `tobytes()`: Converts NumPy array to raw bytes
- `base64.b64encode()`: Encodes bytes to base64 string
- `.decode("utf-8")`: Converts bytes to UTF-8 string

### 6.2 CHIRP Audio Message Creation

The audio is wrapped in a CHIRP message:

```417:423:src/livekit_bridge.py
                # Create CHIRP audio message with Bluejay's sample rate
                message = create_audio_message(
                    base64_audio=base64_audio,
                    sender="agent",
                    sample_rate=output_sample_rate,
                    channels=audio_frame.num_channels,
                )
```

**CHIRP Message Structure:**

The `create_audio_message()` function creates the message:

```104:125:src/chirp_protocol.py
def create_audio_message(
    base64_audio: str,
    sender: Optional[str] = None,
    sample_rate: int = 16000,
    channels: int = 1,
    mime: str = "audio/wav",
) -> ChirpMessage:
    """Create a CHIRP audio message.

    Args:
        base64_audio: Base64-encoded audio bytes (PCM format)
        sender: Identifier of the sender
        sample_rate: Audio sample rate in Hz (default: 16000)
        channels: Number of audio channels (default: 1 for mono)
        mime: MIME type of the audio (default: "audio/wav")
    """
    return ChirpMessage(
        type=ChirpMessageType.AUDIO,
        payload=base64_audio,
        sender=sender,
        metadata={"mime": mime, "sampleRateHz": sample_rate, "channels": channels},
    )
```

**Message Fields:**

- `type`: `ChirpMessageType.AUDIO`
- `payload`: Base64-encoded PCM audio data
- `sender`: "agent"
- `metadata`:
  - `mime`: "audio/wav"
  - `sampleRateHz`: 16000
  - `channels`: 1
- `id`: Auto-generated UUID
- `timestamp`: Auto-generated ISO timestamp

### 6.3 Queue for Transmission

The message is queued for transmission:

```425:426:src/livekit_bridge.py
                # Queue for transmission
                await self._outbound_queue.put(message)
```

**Queue Details:**

- Type: `asyncio.Queue[ChirpMessage]`
- Location: `self._outbound_queue` in `LiveKitBridge`
- Purpose: Buffers messages for WebSocket transmission

---

## Phase 7: WebSocket Transmission to Bluejay

**Location:** `src/websocket_bridge.py` → `src/livekit_bridge.py`

### 7.1 Message Retrieval

The `WebSocketBridge` retrieves messages from the queue:

```271:287:src/livekit_bridge.py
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
```

**Process:**

- Continuously polls the queue with 0.1s timeout
- Yields messages as they become available
- Stops when `_connected` becomes False

### 7.2 WebSocket Send Loop

The `WebSocketBridge` sends messages to Bluejay:

```284:318:src/websocket_bridge.py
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
```

**Process:**

1. Iterates over messages from `get_outbound_messages()`
2. Serializes message to JSON using `message.to_json()`
3. Sends JSON string over WebSocket using `websocket.send()`
4. Logs audio message details

### 7.3 JSON Serialization

The CHIRP message is serialized to JSON:

```46:59:src/chirp_protocol.py
    def to_json(self) -> str:
        """Serialize message to JSON string."""
        data = {
            "id": self.id,
            "type": self.type.value,
            "payload": self.payload,
        }
        if self.sender is not None:
            data["sender"] = self.sender
        if self.timestamp is not None:
            data["timestamp"] = self.timestamp
        if self.metadata is not None:
            data["metadata"] = self.metadata
        return json.dumps(data)
```

**JSON Structure:**

```json
{
  "id": "uuid-here",
  "type": "audio",
  "payload": "base64-encoded-audio-data...",
  "sender": "agent",
  "timestamp": "2024-01-01T12:00:00.000Z",
  "metadata": {
    "mime": "audio/wav",
    "sampleRateHz": 16000,
    "channels": 1
  }
}
```

### 7.4 WebSocket Transmission

The JSON string is sent over the WebSocket connection to Bluejay:

- **Protocol**: WebSocket (ws:// or wss://)
- **Format**: Text frame containing JSON
- **Encoding**: UTF-8
- **Frame Size**: Variable (depends on audio chunk size)

**Example Payload Size:**

- 30ms of audio at 16kHz mono = 480 samples
- 480 samples × 2 bytes (int16) = 960 bytes raw
- Base64 encoding: ~1280 bytes
- JSON overhead: ~200 bytes
- **Total**: ~1480 bytes per frame

---

## Complete Flow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│ Phase 1: TTS Synthesis                                         │
│ ─────────────────────────────────────────────────────────────── │
│ AgentSession (agent.py)                                        │
│   ↓                                                             │
│ LLM generates text → TTS model (Cartesia Sonic-3)             │
│   ↓                                                             │
│ Synthesized audio (24kHz or 48kHz)                            │
│   ↓                                                             │
│ speech_created event fired                                     │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 2: LiveKit Room Publishing                                │
│ ─────────────────────────────────────────────────────────────── │
│ AgentSession automatically publishes audio track                │
│   ↓                                                             │
│ LiveKit SDK receives audio frames                              │
│   ↓                                                             │
│ LiveKit processes/resamples to 48kHz (if needed)               │
│   ↓                                                             │
│ track_published event fired                                    │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 3: Track Subscription                                     │
│ ─────────────────────────────────────────────────────────────── │
│ LiveKitBridge._on_track_published()                            │
│   ↓                                                             │
│ Auto-subscribe to audio track                                  │
│   ↓                                                             │
│ track_subscribed event fired                                   │
│   ↓                                                             │
│ Create async task: _consume_audio_track()                      │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 4: Audio Frame Consumption                               │
│ ─────────────────────────────────────────────────────────────── │
│ _consume_audio_track() starts                                  │
│   ↓                                                             │
│ Create AudioStream from track                                  │
│   ↓                                                             │
│ Iterate over audio frames (48kHz, ~1440 samples/frame)         │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 5: Audio Processing                                      │
│ ─────────────────────────────────────────────────────────────── │
│ Convert bytes → NumPy int16 array                               │
│   ↓                                                             │
│ Resample: 48kHz → 16kHz (using scipy.signal.resample)         │
│   ↓                                                             │
│ Output: ~480 samples/frame at 16kHz                           │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 6: CHIRP Encoding                                        │
│ ─────────────────────────────────────────────────────────────── │
│ Encode audio to base64                                         │
│   ↓                                                             │
│ Create ChirpMessage with:                                      │
│   - type: AUDIO                                                │
│   - payload: base64_audio                                      │
│   - metadata: {sampleRateHz: 16000, channels: 1}              │
│   ↓                                                             │
│ Queue message in _outbound_queue                               │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ Phase 7: WebSocket Transmission                                │
│ ─────────────────────────────────────────────────────────────── │
│ WebSocketBridge._send_to_bluejay()                             │
│   ↓                                                             │
│ Retrieve message from queue (get_outbound_messages)            │
│   ↓                                                             │
│ Serialize to JSON (message.to_json())                          │
│   ↓                                                             │
│ Send over WebSocket (websocket.send())                         │
│   ↓                                                             │
│ Bluejay receives CHIRP audio message                           │
└─────────────────────────────────────────────────────────────────┘
```

---

## Key Technical Details

### Sample Rate Conversions

| Stage            | Sample Rate              | Frame Size (30ms) | Notes                      |
| ---------------- | ------------------------ | ----------------- | -------------------------- |
| TTS Output       | 24kHz (Cartesia default) | ~720 samples      | Model-dependent            |
| LiveKit Internal | 48kHz                    | ~1440 samples     | Standard processing rate   |
| Bluejay Input    | 16kHz                    | ~480 samples      | CHIRP protocol requirement |

### Audio Format Specifications

- **Format**: Linear PCM
- **Bit Depth**: 16-bit signed integers
- **Endianness**: Little-endian
- **Channels**: Mono (1 channel)
- **Encoding**: Base64 for CHIRP payload

### Frame Timing

- **Frame Duration**: 30ms (typical)
- **Frame Rate**: ~33.3 frames/second
- **Latency Considerations**:
  - TTS synthesis: Variable (depends on text length)
  - LiveKit processing: <10ms typically
  - Resampling: <1ms per frame
  - WebSocket transmission: <10ms typically
  - **Total End-to-End**: ~50-100ms + TTS synthesis time

### Buffer Sizes

- **LiveKit Frame**: ~2880 bytes (1440 samples × 2 bytes)
- **Resampled Frame**: ~960 bytes (480 samples × 2 bytes)
- **Base64 Encoded**: ~1280 bytes
- **JSON Message**: ~1480 bytes total

---

## Error Handling

### Connection Loss

If the WebSocket connection is lost:

- `_connected` flag is set to False
- `get_outbound_messages()` stops yielding
- `_send_to_bluejay()` loop exits
- Audio frames continue to be consumed but queued messages are dropped

### Resampling Errors

If resampling fails:

- Exception is logged
- Frame is skipped
- Processing continues with next frame

### Queue Overflow

If the outbound queue fills up:

- `asyncio.Queue.put()` will block
- This naturally throttles audio consumption
- Prevents memory exhaustion

---

## Logging Points

The system logs at key points:

1. **TTS Creation**: `[TTS] Speech created` (agent.py:461)
2. **Track Published**: `Track published` (livekit_bridge.py:310)
3. **Track Subscribed**: `Track subscribed` (livekit_bridge.py:331)
4. **Consumption Start**: `[AUDIO_CONSUME] Starting to consume` (livekit_bridge.py:374)
5. **Frame Processing**: `[AUDIO_CONSUME] Consumed N frames` (every 100 frames)
6. **Resampling**: `[AUDIO_CONSUME] Resampling from XHz to YHz` (livekit_bridge.py:400)
7. **CHIRP Creation**: `[AUDIO_CONSUME] Queued audio frame` (livekit_bridge.py:429)
8. **WebSocket Send**: `[AUDIO_TX] Sent audio message to Bluejay` (websocket_bridge.py:303)

---

## Summary

The complete lifecycle involves:

1. **TTS synthesis** by Cartesia Sonic-3 model (24kHz or 48kHz)
2. **Automatic publishing** to LiveKit room as audio track
3. **Automatic subscription** by LiveKitBridge
4. **Frame-by-frame consumption** at 48kHz
5. **Resampling** to 16kHz for Bluejay compatibility
6. **Base64 encoding** and CHIRP message wrapping
7. **WebSocket transmission** to Bluejay as JSON

The entire process is designed to be low-latency and handle real-time audio streaming efficiently, with proper error handling and logging at each stage.
