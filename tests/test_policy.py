import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import execution_policy
import state_machine
from execution_policy import configure_policy, execution_reason, reset_policy_state, should_execute
from state_machine import GameState, next_state


def test_illegal_state_transition_is_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(state_machine, "LOG_PATHS", {"state_transitions": tmp_path / "state.jsonl"})
    current = GameState.DESKTOP
    nxt = next_state(current, GameState.PLAYING)
    assert nxt == current
    log_file = tmp_path / "state.jsonl"
    assert log_file.exists()
    entry = json.loads(log_file.read_text().splitlines()[-1])
    assert entry["allowed"] is False
    assert entry["from"] == GameState.DESKTOP.value
    assert entry["to"] == GameState.DESKTOP.value


def test_dry_run_blocks_execution() -> None:
    reset_policy_state()
    configure_policy(dry_run=True, cooldown_seconds=0.0, confidence_threshold=0.0)
    allowed = should_execute("click", GameState.MAIN_MENU, 0.9)
    assert allowed is False
    assert execution_reason() == "dry run enabled"


def test_confidence_threshold_blocks_low_values() -> None:
    reset_policy_state()
    configure_policy(dry_run=False, cooldown_seconds=0.0, confidence_threshold=0.7)
    allowed = should_execute("click", GameState.PLAYING, 0.5)
    assert allowed is False
    assert "below threshold" in execution_reason()


def test_cooldown_enforced(monkeypatch) -> None:
    reset_policy_state()
    configure_policy(dry_run=False, cooldown_seconds=1.0, confidence_threshold=0.0)
    clock = {"t": 0.0}
    monkeypatch.setattr(execution_policy.time, "monotonic", lambda: clock["t"])
    first = should_execute("click", GameState.PLAYING, 1.0)
    assert first is True
    clock["t"] += 0.25
    second = should_execute("click", GameState.PLAYING, 1.0)
    assert second is False
    assert "cooldown" in execution_reason()
