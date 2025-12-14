import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import (
    APP_NAME,
    DRY_RUN_DEFAULT,
    ENABLE_STRATEGY_SUGGESTIONS,
    LEARNED_FACTS_FILE,
    LOG_PATHS,
    STRATEGY_MODEL_INTERVAL,
    scale_coords,
)
from controller import Hand
from execution_policy import configure_policy, execution_reason, should_execute
from log_utils import append_jsonl
from safety import check_safety
from state_machine import GameState, next_state
from strategy_suggester import suggest as suggest_strategy
from stability.stall_monitor import check as check_stall
from vision import Eye
from window_manager import detect_z_order, focus_window, get_pid, resolve_window_with_fallbacks

LOOP_TARGET_SECONDS = 0.05


class AegisAgent:
    def __init__(self, dry_run: bool = DRY_RUN_DEFAULT, dump_state: bool = False) -> None:
        self.eye = Eye()
        self.hand = Hand(highlight_callback=self.eye.highlight_target)
        self.state: GameState = GameState.DESKTOP
        self.dry_run = dry_run
        self.dump_state = dump_state
        self._loop_counter = 0
        self._last_strategy: Optional[Dict[str, Any]] = None
        self._trace_buffer: List[Dict[str, Any]] = []
        self._stall_active = False
        self._last_window_rect: Optional[Tuple[int, int, int, int]] = None
        self._started_round = False
        os.makedirs("logs", exist_ok=True)
        Path(LEARNED_FACTS_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(LEARNED_FACTS_FILE).touch(exist_ok=True)
        self._log_paths = LOG_PATHS
        configure_policy(dry_run=self.dry_run)

    def _extract_confidence(self, ai_data: Dict[str, Any]) -> float:
        confidence = ai_data.get("confidence")
        if confidence is None:
            try:
                ui_items = ai_data.get("ui") or []
                confidences = [float(item.get("confidence")) for item in ui_items if item.get("confidence") is not None]
                if confidences:
                    confidence = max(confidences)
            except Exception:
                confidence = None
        try:
            return float(confidence)
        except Exception:
            return 1.0

    def _coords_to_screen(self, coords: Tuple[float, float], window_rect: Tuple[int, int, int, int]) -> Tuple[int, int]:
        return scale_coords(coords[0], coords[1], (0.0, 0.0, 1.0, 1.0), window_rect)

    def _log_line(self, path_key: str, payload: Dict[str, Any]) -> None:
        path = self._log_paths.get(path_key)
        if not path:
            return
        append_jsonl(path, payload)

    def _record_trace_event(self, source: str, state: str, summary: str, details: Dict[str, Any]) -> None:
        event = {"ts": time.time(), "source": source, "state": state, "summary": summary, "details": details}
        self._trace_buffer.append(event)
        if len(self._trace_buffer) > 200:
            self._trace_buffer.pop(0)

    def _log_navigation(
        self,
        ai_data: Dict[str, Any],
        window_rect: Optional[Tuple[int, int, int, int]],
        raw: str,
        prev_state: GameState,
        loop_time: float,
    ) -> None:
        entry = {
            "time": time.time(),
            "state": ai_data.get("state"),
            "prev_state": prev_state.value,
            "action": ai_data.get("action"),
            "coords": ai_data.get("coords"),
            "ui": ai_data.get("ui", []),
            "window": window_rect,
            "confidence": ai_data.get("confidence"),
            "timing": ai_data.get("timing"),
            "loop_time": loop_time,
            "raw": raw,
        }
        self._log_line("navigation", entry)
        self._log_line("agent", {"time": entry["time"], "data": ai_data, "raw": raw})
        self._record_trace_event("vision", ai_data.get("state", "unknown") or "unknown", ai_data.get("action", ""), entry)

    def _log_control(self, kind: str, payload: Dict[str, Any]) -> None:
        entry = {"time": time.time(), "kind": kind, "payload": payload}
        self._log_line("control", entry)

    def _log_action_trace(
        self,
        ai_data: Dict[str, Any],
        window_rect: Optional[Tuple[int, int, int, int]],
        frame_shape: Tuple[int, int, int],
        prev_state: GameState,
        raw: str,
        action_outcome: Dict[str, Any],
    ) -> None:
        entry = {
            "time": time.time(),
            "state": ai_data.get("state"),
            "prev_state": prev_state.value,
            "model_action": ai_data.get("action"),
            "model_key": ai_data.get("key"),
            "model_coords": ai_data.get("coords"),
            "dispatched": action_outcome.get("dispatched", []),
            "executed": action_outcome.get("executed", False),
            "reason": action_outcome.get("reason"),
            "click_local": action_outcome.get("click_local"),
            "click_screen": action_outcome.get("click_screen"),
            "window": window_rect,
            "window_pid": self.eye.window_pid,
            "frame_shape": frame_shape[:2],
            "timing": ai_data.get("timing"),
            "notes": ai_data.get("notes"),
            "raw_excerpt": (raw or "")[:400],
        }
        self._log_line("actions", entry)
        self._record_trace_event("agent", ai_data.get("state", "unknown") or "unknown", ai_data.get("action", ""), entry)

    def _log_stall(self, result: Dict[str, Any]) -> None:
        entry = {
            "time": time.time(),
            "stall_detected": result.get("stall_detected", False),
            "reason": result.get("reason", ""),
            "state": self.state.value,
        }
        self._log_line("stability", entry)

    def _check_stability(self) -> Optional[str]:
        result = check_stall(self._trace_buffer)
        self._stall_active = bool(result.get("stall_detected"))
        if self._stall_active:
            self._log_stall(result)
            if result.get("force_unknown"):
                self.state = GameState.UNKNOWN
            return result.get("reason") or "stall detected"
        return None

    def _log_strategy(self, state: GameState, ai_data: Dict[str, Any], suggestion: Dict[str, Any]) -> None:
        actions = suggestion.get("suggested_actions") or []
        confidences = []
        for act in actions:
            try:
                confidences.append(float(act.get("confidence", 0.0)))
            except Exception:
                continue
        entry = {
            "time": time.time(),
            "state": state.value,
            "money": ai_data.get("money"),
            "round": ai_data.get("round"),
            "summary": suggestion.get("summary"),
            "suggested_actions": actions,
            "notes": suggestion.get("notes") or "",
            "max_confidence": max(confidences) if confidences else None,
        }
        self._log_line("strategy", entry)
        self._record_trace_event("strategy", state.value, suggestion.get("summary", ""), suggestion)

    def _log_policy_decision(
        self,
        state: GameState,
        intent: str,
        confidence: float,
        policy_allowed: bool,
        safety_allowed: bool,
        allowed: bool,
        reason: Optional[str],
    ) -> None:
        entry = {
            "time": time.time(),
            "state": state.value,
            "intent": intent,
            "confidence": confidence,
            "policy_allowed": policy_allowed,
            "safety_allowed": safety_allowed,
            "allowed": allowed,
            "reason": reason or "",
        }
        self._log_line("policy", entry)
        self._record_trace_event("policy", state.value, f"intent={intent} allowed={allowed}", entry)

    def _handle_knowledge(self, ai_data: Dict[str, Any]) -> None:
        knowledge = (ai_data.get("knowledge") or "").strip()
        if not knowledge:
            return
        entry = {"time": time.time(), "state": ai_data.get("state"), "knowledge": knowledge}
        try:
            with open(LEARNED_FACTS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            self.eye.learned_facts.append(knowledge)
            self.eye.knowledge_blob = self.eye._compose_knowledge_blob()
        except Exception as exc:
            logging.warning("Unable to persist learned fact: %s", exc)

    def _ensure_focus_for_action(self) -> None:
        if self.eye.window_pid is None:
            return
        z_info = detect_z_order(self.eye.window_pid)
        if not z_info.get("is_front"):
            logging.info("Bringing game window to front before dispatch.")
            focus_window(self.eye.window_pid)

    def _apply_action(
        self,
        ai_data: Dict[str, Any],
        window_rect: Optional[Tuple[int, int, int, int]],
        frame_shape: Tuple[int, int, int],
        prev_state: GameState,
        allow_execute: bool,
        gate_reason: Optional[str],
    ) -> Tuple[Optional[Tuple[int, int]], Dict[str, Any]]:
        action = ai_data.get("action", "none")
        coords = ai_data.get("coords") or [0.5, 0.5]
        key = ai_data.get("key")
        click_point = None
        screen_point = None
        dispatched: List[Dict[str, Any]] = []
        reason: Optional[str] = gate_reason

        if action not in {"none", "click", "keypress", "navigate"}:
            reason = f"unsupported action {action}"
            action = "none"

        if allow_execute:
            if action in {"click", "navigate"}:
                if window_rect and self.eye.window_pid is not None:
                    self._ensure_focus_for_action()
                    try:
                        nx, ny = float(coords[0]), float(coords[1])
                    except Exception:
                        nx, ny = 0.5, 0.5
                        reason = "invalid coords; defaulted to center"
                    click_point = (int(nx * frame_shape[1]), int(ny * frame_shape[0]))
                    screen_point = self._coords_to_screen((nx, ny), window_rect)
                    self.hand.click(screen_point[0], screen_point[1], already_scaled=True)
                    dispatched.append({"source": "model", "kind": "click", "screen": screen_point, "local": click_point})
                    self._log_control("click", {"action": action, "screen": screen_point, "local": click_point})
                else:
                    reason = reason or "missing window bounds or window pid"
            elif action == "keypress":
                if key:
                    self._ensure_focus_for_action()
                    self.hand.press_key(str(key))
                    dispatched.append({"source": "model", "kind": "keypress", "key": str(key)})
                    self._log_control("keypress", {"key": key})
                else:
                    reason = reason or "keypress requested without a key"
            elif self.state == GameState.PAUSED and action == "none":
                self._ensure_focus_for_action()
                self.hand.press_key("esc")
                dispatched.append({"source": "auto", "kind": "keypress", "key": "esc", "reason": "popup_close"})
                self._log_control("keypress", {"key": "esc", "fallback": "popup_close"})

            if self.state == GameState.PLAYING and not self._started_round and action in {"none", "navigate"}:
                self._ensure_focus_for_action()
                self.hand.press_key("space")
                self._started_round = True
                dispatched.append({"source": "auto", "kind": "keypress", "key": "space", "reason": "start_round"})
                self._log_control("keypress", {"key": "space", "auto": "start_round"})

        if not dispatched and reason is None:
            reason = "no input dispatched"

        outcome = {
            "model_action": action,
            "model_coords": coords,
            "key": key,
            "click_local": click_point,
            "click_screen": screen_point,
            "dispatched": dispatched,
            "executed": bool(dispatched),
            "reason": reason,
        }
        return click_point, outcome

    def _resolve_app_candidates(self) -> list[str]:
        if self.state in {GameState.DESKTOP, GameState.STEAM, GameState.UNKNOWN}:
            return [APP_NAME, "Steam"]
        return [APP_NAME]

    def navigate_state(self, force_model: bool = False) -> GameState:
        app_candidates = self._resolve_app_candidates()
        prev_state = self.state
        loop_start = time.time()
        self._loop_counter += 1

        try:
            ai_data, frame, raw_content, window_rect = self.eye.analyze(self.state.value, app_candidates=app_candidates, force_model=force_model)
        except Exception as exc:
            logging.error("Capture/analysis failed; idling: %s", exc)
            fallback_rect = self._last_window_rect or (0, 0, 1, 1)
            frame = np.zeros((max(1, fallback_rect[3]), max(1, fallback_rect[2]), 3), dtype=np.uint8)
            window_rect = fallback_rect
            ai_data = {
                "state": "unknown",
                "action": "none",
                "coords": [0.5, 0.5],
                "key": None,
                "tower": None,
                "money": None,
                "ui": [],
                "knowledge": "",
                "notes": f"analyze_error:{exc}",
                "timing": {"capture": "error", "prepare": "skipped", "model": "skipped"},
            }
            raw_content = ""

        self.state = next_state(self.state, ai_data.get("state"))
        if self.state != GameState.PLAYING:
            self._started_round = False
        self._last_window_rect = window_rect
        self._handle_knowledge(ai_data)
        if ENABLE_STRATEGY_SUGGESTIONS and STRATEGY_MODEL_INTERVAL > 0:
            if self._loop_counter % STRATEGY_MODEL_INTERVAL == 0:
                suggestion = suggest_strategy(self.state, ai_data)
                self._last_strategy = suggestion
                self._log_strategy(self.state, ai_data, suggestion)
        if self._last_strategy:
            ai_data["strategy_summary"] = self._last_strategy.get("summary")
            ai_data["strategy_actions"] = self._last_strategy.get("suggested_actions", [])

        stall_reason = self._check_stability()

        confidence = self._extract_confidence(ai_data)
        intent = ai_data.get("action", "none")
        reason: Optional[str] = None
        allow_execute = True
        policy_allowed = True
        safety_allowed = True
        if stall_reason:
            allow_execute = False
            reason = stall_reason
            policy_allowed = True
            safety_allowed = True
        else:
            policy_allowed = should_execute(intent, self.state, confidence)
            safety_reason: Optional[str] = None
            if policy_allowed:
                safety_allowed, safety_reason = check_safety(intent)
            allow_execute = policy_allowed and safety_allowed
            if not policy_allowed:
                reason = execution_reason()
            elif not safety_allowed:
                reason = safety_reason

        click_local, action_outcome = self._apply_action(ai_data, window_rect, frame.shape, prev_state, allow_execute, reason)
        decision_reason = reason or "allowed"
        self._log_policy_decision(self.state, intent, confidence, policy_allowed, safety_allowed, allow_execute, decision_reason)
        self.eye.debug_view(frame, ai_data=ai_data, window_rect=window_rect, target=click_local)
        loop_elapsed = time.time() - loop_start
        self._log_navigation(ai_data, window_rect, raw_content, prev_state, loop_elapsed)
        self._log_action_trace(ai_data, window_rect, frame.shape, prev_state, raw_content, action_outcome)

        if self.dump_state:
            logging.info("FSM state=%s", self.state.value)

        return self.state

    def _focus_existing_window(self) -> None:
        info = resolve_window_with_fallbacks()
        if not info:
            return
        pid = get_pid(info)
        if pid:
            focus_window(pid)
        if info.get("bounds"):
            self._last_window_rect = info["bounds"]

    def run(self) -> None:
        logging.info("Starting Aegis agent loop.")
        self._focus_existing_window()
        try:
            # Navigation loop until playing.
            while self.state != GameState.PLAYING:
                state = self.navigate_state(force_model=True)
                if state in {GameState.VICTORY, GameState.DEFEAT}:
                    break
                if not self.eye.viewer_is_open():
                    logging.info("Debug viewer closed; stopping.")
                    return
                time.sleep(0.05)

            # Active play loop.
            while self.eye.viewer_is_open():
                prev_state = self.state
                self.navigate_state(force_model=False)
                if self.state in {GameState.VICTORY, GameState.DEFEAT}:
                    logging.info("Reached terminal state: %s", self.state.value)
                    break
                sleep_for = max(0.0, LOOP_TARGET_SECONDS)
                if sleep_for > 0:
                    time.sleep(sleep_for)
        except KeyboardInterrupt:
            logging.info("Agent stopped by user.")
        finally:
            cv2.destroyAllWindows()
