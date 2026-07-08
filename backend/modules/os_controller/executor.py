import logging
import platform
import subprocess
import webbrowser
from datetime import datetime
from pathlib import Path

import pyautogui
from pydantic import BaseModel

from modules.os_controller.action_parser import (
    ActionType, ParsedAction, sanitize_payload
)

logger = logging.getLogger("sakura")

# ─── PyAutoGUI Safety ─────────────────────────────────────────────────────────
pyautogui.FAILSAFE = True    # Move mouse to top-left corner to abort
pyautogui.PAUSE = 0.1        # 100ms pause between pyautogui calls

OS = platform.system()       # "Windows", "Linux", "Darwin"

# ─── App Allowlist ────────────────────────────────────────────────────────────
# Only these apps can be launched. Add more as needed.
ALLOWED_APPS: dict[str, dict[str, str]] = {
    "firefox":     {"Windows": "firefox",        "Linux": "firefox",         "Darwin": "open -a Firefox"},
    "chrome":      {"Windows": "chrome",         "Linux": "google-chrome",   "Darwin": "open -a 'Google Chrome'"},
    "notepad":     {"Windows": "notepad",        "Linux": "gedit",           "Darwin": "open -a TextEdit"},
    "calculator":  {"Windows": "calc",           "Linux": "gnome-calculator","Darwin": "open -a Calculator"},
    "calc":        {"Windows": "calc",           "Linux": "gnome-calculator","Darwin": "open -a Calculator"},
    "explorer":    {"Windows": "explorer",       "Linux": "nautilus",        "Darwin": "open ~"},
    "terminal":    {"Windows": "wt",             "Linux": "gnome-terminal",  "Darwin": "open -a Terminal"},
    "spotify":     {"Windows": "spotify",        "Linux": "spotify",         "Darwin": "open -a Spotify"},
    "vscode":      {"Windows": "code",           "Linux": "code",            "Darwin": "open -a 'Visual Studio Code'"},
    "code":        {"Windows": "code",           "Linux": "code",            "Darwin": "open -a 'Visual Studio Code'"},
    "discord":     {"Windows": "discord",        "Linux": "discord",         "Darwin": "open -a Discord"},
    "paint":       {"Windows": "mspaint",        "Linux": "gimp",            "Darwin": "open -a Preview"},
    "word":        {"Windows": "winword",        "Linux": "libreoffice",     "Darwin": "open -a 'Microsoft Word'"},
    "excel":       {"Windows": "excel",          "Linux": "libreoffice",     "Darwin": "open -a 'Microsoft Excel'"},
    "powershell":  {"Windows": "powershell",     "Linux": "bash",            "Darwin": "open -a Terminal"},
    "taskmgr":     {"Windows": "taskmgr",        "Linux": "gnome-system-monitor", "Darwin": "open -a 'Activity Monitor'"},
}


class ActionResult(BaseModel):
    success: bool
    message: str
    data: dict = {}


def execute(action: ParsedAction) -> ActionResult:
    """
    Main executor. Sanitizes payload then dispatches to the correct handler.
    Every handler is isolated — failure in one never affects others.
    """
    clean_payload = sanitize_payload(action.type, action.payload)

    if clean_payload is None:
        return ActionResult(
            success=False,
            message=f"🚫 Payload blocked by sanitizer for action: {action.type}"
        )

    logger.info(f"⚡ Executing: {action.type} → '{clean_payload}'")

    match action.type:
        case ActionType.OPEN_URL:
            return _open_url(clean_payload)
        case ActionType.OPEN_APP:
            return _open_app(clean_payload)
        case ActionType.TYPE_TEXT:
            return _type_text(clean_payload)
        case ActionType.SCREENSHOT:
            return _take_screenshot()
        case ActionType.SET_VOLUME:
            return _set_volume(int(clean_payload))
        case ActionType.CONFIRM_REQUIRED:
            return ActionResult(
                success=False,
                message="confirm_required",
                data={"requires_confirmation": True}
            )
        case ActionType.NONE:
            return ActionResult(success=True, message="No action required")
        case _:
            return ActionResult(success=False, message=f"Unknown action: {action.type}")


# ─── Handlers ─────────────────────────────────────────────────────────────────

def _open_url(url: str) -> ActionResult:
    try:
        webbrowser.open(url)
        return ActionResult(success=True, message=f"✅ Opened URL: {url}")
    except Exception as e:
        return ActionResult(success=False, message=str(e))


def _open_app(app_name: str) -> ActionResult:
    if app_name not in ALLOWED_APPS:
        available = ", ".join(ALLOWED_APPS.keys())
        return ActionResult(
            success=False,
            message=f"🚫 '{app_name}' not in allowlist. Available: {available}"
        )
    try:
        cmd = ALLOWED_APPS[app_name].get(OS)
        if not cmd:
            return ActionResult(success=False, message=f"Unsupported OS: {OS}")

        # shell=False prevents shell injection — cmd is a trusted string from allowlist
        subprocess.Popen(
            cmd.split(),
            shell=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return ActionResult(success=True, message=f"✅ Launched: {app_name}")
    except Exception as e:
        return ActionResult(success=False, message=str(e))


def _type_text(text: str) -> ActionResult:
    try:
        import time
        time.sleep(0.5)  # Brief pause so user can focus the target window
        pyautogui.typewrite(text, interval=0.04)
        return ActionResult(success=True, message=f"✅ Typed: '{text[:50]}...'")
    except Exception as e:
        return ActionResult(success=False, message=str(e))


def _take_screenshot() -> ActionResult:
    try:
        # Save to dedicated folder in user's home — never to system paths
        save_dir = Path.home() / "SakuraScreenshots"
        save_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = save_dir / f"sakura_{timestamp}.png"

        screenshot = pyautogui.screenshot()
        screenshot.save(str(save_path))

        logger.info(f"📸 Screenshot saved: {save_path}")
        return ActionResult(
            success=True,
            message=f"✅ Screenshot saved",
            data={"path": str(save_path)}
        )
    except Exception as e:
        return ActionResult(success=False, message=str(e))


def _set_volume(level: int) -> ActionResult:
    try:
        if OS == "Windows":
            # Uses PowerShell audio API — no shell injection possible
            # level is already clamped 0-100 by sanitizer
            script = f"$obj = New-Object -com wscript.shell; $obj.SendKeys([char]173)"
            # Better: use pycaw for Windows volume control
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            # Convert 0-100 to 0.0-1.0
            volume.SetMasterVolumeLevelScalar(level / 100, None)
            return ActionResult(success=True, message=f"✅ Volume set to {level}%")

        elif OS == "Linux":
            subprocess.run(
                ["amixer", "sset", "Master", f"{level}%"],
                shell=False, check=True
            )
            return ActionResult(success=True, message=f"✅ Volume set to {level}%")

        else:
            return ActionResult(success=False, message=f"Volume not supported on {OS}")

    except Exception as e:
        return ActionResult(success=False, message=str(e))