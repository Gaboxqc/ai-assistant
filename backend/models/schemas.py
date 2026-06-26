from pydantic import BaseModel, field_validator
from typing import Literal

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    stream: bool = False

    @field_validator("messages")
    @classmethod
    def must_have_messages(cls, v):
        if not v:
            raise ValueError("messages list cannot be empty")
        return v[-20:]  # Hard cap: keep last 20 turns to avoid context bloat

class Action(BaseModel):
    type: str
    payload: str = ""

class ChatResponse(BaseModel):
    speech: str
    action: Action
    raw: str  # Full LLM output for debugging

class TranscribeResponse(BaseModel):
    text: str
    language: str = "es"

class VoiceCommandResponse(BaseModel):
    """Full pipeline: audio → text → LLM → response"""
    transcription: str
    speech: str
    action: Action
    raw: str

class ExecutionResult(BaseModel):
    success: bool
    message: str
    data: dict = {}

class FullCommandResponse(BaseModel):
    """Complete pipeline response including OS execution result"""
    transcription: str = ""
    speech: str
    action: Action
    execution: ExecutionResult
    raw: str