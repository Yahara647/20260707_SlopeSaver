import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np
from PIL import Image

from application.usecases.save_picture_usecase import SavePictureUseCase
from domain.entities.rgb8_frame import Rgb8Frame
from presentation.threads.low_exposure_compute_thread import LowExposureComputeThread


class ComputationPictureSavingTests(unittest.TestCase):
    def test_save_frame_preserves_pixels_without_another_capture(self):
        camera = Mock()
        usecase = SavePictureUseCase(camera)
        usecase._logger = Mock()
        image = np.array([[0, 50, 255], [3, 80, 120]], dtype=np.uint8)
        frame = Rgb8Frame(image, datetime.now())

        with tempfile.TemporaryDirectory() as directory:
            path = usecase.save_frame(directory, frame)
            self.assertIsNotNone(path)
            with Image.open(path) as saved:
                np.testing.assert_array_equal(np.array(saved), image)
        camera.capture_with_exposure.assert_not_called()

    def test_thread_saves_frames_used_for_led_and_slit_detection(self):
        flags = SimpleNamespace(shutdown=False, save_mode="image_and_result")
        config = SimpleNamespace(app_flags=flags, led_coordinates=None, exposure_for_slit_light=SimpleNamespace(value=3000))
        usecase = Mock()
        saver = Mock()
        thread = LowExposureComputeThread(usecase, saver, config, Mock())
        thread._logger = Mock()
        led_frame = Rgb8Frame(np.full((4, 4), 50, dtype=np.uint8), datetime.now())
        slit_frame = Rgb8Frame(np.full((4, 4), 100, dtype=np.uint8), datetime.now())
        thread._led_position_detector = Mock()
        thread._led_position_detector.detect_led_positions.return_value = (True, Mock(), Mock(), led_frame)
        thread._led_y_to_z_mapping = {}
        thread._slit_light_detector = Mock()
        thread._slit_light_detector.detect_slit_light.return_value = (False, None, None)
        usecase.compute_low_exposure_service.camera_capture_service.capture_with_exposure.return_value = slit_frame
        thread._last_low_exposure_save_time = float("inf")

        with patch("presentation.threads.low_exposure_compute_thread.time.sleep", side_effect=lambda _: setattr(flags, "shutdown", True)):
            thread.run()

        self.assertIs(thread._slit_light_detector.detect_slit_light.call_args.kwargs["frame"], slit_frame.data)
        self.assertEqual(saver.save_frame.call_args_list, [
            call("output/picture_low_exposure", led_frame),
            call("output/picture_slit_light", slit_frame),
        ])
        saver.execute.assert_not_called()
        usecase.compute_low_exposure_service.camera_capture_service.capture_with_exposure.assert_called_once_with(3000)

    def test_missing_computation_images_are_not_replaced_by_new_captures(self):
        saver = Mock()
        thread = LowExposureComputeThread(Mock(), saver, Mock(), Mock())
        thread._logger = Mock()
        thread._save_computation_frames(None, None, 100)
        saver.save_frame.assert_not_called()
        saver.execute.assert_not_called()
        self.assertEqual(thread._logger.warning.call_count, 2)


if __name__ == "__main__":
    unittest.main()
