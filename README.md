# Project Aegis — Autonomous Bloons TD 6 Player (macOS)

Aegis is a local agent that reads Bloons TD 6 frames with Gemma3 Vision via Ollama, visualizes its intent, and drives mouse clicks through PyAutoGUI. Everything runs offline once models are present.

## Setup

See `INSTRUCTIONS.md` for the full one-page Quick Start. The essentials:
1. Steam + Bloons TD 6 must be running (game visible on the primary display).
2. Grant Screen Recording + Accessibility to your terminal/IDE.
3. Run the zero-touch installer:
   ```bash
   ./setup.sh
   ```
4. Activate the virtual environment:
   ```bash
   source venv/bin/activate
   ```

## Running

- Vision test (single capture + overlay + log):
  ```bash
  python main.py --test-vision
  ```
- Full agent loop (runs every 2 seconds, closes when the debug viewer is closed):
  ```bash
  python main.py --run
  ```

## Runtime expectations

- Debug viewer shows live capture, green region boxes (map + money), and a red dot for the next click target.
- Closing the viewer stops the agent. Use CTRL+C or move the mouse to a corner (PyAutoGUI failsafe) to abort.
- RETINA_SCALE defaults to `2.0`; adjust in `config.py` if click drift appears.
