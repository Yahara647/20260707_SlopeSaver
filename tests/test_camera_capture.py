import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from application.usecases.high_exposure_capture_usecase import HighExposureCaptureUseCase
from domain.value_objects.config_values.led_reflection_area import LedReflectionArea
from infrastructure.camera.camera_state import CameraState
from infrastructure.camera.pylon_camera_driver import PylonCameraDriver
from presentation.gui.controllers.camera_setting_controller import CameraSettingController


class CameraCaptureTests(unittest.TestCase):
    def setUp(self):
        self.driver = PylonCameraDriver(CameraState(exposure_time=3000))
        self.driver.logger = Mock()
        self.driver.camera = Mock()

    def grab(self, success=True):
        result = Mock()
        result.GrabSucceeded.return_value = success
        result.Array = np.ones((4, 6), dtype=np.uint8)
        return result

    def set_exposure(self, exposure):
        self.driver.state.exposure_time = exposure
        self.driver._exposure_settling_needed = True
        return True

    def test_unchanged_exposure_uses_one_frame_and_copies_before_release(self):
        grab = self.grab()
        grab.Release.side_effect = lambda: grab.Array.fill(0)
        self.driver.camera.RetrieveResult.return_value = grab
        frame = self.driver.capture_with_exposure(3000)
        self.assertIsNotNone(frame)
        np.testing.assert_array_equal(frame.data, np.ones((4, 6), dtype=np.uint8))
        self.driver.camera.RetrieveResult.assert_called_once()
        grab.Release.assert_called_once()

    def test_failed_frames_are_released_and_exposure_is_restored(self):
        grabs = [self.grab(False) for _ in range(4)]
        self.driver.camera.RetrieveResult.side_effect = grabs
        self.driver._set_exposure_value = Mock(side_effect=self.set_exposure)
        self.assertIsNone(self.driver.capture_with_exposure(20000))
        for grab in grabs:
            grab.Release.assert_called_once()
        self.assertEqual(self.driver.state.exposure_time, 3000)
        self.assertTrue(self.driver._exposure_settling_needed)
        self.driver.logger.error.assert_called()

    def test_restored_exposure_settles_once_then_uses_one_frame(self):
        self.driver._set_exposure_value = Mock(side_effect=self.set_exposure)
        self.driver.camera.RetrieveResult.side_effect = [self.grab() for _ in range(9)]
        self.assertIsNotNone(self.driver.capture_with_exposure(20000))
        self.assertEqual(self.driver.camera.RetrieveResult.call_count, 4)
        self.assertIsNotNone(self.driver.capture_with_exposure(3000))
        self.assertEqual(self.driver.camera.RetrieveResult.call_count, 8)
        self.assertIsNotNone(self.driver.capture_with_exposure(3000))
        self.assertEqual(self.driver.camera.RetrieveResult.call_count, 9)

    def test_capture_exception_still_restores_exposure(self):
        self.driver._set_exposure_value = Mock(side_effect=self.set_exposure)
        self.driver.camera.RetrieveResult.side_effect = RuntimeError("capture failed")
        self.assertIsNone(self.driver.capture_with_exposure(20000))
        self.assertEqual(self.driver.state.exposure_time, 3000)
        self.driver.logger.exception.assert_called_once()

    def test_plain_capture_releases_failed_result(self):
        grab = self.grab(False)
        self.driver.camera.RetrieveResult.return_value = grab
        self.assertIsNone(self.driver.capture())
        grab.Release.assert_called_once()

    def test_maximum_roi_is_independent_of_current_offsets(self):
        nodes = {
            "WidthMax": Mock(GetValue=Mock(return_value=2064)),
            "HeightMax": Mock(GetValue=Mock(return_value=1544)),
            "Width": Mock(GetMax=Mock(return_value=1264), GetInc=Mock(return_value=8)),
            "Height": Mock(GetMax=Mock(return_value=844), GetInc=Mock(return_value=2)),
        }
        self.driver._get_node = Mock(side_effect=nodes.get)
        with patch("infrastructure.camera.pylon_camera_driver.genicam.IsReadable", return_value=True):
            self.assertEqual(self.driver.get_max_resolution(), (2064, 1544))
        nodes["Width"].GetMax.assert_not_called()
        nodes["Height"].GetMax.assert_not_called()

    def test_maximum_roi_requires_readable_maximum_nodes(self):
        self.driver._get_node = Mock(return_value=None)
        with self.assertRaisesRegex(RuntimeError, "maximum size nodes"):
            self.driver.get_max_resolution()

    def test_display_capture_waits_after_failure(self):
        camera = Mock()
        camera.capture_with_exposure.return_value = None
        usecase = HighExposureCaptureUseCase(
            camera, Mock(), SimpleNamespace(exposure_for_display=SimpleNamespace(value=3000))
        )
        usecase._logger = Mock()
        with patch(
            "application.usecases.high_exposure_capture_usecase.time.sleep",
            side_effect=lambda _: usecase.stop(),
        ) as sleep:
            usecase.run()
        camera.capture_with_exposure.assert_called_once()
        sleep.assert_called_once_with(0.1)

    def test_initialize_preserves_packet_size_before_grabbing(self):
        factory = Mock()
        factory.EnumerateDevices.return_value = [Mock()]
        camera = Mock()
        value = [9000]
        packet = Mock()
        packet.GetValue.side_effect = lambda: value[0]
        packet.SetValue.side_effect = lambda size: value.__setitem__(0, size)
        load = Mock()
        load.Execute.side_effect = lambda: value.__setitem__(0, 1500)
        nodes = {
            "GevSCPSPacketSize": packet,
            "UserSetSelector": Mock(),
            "UserSetLoad": load,
        }
        self.driver._get_node = Mock(side_effect=nodes.get)
        self.driver._set_exposure_value = Mock(return_value=True)
        self.driver._set_gain_value = Mock(return_value=True)
        camera.StartGrabbing.side_effect = lambda _: self.assertEqual(value[0], 9000)
        with (
            patch("infrastructure.camera.pylon_camera_driver.pylon.TlFactory.GetInstance", return_value=factory),
            patch("infrastructure.camera.pylon_camera_driver.pylon.InstantCamera", return_value=camera),
            patch("infrastructure.camera.pylon_camera_driver.genicam.IsReadable", return_value=True),
            patch("infrastructure.camera.pylon_camera_driver.genicam.IsWritable", return_value=True),
        ):
            self.assertTrue(self.driver.initialize())
        load.Execute.assert_called_once()
        packet.SetValue.assert_called_once_with(9000)


