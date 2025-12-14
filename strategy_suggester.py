import json
import logging
from pathlib import Path
from typing import Any, Dict, List

try:
    import ollama  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    ollama = None

from config import STRATEGY_MODEL
from state_machine import GameState

_PROMPT_CACHE: str = ""
_ALLOWED_TYPES = {"place_tower", "upgrade", "wait", "pass"}


def _load_prompt_template() -> str:
    global _PROMPT_CACHE
    if _PROMPT_CACHE:
        return _PROMPT_CACHE
    path = Path(__file__).parent / "prompts" / "strategy_prompt.txt"
    try:
        _PROMPT_CACHE = path.read_text(encoding="utf-8")
    except Exception:
        _PROMPT_CACHE = (
            "You are an advisory analyst. Respond with strategy JSON only. Use the provided context.\nContext:\n{context}"
        )
    return _PROMPT_CACHE


def _prune_intent(intent: Any) -> Any:
    if not isinstance(intent, dict):
        return intent
    pruned: Dict[str, Any] = {}
    for key in ("state", "action", "money", "round", "tower", "notes"):
        if key in intent:
            pruned[key] = intent.get(key)
    if "ui" in intent and isinstance(intent.get("ui"), list):
        ui_items = []
        for item in intent.get("ui", []):
            if not isinstance(item, dict):
                continue
            ui_items.append({k: item.get(k) for k in ("label", "confidence") if k in item})
        pruned["ui"] = ui_items
    return pruned


def _build_prompt(state: Any, vision_intent: Any) -> str:
    template = _load_prompt_template()
    state_val = state.value if isinstance(state, GameState) else str(state)
    context = {"state": state_val, "vision_intent": _prune_intent(vision_intent)}
    context_blob = json.dumps(context, indent=2, sort_keys=True)
    return template.format(context=context_blob)


def _call_model(prompt: str) -> str:
    if ollama is None:
        raise RuntimeError("Ollama unavailable")
    response = ollama.chat(
        model=STRATEGY_MODEL,
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": 0.2, "top_p": 0.1},
    )
    if isinstance(response, dict):
        message = response.get("message") or {}
        content = message.get("content") if isinstance(message, dict) else response.get("content")
        if content:
            return str(content)
    raise RuntimeError("Empty strategy model response")


def _clamp_confidence(value: Any) -> float:
    try:
        val = float(value)
    except Exception:
        return 0.0
    if val != val or val in (float("inf"), float("-inf")):
        return 0.0
    return max(0.0, min(1.0, val))


def _coerce_actions(actions: Any) -> List[Dict[str, Any]]:
    coerced: List[Dict[str, Any]] = []
    if isinstance(actions, list):
        for action in actions:
            if not isinstance(action, dict):
                continue
            action_type = str(action.get("type", "wait")).lower()
            if action_type not in _ALLOWED_TYPES:
                action_type = "pass"
            desc = str(action.get("description") or "").strip()
            if not desc:
                desc = "Hold position and observe."
            confidence = _clamp_confidence(action.get("confidence", 0.0))
            coerced.append({"type": action_type, "description": desc, "confidence": confidence})
    if not coerced:
        coerced.append({"type": "wait", "description": "Hold position and gather info.", "confidence": 0.3})
    return coerced


def _coerce_suggestion(raw: Dict[str, Any], state_val: str) -> Dict[str, Any]:
    summary = str(raw.get("summary") or "Maintain current plan and observe.").strip()
    notes = str(raw.get("notes") or "").strip()
    actions = _coerce_actions(raw.get("suggested_actions"))
    suggestion = {"state": state_val, "summary": summary, "suggested_actions": actions, "notes": notes}
    return suggestion


def suggest(state: Any, vision_intent: Any) -> Dict[str, Any]:
    state_val = state.value if isinstance(state, GameState) else str(state)
    prompt = _build_prompt(state, vision_intent)
    parsed: Dict[str, Any] = {}
    try:
        response_text = _call_model(prompt)
        parsed = json.loads(response_text)
    except Exception as exc:
        logging.warning("Strategy suggestion fallback due to error: %s", exc)
    return _coerce_suggestion(parsed, state_val)
