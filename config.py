import logging
from typing import Dict, Tuple

VISION_MODEL = "gemma3:latest"
STRATEGY_MODEL = "gpt-oss:20b"

# Retina scale factor for macOS; logical coordinates are multiplied by this
# to reach pixel coordinates.
RETINA_SCALE = 2.0
DOWNSCALE_FACTOR = 0.5

APP_NAME = "Bloons TD 6"
APP_NAME_ALIASES = ("Bloons TD 6", "BloonsTD6")
WINDOW_FALLBACKS = ("Steam",)

KNOWLEDGE_FILE = "knowledge/game_reference.md"
LEARNED_FACTS_FILE = "knowledge/learned_facts.jsonl"

DRY_RUN_DEFAULT = True
INTENT_CONFIDENCE_THRESHOLD = 0.70
MAX_CLICKS_PER_MIN = 20
ACTION_COOLDOWN_SEC = 1.25
ENABLE_STRATEGY_SUGGESTIONS = True
STRATEGY_MODEL_INTERVAL = 5

# Regions are normalized to the active window (0–1 fractions).
REGION_MONEY: Tuple[float, float, float, float] = (0.01, 0.01, 0.26, 0.12)
REGION_TOWER_BAR: Tuple[float, float, float, float] = (0.0, 0.72, 0.34, 0.28)
REGION_ROUND: Tuple[float, float, float, float] = (0.8, 0.0, 0.2, 0.12)

# Focused ROIs when the agent is actively playing (further downscaled).
ROI_PLAYING: Dict[str, Tuple[float, float, float, float]] = {
    "tower_bar": REGION_TOWER_BAR,
    "money": REGION_MONEY,
    "map_center": (0.2, 0.18, 0.6, 0.6),
    "round_counter": REGION_ROUND,
}

LOG_PATHS = {
    "agent": "logs/agent.jsonl",
    "navigation": "logs/navigation.jsonl",
    "control": "logs/control.jsonl",
    "vision": "logs/vision_test.jsonl",
    "actions": "logs/actions.jsonl",
    "policy": "logs/policy.jsonl",
    "state_transitions": "logs/state_transitions.jsonl",
    "strategy": "logs/strategy.jsonl",
    "stability": "logs/stability.jsonl",
}

DEBUG_AUTO_HIDE_DEFAULT = False
MODEL_INTERVAL_PLAYING = 3
MODEL_INTERVAL_NAVIGATION = 1
LOG_MAX_BYTES = 2_000_000
STALL_NO_STATE_CHANGE_SEC = 20.0
STALL_UNKNOWN_THRESHOLD = 5
STALL_STRATEGY_REPEAT_THRESHOLD = 3
STALL_FORCE_UNKNOWN = True


def normalized_region_to_absolute(region: Tuple[float, float, float, float], window_rect: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    """
    Convert a normalized region within the window into absolute screen
    coordinates (Retina-aware).
    """
    wx, wy, ww, wh = window_rect
    rx, ry, rw, rh = region
    abs_x = wx + rx * ww
    abs_y = wy + ry * wh
    abs_w = rw * ww
    abs_h = rh * wh
    return int(abs_x), int(abs_y), int(abs_w), int(abs_h)


def normalized_region_to_local(region: Tuple[float, float, float, float], window_size: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """Convert a normalized region into pixel offsets within the window frame."""
    ww, wh = window_size
    rx, ry, rw, rh = region
    return int(rx * ww), int(ry * wh), int(rw * ww), int(rh * wh)


def scale_coords(norm_x: float, norm_y: float, region: Tuple[float, float, float, float], window_rect: Tuple[int, int, int, int]) -> Tuple[int, int]:
    """
    Convert normalized [0–1] coords relative to a region (also normalized) into
    absolute screen coords with Retina scaling applied through the window rect.
    """
    wx, wy, ww, wh = window_rect
    rx, ry, rw, rh = region
    nx = max(0.0, min(1.0, float(norm_x)))
    ny = max(0.0, min(1.0, float(norm_y)))
    abs_x = wx + (rx + nx * rw) * ww
    abs_y = wy + (ry + ny * rh) * wh
    return int(abs_x), int(abs_y)


def _get_screen_size() -> Tuple[int, int]:
    """Fetch primary monitor size, preferring mss for consistency with capture."""
    try:
        import mss  # type: ignore

        with mss.mss() as sct:
            mon = sct.monitors[1]
            return int(mon["width"]), int(mon["height"])
    except Exception:
        try:
            import pyautogui  # type: ignore

            size = pyautogui.size()
            return int(size.width), int(size.height)
        except Exception:
            logging.warning("Unable to determine screen size; skipping region bounds check.")
            return 0, 0


def _validate_scale_hint() -> None:
    width, height = _get_screen_size()
    if width and height:
        logging.info("Detected screen size %sx%s; RETINA_SCALE=%s", width, height, RETINA_SCALE)


_validate_scale_hint()


def validate_config() -> list[str]:
    warnings = []
    if not (0.0 <= INTENT_CONFIDENCE_THRESHOLD <= 1.0):
        warnings.append("INTENT_CONFIDENCE_THRESHOLD should be between 0 and 1.")
    if ACTION_COOLDOWN_SEC <= 0:
        warnings.append("ACTION_COOLDOWN_SEC should be positive.")
    if RETINA_SCALE <= 0:
        warnings.append("RETINA_SCALE should be positive.")
    if LOG_MAX_BYTES <= 0:
        warnings.append("LOG_MAX_BYTES should be positive for rotation.")
    if STALL_NO_STATE_CHANGE_SEC <= 0:
        warnings.append("STALL_NO_STATE_CHANGE_SEC should be positive.")
    if STALL_STRATEGY_REPEAT_THRESHOLD <= 0:
        warnings.append("STALL_STRATEGY_REPEAT_THRESHOLD should be positive.")
    if STALL_UNKNOWN_THRESHOLD < 0:
        warnings.append("STALL_UNKNOWN_THRESHOLD should be non-negative.")
    return warnings
