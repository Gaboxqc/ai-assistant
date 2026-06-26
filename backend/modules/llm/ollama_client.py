import httpx
import json
import logging
import platform
from datetime import datetime

from config import settings
from modules.llm.prompts import SYSTEM_PROMPT

logger = logging.getLogger("sakura")


def _build_system_prompt() -> str:
    return SYSTEM_PROMPT.format(
        datetime=datetime.now().strftime("%Y-%m-%d %H:%M"),
        os_info=f"{platform.system()} {platform.release()}"
    )


class OllamaClient:
    def __init__(self):
        self._client = httpx.AsyncClient(
            base_url=settings.ollama_base_url,
            timeout=settings.ollama_timeout
        )

    async def chat(self, messages: list[dict], stream: bool = False) -> dict:
        payload = {
            "model": settings.ollama_model,
            "messages": [
                {"role": "system", "content": _build_system_prompt()},
                *messages
            ],
            "stream": False,
            "options": {"temperature": 0.75}
        }

        print(">>> CALLING OLLAMA <<<", flush=True)

        response = await self._client.post("/api/chat", json=payload)

        print(f">>> STATUS: {response.status_code}", flush=True)
        print(f">>> RAW: {repr(response.text[:300])}", flush=True)

        response.raise_for_status()
        data = response.json()

        print(f">>> KEYS: {list(data.keys())}", flush=True)

        return data

    async def health_check(self) -> bool:
        try:
            r = await self._client.get("/api/tags")
            return r.status_code == 200
        except httpx.ConnectError:
            return False

    async def aclose(self):
        await self._client.aclose()


ollama = OllamaClient()