class CameraRoiControllerTests(unittest.TestCase):
    def setUp(self):
        self.original = LedReflectionArea(x=800, y=700, width=1200, height=800)
        self.config = SimpleNamespace(led_reflection_area=self.original)
        self.camera = Mock()
        self.camera.get_max_resolution.return_value = (2064, 1544)
        self.camera.set_roi.return_value = True
        self.controller = CameraSettingController(self.config, self.camera, Mock(), Mock())
        self.logger_patch = patch("presentation.gui.controllers.camera_setting_controller.logger")
        self.logger = self.logger_patch.start()
        self.addCleanup(self.logger_patch.stop)

    def test_full_frame_is_retried_until_dimensions_match_and_roi_is_restored(self):
        old_image = np.zeros((800, 1200), dtype=np.uint8)
        full_image = np.zeros((1544, 2064), dtype=np.uint8)
        self.camera.capture_with_exposure.side_effect = [
            SimpleNamespace(data=old_image), SimpleNamespace(data=full_image)
        ]
        queue = Mock()
        queue.empty.return_value = False
        queue.get.return_value = (400, 200, 1000, 800)
        with (
            patch("presentation.gui.controllers.camera_setting_controller.multiprocessing.Queue", return_value=queue),
            patch("presentation.gui.controllers.camera_setting_controller.Process") as process,
        ):
            self.controller.on_set_roi(3000)
        self.assertEqual(self.camera.set_roi.call_args_list, [
            unittest.mock.call(x=0, y=0, w=2064, h=1544),
            unittest.mock.call(x=800, y=700, w=1200, h=800),
            unittest.mock.call(x=400, y=200, w=1000, h=800),
        ])
        self.assertEqual(self.camera.capture_with_exposure.call_count, 2)
        args = process.call_args.kwargs["args"]
        self.assertIs(args[1], full_image)
        self.assertEqual(args[2:], ((800, 700, 1200, 800), 2064, 1544))
        self.assertEqual(self.config.led_reflection_area, LedReflectionArea(400, 200, 1000, 800))

    def test_failed_full_frame_capture_restores_original_roi(self):
        self.camera.capture_with_exposure.return_value = None
        with patch("presentation.gui.controllers.camera_setting_controller.Process") as process:
            self.controller.on_set_roi()
        self.camera.set_roi.assert_any_call(x=800, y=700, w=1200, h=800)
        self.assertEqual(self.config.led_reflection_area, self.original)
        process.assert_not_called()

    def test_wrong_sized_frames_do_not_open_roi_editor(self):
        self.camera.capture_with_exposure.return_value = SimpleNamespace(
            data=np.zeros((800, 1200), dtype=np.uint8)
        )
        with patch("presentation.gui.controllers.camera_setting_controller.Process") as process:
            self.controller.on_set_roi()
        self.assertEqual(self.camera.capture_with_exposure.call_count, 4)
        self.camera.set_roi.assert_any_call(x=800, y=700, w=1200, h=800)
        process.assert_not_called()
        self.logger.error.assert_called()

    def test_failure_to_set_or_restore_full_frame_does_not_open_editor(self):
        for responses in ([False, True], [True, False]):
            with self.subTest(responses=responses):
                self.camera.reset_mock()
                self.camera.set_roi.side_effect = responses
                self.camera.capture_with_exposure.return_value = SimpleNamespace(
                    data=np.zeros((1544, 2064), dtype=np.uint8)
                )
                with patch("presentation.gui.controllers.camera_setting_controller.Process") as process:
                    self.controller.on_set_roi()
                self.camera.set_roi.assert_any_call(x=800, y=700, w=1200, h=800)
                process.assert_not_called()
                self.assertEqual(self.config.led_reflection_area, self.original)

    def test_failed_new_roi_restores_camera_without_updating_config(self):
        self.camera.capture_with_exposure.return_value = SimpleNamespace(
            data=np.zeros((1544, 2064), dtype=np.uint8)
        )
        self.camera.set_roi.side_effect = [True, True, False, True]
        queue = Mock()
        queue.empty.return_value = False
        queue.get.return_value = (400, 200, 1000, 800)
        with (
            patch("presentation.gui.controllers.camera_setting_controller.multiprocessing.Queue", return_value=queue),
            patch("presentation.gui.controllers.camera_setting_controller.Process"),
        ):
            self.controller.on_set_roi()
        self.assertEqual(self.camera.set_roi.call_count, 4)
        self.camera.set_roi.assert_called_with(x=800, y=700, w=1200, h=800)
        self.assertEqual(self.config.led_reflection_area, self.original)


if __name__ == "__main__":
    unittest.main()
