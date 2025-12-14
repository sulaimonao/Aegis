import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import health
import log_utils
from stability import stall_monitor
from stability.stall_monitor import check as check_stall
from watchdog import run_with_watchdog


def test_stall_detection_triggers_on_state_stall(monkeypatch) -> None:
    monkeypatch.setattr(stall_monitor, "STALL_NO_STATE_CHANGE_SEC", 1.0)
    trace = [
        {"ts": 0.0, "state": "main_menu", "source": "vision", "summary": ""},
        {"ts": 2.0, "state": "main_menu", "source": "vision", "summary": ""},
    ]
    result = check_stall(trace)
    assert result["stall_detected"] is True
    assert "state unchanged" in result["reason"]


def test_log_rotation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(log_utils, "LOG_MAX_BYTES", 50)
    path = tmp_path / "policy.jsonl"
    log_utils.append_jsonl(path, {"a": "b" * 40})
    first_size = path.stat().st_size
    assert first_size > 0
    log_utils.append_jsonl(path, {"a": "c" * 40})
    rotated = list(tmp_path.glob("policy-*jsonl"))
    assert rotated, "rotation file missing"
    with path.open("r", encoding="utf-8") as f:
        lines = f.readlines()
    assert len(lines) == 1


def test_health_snapshot_schema(tmp_path: Path) -> None:
    policy_log = tmp_path / "policy.jsonl"
    with policy_log.open("w", encoding="utf-8") as f:
        f.write(json.dumps({"time": 0.0, "state": "main_menu"}) + "\n")
        f.write(json.dumps({"time": 5.0, "state": "playing"}) + "\n")
    log_paths = {"policy": str(policy_log)}
    report = health.snapshot_health(log_paths, dry_run=True)
    assert set(report.keys()) == {"uptime_sec", "last_state", "fps", "stall_detected", "dry_run", "logs_present", "generated_at"}
    assert report["last_state"] == "playing"
    assert "policy" in report["logs_present"]


def test_watchdog_handles_keyboardinterrupt() -> None:
    def raiser():
        raise KeyboardInterrupt()

    run_with_watchdog(raiser)
