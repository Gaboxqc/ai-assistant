from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

import json
import logging
from modules.stt.whisper_engine import whisper
from config import settings
from models.schemas import ChatRequest, ChatResponse, Action, TranscribeResponse, VoiceCommandResponse
from modules.llm.ollama_client import ollama

from modules.os_controller.action_parser import parse, ActionType
from modules.os_controller.executor import execute, ActionResult
from models.schemas import FullCommandResponse, ExecutionResult

from fastapi.responses import StreamingResponse, Response
from modules.tts.tts_engine import tts

from fastapi import WebSocket, WebSocketDisconnect
from core.pipeline import manager, SakuraState
import tempfile

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger("sakura")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("🌸 Sakura-chan starting up...")
    if not await ollama.health_check():
        logger.error("❌ Ollama is not running! Start it with: ollama serve")
    else:
        logger.info(f"✅ Ollama connected — model: {settings.ollama_model}")

    if tts.is_ready:
        logger.info(f"✅ Piper TTS ready — {tts.model_path.name}")
    else:
        logger.error("❌ TTS voice model not found — run the download script")
        
    yield
    # Shutdown
    await ollama.aclose()
    logger.info("🌸 Sakura-chan shutting down~")


app = FastAPI(
    title="Sakura Assistant API",
    version="0.1.0",
    lifespan=lifespan
)

# CRITICAL: Lock CORS to localhost only
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        f"http://localhost:{settings.api_port}",
        "tauri://localhost",          # Tauri frontend origin
        "http://localhost:1420",      # Tauri dev server default
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _parse_llm_response(raw: str) -> ChatResponse:
    try:
        cleaned = raw.strip()

        # Remove markdown fences if present
        if "```json" in cleaned:
            cleaned = cleaned.split("```json")[1].split("```")[0].strip()
        elif "```" in cleaned:
            cleaned = cleaned.split("```")[1].split("```")[0].strip()

        # Find the JSON object boundaries
        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1

        if start == -1 or end == 0:
            raise ValueError("No JSON found")

        json_str = cleaned[start:end]
        data = json.loads(json_str)

        speech = data.get("speech", "")
        action_data = data.get("action", {})

        # Handle case where action is a string instead of dict
        if isinstance(action_data, str):
            action_data = {"type": "none", "payload": ""}

        return ChatResponse(
            speech=speech,
            action=Action(
                type=action_data.get("type", "none"),
                payload=action_data.get("payload", "") or ""
            ),
            raw=raw
        )

    except (ValueError, KeyError, json.JSONDecodeError):
        # Fallback: return raw text as speech, no action
        return ChatResponse(
            speech=raw,
            action=Action(type="none"),
            raw=raw
        )


@app.get("/health")
async def health():
    ollama_ok = await ollama.health_check()
    return {
        "status": "ok" if ollama_ok else "degraded",
        "ollama": ollama_ok,
        "model": settings.ollama_model
    }

@app.post("/chat")
async def chat(request: ChatRequest):
    try:
        logger.info(f"📨 Received request: {request.messages}")

        response = await ollama.chat(
            messages=[m.model_dump() for m in request.messages],
            stream=False
        )

        logger.info(f"🤖 Raw Ollama response: {response}")

        raw_content = response["message"]["content"]

        logger.info(f"📝 Raw content: {repr(raw_content)}")

        return _parse_llm_response(raw_content)

    except Exception as e:
        logger.error(f"💥 Full error: {type(e).__name__}: {repr(str(e))}")
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    async def generate():
        try:
            async for chunk in await ollama.chat(
                messages=[m.model_dump() for m in request.messages],
                stream=True
            ):
                # Server-Sent Events format
                yield f"data: {json.dumps({'chunk': chunk})}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )

@app.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(audio: UploadFile = File(...)):
    """
    Accepts a .wav or .webm audio file, returns transcribed text.
    Frontend will send mic recording blobs here.
    """
    try:
        audio_bytes = await audio.read()

        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio file")

        logger.info(f"🎤 Received audio: {audio.filename}, {len(audio_bytes)} bytes")

        text = whisper.transcribe_bytes(audio_bytes)

        if not text:
            return TranscribeResponse(text="", language="es")

        return TranscribeResponse(text=text, language="es")

    except Exception as e:
        logger.error(f"STT error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/voice-command", response_model=VoiceCommandResponse)
