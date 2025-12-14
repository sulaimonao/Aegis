import json
import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List

_SOURCE_MAP = {
    "navigation": "vision",
    "vision": "vision",
    "vision_test": "vision",
    "policy": "policy",
    "state_transitions": "state",
    "strategy": "strategy",
    "agent": "agent",
    "actions": "agent",
    "control": "agent",
    "stability": "state",
}


def _read_lines(path: Path) -> Iterable[str]:
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                yield line
    except FileNotFoundError:
        logging.warning("Replay: missing log file %s", path)
    except Exception as exc:
        logging.warning("Replay: unable to read %s: %s", path, exc)


def _parse_line(line: str, path_key: str) -> Dict[str, Any]:
    try:
        rec = json.loads(line)
        if isinstance(rec, dict):
            return rec
    except json.JSONDecodeError:
        logging.warning("Replay: skipping corrupt line in %s", path_key)
    return {}


def _ts(rec: Dict[str, Any]) -> float:
    for key in ("time", "ts", "timestamp"):
        if key in rec:
            try:
                return float(rec[key])
            except Exception:
                continue
    return 0.0


def _normalize_state(rec: Dict[str, Any]) -> str:
    for key in ("state", "to", "vision"):
        if key in rec and rec.get(key):
            try:
                return str(rec.get(key))
            except Exception:
                continue
    data = rec.get("data")
    if isinstance(data, dict) and data.get("state"):
        return str(data.get("state"))
    return "unknown"


def _summary_for(source: str, rec: Dict[str, Any]) -> str:
    try:
        if source == "policy":
            intent = rec.get("intent", "")
            allowed = rec.get("allowed", False)
            reason = rec.get("reason", "")
            return f"policy intent={intent} allowed={allowed} reason={reason}"
        if source == "state":
            frm = rec.get("from", "")
            to = rec.get("to", "")
            allowed = rec.get("allowed", "")
            reason = rec.get("reason", "")
            return f"state {frm}->{to} allowed={allowed} {reason}".strip()
        if source == "strategy":
            return str(rec.get("summary") or rec.get("notes") or "strategy suggestion")
        if source == "vision":
            action = rec.get("action") or rec.get("data", {}).get("action")
            return f"vision action={action}"
        if source == "agent":
            if "dispatched" in rec or "executed" in rec:
                executed = rec.get("executed")
                reason = rec.get("reason", "")
                return f"agent action executed={executed} {reason}"
            return "agent event"
    except Exception:
        return ""
    return ""


def _normalize(rec: Dict[str, Any], path_key: str) -> Dict[str, Any]:
    source = _SOURCE_MAP.get(path_key, "agent")
    state = _normalize_state(rec)
    summary = _summary_for(source, rec)
    return {
        "ts": _ts(rec),
        "source": source,
        "state": state,
        "summary": summary,
        "details": rec,
    }


def load_trace(log_paths: Dict[str, str]) -> List[Dict[str, Any]]:
    trace: List[Dict[str, Any]] = []
    for key, path_str in log_paths.items():
        path = Path(path_str)
        for line in _read_lines(path):
            rec = _parse_line(line, key)
            if not rec:
                continue
            trace.append(_normalize(rec, key))
    trace.sort(key=lambda r: r.get("ts", 0.0))
    return trace
