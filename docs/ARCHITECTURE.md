# Aegis Architecture

## System Goals
- **Determinism:** Fixed FSM, fixed models, explicit transitions, and gated execution.
- **Observability:** Append-only JSONL logs across perception, policy, strategy, stability, and control with replay support.
- **Safety-first autonomy:** Dry-run default, multilayer gates, stall detection, and watchdog-driven graceful exits.

## High-Level Architecture
- Pipeline: **Vision → FSM → Strategy → Policy → Safety → Execution**.
- Vision (`vision.py`) captures/annotates frames and produces intents.
- FSM (`state_machine.py`) normalizes and validates state transitions.
- Strategy (`strategy_suggester.py`) provides advisory-only recommendations (never executes).
- Policy (`execution_policy.py`) applies dry-run, confidence, cooldown, and state validity.
- Safety (`safety.py`) enforces click rate, repeats, and failsafes; stall monitor suppresses on anomalies.
- Execution (`controller.py` via `Hand`) dispatches only if all gates allow.
- Logs feed **Replay** (`replay/*`) and **Health** reporting for offline inspection.
- Text data flow:
  - Vision intent (JSON) → FSM `next_state` → strategy suggestion (advisory) → policy decision → safety check → optional dispatch → logs.

## Core Modules
- `agent.py` — orchestrates the loop; wires vision, FSM, strategy, policy, safety, execution, logging, stall checks.
- `state_machine.py` — enum states and validated transitions with logging.
- `execution_policy.py` — dry-run flag, confidence threshold, cooldown, state gating.
- `safety.py` — click limits, repeat suppression, failsafe awareness.
- `strategy_suggester.py` — read-only advisory suggestions; never affects execution gates.
- `replay/trace_loader.py`, `replay/timeline.py`, `replay/visualizer.py` — log ingestion, timeline grouping, console/JSON output.
- `stability/stall_monitor.py` — detects stalls (state, repeated strategy, UNKNOWN bursts) and signals suppression.
- `watchdog.py` — graceful Ctrl+C handling wrapper.
- `health.py` — health snapshot from logs (uptime, last state, stall flag, dry-run, log presence).

## State Machine
- States: DESKTOP, STEAM, MAIN_MENU, MAP_SELECT, PLAYING, PAUSED, VICTORY, DEFEAT, UNKNOWN.
- Transition rules are explicit; illegal transitions are logged and rejected (state stays unchanged).
- Vision hints map to normalized states; optional force to UNKNOWN on stall per config.

## Safety Model
- Gating layers:
  - Dry-run default blocks all dispatch unless `--live`.
  - Policy checks confidence thresholds and cooldowns per intent and state.
  - Safety checks enforce click rate caps, repeated intent suppression, and honors pyautogui FAILSAFE.
  - Stall monitor can suppress execution and push FSM to UNKNOWN.
- Execution occurs only if **all** gates allow; reasons are logged to `policy.jsonl` and `actions.jsonl`.

## Observability & Replay
- Logs are append-only JSONL with size-based rotation; no rewriting.
- Key logs: navigation/agent/actions/policy/state_transitions/strategy/stability.
- Replay rebuilds a unified trace ordered by timestamp, then groups into timeline slices for console or JSON export.
- Health snapshots derive from logs (no live probing) for unattended monitoring.

## Extension Points (Frozen)
- Allowed: new advisory-only analyses or offline tools that consume existing logs and trace schema.
- Allowed: additional strategy prompt tuning that preserves advisory-only contract.
- Caution: changes to FSM states/transitions, policy thresholds, or safety limits require full safety review.
- Forbidden: bypassing dry-run default, adding execution paths outside `Hand`, altering log formats, or introducing networked dependencies. 
