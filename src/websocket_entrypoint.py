"""Entrypoint for running the Bluejay WebSocket bridge server.

Run this to start the WebSocket server that accepts connections from Bluejay
and bridges them to LiveKit rooms for agent testing.

Usage:
    python -m src.websocket_entrypoint

Or with custom settings:
    WS_HOST=0.0.0.0 WS_PORT=8080 python -m src.websocket_entrypoint

Environment variables:
    WS_HOST: Host to bind the WebSocket server to (default: 0.0.0.0)
    WS_PORT: Port to bind the WebSocket server to (default: 8080)
    LIVEKIT_URL: LiveKit server URL (required)
    LIVEKIT_API_KEY: LiveKit API key (required)
    LIVEKIT_API_SECRET: LiveKit API secret (required)
"""

import asyncio
import logging
import os
import sys

from dotenv import load_dotenv

# Load environment variables
load_dotenv(".env.local")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger(__name__)


async def main():
    """Main entrypoint for the WebSocket bridge server."""
    # Get configuration from environment
    host = os.environ.get("WS_HOST", "0.0.0.0")
    port = int(os.environ.get("WS_PORT", "8080"))

    # Check for required LiveKit credentials
    livekit_url = os.environ.get("LIVEKIT_URL")
    api_key = os.environ.get("LIVEKIT_API_KEY")
    api_secret = os.environ.get("LIVEKIT_API_SECRET")

    if not all([livekit_url, api_key, api_secret]):
        logger.error(
            "Missing required environment variables. Please set:\n"
            "  LIVEKIT_URL\n"
            "  LIVEKIT_API_KEY\n"
            "  LIVEKIT_API_SECRET"
        )
        sys.exit(1)

    logger.info("=" * 60)
    logger.info("Bluejay WebSocket Bridge Server")
    logger.info("=" * 60)
    logger.info(f"WebSocket server: ws://{host}:{port}")
    logger.info(f"LiveKit server: {livekit_url}")
    logger.info("=" * 60)
    logger.info("Waiting for connections from Bluejay...")

    # Import and run the server
    from websocket_bridge import run_server

    try:
        await run_server(
            host=host,
            port=port,
            livekit_url=livekit_url,
            api_key=api_key,
            api_secret=api_secret,
        )
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    except Exception as e:
        logger.error(f"Server error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

