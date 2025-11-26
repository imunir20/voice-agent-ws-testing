"""Test script for text/chat mode with the WebSocket bridge.

This script tests text-only communication (no audio) to verify that:
1. Text messages are sent correctly via the lk.chat topic
2. Agent receives and processes text input
3. Agent responses come back as text
4. The full text conversation flow works

Usage:
    # Terminal 1: Start the agent
    uv run python src/agent.py dev

    # Terminal 2: Start the WebSocket bridge with text-only mode enabled
    TEXT_ONLY_MODE=true uv run python -m src.websocket_entrypoint

    # Terminal 3: Run this test
    uv run python examples/test_text_chat.py

Note: The TEXT_ONLY_MODE environment variable enables text-only sessions.
      When set to "true", the bridge creates rooms with "bluejay-text-*" names,
      which the agent automatically detects and runs in text-only mode.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone

import websockets

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class TextChatTester:
    """Test text/chat mode with the WebSocket bridge."""

    def __init__(self, url: str = "ws://localhost:8080"):
        self.url = url
        self.websocket = None
        self.message_count = 0

    async def send_text(self, text: str) -> None:
        """Send a text message via CHIRP protocol.

        Args:
            text: The text message to send
        """
        message = {
            "type": "text",
            "payload": text,
            "sender": "test-client",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        await self.websocket.send(json.dumps(message))
        logger.info(f"📤 Sent: {text}")

    async def receive_message(self, timeout: float = 10.0) -> dict | None:
        """Receive and parse a message from the bridge.

        Args:
            timeout: How long to wait for a message

        Returns:
            Parsed message dict or None if timeout
        """
        try:
            raw_message = await asyncio.wait_for(
                self.websocket.recv(), timeout=timeout
            )
            message = json.loads(raw_message)
            self.message_count += 1
            return message
        except asyncio.TimeoutError:
            return None

    async def wait_for_session_ready(self) -> bool:
        """Wait for the session ready status message.

        Returns:
            True if session is ready, False otherwise
        """
        logger.info("⏳ Waiting for session ready...")
        message = await self.receive_message(timeout=10.0)
        
        if not message:
            logger.error("❌ No session ready message received")
            return False

        if message.get("type") == "status" and message.get("payload") == "ready":
            logger.info("✅ Session ready!")
            return True
        else:
            logger.warning(f"⚠️ Unexpected initial message: {message}")
            return False

    async def wait_for_text_response(self, timeout: float = 15.0) -> str | None:
        """Wait for a text response from the agent.

        Args:
            timeout: How long to wait for response

        Returns:
            The text response or None if timeout
        """
        logger.info("⏳ Waiting for agent response...")
        start_time = asyncio.get_event_loop().time()
        
        while (asyncio.get_event_loop().time() - start_time) < timeout:
            message = await self.receive_message(timeout=timeout)
            
            if not message:
                logger.warning("❌ No response received (timeout)")
                return None
            
            msg_type = message.get("type")
            sender = message.get("sender", "unknown")
            
            if msg_type == "text":
                text = message.get("payload", "")
                logger.info(f"✅ Received from {sender}: {text[:150]}{'...' if len(text) > 150 else ''}")
                return text
            elif msg_type == "audio":
                logger.info(f"🔊 Received audio from {sender} (skipping in text-only test)")
            elif msg_type == "status":
                logger.info(f"ℹ️ Status: {message.get('payload')}")
            elif msg_type == "control":
                logger.info(f"🎛️ Control: {message.get('payload')}")
            else:
                logger.warning(f"⚠️ Unknown message type: {msg_type}")
        
        return None

    async def run_conversation_test(self) -> bool:
        """Run a full conversation test.

        Returns:
            True if test passes, False otherwise
        """
        logger.info(f"🔌 Connecting to {self.url}...")
        
        try:
            async with websockets.connect(self.url) as websocket:
                self.websocket = websocket
                logger.info("✅ Connected!")

                # Step 1: Wait for session ready
                if not await self.wait_for_session_ready():
                    return False

                # Step 2: Send greeting
                print("\n" + "="*60)
                print("TEST 1: Greeting")
                print("="*60)
                await self.send_text("Hello!")
                response = await self.wait_for_text_response()
                if not response:
                    logger.error("❌ No greeting response")
                    return False
                print(f"✅ Got greeting response")

                # Step 3: Request appointment
                print("\n" + "="*60)
                print("TEST 2: Appointment Request")
                print("="*60)
                await asyncio.sleep(1)  # Brief pause
                await self.send_text("I'd like to schedule an appointment for cardiology")
                response = await self.wait_for_text_response(timeout=20.0)
                if not response:
                    logger.error("❌ No appointment response")
                    return False
                
                # Check if agent is asking for information
                if any(keyword in response.lower() for keyword in ["name", "information", "help", "schedule"]):
                    print(f"✅ Agent responded appropriately to appointment request")
                else:
                    logger.warning(f"⚠️ Response might not be appropriate: {response[:100]}")

                # Step 4: Provide details
                print("\n" + "="*60)
                print("TEST 3: Provide Patient Details")
                print("="*60)
                await asyncio.sleep(1)
                await self.send_text("My name is John Smith, date of birth January 15, 1980, phone number 555-1234")
                response = await self.wait_for_text_response(timeout=20.0)
                if not response:
                    logger.error("❌ No response to patient details")
                    return False
                print(f"✅ Agent acknowledged patient details")

                # Step 5: Provide appointment time
                print("\n" + "="*60)
                print("TEST 4: Request Specific Time")
                print("="*60)
                await asyncio.sleep(1)
                await self.send_text("Tomorrow at 10 AM would be great")
                response = await self.wait_for_text_response(timeout=20.0)
                if not response:
                    logger.error("❌ No response to time request")
                    return False
                
                # Check if agent confirms or checks availability
                if any(keyword in response.lower() for keyword in ["available", "book", "confirm", "appointment", "schedule"]):
                    print(f"✅ Agent handled appointment time")
                else:
                    logger.warning(f"⚠️ Response might not be appropriate: {response[:100]}")

                # Step 6: Say goodbye
                print("\n" + "="*60)
                print("TEST 5: Closing")
                print("="*60)
                await asyncio.sleep(1)
                await self.send_text("Thank you!")
                response = await self.wait_for_text_response(timeout=15.0)
                if response:
                    print(f"✅ Got closing response")

                print("\n" + "="*60)
                print("✅ ALL TESTS PASSED!")
                print("="*60)
                print(f"\nTotal messages exchanged: {self.message_count}")
                print("Text mode is working correctly!")
                return True

        except websockets.exceptions.WebSocketException as e:
            logger.error(f"❌ WebSocket error: {e}")
            logger.error("Make sure the WebSocket bridge is running!")
            return False
        except Exception as e:
            logger.error(f"❌ Error: {e}", exc_info=True)
            return False


async def main():
    """Run the text chat test."""
    print("="*60)
    print("TEXT/CHAT MODE TEST")
    print("="*60)
    print()
    print("This test verifies text-only communication with the agent.")
    print()
    print("Prerequisites:")
    print("  1. Agent running: uv run python src/agent.py dev")
    print("  2. Bridge running with text-only mode:")
    print("     TEXT_ONLY_MODE=true uv run python -m src.websocket_entrypoint")
    print()
    print("Note: Set TEXT_ONLY_MODE=true to enable text-only sessions.")
    print("      The agent will automatically detect text-only mode from room names.")
    print()
    print("="*60)
    print()
    
    await asyncio.sleep(1)  # Brief pause for readability
    
    tester = TextChatTester()
    success = await tester.run_conversation_test()
    
    print()
    if success:
        print("🎉 Test completed successfully!")
        print("Your text/chat mode is ready for Bluejay!")
    else:
        print("❌ Test failed. Check the logs above for details.")
        print()
        print("Common issues:")
        print("  - Make sure both agent and bridge are running")
        print("  - Check that LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET are set")
        print("  - Look for errors in the agent and bridge logs")
    print()


if __name__ == "__main__":
    asyncio.run(main())

