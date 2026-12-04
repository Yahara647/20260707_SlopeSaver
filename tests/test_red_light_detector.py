import unittest
from datetime import datetime

import numpy as np

from domain.entities.rgb8_frame import Rgb8Frame
from domain.services.red_light_detector import RedLightDetector


class RedLightDetectorTests(unittest.TestCase):
    def setUp(self):
        self.detector = RedLightDetector()

    def test_connected_curved_spots_are_detected_separately(self):
        y_grid, x_grid = np.mgrid[:60, :90]
        centers = [(40, 12), (43, 22), (45, 32), (43, 42)]
        image = np.zeros((60, 90), dtype=np.float64)
        for x, y in centers:
            image += 120 * np.exp(-((x_grid - x) ** 2 / 8 + (y_grid - y) ** 2 / 18))
        image = np.clip(image, 0, 255).astype(np.uint8)
        result = self.detector.execute(Rgb8Frame(image, datetime.now()))
        np.testing.assert_array_equal(result.coords_in_frame, centers)

    def test_single_flat_spot_uses_center(self):
        image = np.zeros((40, 80), dtype=np.uint8)
        image[20:25, 38:43] = 100
        result = self.detector.execute(Rgb8Frame(image, datetime.now()))
        np.testing.assert_array_equal(result.coords_in_frame, [[40, 22]])

    def test_dark_image_has_no_points(self):
        image = np.zeros((30, 20), dtype=np.uint8)
        result = self.detector.execute(Rgb8Frame(image, datetime.now()))
        self.assertEqual(result.coords_in_frame.shape, (0, 2))


if __name__ == "__main__":
    unittest.main()
