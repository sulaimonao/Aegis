# Aegis Zero-Touch Guide

## Quick Start
- Run setup (installs venv, PyObjC, verifies Ollama models):
  ```bash
  ./setup.sh
  source venv/bin/activate
  ```
- Launch the agent:
  ```bash
  python main.py --run
  ```
- The agent will lock onto the Bloons TD 6 window (or Steam if the game is closed), navigate menus, pick the first map on Easy/Standard, and start the round automatically.

## What the Agent Does
- **Window locking**: captures the active Bloons/Steam window; tracks position if it moves, and pauses safely if invisible.
- **State machine navigation**: desktop → Steam → main menu → map select → difficulty → loading → playing → victory/defeat/popups.
- **Controls**: smooth mouse clicks, scroll, and macOS Quartz keyboard events; auto-starts the first round.
- **Debug viewer**: live window feed with UI boxes, red intent dot, state/action text, FPS, and money hints. Close the viewer to stop the loop.
- **Self-teaching**: any text the model reads is appended to `knowledge/learned_facts.jsonl` and fed back into future prompts.

## Running and Stopping
- Vision sanity check without actions:
  ```bash
  python main.py --test-vision
  ```
- Stop the agent: `CTRL+C` or pyautogui failsafe (throw mouse to a screen corner).

## Requirements
- macOS Privacy & Security: enable Accessibility + Screen Recording for your terminal/IDE.
- Steam installed; the agent will try to foreground Steam if Bloons isn’t visible.
- Keep the game window unobstructed on the primary display for best alignment.

## Troubleshooting
- No capture / black frames: Screen Recording permission missing.
- Click drift: adjust display scaling in macOS or tweak `RETINA_SCALE` in `config.py`.
- Slow model calls: lower `DOWNSCALE_FACTOR` or increase `MODEL_INTERVAL_PLAYING` in `config.py`.
- Popups stuck: ensure the window is frontmost; press Esc once to clear before re-running.
