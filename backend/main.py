from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import json
import logging

from config import settings
from models.schemas import ChatRequest, ChatResponse, Action
from modules.llm.ollama_client import ollama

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