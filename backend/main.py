from contextlib import asynccontextmanager
import base64
import json
import logging

import httpx
from fastapi import FastAPI, HTTPException, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response

from config import settings
from models.schemas import (
    ChatRequest, ChatResponse, Action,
    TranscribeResponse, VoiceCommandResponse,
    FullCommandResponse, ExecutionResult
)
from modules.llm.ollama_client import ollama
from modules.stt.whisper_engine import whisper
from modules.tts.tts_engine import tts
from modules.os_controller.action_parser import parse
from modules.os_controller.executor import execute
from core.pipeline import manager, SakuraState

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger("sakura")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🌸 Sakura-chan starting up...")

    if not await ollama.health_check():
        logger.error("❌ Ollama is not running! Start it with: ollama serve")
    else:
        logger.info(f"✅ Ollama connected — model: {settings.ollama_model}")

    if tts.is_ready:
        logger.info(f"✅ TTS ready — {tts.model_path.name}")
    else:
        logger.error("❌ TTS voice engine not ready")

    yield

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
        "tauri://localhost",
        "http://localhost:1420",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# ─── Shared helpers ─────────────────────────────────────────────────────────

def _parse_llm_response(raw: str) -> ChatResponse:
    try:
        cleaned = raw.strip()

        if "```json" in cleaned:
            cleaned = cleaned.split("```json")[1].split("```")[0].strip()
        elif "```" in cleaned:
            cleaned = cleaned.split("```")[1].split("```")[0].strip()

        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1

        if start == -1 or end == 0:
            raise ValueError("No JSON found")

        json_str = cleaned[start:end]
        data = json.loads(json_str)

        speech = data.get("speech", "")
        action_data = data.get("action", {})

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
        return ChatResponse(
            speech=raw,
            action=Action(type="none"),
            raw=raw
        )


async def _synthesize_and_send(ws: WebSocket, text: str):
    """Synthesize speech and push it to the client over the WS."""
    tts_bytes = await tts.synthesize_to_bytes(text)

    if len(tts_bytes) < 100:
        logger.warning(f"⚠️ TTS produced too few bytes: {len(tts_bytes)}, skipping")
        await manager.send_state(SakuraState.IDLE)
        return

    audio_b64 = base64.b64encode(tts_bytes).decode()
    await ws.send_text(json.dumps({
        "type": "audio",
        "data": audio_b64,
        "mime": "audio/mpeg"
    }))


# ─── Health / status ──────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    ollama_ok = await ollama.health_check()
    return {
        "status": "ok" if ollama_ok and tts.is_ready else "degraded",
        "ollama": ollama_ok,
        "model": settings.ollama_model,
        "tts_ready": tts.is_ready,
        "whisper_ready": whisper.model is not None,
    }


@app.get("/tts/status")
async def tts_status():
    return {
        "ready": tts.is_ready,
        "model": tts.model_path.name if tts.model_path else None
    }


# ─── Text-only chat (debug / manual testing) ─────────────────────────────────

@app.post("/chat")
async def chat(request: ChatRequest):
    try:
        response = await ollama.chat(
            messages=[m.model_dump() for m in request.messages],
            stream=False
        )
        raw_content = response["message"]["content"]
        return _parse_llm_response(raw_content)

    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    async def generate():
        try:
            async for chunk in await ollama.chat(
                messages=[m.model_dump() for m in request.messages],
                stream=True
            ):
                yield f"data: {json.dumps({'chunk': chunk})}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# ─── STT ──────────────────────────────────────────────────────────────────────

@app.post("/transcribe", response_model=TranscribeResponse)
async def transcribe(audio: UploadFile = File(...)):
    try:
        audio_bytes = await audio.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio file")

        text = whisper.transcribe_bytes(audio_bytes)
        return TranscribeResponse(text=text or "", language="es")

    except Exception as e:
        logger.error(f"STT error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/voice-command", response_model=VoiceCommandResponse)
async def voice_command(audio: UploadFile = File(...)):
    try:
        audio_bytes = await audio.read()
        transcription = whisper.transcribe_bytes(audio_bytes)

        if not transcription:
            return VoiceCommandResponse(
                transcription="",
                speech="No escuché nada~nya. ¿Puedes repetir?",
                action=Action(type="none"),
                raw=""
            )

        response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )
        raw_content = response["message"]["content"]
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


# ─── Text/voice → OS execution (non-realtime) ────────────────────────────────

