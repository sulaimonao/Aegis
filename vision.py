import base64
import io
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import mss
import numpy as np
import ollama
from PIL import Image

from config import (
    APP_NAME,
    DEBUG_AUTO_HIDE_DEFAULT,
    DOWNSCALE_FACTOR,
    KNOWLEDGE_FILE,
    LEARNED_FACTS_FILE,
    MODEL_INTERVAL_NAVIGATION,
    MODEL_INTERVAL_PLAYING,
    REGION_MONEY,
    ROI_PLAYING,
    VISION_MODEL,
    normalized_region_to_local,
)
from window_manager import detect_z_order, first_available_window, focus_window, get_pid, resolve_window_with_fallbacks

try:
    import pytesseract  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    pytesseract = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def validate_bbox(bbox: Optional[Any], frame_w: int, frame_h: int) -> Optional[Tuple[int, int, int, int]]:
    """
    Validate and clamp a bbox to the frame size.
    Supports normalized [0-1] or absolute pixel inputs.
    """
    if bbox is None or not hasattr(bbox, "__len__") or len(bbox) != 4:
        return None
    try:
        x_f, y_f, w_f, h_f = [float(v) for v in bbox]  # type: ignore
    except Exception:
        logging.debug("Invalid bbox types: %s", bbox)
        return None
    if any(v != v or v in (float("inf"), float("-inf")) for v in (x_f, y_f, w_f, h_f)):
        logging.debug("Non-finite bbox values: %s", bbox)
        return None
    if w_f <= 0 or h_f <= 0:
        logging.debug("Non-positive bbox values: %s", bbox)
        return None

    is_normalized = (
        0.0 <= x_f <= 1.0
        and 0.0 <= y_f <= 1.0
        and 0.0 < w_f <= 1.05
        and 0.0 < h_f <= 1.05
    )

    if is_normalized:
        x_px = int(max(0.0, min(1.0, x_f)) * frame_w)
        y_px = int(max(0.0, min(1.0, y_f)) * frame_h)
        w_px = int(max(0.0, min(1.0, w_f)) * frame_w)
        h_px = int(max(0.0, min(1.0, h_f)) * frame_h)
    else:
        x_px = int(x_f)
        y_px = int(y_f)
        w_px = int(w_f)
        h_px = int(h_f)

    x_px = max(0, min(x_px, frame_w))
    y_px = max(0, min(y_px, frame_h))
    w_px = max(0, min(w_px, frame_w - x_px))
    h_px = max(0, min(h_px, frame_h - y_px))
    if w_px <= 0 or h_px <= 0:
        logging.debug("Discarding empty bbox after clamp: %s", bbox)
        return None
    return x_px, y_px, w_px, h_px

PROMPT_TEMPLATE = """
You are the vision core for an autonomous Bloons TD 6 agent. Always return ONLY strict JSON.
States: "desktop", "steam", "main_menu", "map_select", "difficulty", "loading", "playing", "victory", "defeat", "popup".
Actions: "none", "click", "keypress", "navigate".
If action="keypress", include "key".
coords are normalized to the full active window (0-1 range). Aim at the center of the intended button when uncertain.
When multiple images are provided, the first is the full window; remaining crops follow this order: {roi_order}.
Use external knowledge from the reference and learned_facts:
{knowledge}

Return JSON:
{{
  "state": "<state>",
  "action": "<none|click|keypress|navigate>",
  "coords": [0.0-1.0, 0.0-1.0],
  "key": null | "<key>",
  "tower": null | "<tower_name>",
  "money": <int|null>,
  "ui": [{{"label": "<text>", "coords": [0-1,0-1], "bbox": [x,y,w,h] | null, "confidence": 0-1}}],
  "knowledge": "<short text you read, else empty>",
  "notes": "<concise rationale>"
}}
""".strip()

VIEWER_NAME = "Aegis Vision"
MAX_MODEL_RETRIES = 3


