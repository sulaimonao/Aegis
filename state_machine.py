import json
import time
from enum import Enum
from typing import Any, Dict, Iterable

from config import LOG_PATHS
from log_utils import append_jsonl


class GameState(Enum):
    DESKTOP = "desktop"
    STEAM = "steam"
    MAIN_MENU = "main_menu"
    MAP_SELECT = "map_select"
    PLAYING = "playing"
    PAUSED = "paused"
    VICTORY = "victory"
    DEFEAT = "defeat"
    UNKNOWN = "unknown"


_STATE_ALIASES: Dict[str, GameState] = {
    "desktop": GameState.DESKTOP,
    "steam": GameState.STEAM,
    "main_menu": GameState.MAIN_MENU,
    "map_select": GameState.MAP_SELECT,
    "playing": GameState.PLAYING,
    "paused": GameState.PAUSED,
    "pause": GameState.PAUSED,
    "victory": GameState.VICTORY,
    "defeat": GameState.DEFEAT,
    "unknown": GameState.UNKNOWN,
    "difficulty": GameState.MAP_SELECT,
    "loading": GameState.PLAYING,
    "popup": GameState.PAUSED,
}

_ALLOWED_TRANSITIONS: Dict[GameState, Iterable[GameState]] = {
    GameState.DESKTOP: (GameState.DESKTOP, GameState.STEAM, GameState.MAIN_MENU, GameState.UNKNOWN),
    GameState.STEAM: (GameState.STEAM, GameState.MAIN_MENU, GameState.DESKTOP, GameState.UNKNOWN),
    GameState.MAIN_MENU: (GameState.MAIN_MENU, GameState.MAP_SELECT, GameState.PLAYING, GameState.STEAM, GameState.UNKNOWN),
    GameState.MAP_SELECT: (GameState.MAP_SELECT, GameState.PLAYING, GameState.MAIN_MENU, GameState.UNKNOWN),
    GameState.PLAYING: (GameState.PLAYING, GameState.PAUSED, GameState.VICTORY, GameState.DEFEAT, GameState.UNKNOWN),
    GameState.PAUSED: (GameState.PAUSED, GameState.PLAYING, GameState.MAIN_MENU, GameState.UNKNOWN),
    GameState.VICTORY: (GameState.VICTORY, GameState.MAIN_MENU, GameState.MAP_SELECT, GameState.UNKNOWN),
    GameState.DEFEAT: (GameState.DEFEAT, GameState.MAIN_MENU, GameState.MAP_SELECT, GameState.UNKNOWN),
    GameState.UNKNOWN: (
        GameState.DESKTOP,
        GameState.STEAM,
        GameState.MAIN_MENU,
        GameState.UNKNOWN,
    ),
}

_ACTION_ALLOWED_STATES = {
    GameState.MAIN_MENU,
    GameState.MAP_SELECT,
    GameState.PLAYING,
    GameState.PAUSED,
    GameState.VICTORY,
    GameState.DEFEAT,
}


def _log_transition(prev_state: GameState, vision_state: GameState, next_state_val: GameState, allowed: bool, reason: str) -> None:
    path = LOG_PATHS.get("state_transitions")
    if not path:
        return
    payload: Dict[str, Any] = {
        "time": time.time(),
        "from": prev_state.value,
        "vision": vision_state.value,
        "to": next_state_val.value,
        "allowed": allowed,
        "reason": reason,
    }
    append_jsonl(path, payload)


def _normalize_state(state_hint: Any) -> GameState:
    if isinstance(state_hint, GameState):
        return state_hint
    if not state_hint:
        return GameState.UNKNOWN
    key = str(state_hint).lower()
    return _STATE_ALIASES.get(key, GameState.UNKNOWN)


def next_state(current_state: GameState, vision_state: Any) -> GameState:
    target_state = _normalize_state(vision_state)
    allowed_targets = tuple(_ALLOWED_TRANSITIONS.get(current_state, (current_state,)))
    allowed = target_state in allowed_targets
    reason = "" if allowed else f"illegal transition {current_state.value}->{target_state.value}"
    next_val = target_state if allowed else current_state
    _log_transition(current_state, target_state, next_val, allowed, reason)
    return next_val


def is_action_allowed(state: GameState) -> bool:
    return state in _ACTION_ALLOWED_STATES
