# Soak Testing Guide

## Purpose
- Validate long-running stability in dry-run mode: vision loop, FSM, policy/safety gating, logging, stall monitoring, and watchdog handling.
- Surface slow leaks (memory/log growth), rotation correctness, and replay trace integrity under unattended operation.

## Preconditions
- macOS with Screen Recording permission granted.
- Models pulled locally via `./setup.sh` (gemma3, gpt-oss).
- Virtualenv created; run from repo root.
- Game window available or simulacrum on the primary display; dry-run only, no clicks sent.

## Recommended Durations
- Smoke: **30 minutes** to verify setup and logs.
- Standard: **6–12 hours** for overnight validation.
- Stress: **24–72 hours** for sustained stability and rotation checks.

## Metrics to Observe
- FPS stability in health snapshots (`fps`).
- Log growth and rotation: size limits honored, rotated files appear with timestamps.
- Stall detections: `logs/stability.jsonl` should remain empty or rare; any entry requires review.
- Replay readability: `python main.py --replay-summary` remains coherent after long runs.

## Pass / Fail Criteria
- Pass: No crashes; watchdog exits cleanly; health snapshots show stable FPS and last_state progression; stall_detected remains false or rare with recovery; logs rotate without corruption; replay renders without errors.
- Fail: Repeated stall detections, unbounded log growth, corrupted JSONL, unreadable replay, or watchdog/agent crashes.

## How to Safely Abort
- Preferred: `Ctrl+C` once in the terminal; watchdog ensures clean shutdown.
- Emergency: macOS mouse corner yank triggers pyautogui FAILSAFE (agent stops).
- After abort, collect `logs/soak-*/` outputs and final health snapshots.

## How to Archive Soak Artifacts
- Run soak via `scripts/soak_run.sh <hours>`; artifacts land under `logs/soak-<timestamp>/`.
- Archive directory: `tar czf soak-<timestamp>.tar.gz logs/soak-<timestamp>/`.
- Include rotated logs, per-interval health snapshots, and `agent.log` for review.
