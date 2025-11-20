# Bluejay WebSocket Integration

This guide explains how to set up and use the Bluejay WebSocket bridge to test your LiveKit voice agent with Bluejay's automated testing platform.

## Overview

The Bluejay WebSocket bridge enables your LiveKit voice agent to communicate with Bluejay's AI voice agents via the CHIRP (Conversational Handoff for Inter-agent Realtime Protocol) protocol. This allows you to run automated simulations without requiring a phone number.

### Architecture

```
Bluejay Agent (CHIRP) ←→ WebSocket Bridge ←→ LiveKit Room ←→ Your Agent
```

The bridge:

1. Accepts WebSocket connections from Bluejay
2. Creates a LiveKit room and joins as a programmatic participant
3. Converts CHIRP messages (text/audio) to LiveKit format
4. Forwards audio from Bluejay to the LiveKit room
5. Captures your agent's responses and sends them back to Bluejay

## Prerequisites

- Python 3.9 or higher
- LiveKit Cloud account or self-hosted LiveKit server
- Bluejay account with access to simulations
- Your LiveKit agent (the one in this project)

## Installation

1. Install the required dependencies:

```bash
uv sync
```

This will install:

- `websockets` - WebSocket server implementation
- `numpy` - Audio processing
- `livekit` - LiveKit SDK
- All other existing dependencies

## Configuration

### Environment Variables

Create or update your `.env.local` file with the following variables:

```bash
# LiveKit Configuration (required)
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your-api-key
LIVEKIT_API_SECRET=your-api-secret

# WebSocket Server Configuration (optional)
WS_HOST=0.0.0.0  # Default: 0.0.0.0 (all interfaces)
WS_PORT=8080     # Default: 8080
```

### Getting LiveKit Credentials

