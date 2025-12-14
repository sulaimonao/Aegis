import logging
import subprocess
from typing import Dict, Iterable, Optional, Tuple

from config import APP_NAME, APP_NAME_ALIASES, RETINA_SCALE, WINDOW_FALLBACKS

try:
    import Quartz  # type: ignore
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication  # type: ignore
except Exception:  # pragma: no cover - PyObjC may be missing in CI
    Quartz = None
    NSRunningApplication = None
try:
    import mss  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    mss = None

_PRIMARY_MONITOR: Tuple[int, int, int, int] = (0, 0, 0, 0)


def _app_name_for_pid(pid: int) -> Optional[str]:
    """Resolve an application name for a pid using NSRunningApplication or ps."""
    if NSRunningApplication:
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if app:
            name = app.localizedName()
            if name:
                return str(name)
    try:
        ps_out = subprocess.check_output(["ps", "-p", str(pid), "-o", "comm="], text=True)
        return ps_out.strip().split("/")[-1] if ps_out else None
    except Exception:
        return None


def _matches_alias(name: str, target: str) -> bool:
    lower = name.lower()
    if target.lower() in lower:
        return True
    if target.lower() == APP_NAME.lower():
        for alias in APP_NAME_ALIASES:
            if alias.lower() in lower:
                return True
    return False


def _primary_monitor_bounds() -> Tuple[int, int, int, int]:
    """Return cached primary monitor bounds for clamping."""
    global _PRIMARY_MONITOR
    if _PRIMARY_MONITOR != (0, 0, 0, 0):
        return _PRIMARY_MONITOR
    if mss is not None:
        try:
            with mss.mss() as sct:
                mon = sct.monitors[1]
                _PRIMARY_MONITOR = (
                    int(mon.get("left", 0)),
                    int(mon.get("top", 0)),
                    int(mon.get("width", 0)),
                    int(mon.get("height", 0)),
                )
                return _PRIMARY_MONITOR
        except Exception:
            pass
    return _PRIMARY_MONITOR


def _scale_bounds(bounds: Dict[str, float]) -> Tuple[int, int, int, int]:
    """Scale logical bounds to physical pixels if necessary."""
    raw_x = float(bounds.get("X", 0))
    raw_y = float(bounds.get("Y", 0))
    raw_w = float(bounds.get("Width", 0))
    raw_h = float(bounds.get("Height", 0))

    scale = RETINA_SCALE if RETINA_SCALE > 0 else 1.0
    mon_left, mon_top, mon_w, mon_h = _primary_monitor_bounds()
    already_scaled = False
    if mon_w and mon_h:
        if raw_w >= mon_w * 0.95 or raw_h >= mon_h * 0.95:
            already_scaled = True
    if already_scaled or scale == 1.0:
        return int(raw_x), int(raw_y), int(raw_w), int(raw_h)
    return int(raw_x * scale), int(raw_y * scale), int(raw_w * scale), int(raw_h * scale)


def _clamp_bounds(bounds: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    """Clamp bounds to the primary monitor to avoid overflows."""
    left, top, width, height = bounds
    width = max(1, width)
    height = max(1, height)
    mon_left, mon_top, mon_w, mon_h = _primary_monitor_bounds()
    if mon_w and mon_h:
        max_x = mon_left + mon_w
        max_y = mon_top + mon_h
        left = max(mon_left, min(left, max_x - 1))
        top = max(mon_top, min(top, max_y - 1))
        width = min(width, max_x - left)
        height = min(height, max_y - top)
    return left, top, width, height


def get_window(app_name: str = APP_NAME, prefer_window_id: Optional[int] = None, prefer_pid: Optional[int] = None) -> Optional[Dict[str, object]]:
    """Return window metadata (including exact bounds) for the app via Quartz."""
    if Quartz is None:
        logging.warning("Quartz not available; cannot lock onto %s window.", app_name)
        return None

    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    window_list = Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID)
    if not window_list:
        return None

    best: Optional[Dict[str, object]] = None
    best_score = -1
    for entry in window_list:
        owner = entry.get("kCGWindowOwnerName", "")
        title = entry.get("kCGWindowName", "") or ""
        if not owner and not title:
            continue
        if not (_matches_alias(owner, app_name) or _matches_alias(title, app_name)):
            continue
        bounds = entry.get("kCGWindowBounds", {})
        wx, wy, ww, wh = _clamp_bounds(_scale_bounds(bounds))
        if ww <= 0 or wh <= 0:
            continue
        pid = entry.get("kCGWindowOwnerPID")
        wid = entry.get("kCGWindowNumber")
        candidate = {
            "pid": pid,
            "window_id": wid,
            "bounds": (wx, wy, ww, wh),
            "layer": entry.get("kCGWindowLayer", 0),
            "name": owner or title,
            "title": title,
        }
        score = 0
        if wid and prefer_window_id and wid == prefer_window_id:
            score += 6
        if pid and prefer_pid and pid == prefer_pid:
            score += 3
        if entry.get("kCGWindowLayer", 0) == 0:
            score += 1
        if best is None or score > best_score:
            best = candidate
            best_score = score
            if score >= 6:
                break
    return best