class Eye:
    def __init__(self) -> None:
        self.sct = mss.mss()
        self.last_intent: Optional[Dict[str, Any]] = None
        self.last_raw_content: str = ""
        self.last_state: str = "unknown"
        self.window_rect: Optional[Tuple[int, int, int, int]] = None
        self.window_pid: Optional[int] = None
        self.window_id: Optional[int] = None
        self.monitor_rect: Tuple[int, int, int, int] = self._primary_monitor_rect()
        self._pending_target: Optional[Tuple[int, int]] = None
        self._fps_start = time.time()
        self._fps_frames = 0
        self._last_debug_draw = 0.0
        self._frame_counter = 0
        self.auto_hide = DEBUG_AUTO_HIDE_DEFAULT
        self.learned_facts = self._load_learned_facts()
        self.knowledge_blob = self._compose_knowledge_blob()
        self._last_missing_log = 0.0

    def _primary_monitor_rect(self) -> Tuple[int, int, int, int]:
        try:
            mon = self.sct.monitors[1]
            rect = (int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"]))
            if rect[2] > 0 and rect[3] > 0:
                return rect
        except Exception:
            pass
        return (0, 0, 0, 0)

    def _clamp_to_monitor(self, bounds: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
        mon_left, mon_top, mon_w, mon_h = self.monitor_rect
        if mon_w <= 0 or mon_h <= 0:
            self.monitor_rect = self._primary_monitor_rect()
            mon_left, mon_top, mon_w, mon_h = self.monitor_rect
        left, top, width, height = bounds
        left = max(mon_left, min(left, mon_left + mon_w - 1)) if mon_w else left
        top = max(mon_top, min(top, mon_top + mon_h - 1)) if mon_h else top
        if mon_w:
            width = min(width, mon_left + mon_w - left)
        if mon_h:
            height = min(height, mon_top + mon_h - top)
        width = max(1, width)
        height = max(1, height)
        return left, top, width, height

    def _clamp_roi(self, x: int, y: int, w: int, h: int, frame_shape: Tuple[int, ...]) -> Tuple[int, int, int, int]:
        fh, fw = frame_shape[:2]
        x = max(0, min(x, fw - 1)) if fw else 0
        y = max(0, min(y, fh - 1)) if fh else 0
        w = max(1, min(w, fw - x)) if fw else 0
        h = max(1, min(h, fh - y)) if fh else 0
        return x, y, w, h

    def _fallback_intent(self, hint: str, timings: Dict[str, Any], note: Optional[str] = None) -> Dict[str, Any]:
        payload = {
            "state": "unknown",
            "action": "none",
            "coords": [0.5, 0.5],
            "key": None,
            "tower": None,
            "money": None,
            "ui": [],
            "knowledge": "",
            "notes": note or "",
            "timing": timings,
        }
        if hint and payload["notes"]:
            payload["notes"] = f"{payload['notes']} | hint={hint}"
        return payload

    def _load_learned_facts(self) -> List[str]:
        facts: List[str] = []
        try:
            with open(LEARNED_FACTS_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        text = rec.get("text") or rec.get("knowledge") or rec.get("content") or ""
                    except json.JSONDecodeError:
                        text = line
                    if text:
                        facts.append(str(text))
        except FileNotFoundError:
            return facts
        except Exception as exc:
            logging.warning("Unable to load learned facts: %s", exc)
        return facts

    def _compose_knowledge_blob(self) -> str:
        try:
            with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
                base = f.read()
        except Exception as exc:
            logging.warning("Unable to load knowledge file %s: %s", KNOWLEDGE_FILE, exc)
            base = "Knowledge file missing."

        learned_section = "\n".join(f"- {fact}" for fact in self.learned_facts) if self.learned_facts else "None yet."
        return f"{base}\n\nLearned facts:\n{learned_section}"

    def _refresh_window_rect(self, app_candidates: Optional[List[str]] = None) -> Tuple[int, int, int, int]:
        info = (
            resolve_window_with_fallbacks(APP_NAME, prefer_window_id=self.window_id, prefer_pid=self.window_pid)
            if app_candidates is None
            else first_available_window(app_candidates, prefer_window_id=self.window_id, prefer_pid=self.window_pid)
        )
        if info and "bounds" in info:
            bounds = self._clamp_to_monitor(tuple(info["bounds"]))
            pid = get_pid(info)
            if pid and pid != self.window_pid:
                self.window_pid = pid
            if info.get("window_id") is not None:
                try:
                    self.window_id = int(info.get("window_id"))  # type: ignore[arg-type]
                except Exception:
                    self.window_id = None
            self.window_rect = bounds
            return bounds

        now = time.time()
        if now - self._last_missing_log > 5.0:
            logging.warning("Active game window not found; capturing primary monitor and idling.")
            self._last_missing_log = now
        self.window_pid = None
        self.window_id = None
        if self.monitor_rect == (0, 0, 0, 0):
            self.monitor_rect = self._primary_monitor_rect()
        bounds = self._clamp_to_monitor(self.monitor_rect)
        self.window_rect = bounds
        return bounds

    def capture_raw(self, app_candidates: Optional[List[str]] = None) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
        """Capture the active window (Retina-aware)."""
        bounds = self._refresh_window_rect(app_candidates)
        region = {"left": bounds[0], "top": bounds[1], "width": bounds[2], "height": bounds[3]}
        try:
            shot = self.sct.grab(region)
        except Exception as exc:
            logging.warning("Window capture failed (%s); falling back to primary monitor.", exc)
            self.monitor_rect = self._primary_monitor_rect()
            fallback = {
                "left": self.monitor_rect[0],
                "top": self.monitor_rect[1],
                "width": max(1, self.monitor_rect[2]),
                "height": max(1, self.monitor_rect[3]),
            }
            shot = self.sct.grab(fallback)
            bounds = (fallback["left"], fallback["top"], fallback["width"], fallback["height"])
            self.window_rect = bounds
            self.window_pid = None
            self.window_id = None

        frame = np.array(shot)
        if frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        actual_h, actual_w = frame.shape[:2]
        if (actual_w != bounds[2] or actual_h != bounds[3]) and actual_w > 0 and actual_h > 0:
            logging.info("Adjusting window bounds to captured size %sx%s (requested %s).", actual_w, actual_h, bounds)
            bounds = (bounds[0], bounds[1], actual_w, actual_h)
            self.window_rect = bounds
        return frame, bounds

    def _downscale(self, frame: np.ndarray) -> np.ndarray:
        if DOWNSCALE_FACTOR >= 1.0:
            return frame
        h, w = frame.shape[:2]
        nh, nw = int(h * DOWNSCALE_FACTOR), int(w * DOWNSCALE_FACTOR)
        nh = max(1, nh)
        nw = max(1, nw)
        return cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)

    def _compose_rois(self, frame: np.ndarray) -> List[Tuple[str, np.ndarray]]:
        """Build ROI crops for the playing state."""
        h, w = frame.shape[:2]
        rois: List[Tuple[str, np.ndarray]] = []
        for name, region in ROI_PLAYING.items():
            rx, ry, rw, rh = normalized_region_to_local(region, (w, h))
            rx, ry, rw, rh = self._clamp_roi(rx, ry, rw, rh, frame.shape)
            crop = frame[ry : ry + rh, rx : rx + rw]
            if crop.size == 0:
                continue
            labeled = crop.copy()
            cv2.putText(labeled, name, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 1, cv2.LINE_AA)
            rois.append((name, labeled))
        return rois

    def _prepare_images(self, frame: np.ndarray, state_hint: str) -> Tuple[List[str], List[str]]:
        base = self._downscale(frame)
        images_b64: List[str] = [self._to_base64(base)]
        roi_order: List[str] = ["full_window"]

        if state_hint == "playing":
            for name, roi in self._compose_rois(frame):
                roi_order.append(name)
                images_b64.append(self._to_base64(self._downscale(roi)))
        return images_b64, roi_order

    def _to_png_bytes(self, frame: np.ndarray) -> bytes:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()

    def _to_base64(self, frame: np.ndarray) -> str:
        """Encode frame to base64 string for Ollama multimodal input."""
        png_bytes = self._to_png_bytes(frame)
        return base64.b64encode(png_bytes).decode("ascii")

    def _parse_content(self, content: str, hint: str, timings: Dict[str, Any]) -> Dict[str, Any]:
        content = (content or "").strip()
        fallback = self._fallback_intent(hint or "unknown", timings, note="parse_fallback")
        if not content:
            logging.warning("Empty vision response; using fallback intent.")
            return fallback

        data: Dict[str, Any]
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            start = content.find("{")
            end = content.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    data = json.loads(content[start : end + 1])
                except Exception as exc:
                    logging.warning("Unable to parse JSON fragment: %s", exc)
                    return fallback
            else:
                logging.warning("Unable to parse JSON from model output; content was: %s", content[:200])
                return fallback

        defaults: Dict[str, Any] = {
            "state": hint or "unknown",
            "action": "none",
            "coords": [0.5, 0.5],
            "key": None,
            "tower": None,
            "money": None,
            "ui": [],
            "knowledge": "",
            "notes": "",
            "timing": timings,
        }
        for k, v in defaults.items():
            data.setdefault(k, v)

        coords = data.get("coords")
        try:
            if not isinstance(coords, (list, tuple)) or len(coords) != 2:
                raise ValueError("coords missing or wrong length")
            cx, cy = float(coords[0]), float(coords[1])
            if not np.isfinite(cx) or not np.isfinite(cy):
                raise ValueError("coords not finite")
            data["coords"] = [max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy))]
        except Exception as exc:
            logging.warning("Invalid coords in vision output; defaulting to center: %s", exc)
            data["coords"] = [0.5, 0.5]

        action = str(data.get("action") or "none").lower()
        if action not in {"none", "click", "keypress", "navigate"}:
            logging.warning("Invalid action '%s' from model; defaulting to none.", action)
            action = "none"
        data["action"] = action
        data["timing"] = timings
        return data

    def _call_model(self, images_b64: List[str], roi_order: List[str]) -> str:
        prompt = PROMPT_TEMPLATE.format(knowledge=self.knowledge_blob, roi_order=", ".join(roi_order))
        payload = {
            "role": "user",
            "content": prompt,
            "images": images_b64,
        }
        last_exc: Optional[Exception] = None
        for attempt in range(1, MAX_MODEL_RETRIES + 1):
            try:
                resp = ollama.chat(model=VISION_MODEL, messages=[payload])
                return resp.get("message", {}).get("content", "")
            except Exception as exc:
                last_exc = exc
                logging.warning("Ollama vision call failed (attempt %s/%s): %s", attempt, MAX_MODEL_RETRIES, exc)
                time.sleep(0.35 * attempt)
        raise RuntimeError(f"Ollama vision calls failed after {MAX_MODEL_RETRIES} attempts: {last_exc}")

    def _should_run_model(self, state_hint: str, force_model: bool) -> bool:
        if force_model or self.last_intent is None:
            return True
        interval = MODEL_INTERVAL_PLAYING if state_hint == "playing" else MODEL_INTERVAL_NAVIGATION
        interval = max(1, int(interval))
        return self._frame_counter % interval == 0

    def _extract_money_hint(self, frame: np.ndarray) -> Optional[int]:
        if pytesseract is None:
            return None
        h, w = frame.shape[:2]
        rx, ry, rw, rh = normalized_region_to_local(REGION_MONEY, (w, h))
        rx, ry, rw, rh = self._clamp_roi(rx, ry, rw, rh, frame.shape)
        crop = frame[ry : ry + rh, rx : rx + rw]
        if crop.size == 0:
            return None
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        text = pytesseract.image_to_string(thresh, config="--psm 7 -c tessedit_char_whitelist=0123456789")
        digits = "".join(ch for ch in text if ch.isdigit())
        if not digits:
            return None
        try:
            return int(digits)
        except Exception:
            return None

    def analyze(
        self, state_hint: Optional[str] = None, app_candidates: Optional[List[str]] = None, force_model: bool = False
    ) -> Tuple[Dict[str, Any], np.ndarray, str, Tuple[int, int, int, int]]:
        """Analyze the active window and return parsed JSON, frame, raw text, window rect."""
        self._frame_counter += 1
        loop_start = time.time()
        frame, window_rect = self.capture_raw(app_candidates)
        capture_time = time.time() - loop_start

        hint = (state_hint or self.last_state or "unknown").lower()
        prep_start = time.time()
        images_b64, roi_order = self._prepare_images(frame, hint)
        prep_time = time.time() - prep_start

        timings = {"capture": round(capture_time, 3), "prepare": round(prep_time, 3)}
        run_model = self._should_run_model(hint, force_model)
        raw_content = ""
        parsed: Optional[Dict[str, Any]] = None

        if run_model:
            try:
                model_start = time.time()
                raw_content = self._call_model(images_b64, roi_order)
                timings["model"] = round(time.time() - model_start, 3)
                parsed = self._parse_content(raw_content, hint, timings)
            except Exception as exc:
                logging.error("Capture/analysis failed, using safe fallback: %s", exc)
                timings["model"] = "error"
                parsed = None
        else:
            timings["model"] = "skipped"
            parsed = dict(self.last_intent) if self.last_intent else None

        intent = self._fallback_intent(hint, timings)
        if parsed:
            try:
                intent.update(parsed)
            except Exception:
                logging.debug("Unable to merge parsed intent; retaining fallback.")

        coords = intent.get("coords") or [0.5, 0.5]
        try:
            cx, cy = float(coords[0]), float(coords[1])
            if not np.isfinite(cx) or not np.isfinite(cy):
                raise ValueError("non-finite coords")
            intent["coords"] = [max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy))]
        except Exception:
            intent["coords"] = [0.5, 0.5]

        action = str(intent.get("action") or "none").lower()
        if action not in {"none", "click", "keypress", "navigate"}:
            logging.info("Invalid or missing action '%s'; forcing none.", action)
            action = "none"
        intent["action"] = action
        intent["state"] = str(intent.get("state") or hint or "unknown")
        intent["timing"] = timings

        if self.window_pid is None:
            if intent["action"] != "none":
                logging.info("No active window pid; idling instead of action.")
            intent["action"] = "none"
            if intent["state"] == hint:
                intent["state"] = "unknown"
            intent["notes"] = (intent.get("notes", "") + " window_missing").strip()

        money_hint = self._extract_money_hint(frame)
        if intent.get("money") is None and money_hint is not None:
            intent["money"] = money_hint

        self.last_intent = intent
        self.last_raw_content = raw_content
        self.last_state = intent.get("state", hint)
        return intent, frame, raw_content, window_rect

    def highlight_target(self, x: int, y: int) -> None:
        """Receive pre-click target to display as a red dot (window-local)."""
        if self.window_rect:
            rel_x = int(x - self.window_rect[0])
            rel_y = int(y - self.window_rect[1])
            self._pending_target = (rel_x, rel_y)
        else:
            self._pending_target = (int(x), int(y))

    def _fps_counter(self) -> float:
        self._fps_frames += 1
        elapsed = time.time() - self._fps_start
        if elapsed <= 0:
            return 0.0
        return round(self._fps_frames / elapsed, 2)

    def debug_view(
        self,
        frame: np.ndarray,
        ai_data: Optional[Dict[str, Any]] = None,
        window_rect: Optional[Tuple[int, int, int, int]] = None,
        target: Optional[Tuple[int, int]] = None,
    ) -> None:
        if frame is None or frame.size == 0:
            return

        h, w = frame.shape[:2]
        force_show = not self.auto_hide
        display = frame.copy()

        ui_elements = ai_data.get("ui", []) if isinstance(ai_data, dict) else []
        if not isinstance(ui_elements, list):
            ui_elements = []
        for ui in ui_elements:
            if not isinstance(ui, dict):
                continue
            bbox = validate_bbox(ui.get("bbox"), w, h)
            coords = ui.get("coords")
            conf_raw = ui.get("confidence", 0.0)
            conf = float(conf_raw) if conf_raw is not None else 0.0
            label = ui.get("label") or ui.get("type") or "ui"
            if bbox:
                bx, by, bw, bh = bbox
                cv2.rectangle(display, (bx, by), (bx + bw, by + bh), (0, 255, 0), 1)
                cv2.putText(
                    display,
                    f"{label} {conf:.2f}",
                    (bx, max(12, by - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.4,
                    (0, 255, 0),
                    1,
                    cv2.LINE_AA,
                )
            elif coords and hasattr(coords, "__len__") and len(coords) == 2:
                try:
                    ux_f, uy_f = float(coords[0]), float(coords[1])
                    if not np.isfinite(ux_f) or not np.isfinite(uy_f):
                        raise ValueError("non-finite coords")
                except Exception:
                    continue
                ux = int(max(0.0, min(1.0, ux_f)) * w)
                uy = int(max(0.0, min(1.0, uy_f)) * h)
                cv2.rectangle(display, (ux - 10, uy - 10), (ux + 10, uy + 10), (255, 0, 0), 1)
                cv2.putText(
                    display,
                    f"{label} {conf:.2f}",
                    (ux + 8, max(12, uy + 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.4,
                    (255, 0, 0),
                    1,
                    cv2.LINE_AA,
                )

        dot = target or self._pending_target
        if not dot and isinstance(ai_data, dict) and ai_data.get("coords"):
            try:
                cx = int(float(ai_data["coords"][0]) * w)
                cy = int(float(ai_data["coords"][1]) * h)
                dot = (cx, cy)
            except Exception:
                dot = None
        if dot:
            cv2.circle(display, (int(dot[0]), int(dot[1])), 10, (0, 0, 255), -1)
            if ai_data and ai_data.get("action"):
                cv2.putText(
                    display,
                    ai_data.get("action", ""),
                    (int(dot[0]) + 12, int(dot[1]) - 12),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 0, 255),
                    1,
                    cv2.LINE_AA,
                )
            force_show = True

        overlay_lines = []
        if isinstance(ai_data, dict):
            overlay_lines.append(f"STATE {str(ai_data.get('state', 'unknown')).upper()}")
            overlay_lines.append(f"action: {ai_data.get('action', 'none')}")
            if ai_data.get("money") is not None:
                overlay_lines.append(f"money: {ai_data.get('money')}")
            if ai_data.get("notes"):
                overlay_lines.append(f"{ai_data.get('notes')[:60]}")
            if ai_data.get("strategy_summary"):
                overlay_lines.append(f"strategy: {str(ai_data.get('strategy_summary'))[:80]}")
                actions = ai_data.get("strategy_actions") or []
                if actions and isinstance(actions, list):
                    act = actions[0] if actions else {}
                    try:
                        act_desc = str(act.get("description", "")) if isinstance(act, dict) else ""
                        act_type = str(act.get("type", "")) if isinstance(act, dict) else ""
                        act_conf = float(act.get("confidence", 0.0)) if isinstance(act, dict) else 0.0
                        overlay_lines.append(f"suggest: {act_type} ({act_conf:.2f}) {act_desc[:60]}")
                    except Exception:
                        pass

        fps = self._fps_counter()
        overlay_lines.append(f"FPS {fps:.2f}")
        rect = window_rect or self.window_rect
        if rect:
            overlay_lines.append(f"Window {rect[2]}x{rect[3]}")

        for idx, line in enumerate(overlay_lines):
            cv2.putText(display, line, (10, 18 + idx * 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

        now = time.time()
        if self.auto_hide and not force_show and (now - self._last_debug_draw) < 0.5:
            return

        cv2.imshow(VIEWER_NAME, display)
        self._last_debug_draw = now
        key = cv2.waitKey(1) & 0xFF
        if key == ord("a"):
            self.auto_hide = not self.auto_hide
            logging.info("Debug viewer auto-hide set to %s", self.auto_hide)

    def viewer_is_open(self) -> bool:
        try:
            state = cv2.getWindowProperty(VIEWER_NAME, cv2.WND_PROP_VISIBLE)
            return state >= 1
        except Exception:
            return False

    def screen_recording_ok(self) -> bool:
        """Probe screen recording permission by attempting a tiny grab."""
        try:
            _ = self.capture_raw()
            return True
        except Exception as exc:
            try:
                monitor = self.sct.monitors[1]
                tiny = {"left": monitor["left"], "top": monitor["top"], "width": 2, "height": 2}
                _ = self.sct.grab(tiny)
                return True
            except Exception:
                logging.warning("Screen recording probe failed: %s", exc)
                return False
