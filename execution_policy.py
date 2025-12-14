import time
from typing import Any, Optional

from config import ACTION_COOLDOWN_SEC, DRY_RUN_DEFAULT, INTENT_CONFIDENCE_THRESHOLD
from state_machine import GameState, is_action_allowed

_dry_run_enabled = DRY_RUN_DEFAULT
_cooldown_seconds = float(ACTION_COOLDOWN_SEC)
_confidence_threshold = float(INTENT_CONFIDENCE_THRESHOLD)
_last_execution_time = float("-inf")
_last_reason = ""


def configure_policy(dry_run: Optional[bool] = None, cooldown_seconds: Optional[float] = None, confidence_threshold: Optional[float] = None) -> None:
    global _dry_run_enabled, _cooldown_seconds, _confidence_threshold
    if dry_run is not None:
        _dry_run_enabled = bool(dry_run)
    if cooldown_seconds is not None and cooldown_seconds >= 0:
        _cooldown_seconds = float(cooldown_seconds)
    if confidence_threshold is not None and 0.0 <= confidence_threshold <= 1.0:
        _confidence_threshold = float(confidence_threshold)


def reset_policy_state() -> None:
    global _last_execution_time, _last_reason
    _last_execution_time = float("-inf")
    _last_reason = ""


def execution_reason() -> str:
    return _last_reason


def _set_reason(message: str) -> None:
    global _last_reason
    _last_reason = message


def should_execute(intent: Any, state: GameState, confidence: Optional[float]) -> bool:
    global _last_execution_time
    normalized_intent = (str(intent).lower() if intent is not None else "none").strip()
    now = time.monotonic()

    if normalized_intent in ("", "none"):
        _set_reason("no intent")
        return False

    if _dry_run_enabled:
        _set_reason("dry run enabled")
        return False

    if not is_action_allowed(state):
        _set_reason(f"state {state.value} not allowed")
        return False

    if normalized_intent in {"click", "navigate"}:
        try:
            conf_val = float(confidence) if confidence is not None else 0.0
        except Exception:
            conf_val = 0.0
        if conf_val < _confidence_threshold:
            _set_reason(f"confidence {conf_val:.2f} below threshold {_confidence_threshold:.2f}")
            return False

    elapsed = now - _last_execution_time
    if elapsed < _cooldown_seconds:
        remaining = _cooldown_seconds - elapsed
        _set_reason(f"cooldown active ({remaining:.2f}s remaining)")
        return False

    _last_execution_time = now
    _set_reason("allowed")
    return True
