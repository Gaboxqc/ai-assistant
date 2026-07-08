import re
import logging
from enum import Enum
from urllib.parse import urlparse
from pydantic import BaseModel

logger = logging.getLogger("sakura")


class ActionType(str, Enum):
    OPEN_APP         = "open_app"
    OPEN_URL         = "open_url"
    TYPE_TEXT        = "type_text"
    SCREENSHOT       = "take_screenshot"
    SET_VOLUME       = "set_volume"
    NONE             = "none"
    CONFIRM_REQUIRED = "confirm_required"
    # Intentionally MISSING: run_shell, delete_file, run_script, format, etc.


class ParsedAction(BaseModel):
    type: ActionType
    payload: str = ""


# ─── Blocklist: patterns rejected in ANY payload ──────────────────────────────
FORBIDDEN_PATTERNS = [
    r"rm\s+-rf",
    r"del\s+/[fqs]",
    r"format\s+[a-zA-Z]:",
    r"rd\s+/s",
    r"shutdown",
    r"taskkill",
    r"\.\.[/\\]",           # Path traversal
    r"/etc/",
    r"/bin/",
    r"/sys/",
    r"C:\\Windows\\System32",
    r"C:\\Windows\\SysWOW64",
    r"HKEY_",               # Registry access
    r"powershell\s+-",      # PowerShell flags
    r"cmd\s+/c",
    r"eval\(",
    r"exec\(",
    r"__import__",
]

ALLOWED_URL_SCHEMES = {"http", "https"}


def _is_forbidden(payload: str) -> bool:
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, payload, re.IGNORECASE):
            logger.warning(f"🚫 Blocked forbidden pattern '{pattern}' in: {payload}")
            return True
    return False


def sanitize_payload(action_type: ActionType, payload: str) -> str | None:
    """
    Returns sanitized payload or None if it must be blocked.
    None = action is killed entirely before reaching the executor.
    """
    if _is_forbidden(payload):
        return None

    match action_type:

        case ActionType.OPEN_URL:
            parsed = urlparse(payload)
            if parsed.scheme not in ALLOWED_URL_SCHEMES:
                logger.warning(f"🚫 Blocked URL scheme: {parsed.scheme}")
                return None
            return payload

        case ActionType.OPEN_APP:
            # Strip .exe extension if present
            payload = payload.strip().lower()
            payload = re.sub(r"\.exe$", "", payload)  # ← add this

            if re.fullmatch(r"[a-zA-Z0-9_\-\s]{1,64}", payload):
                return payload
            logger.warning(f"🚫 Blocked unsafe app name: {payload}")
            return None

        case ActionType.TYPE_TEXT:
            # Strip control characters that could trigger OS shortcuts
            sanitized = re.sub(r"[\x00-\x1f\x7f]", "", payload)
            return sanitized[:500]  # Hard cap at 500 characters

        case ActionType.SET_VOLUME:
            # Only allow integers 0-100
            if re.fullmatch(r"\d{1,3}", payload.strip()):
                value = int(payload.strip())
                return str(max(0, min(100, value)))  # Clamp to 0-100
            return None

        case ActionType.SCREENSHOT:
            return "screenshot"  # Payload irrelevant, normalized

        case _:
            return payload


def parse(raw_action: dict) -> ParsedAction:
    """
    Entry point. Converts raw LLM dict → validated ParsedAction.
    Any unknown action type becomes NONE — never raises, never crashes.
    """
    try:
        return ParsedAction(**raw_action)
    except Exception as e:
        logger.warning(f"⚠️ Invalid action from LLM, neutralized: {e}")
        return ParsedAction(type=ActionType.NONE)