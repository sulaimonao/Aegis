import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import strategy_suggester
from state_machine import GameState


def test_suggestion_has_no_execution_fields(monkeypatch) -> None:
    fake_response = json.dumps(
        {
            "state": "playing",
            "summary": "Consider reinforcing the front line.",
            "suggested_actions": [
                {
                    "type": "place_tower",
                    "description": "Place a dart monkey near the front choke.",
                    "confidence": 0.82,
                    "coords": [0.5, 0.5],
                    "click": True,
                }
            ],
            "notes": "Focus on early defense.",
        }
    )
    monkeypatch.setattr(strategy_suggester, "_call_model", lambda prompt: fake_response)
    suggestion = strategy_suggester.suggest(GameState.PLAYING, {"money": 350})
    serialized = json.dumps(suggestion)
    assert "coords" not in serialized
    assert "click" not in serialized
    assert suggestion["state"] == GameState.PLAYING.value
    assert suggestion["suggested_actions"][0]["type"] in {"place_tower", "upgrade", "wait", "pass"}


def test_suggestion_schema_defaults(monkeypatch) -> None:
    monkeypatch.setattr(strategy_suggester, "_call_model", lambda prompt: "{}")
    suggestion = strategy_suggester.suggest(GameState.MAIN_MENU, {"state": "main_menu"})
    assert set(suggestion.keys()) == {"state", "summary", "suggested_actions", "notes"}
    assert isinstance(suggestion["summary"], str)
    assert isinstance(suggestion["notes"], str)
    assert isinstance(suggestion["suggested_actions"], list)
    assert suggestion["suggested_actions"]
    assert all("confidence" in act for act in suggestion["suggested_actions"])


def test_prompt_formatting_snapshot(monkeypatch) -> None:
    base_dir = Path(__file__).resolve().parents[1]
    prompt_path = base_dir / "prompts" / "strategy_prompt.txt"
    template = prompt_path.read_text(encoding="utf-8")
    monkeypatch.setattr(strategy_suggester, "_load_prompt_template", lambda: template)
    prompt = strategy_suggester._build_prompt(
        GameState.MAP_SELECT,
        {"state": "playing", "action": "click", "money": 300, "ui": [{"label": "Play"}]},
    )
    expected = (
        "You are an advisory analyst for Bloons TD 6.\n"
        "You never control input devices and you never request clicks or keypresses.\n"
        "Give strategic suggestions only, in natural language.\n"
        "Keep tone advisory, not imperative.\n"
        "\n"
        "Forbidden:\n"
        "- Any coordinates, cursor, clicking, pressing, or imperative execution verbs.\n"
        "- Any request to move or interact with UI.\n"
        "\n"
        "Allowed action types: \"place_tower\", \"upgrade\", \"wait\", \"pass\".\n"
        "Provide 1-3 suggested_actions with descriptions and confidence (0-1).\n"
        "Summary must be 1-2 sentences. Notes must be concise rationale.\n"
        "\n"
        "Context:\n"
        "{\n"
        "  \"state\": \"map_select\",\n"
        "  \"vision_intent\": {\n"
        "    \"action\": \"click\",\n"
        "    \"money\": 300,\n"
        "    \"state\": \"playing\",\n"
        "    \"ui\": [\n"
        "      {\n"
        "        \"label\": \"Play\"\n"
        "      }\n"
        "    ]\n"
        "  }\n"
        "}\n"
        "\n"
        "Respond ONLY with JSON following this schema:\n"
        "{\n"
        "  \"state\": \"<current_state>\",\n"
        "  \"summary\": \"<1-2 sentence suggestion>\",\n"
        "  \"suggested_actions\": [\n"
        "    {\"type\": \"<place_tower|upgrade|wait|pass>\", \"description\": \"<human-readable>\", \"confidence\": 0.0}\n"
        "  ],\n"
        "  \"notes\": \"<concise rationale>\"\n"
        "}\n"
    )
    assert prompt == expected
