# backend/modules/tts/tts_engine.py

import io
import wave
import logging
import threading
from pathlib import Path
from piper import PiperVoice

logger = logging.getLogger("sakura")

# ─── Voice model path ─────────────────────────────────────────────────────────
VOICES_DIR = Path(__file__).parent.parent.parent / "voices"


class PiperEngine:
    def __init__(self):
        self._lock = threading.Lock()  # Thread-safe synthesis
        self.voice = None
        self.model_path = None
        self._load_voice()

    def _load_voice(self):
        """Auto-detect and load first available .onnx voice model."""
        onnx_files = list(VOICES_DIR.glob("*.onnx"))

        if not onnx_files:
            logger.error(f"❌ No .onnx voice models found in {VOICES_DIR}")
            logger.error("Run the download script in Step 4.2 first.")
            return

        self.model_path = onnx_files[0]
        logger.info(f"🔊 Loading voice model: {self.model_path.name}")

        self.voice = PiperVoice.load(
            str(self.model_path),
            config_path=str(self.model_path) + ".json",
            use_cuda=False   # Set True if you have CUDA GPU
        )

        logger.info("✅ Piper TTS voice loaded")

    def synthesize_to_bytes(self, text: str) -> bytes:
        if not self.voice:
            raise RuntimeError("TTS voice not loaded")

        if not text or not text.strip():
            raise ValueError("Empty text provided to TTS")

        clean_text = self._clean_for_tts(text)
        logger.info(f"🔊 Synthesizing: '{clean_text[:80]}'")

        import numpy as np

        with self._lock:
            raw_pcm = b""

            for chunk in self.voice.synthesize(clean_text):
                # Convert float32 array (-1.0 to 1.0) → int16 PCM bytes
                audio_int16 = (chunk.audio_float_array * 32767).astype(np.int16)
                raw_pcm += audio_int16.tobytes()

            logger.info(f"Raw PCM bytes: {len(raw_pcm)}")

            # Wrap PCM in proper WAV container
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(self.voice.config.sample_rate)
                wav_file.writeframes(raw_pcm)

            wav_buffer.seek(0)
            wav_bytes = wav_buffer.read()

        logger.info(f"✅ Synthesized {len(wav_bytes)} bytes")
        return wav_bytes

    def synthesize_to_file(self, text: str, output_path: str) -> str:
        """Save synthesized audio to a .wav file. Returns the path."""
        wav_bytes = self.synthesize_to_bytes(text)

        with open(output_path, "wb") as f:
            f.write(wav_bytes)

        logger.info(f"💾 Audio saved to: {output_path}")
        return output_path

    def _clean_for_tts(self, text: str) -> str:
        """
        Remove elements that don't synthesize well:
        emojis, markdown, URLs, excessive punctuation.
        """
        import re

        # Remove emojis
        emoji_pattern = re.compile(
            "["
            "\U0001F600-\U0001F64F"  # emoticons
            "\U0001F300-\U0001F5FF"  # symbols & pictographs
            "\U0001F680-\U0001F6FF"  # transport & map
            "\U0001F1E0-\U0001F1FF"  # flags
            "\U00002702-\U000027B0"
            "\U000024C2-\U0001F251"
            "]+",
            flags=re.UNICODE
        )
        text = emoji_pattern.sub("", text)

        # Remove markdown bold/italic
        text = re.sub(r"\*{1,3}(.*?)\*{1,3}", r"\1", text)

        # Remove URLs
        text = re.sub(r"https?://\S+", "", text)

        # Normalize whitespace
        text = re.sub(r"\s+", " ", text).strip()

        # Cap length — TTS gets slow on very long texts
        if len(text) > 400:
            text = text[:400] + "..."

        return text

    @property
    def is_ready(self) -> bool:
        return self.voice is not None


# Singleton — loads model once on startup
tts = PiperEngine()