import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replay.trace_loader import load_trace
from replay.timeline import build_timeline
from replay.visualizer import print_timeline


def _write_jsonl(path: Path, records: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")


def test_trace_merge_ordering(tmp_path: Path) -> None:
    policy_log = tmp_path / "policy.jsonl"
    state_log = tmp_path / "state.jsonl"
    _write_jsonl(
        policy_log,
        [
            {"time": 5.0, "intent": "click", "allowed": True, "state": "playing"},
            {"time": 1.0, "intent": "none", "allowed": False, "state": "main_menu"},
        ],
    )
    _write_jsonl(state_log, [{"time": 2.0, "from": "main_menu", "to": "map_select", "allowed": True}])
    trace = load_trace({"policy": str(policy_log), "state_transitions": str(state_log)})
    ts_list = [e["ts"] for e in trace]
    assert ts_list == sorted(ts_list)
    assert trace[0]["state"] == "main_menu"


def test_missing_logs_tolerated(tmp_path: Path) -> None:
    existing = tmp_path / "strategy.jsonl"
    _write_jsonl(existing, [{"time": 1.0, "summary": "Hold position"}])
    trace = load_trace({"strategy": str(existing), "agent": str(tmp_path / "missing.jsonl")})
    assert any(entry["source"] == "strategy" for entry in trace)


def test_timeline_output_snapshot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log_path = tmp_path / "policy.jsonl"
    _write_jsonl(
        log_path,
        [
            {"time": 0.0, "intent": "click", "allowed": True, "state": "main_menu"},
            {"time": 0.6, "intent": "none", "allowed": False, "state": "main_menu", "reason": "cooldown"},
            {"time": 2.0, "intent": "click", "allowed": True, "state": "playing"},
        ],
    )
    trace = load_trace({"policy": str(log_path)})
    timeline = build_timeline(trace, gap_threshold=1.0)
    print_timeline(timeline)
    captured = capsys.readouterr().out.strip()
    expected = "\n".join(
        [
            "IDX  START      END        DUR      STATE     EVENTS",
            "0    0.00       0.60       0.60     navigation policy:policy intent=click allowed=True reason= | policy:policy intent=none allowed=False reason=cooldown",
            "1    0.60       2.00       1.40     idle      gap:idle gap 1.40s",
            "2    2.00       2.00       0.00     playing   policy:policy intent=click allowed=True reason=",
        ]
    )
    assert captured == expected
