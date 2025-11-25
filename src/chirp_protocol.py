"""CHIRP Protocol implementation for Bluejay integration.

CHIRP (Conversational Handoff for Inter-agent Realtime Protocol) is a real-time
A2A communication protocol for bidirectional agent communication over websockets.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


class ChirpMessageType(str, Enum):
    """CHIRP message types."""

    TEXT = "text"
    AUDIO = "live_audio"
    STATUS = "status"
    CONTROL = "control"


@dataclass
class ChirpMessage:
    """CHIRP protocol message.

    Required fields: type, payload
    Optional fields: id, sender, timestamp, metadata
    """

    type: ChirpMessageType
    payload: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    sender: Optional[str] = None
    timestamp: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None

    def __post_init__(self):
        """Ensure type is a ChirpMessageType enum."""
        if isinstance(self.type, str):
            self.type = ChirpMessageType(self.type)
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc).isoformat()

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

    def to_dict(self) -> dict[str, Any]:
        """Convert message to dictionary."""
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
        return data

    @classmethod
    def from_json(cls, json_str: str) -> "ChirpMessage":
        """Parse CHIRP message from JSON string."""
        data = json.loads(json_str)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChirpMessage":
        """Parse CHIRP message from dictionary."""
        return cls(
            type=ChirpMessageType(data["type"]),
            payload=data["payload"],
            id=data.get("id", str(uuid.uuid4())),
            sender=data.get("sender"),
            timestamp=data.get("timestamp"),
            metadata=data.get("metadata"),
        )


def create_text_message(
    text: str, sender: Optional[str] = None, metadata: Optional[dict[str, Any]] = None
) -> ChirpMessage:
    """Create a CHIRP text message."""
    return ChirpMessage(
        type=ChirpMessageType.TEXT, payload=text, sender=sender, metadata=metadata
    )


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


def create_status_message(
    status: str,
    sender: Optional[str] = None,
    code: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> ChirpMessage:
    """Create a CHIRP status message.

    Common status codes:
    - session.ready: Session is ready for communication
    - session.closed: Session has been closed
    """
    meta = metadata or {}
    if code is not None:
        meta["code"] = code
    return ChirpMessage(
        type=ChirpMessageType.STATUS, payload=status, sender=sender, metadata=meta
    )


def create_control_message(
    message: str,
    sender: Optional[str] = None,
    code: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> ChirpMessage:
    """Create a CHIRP control message.

    Common control codes:
    - bad_request: Invalid or unsupported payload
    - control.ack: Acknowledgement of control message
    """
    meta = metadata or {}
    if code is not None:
        meta["code"] = code
    return ChirpMessage(
        type=ChirpMessageType.CONTROL, payload=message, sender=sender, metadata=meta
    )