async def voice_command(audio: UploadFile = File(...)):
    """
    Full pipeline in one endpoint:
    Audio → Whisper (STT) → Ollama (LLM) → Structured Response
    This is the main endpoint the frontend will use.
    """
    try:
        # Step 1: Transcribe audio to text
        audio_bytes = await audio.read()
        transcription = whisper.transcribe_bytes(audio_bytes)

        if not transcription:
            return VoiceCommandResponse(
                transcription="",
                speech="No escuché nada~nya. ¿Puedes repetir?",
                action=Action(type="none"),
                raw=""
            )

        logger.info(f"🎤 Voice input: '{transcription}'")

        # Step 2: Send to LLM
        response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )

        raw_content = response["message"]["content"]

        # Step 3: Parse and return
        parsed = _parse_llm_response(raw_content)

        return VoiceCommandResponse(
            transcription=transcription,
            speech=parsed.speech,
            action=parsed.action,
            raw=parsed.raw
        )

    except Exception as e:
        logger.error(f"Voice command error: {e}")
        raise HTTPException(status_code=503, detail=str(e))

@app.post("/execute", response_model=FullCommandResponse)
async def execute_command(request: ChatRequest):
    """
    Full pipeline: Text → LLM → Parse → Sanitize → Execute → Response
    This is the production endpoint that actually controls the OS.
    """
    try:
        # Step 1: Get LLM response
        response = await ollama.chat(
            messages=[m.model_dump() for m in request.messages],
            stream=False
        )
        raw_content = response["message"]["content"]
        parsed_response = _parse_llm_response(raw_content)

        # Step 2: Parse and sanitize the action
        parsed_action = parse({
            "type": parsed_response.action.type,
            "payload": parsed_response.action.payload
        })

        # Step 3: Execute (sandboxed)
        result = execute(parsed_action)

        logger.info(f"🎯 Action result: {result.message}")

        return FullCommandResponse(
            speech=parsed_response.speech,
            action=parsed_response.action,
            execution=ExecutionResult(
                success=result.success,
                message=result.message,
                data=result.data
            ),
            raw=raw_content
        )

    except Exception as e:
        logger.error(f"Execute error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/voice-execute", response_model=FullCommandResponse)
