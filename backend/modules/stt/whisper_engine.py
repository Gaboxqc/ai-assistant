# backend/modules/stt/whisper_engine.py

import logging
import wave
import io
from pathlib import Path
from faster_whisper import WhisperModel

logger = logging.getLogger("sakura")


class WhisperEngine:
    def __init__(self, model_size: str = "medium", device: str = "cpu"):
        """
        model_size options: tiny, base, small, medium, large-v2
        device options: "cpu" or "cuda" (if you have a GPU)
        Start with "small" for speed, upgrade to "medium" for accuracy.
        """
        logger.info(f"🎤 Loading Whisper model: {model_size} on {device}")
        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type="int8"  # int8 = fastest on CPU, no quality loss
        )
        logger.info("✅ Whisper model loaded")

    def transcribe_file(self, audio_path: str, language: str = "es") -> str:
        """Transcribe an audio file from disk."""
        segments, info = self.model.transcribe(
            audio_path,
            language=language,
            beam_size=5,
            vad_filter=True,        # Filters out silence automatically
            vad_parameters=dict(
                min_silence_duration_ms=500
            )
        )
        text = " ".join(segment.text.strip() for segment in segments)
        logger.info(f"📝 Transcribed: '{text}'")
        return text.strip()

    def transcribe_bytes(self, audio_bytes: bytes, language: str = "es") -> str:
        """Transcribe raw audio bytes (from frontend upload)."""
        audio_buffer = io.BytesIO(audio_bytes)
        segments, _ = self.model.transcribe(
            audio_buffer,
            language=language,
            beam_size=5,
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in segments)
        logger.info(f"📝 Transcribed from bytes: '{text}'")
        return text.strip()


# Singleton — loads model once on startup
whisper = WhisperEngine(model_size="small", device="cpu")