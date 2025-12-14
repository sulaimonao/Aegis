import time
from collections import deque
from typing import Any, Deque, Tuple

import pyautogui

from config import MAX_CLICKS_PER_MIN

_click_times: Deque[float] = deque()
_last_intent = ""
_last_intent_time = 0.0
_repeat_count = 0
_REPEAT_WINDOW_SEC = 8.0
_REPEAT_LIMIT = 4


def reset_safety_state() -> None:
    global _click_times, _last_intent, _last_intent_time, _repeat_count
    _click_times.clear()
    _last_intent = ""
    _last_intent_time = 0.0
    _repeat_count = 0


def _prune_clicks(now: float) -> None:
    while _click_times and now - _click_times[0] > 60.0:
        _click_times.popleft()


def check_safety(intent: Any) -> Tuple[bool, str]:
    now = time.monotonic()
    normalized_intent = (str(intent).lower() if intent is not None else "none").strip()

    if not getattr(pyautogui, "FAILSAFE", True):
        return False, "failsafe disabled"

    if normalized_intent in {"click", "navigate"}:
        _prune_clicks(now)
        _click_times.append(now)
        if len(_click_times) > MAX_CLICKS_PER_MIN:
            return False, "max clicks per minute exceeded"

    global _last_intent, _last_intent_time, _repeat_count
    if normalized_intent == _last_intent and normalized_intent not in ("", "none"):
        if now - _last_intent_time <= _REPEAT_WINDOW_SEC:
            _repeat_count += 1
        else:
            _repeat_count = 1
    else:
        _repeat_count = 1

    _last_intent = normalized_intent
    _last_intent_time = now

    if _repeat_count > _REPEAT_LIMIT and normalized_intent not in ("", "none"):
        return False, "repeated intent suppression"

    return True, ""