def get_pid(window_dict: Optional[Dict[str, object]]) -> Optional[int]:
    """Extract PID from a window dict."""
    if not window_dict:
        return None
    pid = window_dict.get("pid")
    try:
        return int(pid) if pid is not None else None
    except Exception:
        return None


def focus_window(pid: int) -> bool:
    """Make the target pid frontmost if possible."""
    try:
        if NSRunningApplication:
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if app:
                app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
                return True
    except Exception as exc:
        logging.debug("NSRunningApplication bring-to-front failed: %s", exc)

    app_name = _app_name_for_pid(pid)
    if not app_name:
        return False
    try:
        script = f'tell application "{app_name}" to activate'
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True)
        return True
    except Exception as exc:  # pragma: no cover
        logging.debug("AppleScript bring-to-front failed: %s", exc)
        return False


def resize_window(pid: int, width: int, height: int) -> bool:
    """Best-effort resize of the first window for the pid to the target size."""
    app_name = _app_name_for_pid(pid)
    if not app_name:
        return False

    target = get_window(app_name)
    left, top = 50, 50
    if target and target.get("pid") == pid:
        bx, by, _, _ = target.get("bounds", (50, 50, 0, 0))
        left, top = int(bx / RETINA_SCALE), int(by / RETINA_SCALE)
    try:
        script = f'tell application "{app_name}" to set bounds of window 1 to {{{left}, {top}, {left + width}, {top + height}}}'
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True)
        return True
    except Exception as exc:  # pragma: no cover
        logging.debug("Resize window failed: %s", exc)
        return False


def detect_z_order(pid: int) -> Dict[str, object]:
    """Check if the target pid owns the top window; warn if not visible."""
    if Quartz is None:
        return {"visible": False, "is_front": False, "front_pid": None, "index": None}

    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    window_list = Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID)
    if not window_list:
        return {"visible": False, "is_front": False, "front_pid": None, "index": None}

    visible = False
    idx_hit: Optional[int] = None
    for idx, entry in enumerate(window_list):
        owner_pid = entry.get("kCGWindowOwnerPID")
        if owner_pid == pid:
            visible = True
            idx_hit = idx
            break
    front_pid = window_list[0].get("kCGWindowOwnerPID") if window_list else None
    is_front = front_pid == pid
    if visible and not is_front:
        logging.warning("Game window is not frontmost (front pid=%s, target pid=%s).", front_pid, pid)
    return {"visible": visible, "is_front": is_front, "front_pid": front_pid, "index": idx_hit}


def first_available_window(app_candidates: Iterable[str] = (APP_NAME,), prefer_window_id: Optional[int] = None, prefer_pid: Optional[int] = None) -> Optional[Dict[str, object]]:
    """Return the first visible window among the provided app names."""
    for candidate in app_candidates:
        win = get_window(candidate, prefer_window_id=prefer_window_id, prefer_pid=prefer_pid)
        if win:
            return win
    return None


def resolve_window_with_fallbacks(primary: str = APP_NAME, prefer_window_id: Optional[int] = None, prefer_pid: Optional[int] = None) -> Optional[Dict[str, object]]:
    """Try the primary app first, then configured fallbacks."""
    win = get_window(primary, prefer_window_id=prefer_window_id, prefer_pid=prefer_pid)
    if win:
        return win
    fallback = first_available_window(WINDOW_FALLBACKS, prefer_window_id=prefer_window_id, prefer_pid=prefer_pid)
    if fallback:
        logging.info("Using fallback window candidate: %s", fallback.get("name"))
    return fallback
