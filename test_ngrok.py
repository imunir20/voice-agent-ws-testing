#!/usr/bin/env python3
"""Test ngrok WebSocket connection.

Usage:
    python test_ngrok.py https://your-ngrok-url.ngrok-free.app
"""

import asyncio
import json
import sys

try:
    import websockets
except ImportError:
    print("Error: websockets not installed")
    print("Run: uv sync")
    sys.exit(1)


async def test_ngrok(url: str):
    """Test connection to ngrok URL."""
    # Convert https:// to wss://
    if url.startswith("https://"):
        ws_url = url.replace("https://", "wss://")
    elif url.startswith("http://"):
        ws_url = url.replace("http://", "ws://")
    else:
        ws_url = url

    print(f"Testing connection to: {ws_url}")
    print("-" * 60)

    try:
        # Connect with timeout using asyncio.wait_for instead
        websocket = await asyncio.wait_for(
            websockets.connect(ws_url),
            timeout=10
        )
        
        async with websocket:
            print("✅ Connected successfully!")

            # Wait for session ready
            message = await asyncio.wait_for(websocket.recv(), timeout=5)
            data = json.loads(message)

            print(f"✅ Received: {data.get('type')} - {data.get('payload')}")

            if data.get("type") == "status" and data.get("payload") == "ready":
                print("✅ Session ready!")
                print()
                print("=" * 60)
                print("SUCCESS! Your ngrok connection works!")
                print("=" * 60)
                print()
                print("Use this URL in Bluejay:")
                print(f"  {url}")
                print()
                print("Make sure in Bluejay settings:")
                print("  - Integration Type: WebSocket")
                print(f"  - URL: {url}")
                print("  - NOT: wss://bluejay-playbook-ilx497fg.livekit.cloud")
                return True
            else:
                print("⚠️ Unexpected response")
                return False

    except asyncio.TimeoutError:
        print("❌ Connection timeout")
        print()
        print("Possible issues:")
        print("  - ngrok not running")
        print("  - Bridge not running")
        print("  - Wrong URL")
        return False
    except websockets.exceptions.WebSocketException as e:
        print(f"❌ WebSocket Error: {e}")
        print()
        print("Possible issues:")
        print("  - Wrong URL format")
        print("  - ngrok not forwarding correctly")
        print("  - Bridge not responding")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        print()
        print("This might be a connection or network issue.")
        return False


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python test_ngrok.py https://your-ngrok-url.ngrok-free.app")
        print()
        print("Get your ngrok URL from: http://127.0.0.1:4040")
        sys.exit(1)

    url = sys.argv[1]
    result = asyncio.run(test_ngrok(url))
    sys.exit(0 if result else 1)

