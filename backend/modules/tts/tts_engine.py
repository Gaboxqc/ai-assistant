# backend/modules/tts/tts_engine.py

import io
import logging
import re
import tempfile
import os
import threading
from pathlib import Path

logger = logging.getLogger("sakura")

VOICE  = "es-MX-DaliaNeural"
PITCH  = "+50Hz"
RATE   = "+15%"
VOLUME = "+10%"


class EdgeTTSEngine:
    def __init__(self):
        self._ready = False
        self.model_path = Path(VOICE)
        self._load()

    def _load(self):
        try:
            import edge_tts
            logger.info(f"✅ edge-tts ready — voice: {VOICE}")
            self._ready = True
        except ImportError:
            logger.error("❌ edge-tts not installed")
            self._ready = False

    # ← Now async — FastAPI will await this directly
    async def synthesize_to_bytes(self, text: str) -> bytes:
        if not self._ready:
            raise RuntimeError("edge-tts not loaded")

        clean_text = self._clean_for_tts(text)
        logger.info(f"🔊 Synthesizing: '{clean_text[:80]}'")

        import edge_tts

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            # Pass prosody directly as constructor args — NO SSML wrapper
            tts = edge_tts.Communicate(
                clean_text,
                VOICE,
                pitch=PITCH,
                rate=RATE,
                volume=VOLUME
            )
            await tts.save(tmp_path)

            with open(tmp_path, "rb") as f:
                audio_bytes = f.read()
        finally:
            os.unlink(tmp_path)

        logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")
        return audio_bytes

    def _clean_for_tts(self, text: str) -> str:
        emoji_pattern = re.compile(
            "["
            "\U0001F600-\U0001F64F"
            "\U0001F300-\U0001F5FF"
            "\U0001F680-\U0001F6FF"
            "\U0001F1E0-\U0001F1FF"
            "\U00002702-\U000027B0"
            "\U000024C2-\U0001F251"
            "]+",
            flags=re.UNICODE
        )
        text = emoji_pattern.sub("", text)
        text = re.sub(r"\*{1,3}(.*?)\*{1,3}", r"\1", text)
        text = re.sub(r"https?://\S+", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        # NO XML escaping needed anymore
        if len(text) > 500:
            text = text[:500] + "."
        return text

    @property
    def is_ready(self) -> bool:
        return self._ready


tts = EdgeTTSEngine()