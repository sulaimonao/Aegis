import argparse
import json
import logging
import os
import subprocess
import time
from typing import List

import cv2

from agent import AegisAgent
from config import DRY_RUN_DEFAULT, LOG_PATHS, scale_coords, validate_config
from health import snapshot_health
from replay.trace_loader import load_trace
from replay.timeline import build_timeline
from replay.visualizer import dump_json, print_timeline
from watchdog import run_with_watchdog
from vision import Eye, VIEWER_NAME
from window_manager import focus_window, get_pid, resolve_window_with_fallbacks

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def _process_running(candidates: List[str]) -> bool:
    for name in candidates:
        try:
            result = subprocess.run(["pgrep", "-f", name], capture_output=True, text=True)
            if result.returncode == 0:
                return True
        except FileNotFoundError:
            try:
                ps_out = subprocess.check_output(["ps", "aux"], text=True)
                if name.lower() in ps_out.lower():
                    return True
            except Exception:
                continue
        except Exception:
            continue
    return False


def _frontmost_app() -> str:
    try:
        result = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        return ""
    return ""


def _ensure_steam_running() -> None:
    if _process_running(["Steam"]):
        return
    try:
        subprocess.Popen(["open", "-a", "Steam"])
        logging.info("Launching Steam...")
    except Exception as exc:
        logging.warning("Unable to launch Steam automatically: %s", exc)


def focus_known_window() -> None:
    info = resolve_window_with_fallbacks()
    if not info:
        return
    pid = get_pid(info)
    if pid:
        focus_window(pid)


def warn_environment(eye: Eye) -> None:
    if not _process_running(["Steam"]):
        logging.info("Steam is not running; attempting auto-launch.")
        _ensure_steam_running()

    if not eye.screen_recording_ok():
        logging.warning("Screen Recording permission appears missing. Grant it in Privacy & Security.")


def run_test_vision() -> None:
    os.makedirs("logs", exist_ok=True)
    eye = Eye()
    warn_environment(eye)

    ai_data, frame, raw_content, window_rect = eye.analyze(state_hint="desktop", force_model=True)
    target = ai_data.get("coords") or [0.5, 0.5]
    nx, ny = 0.5, 0.5
    try:
        nx, ny = float(target[0]), float(target[1])
    except Exception:
        pass
    abs_x, abs_y = scale_coords(nx, ny, (0.0, 0.0, 1.0, 1.0), window_rect)
    local_target = (int(nx * frame.shape[1]), int(ny * frame.shape[0]))
    eye.highlight_target(abs_x, abs_y)

    print(json.dumps(ai_data, indent=2))
    log_entry = {"time": time.time(), "data": ai_data, "raw": raw_content, "window": window_rect}
    from log_utils import append_jsonl

    append_jsonl(LOG_PATHS.get("vision", os.path.join("logs", "vision_test.jsonl")), log_entry)

    eye.debug_view(frame, ai_data=ai_data, window_rect=window_rect, target=local_target)
    print("Vision test complete. Close the debug window or press ESC to exit.")
    while True:
        if not eye.viewer_is_open():
            break
        if cv2.waitKey(10) & 0xFF == 27:
            break
    cv2.destroyWindow(VIEWER_NAME)
    cv2.destroyAllWindows()


def run_replay(summary_only: bool = False, json_path: str | None = None) -> None:
    trace = load_trace(LOG_PATHS)
    timeline = build_timeline(trace)
    if json_path:
        dump_json(timeline, json_path)
    if summary_only or not json_path:
        print_timeline(timeline)


def run_health_report(dry_run: bool) -> None:
    report = snapshot_health(LOG_PATHS, dry_run=dry_run)
    print(json.dumps(report, indent=2))


def run_agent(dry_run: bool, dump_state: bool) -> None:
    agent = AegisAgent(dry_run=dry_run, dump_state=dump_state)
    warn_environment(agent.eye)
    focus_known_window()
    agent.run()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Project Aegis - Autonomous Bloons TD 6 Player")
    parser.add_argument("--run", action="store_true", help="Run the autonomous agent (dry-run by default).")
    parser.add_argument("--live", action="store_true", help="Allow execution (override dry-run).")
    parser.add_argument("--dry-run", action="store_true", help="Force no-click mode.")
    parser.add_argument("--dump-state", action="store_true", help="Print FSM state each loop.")
    parser.add_argument("--test-vision", action="store_true", help="Run a single vision cycle for testing.")
    parser.add_argument("--replay", action="store_true", help="Render replay timeline from logs.")
    parser.add_argument("--replay-summary", action="store_true", help="Render replay summary timeline.")
    parser.add_argument("--replay-json", type=str, help="Write replay timeline JSON to path.")
    parser.add_argument("--health", action="store_true", help="Print health snapshot and exit.")
    parser.add_argument("--watchdog", action="store_true", default=True, help="Enable watchdog for graceful aborts (default on).")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    for warning in validate_config():
        logging.warning("Config warning: %s", warning)

    if args.health:
        run_health_report(dry_run=DRY_RUN_DEFAULT)
    elif args.replay or args.replay_summary or args.replay_json:
        run_replay(summary_only=bool(args.replay_summary or args.replay), json_path=args.replay_json)
    elif args.test_vision:
        run_test_vision()
    elif args.run:
        selected_dry_run = DRY_RUN_DEFAULT
        if args.dry_run:
            selected_dry_run = True
        elif args.live:
            selected_dry_run = False
        runner = lambda: run_agent(dry_run=selected_dry_run, dump_state=bool(args.dump_state))
        if args.watchdog:
            run_with_watchdog(runner)
        else:
            runner()
    else:
        print("Usage:")
        print("  python main.py --test-vision")
        print("  python main.py --run [--live|--dry-run] [--dump-state]")
        print("  python main.py --replay [--replay-json path]")
