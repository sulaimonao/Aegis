import logging
import time
from typing import Iterable, Tuple

import pyautogui

from config import RETINA_SCALE, scale_coords
from input_keys import hold_key, press_key, release_key, type_text

# Enable failsafe so users can yank the mouse to a corner to abort.
pyautogui.FAILSAFE = True
pyautogui.MINIMUM_DURATION = 0.01


class Hand:
    def __init__(self, move_duration: float = 0.12, highlight_callback=None) -> None:
        self.move_duration = move_duration
        self._screen_size = pyautogui.size()
        self.highlight_callback = highlight_callback

    def _apply_scale(self, x: float, y: float, already_scaled: bool = False) -> tuple[int, int]:
        if already_scaled:
            sx, sy = int(x), int(y)
        else:
            sx, sy = int(x * RETINA_SCALE), int(y * RETINA_SCALE)
        sx = max(0, min(sx, self._screen_size.width - 1))
        sy = max(0, min(sy, self._screen_size.height - 1))
        return sx, sy

    def _smooth_move(self, sx: int, sy: int) -> None:
        """Move in small eased steps to reduce wobble."""
        start_x, start_y = pyautogui.position()
        steps = max(4, int(self.move_duration / 0.01))
        for i in range(1, steps + 1):
            t = i / steps
            eased = t * t * (3 - 2 * t)  # smoothstep
            ix = int(start_x + (sx - start_x) * eased)
            iy = int(start_y + (sy - start_y) * eased)
            pyautogui.moveTo(ix, iy, duration=0)
            time.sleep(self.move_duration / steps)

    def move_to(self, x: float, y: float, already_scaled: bool = False) -> Tuple[int, int]:
        sx, sy = self._apply_scale(x, y, already_scaled)
        self._smooth_move(sx, sy)
        return sx, sy

    def click(self, x: float, y: float, already_scaled: bool = False) -> Tuple[int, int]:
        sx, sy = self.move_to(x, y, already_scaled=already_scaled)
        if self.highlight_callback:
            self.highlight_callback(sx, sy)
        pyautogui.click(sx, sy)
        return sx, sy

    def click_ui(self, coords: Tuple[float, float], window_rect: Tuple[int, int, int, int]) -> Tuple[int, int]:
        """Click using normalized window coords."""
        sx, sy = scale_coords(coords[0], coords[1], (0.0, 0.0, 1.0, 1.0), window_rect)
        return self.click(sx, sy, already_scaled=True)

    def multi_click(self, points: Iterable[Tuple[int, int]], pause: float = 0.04) -> None:
        """Click through a sequence of already-scaled screen points."""
        for px, py in points:
            if self.highlight_callback:
                self.highlight_callback(px, py)
            self._smooth_move(px, py)
            pyautogui.click(px, py)
            time.sleep(pause)

    def scroll_wheel(self, clicks: int) -> None:
        pyautogui.scroll(clicks)

    def press_key(self, key: str) -> None:
        press_key(key)

    def release_key(self, key: str) -> None:
        release_key(key)

    def type(self, text: str) -> None:
        type_text(text)

    def hold_key(self, key: str, hold_seconds: float = 0.25) -> None:
        hold_key(key, hold_seconds)


class Gamepad:
    """
    Optional stub for future gamepad output. Real gamepad events can be wired
    in later (e.g., via hidapi). Methods are no-ops for now.
    """

    def press_button(self, button: str) -> None:  # pragma: no cover - stub
        logging.debug("Gamepad press stub: %s", button)

    def move_stick(self, x: float, y: float) -> None:  # pragma: no cover - stub
        logging.debug("Gamepad stick stub: %s, %s", x, y)