1. Go to your [LiveKit Cloud dashboard](https://cloud.livekit.io)
2. Select your project
3. Go to Settings → Keys
4. Copy your API Key and Secret

## Running the WebSocket Bridge

### Local Development

To run the WebSocket bridge locally:

```bash
uv run python -m src.websocket_entrypoint
```

You should see output like:

```
============================================================
Bluejay WebSocket Bridge Server
============================================================
WebSocket server: ws://0.0.0.0:8080
LiveKit server: wss://your-project.livekit.cloud
============================================================
Waiting for connections from Bluejay...
```

### Running Your Agent

In a separate terminal, run your LiveKit agent as usual:

```bash
uv run python src/agent.py dev
```

## Configuring Bluejay

1. Log in to your Bluejay dashboard
2. Go to your agent configuration
3. In the integration settings, select **WebSocket**
4. Enter your WebSocket URL:
   - Local testing: `ws://localhost:8080`
   - Deployed: `wss://your-domain.com` (or `ws://` if not using TLS)

## Testing the Integration

### Quick Test

1. Start the WebSocket bridge
2. Start your LiveKit agent
3. Create a new simulation in Bluejay
4. Run the simulation

You should see logs in the WebSocket bridge showing:

- Connection from Bluejay
- LiveKit room creation
- Audio/text message exchange
- Session completion

### Monitoring

The WebSocket bridge logs all important events:

```
INFO - New connection from ('203.0.113.45', 54321)
INFO - Connected to room bluejay-a1b2c3d4
INFO - Published audio track to room
INFO - Sent session ready to ('203.0.113.45', 54321)
DEBUG - Received audio message from Bluejay
DEBUG - Forwarded audio to LiveKit
INFO - Participant connected: agent-session (Hospital Receptionist)
DEBUG - Sent audio message to Bluejay
```

## Deployment

### Prerequisites for Production

- A server with a public IP address or domain
- Firewall configured to allow inbound WebSocket connections
- (Recommended) SSL/TLS certificate for secure WebSocket (wss://)

### Deployment Options

#### Option 1: Docker (Recommended)

Create a `Dockerfile.bluejay` in your project root:

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY pyproject.toml uv.lock ./
COPY src/ ./src/

# Install uv
RUN pip install uv

# Install dependencies
RUN uv sync --frozen

# Expose WebSocket port
EXPOSE 8080

# Run the WebSocket bridge
CMD ["uv", "run", "python", "-m", "src.websocket_entrypoint"]
```

Build and run:

```bash
docker build -f Dockerfile.bluejay -t bluejay-bridge .

docker run -d \
  --name bluejay-bridge \
  -p 8080:8080 \
  -e LIVEKIT_URL=wss://your-project.livekit.cloud \
  -e LIVEKIT_API_KEY=your-api-key \
  -e LIVEKIT_API_SECRET=your-api-secret \
  bluejay-bridge
```

#### Option 2: systemd Service

Create `/etc/systemd/system/bluejay-bridge.service`:

```ini
[Unit]
Description=Bluejay WebSocket Bridge
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/agent-starter-python
Environment="LIVEKIT_URL=wss://your-project.livekit.cloud"
Environment="LIVEKIT_API_KEY=your-api-key"
Environment="LIVEKIT_API_SECRET=your-api-secret"
Environment="WS_HOST=0.0.0.0"
Environment="WS_PORT=8080"
ExecStart=/usr/local/bin/uv run python -m src.websocket_entrypoint
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable bluejay-bridge
sudo systemctl start bluejay-bridge
```

#### Option 3: Reverse Proxy with nginx

For secure WebSocket connections (wss://), use nginx as a reverse proxy:

```nginx
server {
    listen 443 ssl http2;
    server_name your-domain.com;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # WebSocket timeouts
        proxy_connect_timeout 7d;
        proxy_send_timeout 7d;
        proxy_read_timeout 7d;
    }
}
```

### Firewall Configuration

Ensure your firewall allows inbound connections on the WebSocket port:

```bash
# UFW (Ubuntu)
sudo ufw allow 8080/tcp

# firewalld (CentOS/RHEL)
sudo firewall-cmd --permanent --add-port=8080/tcp
sudo firewall-cmd --reload

# iptables
sudo iptables -A INPUT -p tcp --dport 8080 -j ACCEPT
```

## Troubleshooting

### Connection Issues

**Problem**: Bluejay cannot connect to the WebSocket server

**Solutions**:

- Verify the server is running: `ps aux | grep websocket_entrypoint`
- Check if the port is accessible: `netstat -tulpn | grep 8080`
- Test connectivity: `curl -i -N -H "Connection: Upgrade" -H "Upgrade: websocket" http://your-server:8080`
- Check firewall rules
- Verify the URL in Bluejay settings

### LiveKit Connection Issues

**Problem**: Bridge cannot connect to LiveKit

**Solutions**:

- Verify LiveKit credentials are correct
- Check that LIVEKIT_URL uses the correct protocol (wss:// for cloud, ws:// for local)
- Test LiveKit connectivity: `curl https://your-project.livekit.cloud`
- Check LiveKit Cloud status page

### Audio Issues

**Problem**: Audio is not being transmitted properly

**Solutions**:

- Verify audio format matches (16kHz PCM mono)
- Check logs for audio frame errors
- Ensure numpy is installed correctly
- Check for audio encoding/decoding errors in logs

### Agent Not Responding

**Problem**: Agent doesn't respond to Bluejay's input

**Solutions**:

- Verify your agent is running and connected to LiveKit
- Check that the agent is dispatching to the correct rooms
- Review agent logs for errors
- Ensure the agent is subscribed to participant audio tracks

## CHIRP Protocol Reference

### Message Types

The bridge handles four CHIRP message types:

#### Text Message

```json
{
  "type": "text",
  "payload": "Hello, I need help",
  "sender": "bluejay-agent",
  "timestamp": "2025-01-01T12:00:00.000Z"
}
```

#### Audio Message

```json
{
  "type": "audio",
  "payload": "<base64-encoded-pcm>",
  "sender": "bluejay-agent",
  "timestamp": "2025-01-01T12:00:01.000Z",
  "metadata": {
    "mime": "audio/wav",
    "sampleRateHz": 16000,
    "channels": 1
  }
}
```

#### Status Message

```json
{
  "type": "status",
  "payload": "ready",
  "sender": "livekit-bridge",
  "timestamp": "2025-01-01T12:00:00.000Z",
  "metadata": {
    "code": "session.ready"
  }
}
```

#### Control Message

```json
{
  "type": "control",
  "payload": "ack",
  "sender": "livekit-bridge",
  "timestamp": "2025-01-01T12:00:00.000Z",
  "metadata": {
    "code": "control.ack"
  }
}
```

## Performance Considerations

- Each WebSocket connection creates a new LiveKit room
- Audio is processed in 30ms chunks (480 samples at 16kHz)
- Memory usage: ~50-100MB per active connection
- CPU usage: Minimal, mostly I/O bound

## Security Considerations

- **Never expose API keys in logs or error messages** (already handled in the code)
- Use secure WebSocket (wss://) in production
- Consider implementing authentication for WebSocket connections
- Use firewall rules to restrict access to trusted IP addresses
- Regularly rotate LiveKit API credentials
- Monitor for unusual connection patterns

## Support

For issues with:

- **Bluejay integration**: Contact Bluejay support
- **LiveKit connectivity**: Check [LiveKit docs](https://docs.livekit.io)
- **This bridge implementation**: Check logs and review code in:
  - `src/chirp_protocol.py` - CHIRP message handling
  - `src/livekit_bridge.py` - LiveKit integration
  - `src/websocket_bridge.py` - WebSocket server
  - `src/websocket_entrypoint.py` - Server entrypoint

## Additional Resources

- [Bluejay WebSocket Documentation](https://docs.getbluejay.ai/simulation-integrations/websockets)
- [CHIRP Protocol Specification](https://docs.getbluejay.ai/simulation-integrations/websockets#chirp-payload-schema)
- [LiveKit Agents Documentation](https://docs.livekit.io/agents)
- [LiveKit Cloud Dashboard](https://cloud.livekit.io)