async def voice_execute(audio: UploadFile = File(...)):
    """
    The MASTER endpoint — complete pipeline:
    Audio → Whisper → Ollama → Parser → Sandbox → Execute
    """
    try:
        # Step 1: Transcribe
        audio_bytes = await audio.read()
        transcription = whisper.transcribe_bytes(audio_bytes)

        if not transcription:
            return FullCommandResponse(
                transcription="",
                speech="No escuché nada~nya. ¿Puedes repetir? 🌸",
                action=Action(type="none"),
                execution=ExecutionResult(success=False, message="Empty transcription"),
                raw=""
            )

        logger.info(f"🎤 Voice: '{transcription}'")

        # Step 2: LLM
        response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )
        raw_content = response["message"]["content"]
        parsed_response = _parse_llm_response(raw_content)

        # Step 3: Parse + sanitize
        parsed_action = parse({
            "type": parsed_response.action.type,
            "payload": parsed_response.action.payload
        })

        # Step 4: Execute
        result = execute(parsed_action)

        return FullCommandResponse(
            transcription=transcription,
            speech=parsed_response.speech,
            action=parsed_response.action,
            execution=ExecutionResult(
                success=result.success,
                message=result.message,
                data=result.data
            ),
            raw=raw_content
        )

    except Exception as e:
        logger.error(f"Voice execute error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


# ─── TTS Endpoints ────────────────────────────────────────────────────────────

@app.post("/speak")
async def speak(request: dict):
    try:
        text = request.get("text", "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="No text provided")

        audio_bytes = await tts.synthesize_to_bytes(text)

        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",        # ← MP3 instead of WAV
            headers={
                "Content-Disposition": "inline; filename=sakura.mp3",
                "Content-Length": str(len(audio_bytes))
            }
        )
    except Exception as e:
        logger.error(f"TTS error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/tts/status")
async def tts_status():
    """Check if TTS engine is loaded and ready."""
    return {
        "ready": tts.is_ready,
        "model": tts.model_path.name if tts.model_path else None
    }


@app.post("/voice-full", response_model=FullCommandResponse)
async def voice_full(audio: UploadFile = File(...)):
    """
    THE COMPLETE PIPELINE — everything in one endpoint:
    🎤 Audio → 👂 STT → 🧠 LLM → 🛡️ Sandbox → ⚡ Execute → 🔊 TTS

    Returns JSON with execution result.
    Frontend plays the speech audio via /speak separately.
    """
    try:
        # Step 1: Transcribe audio
        audio_bytes = await audio.read()
        transcription = whisper.transcribe_bytes(audio_bytes)

        if not transcription:
            fallback_speech = "No escuché nada~nya. ¿Puedes repetir? 🌸"
            return FullCommandResponse(
                transcription="",
                speech=fallback_speech,
                action=Action(type="none"),
                execution=ExecutionResult(
                    success=False,
                    message="Empty transcription"
                ),
                raw=""
            )

        logger.info(f"🎤 Heard: '{transcription}'")

        # Step 2: LLM
        llm_response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )
        raw_content = llm_response["message"]["content"]
        parsed = _parse_llm_response(raw_content)

        # Step 3: Parse + sanitize action
        parsed_action = parse({
            "type": parsed.action.type,
            "payload": parsed.action.payload
        })

        # Step 4: Execute OS action
        result = execute(parsed_action)

        # Step 5: Synthesize speech in background
        # (frontend will call /speak with the speech text)
        logger.info(f"🔊 Speech ready: '{parsed.speech[:60]}...'")

        return FullCommandResponse(
            transcription=transcription,
            speech=parsed.speech,
            action=parsed.action,
            execution=ExecutionResult(
                success=result.success,
                message=result.message,
                data=result.data
            ),
            raw=raw_content
        )

    except Exception as e:
        logger.error(f"Voice full pipeline error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """
    Main real-time WebSocket connection.

    Message protocol (client → server):
    { "type": "audio_chunk", "data": <base64 bytes> }  ← streaming mic data
    { "type": "audio_end" }                             ← stop recording
    { "type": "ping" }                                  ← keepalive

    Message protocol (server → client):
    { "type": "state", "state": "listening|processing|speaking|idle" }
    { "type": "transcript", "text": "..." }
    { "type": "response", "speech": "...", "action": {...}, "execution": {...} }
    { "type": "error", "message": "..." }
    """
    origin = ws.headers.get("origin", "")
    if origin and origin not in ("tauri://localhost", "http://localhost:1420"):
        await ws.close(code=1008)
        return
    await manager.connect(ws)
    audio_chunks: list[bytes] = []

    try:
        await manager.send_state(SakuraState.IDLE)

        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))

            elif msg_type == "start_recording":
                audio_chunks.clear()
                await manager.send_state(SakuraState.LISTENING)
                logger.info("🎤 Recording started via WS")

            elif msg_type == "audio_chunk":
                # Receive base64-encoded audio chunk
                import base64
                chunk_b64 = msg.get("data", "")
                if chunk_b64:
                    audio_chunks.append(base64.b64decode(chunk_b64))

            elif msg_type == "audio_end":
                if not audio_chunks:
                    await manager.send_state(SakuraState.IDLE)
                    continue

                await manager.send_state(SakuraState.PROCESSING)

                try:
                    # Combine all chunks
                    audio_bytes = b"".join(audio_chunks)
                    audio_chunks.clear()

                    # Step 1: Transcribe
                    transcription = whisper.transcribe_bytes(audio_bytes)
                    logger.info(f"🎤 WS transcription: '{transcription}'")

                    if not transcription.strip():
                        await manager.send_state(SakuraState.IDLE)
                        continue

                    await manager.send_transcript(transcription)

                    # Step 2: LLM
                    llm_response = await ollama.chat(
                        messages=[{"role": "user", "content": transcription}],
                        stream=False
                    )
                    raw_content = llm_response["message"]["content"]
                    parsed = _parse_llm_response(raw_content)

                    # Step 3: Execute OS action
                    parsed_action = parse({
                        "type": parsed.action.type,
                        "payload": parsed.action.payload
                    })
                    result = execute(parsed_action)

                    # Step 4: Send response to frontend
                    await manager.send_response(
                        speech=parsed.speech,
                        action={
                            "type": parsed.action.type,
                            "payload": parsed.action.payload
                        },
                        execution={
                            "success": result.success,
                            "message": result.message
                        }
                    )

                    # Step 5: TTS — guard against empty speech
                    await manager.send_state(SakuraState.SPEAKING)

                    speech_text = parsed.speech.strip()

                    # Fallback if LLM returned empty speech
                    if not speech_text:
                        speech_text = "Listo~desu!"

                    tts_bytes = await tts.synthesize_to_bytes(speech_text)

                    if len(tts_bytes) < 100:
                        # Audio too small — skip playback, go straight to idle
                        logger.warning(f"⚠️ TTS produced too few bytes: {len(tts_bytes)}, skipping")
                        await manager.send_state(SakuraState.IDLE)
                        continue

                    # Send audio as base64
                    import base64
                    audio_b64 = base64.b64encode(tts_bytes).decode()
                    await ws.send_text(json.dumps({
                        "type": "audio",
                        "data": audio_b64,
                        "mime": "audio/mpeg"
                    }))

                except Exception as e:
                    logger.error(f"WS pipeline error: {e}")
                    await manager.send_error(str(e))
                    await manager.send_state(SakuraState.IDLE)

    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception as e:
        logger.error(f"WS error: {e}")
        manager.disconnect(ws)