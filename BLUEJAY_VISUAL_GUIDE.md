# Bluejay Integration Visual Guide

## Connection Flow

```
                    ┌───────────────────────────────────┐
                    │    Bluejay Testing Platform       │
                    │   (AI Voice Agent Simulator)      │
                    └───────────────┬───────────────────┘
                                    │
                                    │ WebSocket (CHIRP Protocol)
                                    │ ws://your-server:8080
                                    ▼
                    ┌───────────────────────────────────┐
                    │    WebSocket Bridge Server        │
                    │    (websocket_entrypoint.py)      │
                    └───────────────┬───────────────────┘
                                    │
                    ┌───────────────┴───────────────────┐
                    │                                   │
                    ▼                                   ▼
        ┌───────────────────────┐       ┌───────────────────────┐
        │  CHIRP Protocol       │       │  LiveKit Bridge       │
        │  (chirp_protocol.py)  │       │  (livekit_bridge.py)  │
        └───────────┬───────────┘       └───────────┬───────────┘
                    │                               │
                    │ Parse/Create                  │ Room Management
                    │ CHIRP Messages                │ Audio Conversion
                    │                               │
                    └───────────────┬───────────────┘
                                    │
                                    ▼
                    ┌───────────────────────────────────┐
                    │      LiveKit Room (WebRTC)        │
                    │   - Unique per test session       │
                    │   - Audio tracks                  │
                    │   - Data channels                 │
                    └───────────────┬───────────────────┘
                                    │
                                    ▼
                    ┌───────────────────────────────────┐
                    │    Your LiveKit Voice Agent       │
                    │    (agent.py)                     │
                    │   - Hospital Receptionist         │
                    │   - Appointment Management        │
                    └───────────────────────────────────┘
```

## Message Flow Examples

### Text Message Flow

```
Bluejay                 Bridge                  LiveKit              Agent
   │                      │                        │                   │
   │  ┌──────────────┐   │                        │                   │
   │  │ "Hello, I'd  │   │                        │                   │
   │  │ like to book │   │                        │                   │
   │  │ appointment" │   │                        │                   │
   │  └──────┬───────┘   │                        │                   │
   │         │            │                        │                   │
   ├─────────┼───────────▶│ Parse CHIRP           │                   │
   │         │            │ text message          │                   │
   │         │            │                        │                   │
   │         │            ├────────────────────────┼──────────────────▶│
   │         │            │  Publish text data     │  Receives text    │
   │         │            │                        │                   │
   │         │            │                        │  ┌──────────────┐ │
   │         │            │                        │  │ Process with │ │
   │         │            │                        │  │ LLM          │ │
   │         │            │                        │  └──────┬───────┘ │
   │         │            │                        │         │         │
   │         │            │  ◀──────Text Response──┼─────────┘         │
   │         │            │                        │                   │
   │  ◀──────┼────────────┤ Create CHIRP          │                   │
   │         │            │ text message          │                   │
   │  ┌──────┴───────┐   │                        │                   │
   │  │ "I'd be     │   │                        │                   │
   │  │ happy to    │   │                        │                   │
   │  │ help..."    │   │                        │                   │
   │  └──────────────┘   │                        │                   │
```

### Audio Message Flow

