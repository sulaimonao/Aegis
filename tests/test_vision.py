import json
import unittest
from unittest import mock

import numpy as np

from vision import Eye


class VisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.eye = Eye()
        self.dummy_frame = np.zeros((120, 160, 3), dtype=np.uint8)
        self.window_rect = (0, 0, 160, 120)

    def test_prepare_images_adds_rois_in_play_state(self) -> None:
        images, order = self.eye._prepare_images(self.dummy_frame, "playing")
        self.assertGreaterEqual(len(images), 2)
        self.assertIn("map_center", order)

    def test_analyze_uses_parsed_json(self) -> None:
        fake_payload = {
            "state": "main_menu",
            "action": "click",
            "coords": [0.5, 0.5],
            "ui": [{"label": "Play", "coords": [0.5, 0.5], "confidence": 0.8}],
            "timing": {"capture": 0.01},
        }
        with mock.patch.object(Eye, "capture_raw", return_value=(self.dummy_frame, self.window_rect)):
            with mock.patch.object(Eye, "_call_model", return_value=json.dumps(fake_payload)):
                parsed, frame, raw, rect = self.eye.analyze(force_model=True)
        self.assertEqual(parsed["state"], "main_menu")
        self.assertEqual(parsed["coords"], [0.5, 0.5])
        self.assertEqual(frame.shape, self.dummy_frame.shape)
        self.assertEqual(rect, self.window_rect)
        self.assertIsInstance(raw, str)


if __name__ == "__main__":
    unittest.main()
