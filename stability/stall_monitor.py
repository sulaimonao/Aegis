import time
from typing import Any, Dict, Iterable, List

from config import (
    STALL_FORCE_UNKNOWN,
    STALL_NO_STATE_CHANGE_SEC,
    STALL_STRATEGY_REPEAT_THRESHOLD,
    STALL_UNKNOWN_THRESHOLD,
)


def _last_state_change(trace: List[Dict[str, Any]]) -> float:
    if not trace:
        return 0.0
    last_state = trace[-1].get("state", "unknown")
    last_ts = trace[-1].get("ts", 0.0)
    for event in reversed(trace):
        if event.get("state") != last_state:
            return last_ts - event.get("ts", last_ts)
    return last_ts - trace[0].get("ts", last_ts)


def _count_unknown(trace: Iterable[Dict[str, Any]]) -> int:
    return sum(1 for ev in trace if str(ev.get("state", "")).lower() == "unknown")


def _strategy_repeat(trace: Iterable[Dict[str, Any]]) -> bool:
    recent = [ev for ev in trace if ev.get("source") == "strategy"]
    if not recent:
        return False
    summaries = [str(ev.get("summary") or "") for ev in recent[-STALL_STRATEGY_REPEAT_THRESHOLD:]]
    if len(summaries) < STALL_STRATEGY_REPEAT_THRESHOLD:
        return False
    return all(s == summaries[0] and s != "" for s in summaries)


def check(trace_slice: List[Dict[str, Any]]) -> Dict[str, Any]:
    trace_sorted = sorted(trace_slice, key=lambda r: r.get("ts", 0.0))
    stall_reason = ""
    now_ts = time.time()
    if trace_sorted:
        last_ts = trace_sorted[-1].get("ts", now_ts)
    else:
        last_ts = now_ts

    state_delta = _last_state_change(trace_sorted)
    if state_delta >= STALL_NO_STATE_CHANGE_SEC:
        stall_reason = f"state unchanged for {state_delta:.1f}s"

    unknown_count = _count_unknown(trace_sorted[-STALL_UNKNOWN_THRESHOLD:])
    if not stall_reason and STALL_UNKNOWN_THRESHOLD > 0 and unknown_count >= STALL_UNKNOWN_THRESHOLD:
        stall_reason = "vision unknown repeated"

    if not stall_reason and _strategy_repeat(trace_sorted):
        stall_reason = "repeated strategy suggestions"

    stall_detected = bool(stall_reason)
    return {
        "stall_detected": stall_detected,
        "reason": stall_reason,
        "force_unknown": STALL_FORCE_UNKNOWN if stall_detected else False,
        "last_ts": last_ts,
    }