```
Bluejay                 Bridge                  LiveKit              Agent
   │                      │                        │                   │
   │  ┌──────────────┐   │                        │                   │
   │  │ Voice input  │   │                        │                   │
   │  │ (base64 PCM) │   │                        │                   │
   │  └──────┬───────┘   │                        │                   │
   │         │            │                        │                   │
   ├─────────┼───────────▶│ Decode base64         │                   │
   │         │            │ Convert to            │                   │
   │         │            │ AudioFrames           │                   │
   │         │            │                        │                   │
   │         │            ├────────────────────────┼──────────────────▶│
   │         │            │  Publish audio track   │  STT processes    │
   │         │            │  (16kHz PCM mono)      │  audio            │
   │         │            │                        │                   │
   │         │            │                        │  ┌──────────────┐ │
   │         │            │                        │  │ LLM generates│ │
   │         │            │                        │  │ response     │ │
   │         │            │                        │  └──────┬───────┘ │
   │         │            │                        │         │         │
   │         │            │                        │  ┌──────▼───────┐ │
   │         │            │                        │  │ TTS synth    │ │
   │         │            │                        │  │ speech       │ │
   │         │            │                        │  └──────┬───────┘ │
   │         │            │                        │         │         │
   │         │            │  ◀──────AudioFrames────┼─────────┘         │
   │         │            │                        │                   │
   │         │            │ Convert to PCM        │                   │
   │         │            │ Encode base64         │                   │
   │         │            │ Create CHIRP audio    │                   │
   │  ◀──────┼────────────┤                        │                   │
   │         │            │                        │                   │
   │  ┌──────┴───────┐   │                        │                   │
   │  │ Agent voice  │   │                        │                   │
   │  │ (base64 PCM) │   │                        │                   │
   │  └──────────────┘   │                        │                   │
```

## CHIRP Message Format

### Text Message
```json
{
  "type": "text",
  "payload": "I'd like to schedule an appointment",
  "id": "msg-123",
  "sender": "bluejay-agent",
  "timestamp": "2025-01-20T10:30:00.000Z"
}
```

### Audio Message
```json
{
  "type": "audio",
  "payload": "UklGRiQAAABXQVZFZm10IBAAAA...",  // base64 PCM
  "id": "msg-124",
  "sender": "bluejay-agent",
  "timestamp": "2025-01-20T10:30:01.000Z",
  "metadata": {
    "mime": "audio/wav",
    "sampleRateHz": 16000,
    "channels": 1
  }
}
```

### Status Message
```json
{
  "type": "status",
  "payload": "ready",
  "id": "status-1",
  "sender": "livekit-bridge",
  "timestamp": "2025-01-20T10:30:00.000Z",
  "metadata": {
    "code": "session.ready"
  }
}
```

## Session Lifecycle

```
Bluejay                                Bridge                     LiveKit
   │                                      │                          │
   │ 1. Connect WebSocket                 │                          │
   ├─────────────────────────────────────▶│                          │
   │                                      │                          │
   │                                      │ 2. Create Room           │
   │                                      ├─────────────────────────▶│
   │                                      │                          │
   │                                      │ 3. Join as Participant   │
   │                                      ├─────────────────────────▶│
   │                                      │                          │
   │ 4. Session Ready                     │                          │
   │◀─────────────────────────────────────┤                          │
   │                                      │                          │
   │ 5. Exchange Messages & Audio         │                          │
   │◀────────────────────────────────────▶│◀────────────────────────▶│
   │                                      │                          │
   │                   ... Simulation runs for N minutes ...         │
   │                                      │                          │
   │ 6. Close Connection                  │                          │
   ├─────────────────────────────────────▶│                          │
   │                                      │                          │
   │                                      │ 7. Disconnect & Cleanup  │
   │                                      ├─────────────────────────▶│
   │                                      │                          │
```

## Audio Conversion Details

```
┌─────────────────────────────────────────────────────────────────┐
│  Bluejay Side (CHIRP)                                           │
│                                                                 │
│  • Format: 16kHz PCM, Mono, 16-bit                             │
│  • Encoding: Base64 string                                      │
│  • Example: "UklGRiQAAABXQVZFZm10IBAA..."                      │
└─────────────────┬───────────────────────────────────────────────┘
                  │
                  │ Bridge Converts
                  ▼
┌─────────────────────────────────────────────────────────────────┐
│  LiveKit Side (RTC)                                             │
│                                                                 │
│  • Format: AudioFrame objects                                   │
│  • Sample Rate: 16000 Hz                                        │
│  • Channels: 1 (mono)                                           │
│  • Chunk Size: 480 samples (30ms)                               │
│  • Data Type: numpy.int16                                       │
└─────────────────────────────────────────────────────────────────┘
```

## File Organization

