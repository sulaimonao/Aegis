import time
from pathlib import Path
from typing import Any, Dict, List

from replay.trace_loader import load_trace
from stability.stall_monitor import check as check_stall


def _uptime(trace: List[Dict[str, Any]]) -> float:
    if len(trace) < 2:
        return 0.0
    return max(0.0, trace[-1].get("ts", 0.0) - trace[0].get("ts", 0.0))


def snapshot_health(log_paths: Dict[str, str], dry_run: bool) -> Dict[str, Any]:
    trace = load_trace(log_paths)
    last_state = trace[-1].get("state", "unknown") if trace else "unknown"
    uptime_sec = _uptime(trace)
    fps = 0.0
    if trace and uptime_sec > 0:
        fps = round(len(trace) / max(uptime_sec, 1e-6), 2)
    stall = check_stall(trace[-50:]) if trace else {"stall_detected": False}
    logs_present = [key for key, path in log_paths.items() if Path(path).exists()]
    return {
        "uptime_sec": uptime_sec,
        "last_state": last_state,
        "fps": fps,
        "stall_detected": bool(stall.get("stall_detected")),
        "dry_run": dry_run,
        "logs_present": logs_present,
        "generated_at": time.time(),
    }
