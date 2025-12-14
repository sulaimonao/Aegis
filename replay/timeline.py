from typing import Any, Dict, List


def _phase_for_state(state: str) -> str:
    state_l = (state or "").lower()
    if state_l in ("playing", "victory", "defeat", "paused"):
        return "playing"
    if state_l in ("desktop", "steam", "main_menu", "map_select", "unknown"):
        return "navigation"
    if state_l == "idle":
        return "idle"
    return "navigation"


def _state_priority(state: str) -> int:
    phase = _phase_for_state(state)
    if phase == "playing":
        return 3
    if phase == "navigation":
        return 2
    return 1


def build_timeline(trace: List[Dict[str, Any]], gap_threshold: float = 1.0) -> List[Dict[str, Any]]:
    if not trace:
        return []
    trace_sorted = sorted(trace, key=lambda r: r.get("ts", 0.0))
    timeline: List[Dict[str, Any]] = []
    current = {"t_start": trace_sorted[0].get("ts", 0.0), "t_end": trace_sorted[0].get("ts", 0.0), "state": _phase_for_state(trace_sorted[0].get("state", "")), "events": [trace_sorted[0]]}
    last_ts = trace_sorted[0].get("ts", 0.0)

    for event in trace_sorted[1:]:
        ts = event.get("ts", 0.0)
        if ts - last_ts > gap_threshold:
            timeline.append(current)
            gap_entry = {
                "t_start": last_ts,
                "t_end": ts,
                "state": "idle",
                "events": [{"ts": last_ts, "source": "gap", "state": "idle", "summary": f"idle gap {ts - last_ts:.2f}s", "details": {"duration": ts - last_ts}}],
            }
            timeline.append(gap_entry)
            current = {"t_start": ts, "t_end": ts, "state": _phase_for_state(event.get("state", "")), "events": [event]}
        else:
            current["events"].append(event)
            current["t_end"] = ts
            if _state_priority(event.get("state", "")) >= _state_priority(current.get("state", "")):
                current["state"] = _phase_for_state(event.get("state", ""))
        last_ts = ts

    timeline.append(current)
    return timeline