```
agent-starter-python/
│
├── src/
│   ├── agent.py                  ← Your voice agent
│   │
│   ├── chirp_protocol.py         ← CHIRP message handling
│   │   • ChirpMessage class
│   │   • Message type enums
│   │   • Helper functions
│   │
│   ├── livekit_bridge.py         ← LiveKit integration
│   │   • Room management
│   │   • Audio conversion
│   │   • Track publishing/subscribing
│   │
│   ├── websocket_bridge.py       ← WebSocket server
│   │   • Connection handling
│   │   • CHIRP ↔ LiveKit routing
│   │   • Session lifecycle
│   │
│   └── websocket_entrypoint.py   ← Server startup
│       • CLI interface
│       • Configuration loading
│       • Logging setup
│
├── tests/
│   ├── test_chirp_protocol.py    ← Protocol tests (14 tests)
│   └── test_websocket_bridge.py  ← Bridge tests (9 tests)
│
├── examples/
│   └── test_chirp_connection.py  ← Local testing script
│
└── Documentation
    ├── README_BLUEJAY.md         ← Complete guide
    ├── BLUEJAY_QUICKSTART.md     ← Quick start
    └── IMPLEMENTATION_SUMMARY.md ← What was built
```

## Quick Commands Reference

```bash
# Development
uv run python src/agent.py dev                    # Start agent
uv run python -m src.websocket_entrypoint        # Start bridge
uv run python examples/test_chirp_connection.py  # Test locally

# Testing
uv run pytest tests/test_chirp_protocol.py -v    # Test protocol
uv run pytest tests/test_websocket_bridge.py -v  # Test bridge
uv run pytest                                     # Run all tests

# Production
docker build -f Dockerfile.bluejay -t bridge .   # Build container
docker run -p 8080:8080 bridge                   # Run container
```

## Monitoring Tips

Watch for these log messages to verify operation:

```
INFO - Bluejay WebSocket Bridge Server           ← Server started
INFO - WebSocket server: ws://0.0.0.0:8080       ← Listening
INFO - New connection from ('IP', PORT)          ← Bluejay connected
INFO - Connected to room bluejay-abc123          ← Room created
INFO - Published audio track to room             ← Ready to receive
INFO - Sent session ready to ('IP', PORT)        ← Session active
DEBUG - Received audio message from Bluejay      ← Audio flowing in
DEBUG - Sent audio message to Bluejay            ← Audio flowing out
INFO - Connection closed from ('IP', PORT)       ← Session ended
```

## Troubleshooting Flowchart

```
Connection Issues?
   │
   ├─ Cannot connect to bridge
   │    └─▶ Check: Bridge running? Port open? Firewall?
   │
   ├─ Cannot connect to LiveKit
   │    └─▶ Check: Credentials? LIVEKIT_URL correct?
   │
   └─ No audio flowing
        └─▶ Check: Agent running? Audio format? Logs?

Audio Issues?
   │
   ├─ Distorted audio
   │    └─▶ Check: Sample rate match (16kHz)? Encoding correct?
   │
   ├─ No audio received
   │    └─▶ Check: Agent subscribing? Bridge publishing?
   │
   └─ Audio cutting out
        └─▶ Check: Network? Frame size? Buffer?

Agent Issues?
   │
   ├─ Agent not responding
   │    └─▶ Check: Agent dispatching? Room name correct?
   │
   ├─ Wrong responses
   │    └─▶ Check: Prompt? Tools configured? Test with console mode
   │
   └─ Slow responses
        └─▶ Check: Model latency? Network? Turn detection?
```

## Success Metrics

When everything is working, you should see:

✅ Bridge accepts connections  
✅ Session ready status sent immediately  
✅ Audio flowing bidirectionally  
✅ Agent responses in < 2 seconds  
✅ No error messages in logs  
✅ Clean session termination  

## Support Resources

- **Documentation**: README_BLUEJAY.md
- **Quick Start**: BLUEJAY_QUICKSTART.md
- **Implementation**: IMPLEMENTATION_SUMMARY.md
- **Bluejay Docs**: https://docs.getbluejay.ai
- **LiveKit Docs**: https://docs.livekit.io

