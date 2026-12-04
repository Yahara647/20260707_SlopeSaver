import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np

from application.services.led.led_control_service import LedControlService
from domain.services.led_position_detection_service import LedPositionDetectionService
from domain.value_objects.computed_values.red_bright_points_in_frame import RedBrightPointsInFrame
from infrastructure.dio.dio_led_driver import DioLedDriver
from infrastructure.dio.dio_state import DioState


class LedPowerControlTests(unittest.TestCase):
    def setUp(self):
        logger_patch = patch("infrastructure.dio.dio_led_driver.logger")
        logger_patch.start()
        self.addCleanup(logger_patch.stop)
        self.driver = DioLedDriver(DioState())
        self.client = Mock()
        self.driver.client = self.client
        self.bits = [False] * 64
        self.bits[48] = True
        self.client.write_coil.side_effect = self.write_coil
        self.client.write_coils.side_effect = self.write_coils
        self.client.read_coils.side_effect = self.read_coils
        self.control = LedControlService(self.driver, Mock())

    def write_coil(self, address, state):
        self.bits[address] = state
        return Mock(isError=Mock(return_value=False))

    def read_coils(self, address, *, count):
        return Mock(bits=self.bits[:count], isError=Mock(return_value=False))

    def write_coils(self, address, states):
        self.bits[address:address + len(states)] = states
        return Mock(isError=Mock(return_value=False))

    def test_individual_on_and_last_off_control_power(self):
        self.assertTrue(self.driver.set_led(47, True))
        self.assertTrue(self.bits[63])
        self.assertTrue(self.control.turn_off_only(47))
        self.assertFalse(self.bits[63])
        self.assertTrue(self.bits[48])
        self.client.read_coils.assert_called_with(0, count=48)

    def test_other_led_keeps_power_on(self):
        self.bits[0] = self.bits[47] = True
        self.assertTrue(self.control.turn_off_only(47))
        self.assertTrue(self.bits[0])
        self.assertTrue(self.bits[63])

    def test_batch_operations_update_power_once_after_readback(self):
        operations = (
            (self.control.turn_on_all, [True] * 48),
            (lambda: self.control.turn_only(47), [False] * 47 + [True]),
            (self.control.turn_off_all, [False] * 48),
        )
        for operation, expected in operations:
            with self.subTest(expected=expected):
                self.client.reset_mock()
                self.assertTrue(operation())
                self.assertEqual(self.bits[:48], expected)
                self.assertEqual(self.bits[63], any(expected))
                self.client.write_coils.assert_called_once_with(0, expected)
                self.assertEqual(self.client.write_coil.call_count, 1)
                self.assertEqual(self.client.mock_calls, [
                    call.write_coils(0, expected),
                    call.read_coils(0, count=48),
                    call.write_coil(63, any(expected)),
                ])
                self.assertTrue(self.bits[48])

    def test_power_uses_readback_not_requested_state(self):
        self.client.write_coil.side_effect = lambda *args: Mock(
            isError=Mock(return_value=False)
        )
        self.assertTrue(self.driver.set_led(0, True))
        self.client.write_coil.assert_called_with(63, False)

    def test_failed_readback_does_not_guess_power(self):
        responses = (
            None,
            Mock(isError=Mock(return_value=True)),
            Mock(bits=[False] * 47, isError=Mock(return_value=False)),
        )
        for response in responses:
            with self.subTest(response=response):
                self.client.reset_mock()
                self.client.read_coils.side_effect = None
                self.client.read_coils.return_value = response
                self.assertFalse(self.driver.set_led(0, True))
                self.client.write_coil.assert_called_once_with(0, True)

    def test_partial_failure_still_synchronizes_power(self):
        self.bits[0] = True
        self.client.write_coils.side_effect = None
        self.client.write_coils.return_value = Mock(isError=Mock(return_value=True))
        self.assertFalse(self.control.turn_off_all())
        self.client.write_coil.assert_called_with(63, True)

    def test_power_write_failure_is_reported(self):
        self.client.write_coil.side_effect = [
            Mock(isError=Mock(return_value=False)),
            Mock(isError=Mock(return_value=True)),
        ]
        self.assertFalse(self.driver.set_led(0, True))

    def test_initialize_turns_off_leds_and_power_only(self):
        self.bits = [True] * 64
        with patch("infrastructure.dio.dio_led_driver.ModbusTcpClient", return_value=self.client):
            self.assertTrue(self.driver.initialize())
        self.assertEqual(self.bits[:48], [False] * 48)
        self.assertEqual(self.bits[48:63], [True] * 15)
        self.assertFalse(self.bits[63])

    def test_extra_io_cannot_be_used_as_led(self):
        self.assertFalse(self.driver.set_led(48, True))
        self.assertFalse(self.control.turn_only(63))
        self.client.write_coil.assert_not_called()
        self.client.write_coils.assert_not_called()


class LedDetectionShutdownTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(
            app_flags=SimpleNamespace(shutdown=False),
            exposure_for_computation=SimpleNamespace(value=20000),
        )
        self.control = Mock()
        self.control.led_driver.state.output_num = 48
        self.camera = Mock()
        self.service = LedPositionDetectionService(
            self.control, self.camera, self.config, Mock()
        )
        sleep_patch = patch("domain.services.led_position_detection_service.time.sleep")
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def test_shutdown_before_search_does_not_turn_on(self):
        self.config.app_flags.shutdown = True
        self.assertEqual(self.service.detect_led_positions(None, None, Mock()), (False, None, None, None))
        self.control.turn_only.assert_not_called()
        self.control.turn_off_all.assert_called_once()
        self.camera.capture_with_exposure.assert_not_called()

    def test_shutdown_during_led_write_stops_before_capture(self):
        def turn_only(led_id):
            self.config.app_flags.shutdown = True
            return True

        self.control.turn_only.side_effect = turn_only
        self.assertEqual(self.service.detect_led_positions(None, None, Mock()), (False, None, None, None))
        self.control.turn_only.assert_called_once_with(0)
        self.control.turn_off_all.assert_called_once()
        self.camera.capture_with_exposure.assert_not_called()

    def test_shutdown_during_capture_does_not_try_next_led(self):
        def capture(exposure):
            self.config.app_flags.shutdown = True
            return None

        self.camera.capture_with_exposure.side_effect = capture
        self.assertEqual(self.service.detect_led_positions(None, None, Mock()), (False, None, None, None))
        self.camera.capture_with_exposure.assert_called_once()
        self.control.turn_only.assert_called_once_with(0)
        self.control.turn_off_all.assert_called_once()
        self.control.turn_on_all.assert_not_called()


class LedDetectionRetryTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(
            app_flags=SimpleNamespace(shutdown=False),
            exposure_for_computation=SimpleNamespace(value=3000),
        )
        self.control = Mock()
        self.control.led_driver.state.output_num = 1
        self.control.turn_only.return_value = True
        self.control.turn_on_all.return_value = True
        self.control.turn_off_all.return_value = True
        self.camera = Mock()
        self.detector = Mock()
        self.logger = Mock()
        self.service = LedPositionDetectionService(
            self.control, self.camera, self.config, self.logger
        )
        sleep_patch = patch("domain.services.led_position_detection_service.time.sleep")
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    @staticmethod
    def points(count):
        return RedBrightPointsInFrame.create(
            np.array([(10, 10 + 10 * i) for i in range(count)], dtype=np.int32).reshape(-1, 2)
        )

    def test_retries_until_three_points_are_detected(self):
        final_frame = object()
        self.camera.capture_with_exposure.side_effect = [object(), object(), final_frame]
        self.detector.detect.side_effect = [self.points(1), self.points(1), self.points(3)]
        with patch("domain.services.led_position_detection_service.time.monotonic", side_effect=[0, 0.1, 0.11]):
            success, points, numbers, frame = self.service.detect_led_positions(None, None, self.detector)
        self.assertTrue(success)
        self.assertIs(frame, final_frame)
        self.assertIs(self.detector.detect.call_args.args[0], frame)
        self.assertEqual(len(points.coords_in_frame), 3)
        self.assertEqual(numbers.led_nums.tolist(), [0, 1, 2])
        self.assertEqual(self.camera.capture_with_exposure.call_count, 3)
        self.assertEqual(self.control.turn_off_all.call_count, 2)

    def test_timeout_uses_last_successfully_captured_image(self):
        final_frame = object()
        self.camera.capture_with_exposure.side_effect = [object(), final_frame, None]
        self.detector.detect.side_effect = [self.points(1), self.points(2)]
        with patch("domain.services.led_position_detection_service.time.monotonic", side_effect=[0, 0.1, 0.11, 0.5]):
            success, points, numbers, frame = self.service.detect_led_positions(None, None, self.detector)
        self.assertTrue(success)
        self.assertIs(frame, final_frame)
        self.assertEqual(len(points.coords_in_frame), 2)
        self.assertEqual(numbers.led_nums.tolist(), [0, 1])
        self.assertTrue(any("0.5秒以内" in str(c) for c in self.logger.warning.call_args_list))

    def test_deadline_after_wait_does_not_start_another_capture(self):
        self.camera.capture_with_exposure.side_effect = [object(), object()]
        self.detector.detect.side_effect = [self.points(1), self.points(1)]
        with patch("domain.services.led_position_detection_service.time.monotonic", side_effect=[0, 0.49, 0.5]):
            success, points, _, _ = self.service.detect_led_positions(None, None, self.detector)
        self.assertTrue(success)
        self.assertEqual(len(points.coords_in_frame), 1)
        self.assertEqual(self.camera.capture_with_exposure.call_count, 2)

    def test_shutdown_during_retry_turns_off_leds(self):
        def capture(exposure):
            if self.camera.capture_with_exposure.call_count == 2:
                self.config.app_flags.shutdown = True
            return object()

        self.camera.capture_with_exposure.side_effect = capture
        self.detector.detect.return_value = self.points(1)
        with patch("domain.services.led_position_detection_service.time.monotonic", return_value=0):
            self.assertEqual(self.service.detect_led_positions(None, None, self.detector), (False, None, None, None))
        self.assertEqual(self.control.turn_off_all.call_count, 2)
        self.assertEqual(self.camera.capture_with_exposure.call_count, 2)


if __name__ == "__main__":
    unittest.main()
