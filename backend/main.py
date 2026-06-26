from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import json
import logging
from modules.stt.whisper_engine import whisper
from config import settings
from models.schemas import ChatRequest, ChatResponse, Action, TranscribeResponse, VoiceCommandResponse
from modules.llm.ollama_client import ollama

from modules.os_controller.action_parser import parse, ActionType
from modules.os_controller.executor import execute, ActionResult
from models.schemas import FullCommandResponse, ExecutionResult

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
        # Clean the raw string first
        cleaned = raw.strip()

        # Wrap in braces if model forgot the outer {}
        if not cleaned.startswith("{"):
            cleaned = "{" + cleaned
        if not cleaned.endswith("}"):
            cleaned = cleaned + "}"

        # Remove markdown fences if present
        if "```json" in cleaned:
            cleaned = cleaned.split("```json")[1].split("```")[0].strip()

        data = json.loads(cleaned)
        return ChatResponse(
            speech=data.get("speech", raw),
            action=Action(
                type=data.get("action", {}).get("type", "none"),
                payload=data.get("action", {}).get("payload", "")
            ),
            raw=raw
        )
    except (ValueError, KeyError, json.JSONDecodeError):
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


import httpx  # add to imports at top


@app.get("/debug-ollama")
async def debug_ollama():
    """Calls Ollama directly, no modules, no classes."""
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            payload = {
                "model": "llama3",
                "messages": [
                    {"role": "user", "content": "di solo: hola"}
                ],
                "stream": False
            }
            print(">>> DIRECT OLLAMA CALL <<<", flush=True)
            response = await client.post(
                "http://localhost:11434/api/chat",
                json=payload
            )
            print(f">>> STATUS: {response.status_code}", flush=True)
            print(f">>> RAW: {repr(response.text[:500])}", flush=True)

            return {
                "status": response.status_code,
                "raw": response.text[:500]
            }
    except Exception as e:
        return {"error": type(e).__name__, "detail": str(e)}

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