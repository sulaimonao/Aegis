import json
from pathlib import Path
from typing import Any, Iterable, List, Optional


def _filter_events(events: List[dict], source_filter: Optional[Iterable[str]]) -> List[dict]:
    if not source_filter:
        return events
    allowed = {s.lower() for s in source_filter}
    return [e for e in events if str(e.get("source", "")).lower() in allowed]


def _filter_timeline(timeline: List[dict], state_filter: Optional[Iterable[str]], source_filter: Optional[Iterable[str]]) -> List[dict]:
    if not timeline:
        return []
    filtered: List[dict] = []
    allowed_states = {s.lower() for s in state_filter} if state_filter else None
    for entry in timeline:
        state_ok = True
        if allowed_states is not None:
            state_ok = str(entry.get("state", "")).lower() in allowed_states
        if not state_ok:
            continue
        events = _filter_events(entry.get("events", []), source_filter)
        if not events and entry.get("events"):
            continue
        new_entry = dict(entry)
        new_entry["events"] = events
        filtered.append(new_entry)
    return filtered


def print_timeline(timeline: List[dict], state_filter: Optional[Iterable[str]] = None, source_filter: Optional[Iterable[str]] = None) -> None:
    timeline = _filter_timeline(timeline, state_filter, source_filter)
    timeline_sorted = sorted(timeline, key=lambda t: t.get("t_start", 0.0))
    header = f"{'IDX':<4} {'START':<10} {'END':<10} {'DUR':<8} STATE     EVENTS"
    print(header)
    for idx, entry in enumerate(timeline_sorted):
        start = entry.get("t_start", 0.0)
        end = entry.get("t_end", start)
        dur = max(0.0, end - start)
        state = entry.get("state", "unknown")
        events = entry.get("events", [])
        summaries = []
        for ev in events:
            src = ev.get("source", "")
            summary = ev.get("summary", "")
            summaries.append(f"{src}:{summary}")
        events_str = " | ".join(summaries)
        print(f"{idx:<4} {start:<10.2f} {end:<10.2f} {dur:<8.2f} {state:<9} {events_str}")


def dump_json(timeline: List[dict], path: Any, state_filter: Optional[Iterable[str]] = None, source_filter: Optional[Iterable[str]] = None) -> None:
    timeline = _filter_timeline(timeline, state_filter, source_filter)
    path_obj = Path(path)
    path_obj.parent.mkdir(parents=True, exist_ok=True)
    with path_obj.open("w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=2)