@app.post("/execute", response_model=FullCommandResponse)
async def execute_command(request: ChatRequest):
    try:
        response = await ollama.chat(
            messages=[m.model_dump() for m in request.messages],
            stream=False
        )
        raw_content = response["message"]["content"]
        parsed_response = _parse_llm_response(raw_content)

        parsed_action = parse({
            "type": parsed_response.action.type,
            "payload": parsed_response.action.payload
        })
        result = execute(parsed_action)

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
    try:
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

        response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )
        raw_content = response["message"]["content"]
        parsed_response = _parse_llm_response(raw_content)

        parsed_action = parse({
            "type": parsed_response.action.type,
            "payload": parsed_response.action.payload
        })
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


@app.post("/voice-full", response_model=FullCommandResponse)
async def voice_full(audio: UploadFile = File(...)):
    try:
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

        llm_response = await ollama.chat(
            messages=[{"role": "user", "content": transcription}],
            stream=False
        )
        raw_content = llm_response["message"]["content"]
        parsed = _parse_llm_response(raw_content)

        parsed_action = parse({
            "type": parsed.action.type,
            "payload": parsed.action.payload
        })
        result = execute(parsed_action)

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


# ─── TTS ──────────────────────────────────────────────────────────────────────

@app.post("/speak")
async def speak(request: dict):
    try:
        text = request.get("text", "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="No text provided")

        audio_bytes = await tts.synthesize_to_bytes(text)

        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": "inline; filename=sakura.mp3",
                "Content-Length": str(len(audio_bytes))
            }
        )
    except Exception as e:
        logger.error(f"TTS error: {e}")
        raise HTTPException(status_code=503, detail=str(e))


# ─── Real-time WebSocket pipeline ─────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """
    Message protocol (client → server):
    { "type": "start_recording" }
    { "type": "audio_chunk", "data": <base64> }
    { "type": "audio_end" }
    { "type": "speaking_done" }
    { "type": "ping" }

    Message protocol (server → client):
    { "type": "state", "state": "idle|recording|processing|speaking|error" }
    { "type": "transcript", "text": "..." }
    { "type": "response", "speech": "...", "action": {...}, "execution": {...} }
    { "type": "audio", "data": <base64>, "mime": "audio/mpeg" }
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
                chunk_b64 = msg.get("data", "")
                if chunk_b64:
                    audio_chunks.append(base64.b64decode(chunk_b64))

            elif msg_type == "speaking_done":
                # Client finished playback — nothing to do, state already idle
                pass

            elif msg_type == "audio_end":
                if not audio_chunks:
                    await manager.send_state(SakuraState.IDLE)
                    continue

                await manager.send_state(SakuraState.PROCESSING)

                try:
                    audio_bytes = b"".join(audio_chunks)
                    audio_chunks.clear()

                    # Step 1: Transcribe
                    transcription = whisper.transcribe_bytes(audio_bytes)
                    logger.info(f"🎤 WS transcription: '{transcription}'")

                    # No speech detected — give Sakura a voice instead of going silent
                    if not transcription.strip():
                        await manager.send_transcript("")
                        no_speech_msg = "No escuché nada~nya. ¿Puedes repetir? 🌸"
                        await manager.send_response(
                            speech=no_speech_msg,
                            action={"type": "none", "payload": ""},
                            execution={"success": False, "message": ""}
                        )
                        await manager.send_state(SakuraState.SPEAKING)
                        await _synthesize_and_send(ws, no_speech_msg)
                        continue

                    await manager.send_transcript(transcription)

                    # Step 2: LLM — with per-connection conversation history
                    history = manager.get_history(ws)
                    llm_response = await ollama.chat(
                        messages=[*history, {"role": "user", "content": transcription}],
                        stream=False
                    )
                    raw_content = llm_response["message"]["content"]
                    parsed = _parse_llm_response(raw_content)

                    # Step 3: Sandbox + execute OS action
                    parsed_action = parse({
                        "type": parsed.action.type,
                        "payload": parsed.action.payload
                    })
                    result = execute(parsed_action)

                    # Step 4: Save this turn to conversation history
                    manager.push_turn(ws, transcription, parsed.speech)

                    # Step 5: Send response to frontend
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

                    # Step 6: TTS
                    await manager.send_state(SakuraState.SPEAKING)
                    speech_text = parsed.speech.strip() or "Listo~desu!"
                    await _synthesize_and_send(ws, speech_text)


                except httpx.ConnectError:

                    logger.error("WS pipeline error: Ollama unreachable")

                    await manager.send_error("No puedo conectar con Ollama~nya. ¿Está corriendo?")

                    await manager.send_state(SakuraState.IDLE)


                except Exception as e:

                    # logger.exception prints the FULL traceback, not just str(e)

                    logger.exception("WS pipeline error — full traceback below:")

                    await manager.send_error(f"Algo salió mal~ ({type(e).__name__})")

                    await manager.send_state(SakuraState.IDLE)

    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception as e:
        logger.error(f"WS error: {e}")
        manager.disconnect(ws)