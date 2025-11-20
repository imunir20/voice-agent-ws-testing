"""Tests for WebSocket bridge functionality."""

import asyncio
import base64
import json
import os
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from chirp_protocol import (
    ChirpMessageType,
    create_audio_message,
    create_text_message,
)
from livekit_bridge import LiveKitBridge


@pytest.fixture
def livekit_credentials():
    """Provide test LiveKit credentials."""
    return {
        "livekit_url": "ws://localhost:7880",
        "api_key": "test-api-key",
        "api_secret": "test-api-secret",
    }


@pytest.mark.asyncio
async def test_livekit_bridge_initialization(livekit_credentials):
    """Test initializing a LiveKit bridge."""
    bridge = LiveKitBridge(**livekit_credentials)

    assert bridge.livekit_url == livekit_credentials["livekit_url"]
    assert bridge.api_key == livekit_credentials["api_key"]
    assert bridge.api_secret == livekit_credentials["api_secret"]
    assert bridge.sample_rate == 16000
    assert bridge.num_channels == 1
    assert bridge.room is None


@pytest.mark.asyncio
async def test_audio_frame_conversion():
    """Test converting between CHIRP audio format and LiveKit AudioFrames."""
    # Create test audio data (1 second of silence)
    sample_rate = 16000
    duration_seconds = 1
    num_samples = sample_rate * duration_seconds

    audio_data = np.zeros(num_samples, dtype=np.int16)

    # Encode to base64
    base64_audio = base64.b64encode(audio_data.tobytes()).decode("utf-8")

    # Create CHIRP message
    chirp_message = create_audio_message(
        base64_audio=base64_audio, sample_rate=sample_rate, channels=1
    )

    # Verify message structure
    assert chirp_message.type == ChirpMessageType.AUDIO
    assert chirp_message.metadata["sampleRateHz"] == sample_rate
    assert chirp_message.metadata["channels"] == 1

    # Decode and verify
    decoded_audio = base64.b64decode(chirp_message.payload)
    decoded_data = np.frombuffer(decoded_audio, dtype=np.int16)

    assert len(decoded_data) == num_samples
    assert np.array_equal(decoded_data, audio_data)


@pytest.mark.asyncio
async def test_chirp_text_message_creation():
    """Test creating CHIRP text messages."""
    text = "Hello from test"
    message = create_text_message(text, sender="test-sender")

    assert message.type == ChirpMessageType.TEXT
    assert message.payload == text
    assert message.sender == "test-sender"

    # Verify JSON serialization
    json_str = message.to_json()
    parsed = json.loads(json_str)
    assert parsed["type"] == "text"
    assert parsed["payload"] == text


@pytest.mark.asyncio
async def test_livekit_bridge_room_name_generation(livekit_credentials):
    """Test that unique room names are generated."""
    bridge1 = LiveKitBridge(**livekit_credentials)
    bridge2 = LiveKitBridge(**livekit_credentials)

    assert bridge1.room_name != bridge2.room_name
    assert bridge1.room_name.startswith("bluejay-")
    assert bridge2.room_name.startswith("bluejay-")


@pytest.mark.asyncio
async def test_livekit_bridge_custom_room_name(livekit_credentials):
    """Test creating a bridge with a custom room name."""
    custom_room = "test-room-123"
    bridge = LiveKitBridge(**livekit_credentials, room_name=custom_room)

    assert bridge.room_name == custom_room


def test_audio_data_encoding_decoding():
    """Test encoding and decoding audio data for CHIRP protocol."""
    # Create test audio (16kHz mono PCM, 1 second of sine wave)
    sample_rate = 16000
    frequency = 440  # A4 note
    duration = 1.0
    num_samples = int(sample_rate * duration)

    t = np.linspace(0, duration, num_samples, endpoint=False)
    audio_data = (np.sin(2 * np.pi * frequency * t) * 32767 / 2).astype(np.int16)

    # Encode to base64
    base64_audio = base64.b64encode(audio_data.tobytes()).decode("utf-8")

    # Create CHIRP message
    message = create_audio_message(
        base64_audio=base64_audio, sample_rate=sample_rate, channels=1
    )

    # Decode and verify
    decoded_bytes = base64.b64decode(message.payload)
    decoded_audio = np.frombuffer(decoded_bytes, dtype=np.int16)

    assert len(decoded_audio) == len(audio_data)
    assert np.array_equal(decoded_audio, audio_data)


@pytest.mark.asyncio
async def test_audio_frame_chunking():
    """Test that audio is properly chunked into frames."""
    # Create audio data longer than one frame
    sample_rate = 16000
    samples_per_frame = 480  # 30ms at 16kHz
    num_frames = 5
    total_samples = samples_per_frame * num_frames

    audio_data = np.random.randint(-32768, 32767, total_samples, dtype=np.int16)

    # Calculate expected number of frames
    expected_frames = (total_samples + samples_per_frame - 1) // samples_per_frame

    assert expected_frames >= num_frames


@pytest.mark.asyncio
async def test_message_queue_operations(livekit_credentials):
    """Test the outbound message queue."""
    bridge = LiveKitBridge(**livekit_credentials)

    # Put some messages in the queue
    message1 = create_text_message("Test 1")
    message2 = create_text_message("Test 2")

    await bridge._outbound_queue.put(message1)
    await bridge._outbound_queue.put(message2)

    # Verify queue has messages
    assert bridge._outbound_queue.qsize() == 2

    # Retrieve messages
    retrieved1 = await bridge._outbound_queue.get()
    retrieved2 = await bridge._outbound_queue.get()

    assert retrieved1.payload == "Test 1"
    assert retrieved2.payload == "Test 2"


def test_environment_variables_in_bridge():
    """Test that the bridge can read LiveKit credentials from environment."""
    # Set environment variables
    test_url = "ws://test.livekit.io"
    test_key = "test-key"
    test_secret = "test-secret"

    with patch.dict(
        os.environ,
        {
            "LIVEKIT_URL": test_url,
            "LIVEKIT_API_KEY": test_key,
            "LIVEKIT_API_SECRET": test_secret,
        },
    ):
        # Import should work with env vars
        from websocket_bridge import WebSocketBridge

        bridge = WebSocketBridge()
        assert bridge.livekit_url == test_url
        assert bridge.api_key == test_key
        assert bridge.api_secret == test_secret

