import json
import logging
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import WebSocket

logger = logging.getLogger("sakura")


class SakuraState(str, Enum):
    IDLE       = "idle"
    LISTENING  = "recording"   # matches frontend RecorderState
    PROCESSING = "processing"
    SPEAKING   = "speaking"
    ERROR      = "error"


class ConnectionManager:
    def __init__(self):
        self.active: list["WebSocket"] = []

    async def connect(self, ws: "WebSocket"):
        await ws.accept()
        self.active.append(ws)
        logger.info(f"🔌 WS connected — total: {len(self.active)}")

    def disconnect(self, ws: "WebSocket"):
        if ws in self.active:
            self.active.remove(ws)
        logger.info(f"🔌 WS disconnected — total: {len(self.active)}")

    async def broadcast(self, data: dict):
        message = json.dumps(data)
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def send_state(self, state: SakuraState, **kwargs):
        await self.broadcast({"type": "state", "state": state.value, **kwargs})

    async def send_transcript(self, text: str):
        await self.broadcast({"type": "transcript", "text": text})

    async def send_response(self, speech: str, action: dict, execution: dict):
        await self.broadcast({
            "type": "response",
            "speech": speech,
            "action": action,
            "execution": execution
        })

    async def send_error(self, message: str):
        await self.broadcast({"type": "error", "message": message})


manager = ConnectionManager()