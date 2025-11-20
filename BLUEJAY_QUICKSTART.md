# Bluejay Integration Quick Start

This is a condensed guide to get your Bluejay WebSocket integration running quickly. For detailed documentation, see [README_BLUEJAY.md](README_BLUEJAY.md).

## Prerequisites

- LiveKit Cloud account with API credentials
- Python 3.9+ with `uv` installed

## Setup (5 minutes)

### 1. Install Dependencies

```bash
uv sync
```

### 2. Configure Environment

Create `.env.local`:

```bash
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your-api-key
LIVEKIT_API_SECRET=your-api-secret
```

### 3. Start Your Agent

In terminal 1:

```bash
uv run python src/agent.py dev
```

### 4. Start the WebSocket Bridge

In terminal 2:

```bash
uv run python -m src.websocket_entrypoint
```

You should see:

```
============================================================
Bluejay WebSocket Bridge Server
============================================================
WebSocket server: ws://0.0.0.0:8080
LiveKit server: wss://your-project.livekit.cloud
============================================================
Waiting for connections from Bluejay...
```

### 5. Test Locally (Optional)

In terminal 3:

```bash
uv run python examples/test_chirp_connection.py
```

This verifies the bridge is working before connecting Bluejay.

### 6. Configure Bluejay

1. Log in to Bluejay dashboard
2. Go to your agent settings
3. Select **WebSocket** integration
4. Enter: `ws://your-server-ip:8080`
   - For local testing with ngrok/tunneling: use the tunnel URL
   - For production: use your public server URL or domain

### 7. Run Your First Simulation

Create and run a simulation in Bluejay. Watch the logs in terminal 2 to see the connection and message flow.

## Architecture

```
Bluejay Agent → WebSocket (CHIRP) → Bridge → LiveKit Room → Your Agent
                                      ↓
                                   Converts:
                                   - Audio: base64 PCM ↔ AudioFrames
                                   - Text: CHIRP ↔ LiveKit data packets
```

## What's Included

- ✅ CHIRP protocol implementation (`src/chirp_protocol.py`)
- ✅ WebSocket server (`src/websocket_bridge.py`)
- ✅ LiveKit room bridge (`src/livekit_bridge.py`)
- ✅ Bidirectional audio conversion
- ✅ Session lifecycle management
- ✅ Error handling
- ✅ Test suite (`tests/test_*.py`)
- ✅ Local test script (`examples/test_chirp_connection.py`)

## Common Issues

### "Cannot connect to WebSocket"

- Verify bridge is running: `ps aux | grep websocket_entrypoint`
- Check port is open: `netstat -tulpn | grep 8080`
- For remote testing, ensure firewall allows port 8080

### "LiveKit connection failed"

- Verify credentials in `.env.local`
- Check `LIVEKIT_URL` format (should start with `wss://`)
- Ensure your LiveKit project is active

### "Agent not responding"

- Verify your agent is running (`uv run python src/agent.py dev`)
- Check agent logs for errors
- Ensure agent is dispatching to rooms correctly

## Quick Commands

```bash
# Start agent
uv run python src/agent.py dev

# Start bridge
uv run python -m src.websocket_entrypoint

# Test locally
uv run python examples/test_chirp_connection.py

# Run tests
uv run pytest tests/test_chirp_protocol.py
uv run pytest tests/test_websocket_bridge.py

# Check logs
tail -f /var/log/bluejay-bridge.log  # if using systemd
docker logs -f bluejay-bridge        # if using Docker
```

## Next Steps

- **Production Deployment**: See [README_BLUEJAY.md#deployment](README_BLUEJAY.md#deployment)
- **Advanced Configuration**: See [README_BLUEJAY.md#configuration](README_BLUEJAY.md#configuration)
- **Troubleshooting**: See [README_BLUEJAY.md#troubleshooting](README_BLUEJAY.md#troubleshooting)
- **CHIRP Protocol**: See [README_BLUEJAY.md#chirp-protocol-reference](README_BLUEJAY.md#chirp-protocol-reference)

## Support

- Bluejay: https://docs.getbluejay.ai
- LiveKit: https://docs.livekit.io
- Issues: Check logs in terminal running `websocket_entrypoint.py`
