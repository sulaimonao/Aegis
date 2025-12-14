# Aegis Runbook

## Overview
- Aegis is a macOS-only autonomous assistant for Bloons TD 6 that observes the game window, infers state, suggests strategy, and optionally dispatches inputs.
- It never self-modifies, never learns online, and never uses networked services beyond local model calls.
- It operates deterministically through fixed models (vision: gemma3, strategy: gpt-oss) and explicit safety gates.
- It does **not** install dependencies at runtime, does not access external APIs, and does not bypass macOS security prompts.

## Quick Start
- Run `./setup.sh` once to install local requirements and models.
- Default execution is **dry-run**: the agent perceives and logs but suppresses all clicks/keypresses unless `--live` is supplied.
- Launch with `python main.py --run` to start in dry-run; close the vision window or press Ctrl+C to exit.

## Execution Modes
- Dry-run (default): `python main.py --run` — perception, strategy, policy evaluation, **no input dispatch**.
- Live execution: `python main.py --run --live` — allows dispatch if all gates (policy, safety, stall monitor) permit.
- Replay only: `python main.py --replay` or `--replay-summary` or `--replay-json <path>` — reads logs, produces timeline, no capture or control.
- Health snapshot: `python main.py --health` — prints current health JSON derived from logs; no capture or control.

## CLI Reference
- `--run` start agent loop (dry-run unless `--live`).
- `--live` enable execution; **removes dry-run suppression** but other gates still apply.
- `--dry-run` force suppression even if `--live` is present.
- `--dump-state` print FSM state each loop.
- `--test-vision` single vision cycle for diagnostics; no control.
- `--replay`, `--replay-summary`, `--replay-json <path>` render timelines from existing logs only.
- `--health` output health snapshot JSON.
- `--watchdog/--no-watchdog` (default on) wraps run with graceful Ctrl+C handling; never injects inputs.
- Safety implications: only `--live` can allow physical inputs; all other flags are read-only.

## Operational Safety
- Emergency abort: macOS mouse corner yank (pyautogui FAILSAFE) instantly raises an exception; Ctrl+C is always honored.
- Watchdog: intercepts KeyboardInterrupt to ensure clean shutdown and log flushing; does not retry or resume.
- Stall detection: monitors recent trace for state stalls, repeated strategy, or excessive UNKNOWN; on trigger, logs to `logs/stability.jsonl`, suppresses execution, and can force FSM to UNKNOWN until recovery.

## Logs & Replay
- Log files (JSONL): `agent`, `navigation`, `control`, `vision`, `actions`, `policy`, `state_transitions`, `strategy`, `stability`.
- Rotation: files are size-limited (configurable) and rotated with timestamp suffix when exceeded.
- Replay workflow:
  - `python main.py --replay-summary` to print a compact timeline to console.
  - `python main.py --replay-json out.json` to export full timeline for tooling.
  - Replay reads only logs; no capture, no control.

## Failure Scenarios
- Vision failure: analyze errors are logged; agent holds position (no dispatch) and continues once capture resumes.
- Unknown state: FSM remains or is forced to UNKNOWN; actions suppressed by policy; monitor logs for recovery.
- Stall trigger: execution suppressed; check `logs/stability.jsonl` for reason, verify window focus and vision health, then restart if needed.
- Proper recovery: restart agent (`Ctrl+C` then relaunch) after verifying permissions and window state; do not bypass safety gates.

## What NOT to Change
- Do not alter FSM states or transition rules without full audit.
- Do not disable dry-run default, policy gates, or safety checks.
- Do not add input pathways outside controller/hand or bypass FAILSAFE.
- Do not change logging to non-append or non-JSONL formats.
- Do not introduce networked dependencies or external APIs. 
