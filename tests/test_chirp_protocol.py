"""Tests for CHIRP protocol implementation."""

import json

import pytest

from chirp_protocol import (
    ChirpMessage,
    ChirpMessageType,
    create_audio_message,
    create_control_message,
    create_status_message,
    create_text_message,
)


def test_create_text_message():
    """Test creating a CHIRP text message."""
    message = create_text_message("Hello, world!", sender="test-sender")

    assert message.type == ChirpMessageType.TEXT
    assert message.payload == "Hello, world!"
    assert message.sender == "test-sender"
    assert message.id is not None
    assert message.timestamp is not None


def test_create_audio_message():
    """Test creating a CHIRP audio message."""
    base64_audio = "dGVzdCBhdWRpbyBkYXRh"  # "test audio data" in base64
    message = create_audio_message(
        base64_audio=base64_audio,
        sender="test-sender",
        sample_rate=16000,
        channels=1,
    )

    assert message.type == ChirpMessageType.AUDIO
    assert message.payload == base64_audio
    assert message.sender == "test-sender"
    assert message.metadata is not None
    assert message.metadata["sampleRateHz"] == 16000
    assert message.metadata["channels"] == 1
    assert message.metadata["mime"] == "audio/wav"


def test_create_status_message():
    """Test creating a CHIRP status message."""
    message = create_status_message(
        status="ready", sender="test-sender", code="session.ready"
    )

    assert message.type == ChirpMessageType.STATUS
    assert message.payload == "ready"
    assert message.sender == "test-sender"
    assert message.metadata is not None
    assert message.metadata["code"] == "session.ready"


def test_create_control_message():
    """Test creating a CHIRP control message."""
    message = create_control_message(
        message="ack", sender="test-sender", code="control.ack"
    )

    assert message.type == ChirpMessageType.CONTROL
    assert message.payload == "ack"
    assert message.sender == "test-sender"
    assert message.metadata is not None
    assert message.metadata["code"] == "control.ack"


def test_message_to_json():
    """Test serializing a CHIRP message to JSON."""
    message = create_text_message("Test message", sender="test")
    json_str = message.to_json()

    data = json.loads(json_str)
    assert data["type"] == "text"
    assert data["payload"] == "Test message"
    assert data["sender"] == "test"
    assert "id" in data
    assert "timestamp" in data


def test_message_from_json():
    """Test parsing a CHIRP message from JSON."""
    json_str = json.dumps(
        {
            "id": "test-id",
            "type": "text",
            "sender": "test-sender",
            "timestamp": "2025-01-01T12:00:00.000Z",
            "payload": "Test message",
        }
    )

    message = ChirpMessage.from_json(json_str)
    assert message.id == "test-id"
    assert message.type == ChirpMessageType.TEXT
    assert message.sender == "test-sender"
    assert message.timestamp == "2025-01-01T12:00:00.000Z"
    assert message.payload == "Test message"


def test_message_minimal_fields():
    """Test parsing a CHIRP message with only required fields."""
    json_str = json.dumps({"type": "text", "payload": "Minimal message"})

    message = ChirpMessage.from_json(json_str)
    assert message.type == ChirpMessageType.TEXT
    assert message.payload == "Minimal message"
    assert message.id is not None  # Generated automatically
    assert message.sender is None
    assert message.metadata is None


def test_message_roundtrip():
    """Test that a message can be serialized and deserialized."""
    original = create_audio_message(
        base64_audio="dGVzdCBhdWRpbw==",
        sender="test-sender",
        sample_rate=16000,
        channels=1,
    )

    json_str = original.to_json()
    restored = ChirpMessage.from_json(json_str)

    assert restored.id == original.id
    assert restored.type == original.type
    assert restored.payload == original.payload
    assert restored.sender == original.sender
    assert restored.metadata == original.metadata


def test_message_to_dict():
    """Test converting a message to a dictionary."""
    message = create_text_message("Test", sender="sender")
    data = message.to_dict()

    assert isinstance(data, dict)
    assert data["type"] == "text"
    assert data["payload"] == "Test"
    assert data["sender"] == "sender"
    assert "id" in data
    assert "timestamp" in data


def test_message_from_dict():
    """Test creating a message from a dictionary."""
    data = {
        "id": "test-id",
        "type": "status",
        "payload": "ready",
        "sender": "server",
        "timestamp": "2025-01-01T12:00:00.000Z",
        "metadata": {"code": "session.ready"},
    }

    message = ChirpMessage.from_dict(data)
    assert message.id == "test-id"
    assert message.type == ChirpMessageType.STATUS
    assert message.payload == "ready"
    assert message.sender == "server"
    assert message.timestamp == "2025-01-01T12:00:00.000Z"
    assert message.metadata == {"code": "session.ready"}


@pytest.mark.parametrize(
    "message_type",
    [
        ChirpMessageType.TEXT,
        ChirpMessageType.AUDIO,
        ChirpMessageType.STATUS,
        ChirpMessageType.CONTROL,
    ],
)
def test_all_message_types(message_type):
    """Test that all message types can be created and parsed."""
    message = ChirpMessage(type=message_type, payload="test payload")

    json_str = message.to_json()
    restored = ChirpMessage.from_json(json_str)

    assert restored.type == message_type
    assert restored.payload == "test payload"

