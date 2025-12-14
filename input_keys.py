import logging
import time
from typing import Optional

try:
    import Quartz  # type: ignore
except Exception:  # pragma: no cover - PyObjC may be absent
    Quartz = None

try:
    import pyautogui  # type: ignore
except Exception:  # pragma: no cover
    pyautogui = None

# Common macOS virtual keycodes.
KEYCODES = {
    "space": 49,
    "enter": 36,
    "return": 36,
    "esc": 53,
    "escape": 53,
    "cmd": 55,
    "command": 55,
    "tab": 48,
    "shift": 56,
}


def _keycode_from_char(ch: str) -> Optional[int]:
    if Quartz is None:
        return None
    if len(ch) != 1:
        return None
    if ch.isalpha():
        return getattr(Quartz, f"kVK_ANSI_{ch.upper()}", None)
    if ch.isdigit():
        return getattr(Quartz, f"kVK_ANSI_{ch}", None)
    special = {
        " ": Quartz.kVK_Space,
        ".": Quartz.kVK_ANSI_Period,
        ",": Quartz.kVK_ANSI_Comma,
        "/": Quartz.kVK_ANSI_Slash,
        ";": Quartz.kVK_ANSI_Semicolon,
        "'": Quartz.kVK_ANSI_Quote,
        "-": Quartz.kVK_ANSI_Minus,
        "=": Quartz.kVK_ANSI_Equal,
        "[": Quartz.kVK_ANSI_LeftBracket,
        "]": Quartz.kVK_ANSI_RightBracket,
        "\\": Quartz.kVK_ANSI_Backslash,
    }
    return special.get(ch)


def _post_keycode(code: int, down: bool, flags: int = 0) -> bool:
    if Quartz is None:
        return False
    try:
        event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        if flags:
            Quartz.CGEventSetFlags(event, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        return True
    except Exception as exc:  # pragma: no cover
        logging.debug("Quartz key event failed: %s", exc)
        return False


def _post_unicode(ch: str, down: bool) -> bool:
    if Quartz is None:
        return False
    try:
        event = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
        Quartz.CGEventKeyboardSetUnicodeString(event, len(ch), ch)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        return True
    except Exception as exc:  # pragma: no cover
        logging.debug("Quartz unicode key event failed: %s", exc)
        return False


def press_key(key: str) -> None:
    code = KEYCODES.get(key.lower())
    if code is None:
        code = _keycode_from_char(key)
    if code is None:
        if pyautogui:
            pyautogui.press(key)
        else:
            logging.warning("Unknown key requested: %s", key)
        return
    if not _post_keycode(code, True):
        if pyautogui:
            pyautogui.press(key)
            return
    _post_keycode(code, False)


def hold_key(key: str, hold_seconds: float = 0.25) -> None:
    code = KEYCODES.get(key.lower())
    if code is None:
        code = _keycode_from_char(key)
    if code is None:
        if pyautogui:
            pyautogui.keyDown(key)
            time.sleep(max(0.05, hold_seconds))
            pyautogui.keyUp(key)
        else:
            logging.warning("Unknown key requested for hold: %s", key)
        return
    if _post_keycode(code, True):
        time.sleep(max(0.05, hold_seconds))
        _post_keycode(code, False)
    elif pyautogui:
        pyautogui.keyDown(key)
        time.sleep(max(0.05, hold_seconds))
        pyautogui.keyUp(key)


def release_key(key: str) -> None:
    code = KEYCODES.get(key.lower())
    if code is None:
        code = _keycode_from_char(key)
    if code is None:
        if pyautogui:
            pyautogui.keyUp(key)
        return
    _post_keycode(code, False)


def type_text(text: str, key_delay: float = 0.01) -> None:
    if Quartz is None:
        if pyautogui:
            pyautogui.typewrite(text, interval=key_delay)
        else:
            logging.warning("No input backend available for typing.")
        return

    for ch in text:
        if not _post_unicode(ch, True):
            break
        _post_unicode(ch, False)
        time.sleep(key_delay)
