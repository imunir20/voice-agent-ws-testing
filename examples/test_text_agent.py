"""Simple test script to verify text-only agent connection.

This script tests the text-only agent by connecting directly to LiveKit
and sending/receiving text messages.

Usage:
    # In one terminal, start the text agent:
    uv run python src/text_agent.py dev

    # In another terminal, run this test:
    uv run python examples/test_text_agent.py
"""

import asyncio
import logging
import os
from typing import Optional

from dotenv import load_dotenv
from livekit import api, rtc

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

# Store active tasks to prevent garbage collection
_active_tasks = set()


async def async_handle_text_stream(reader, participant_identity: str, responses: list):
    """Handle incoming text stream from agent.

    Args:
        reader: Text stream reader
        participant_identity: Identity of the participant sending the stream
        responses: List to append responses to
    """
    try:
        info = reader.info
        logger.info(
            f"📥 Text stream received from {participant_identity}\n"
            f"  Topic: {info.topic}\n"
            f"  Timestamp: {info.timestamp}"
        )

        # Read the entire text after the stream completes
        text = await reader.read_all()
        logger.info(f"✅ Received response ({len(text)} chars): {text[:150]}{'...' if len(text) > 150 else ''}")
        responses.append(text)
    except Exception as e:
        logger.error(f"❌ Error reading text stream: {e}", exc_info=True)


def handle_text_stream(reader, participant_identity: str, responses: list):
    """Wrapper to handle text stream in async context."""
    task = asyncio.create_task(
        async_handle_text_stream(reader, participant_identity, responses)
    )
    _active_tasks.add(task)
    task.add_done_callback(lambda t: _active_tasks.remove(t))


async def test_text_agent(
    livekit_url: Optional[str] = None,
    api_key: Optional[str] = None,
    api_secret: Optional[str] = None,
    room_name: str = "test-text-room",
):
    """Test connection to the text-only agent.

    Args:
        livekit_url: LiveKit server URL (defaults to LIVEKIT_URL env var)
        api_key: LiveKit API key (defaults to LIVEKIT_API_KEY env var)
        api_secret: LiveKit API secret (defaults to LIVEKIT_API_SECRET env var)
        room_name: Name of the room to join
    """
    # Get credentials from environment if not provided
    livekit_url = livekit_url or os.getenv("LIVEKIT_URL")
    api_key = api_key or os.getenv("LIVEKIT_API_KEY")
    api_secret = api_secret or os.getenv("LIVEKIT_API_SECRET")

    if not all([livekit_url, api_key, api_secret]):
        logger.error(
            "Missing LiveKit credentials. Set LIVEKIT_URL, LIVEKIT_API_KEY, "
            "and LIVEKIT_API_SECRET environment variables."
        )
        return

    logger.info(f"Connecting to LiveKit room: {room_name}")

    # Generate access token
    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity("test-client")
        .with_name("Test Client")
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
            )
        )
        .to_jwt()
    )

    # Connect to room
    room = rtc.Room()
    responses = []

    try:
        # Register handler for agent responses (lk.transcription topic)
        room.register_text_stream_handler(
            "lk.transcription",
            lambda reader, participant_identity: handle_text_stream(
                reader, participant_identity, responses
            ),
        )

        # Connect to room
        await room.connect(livekit_url, token)
        logger.info("✅ Connected to room successfully!")

        # Wait a moment for agent to join
        await asyncio.sleep(2)

        # Check if agent is in the room
        remote_participants = list(room.remote_participants.values())
        if not remote_participants:
            logger.warning("⚠️ No agent found in room. Make sure the agent is running!")
            logger.info("Waiting a bit longer for agent to join...")
            await asyncio.sleep(3)
            remote_participants = list(room.remote_participants.values())

        if remote_participants:
            logger.info(f"✅ Found {len(remote_participants)} participant(s) in room")
        else:
            logger.error("❌ Agent not found. Make sure the agent is running!")
            return

        # Send a text message
        test_message = "Hello! I would like to schedule an appointment for tomorrow at 10 AM"
        logger.info(f"📤 Sending text message: {test_message}")
        initial_response_count = len(responses)
        info = await room.local_participant.send_text(test_message, topic="lk.chat")
        logger.info(f"✓ Sent text message (stream ID: {info.stream_id})")

        # Wait for response with timeout
        logger.info("⏳ Waiting for agent response...")
        timeout = 20.0
        start_time = asyncio.get_event_loop().time()
        while len(responses) == initial_response_count:
            await asyncio.sleep(0.5)
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= timeout:
                logger.warning(f"⚠️ Timeout waiting for response after {timeout}s")
                break

        if len(responses) > initial_response_count:
            logger.info(f"✅ Received {len(responses) - initial_response_count} response(s)")
            for i, response in enumerate(responses[initial_response_count:], 1):
                logger.info(f"\nResponse {i}:\n{response}")
        else:
            logger.warning("⚠️ No response received from agent")

        # Send another message
        await asyncio.sleep(1)
        test_message2 = "My name is John Smith"
        logger.info(f"\n📤 Sending second message: {test_message2}")
        second_response_count = len(responses)
        info2 = await room.local_participant.send_text(test_message2, topic="lk.chat")
        logger.info(f"✓ Sent text message (stream ID: {info2.stream_id})")

        # Wait for second response
        logger.info("⏳ Waiting for second agent response...")
        start_time = asyncio.get_event_loop().time()
        while len(responses) == second_response_count:
            await asyncio.sleep(0.5)
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= timeout:
                logger.warning(f"⚠️ Timeout waiting for second response after {timeout}s")
                break

        if len(responses) > second_response_count:
            logger.info(f"✅ Received {len(responses)} total responses")
            for i, response in enumerate(responses[second_response_count:], 1):
                logger.info(f"\nSecond Response {i}:\n{response}")
        else:
            logger.warning("⚠️ No second response received")

        logger.info("\n✅ Test completed!")

    except Exception as e:
        logger.error(f"❌ Error: {e}", exc_info=True)
    finally:
        await room.disconnect()
        logger.info("Disconnected from room")


if __name__ == "__main__":
    print("=" * 60)
    print("Text-Only Agent Test")
    print("=" * 60)
    print()
    print("This script will:")
    print("  1. Connect to a LiveKit room")
    print("  2. Send text messages to the agent")
    print("  3. Listen for agent responses")
    print()
    print("Make sure the text agent is running first:")
    print("  uv run python src/text_agent.py dev")
    print()
    print("=" * 60)
    print()

    asyncio.run(test_text_agent())

