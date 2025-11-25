#!/usr/bin/env python3
"""Simple WebSocket server exactly as shown in Bluejay docs.

This tests if Bluejay can connect to a minimal implementation.
"""

import asyncio
import json
import os
import uuid
import websockets
from datetime import datetime, timezone

PORT = int(os.environ.get('PORT', '8080'))

async def handler(ws):
    print(f"New connection from {ws.remote_address}")
    
    # send greeting
    await ws.send(json.dumps({
        "id": str(uuid.uuid4()),
        "type": "status",
        "sender": "server",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": "ready",
        "metadata": {"code": "session.ready"}
    }))
    print("Sent session ready")
    
    async for raw in ws:
        msg = json.loads(raw)
        print(f"Received: {msg.get('type')} - {msg.get('payload', '')[:50]}")
        
        if msg.get("type") == "text":
            await ws.send(json.dumps({
                "type": "text",
                "payload": f"received: {msg.get('payload')}"
            }))
            print(f"Echoed text message")
            
        elif msg.get("type") == "control":
            await ws.send(json.dumps({
                "type": "status",
                "payload": "ack",
                "metadata": {"code": "control.ack"}
            }))
            print(f"Sent control ack")

async def main():
    async with websockets.serve(handler, host="0.0.0.0", port=PORT):
        print(f"ws server listening on :{PORT}")
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())

