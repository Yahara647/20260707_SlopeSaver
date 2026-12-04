from pymodbus.client import ModbusTcpClient
from domain.interfaces.i_led_driver import ILedDriver
from infrastructure.dio.dio_state import DioState
from logger.logger import logger
import threading


class DioLedDriver(ILedDriver):
    """LED出力を操作し、読み戻した状態に合わせて元電源出力を更新する。"""

    def __init__(self, state: DioState):
        self.state: DioState = state
        self.client: ModbusTcpClient | None = None

        # 排他制御
        self._lock = threading.Lock()

    def initialize(self) -> bool:
        try:
            self.client = ModbusTcpClient(
                self.state.host,
                timeout=self.state.timeout
            )

            if not self.client.connect():
                logger.error("DioLedDriver: Modbus 接続に失敗しました")
                return False

            logger.info("DioLedDriver: Modbus 接続成功")

            if not self.set_led_states(dict.fromkeys(range(self.state.output_num), False)):
                return False

            logger.info("DioLedDriver: 全 LED を OFF に初期化しました")
            return True

        except Exception as e:
            logger.error(f"DioLedDriver: 初期化中に例外発生: {e}")
            return False

    def set_led(self, led_id: int, state: bool) -> bool:
        return self.set_led_states({led_id: state})

    def set_led_states(self, states: dict[int, bool]) -> bool:
        if self.client is None:
            logger.error("DioLedDriver: 初期化されていません")
            return False

        if not states or any(not 0 <= led_id < self.state.output_num for led_id in states):
            logger.error(f"DioLedDriver: LED 出力指定が空または範囲外です: {states}")
            return False

        # LED書き込みから状態確認・元電源更新までを一つの操作として排他する。
        with self._lock:
            success = True
            try:
                if len(states) == self.state.output_num:
                    values = [bool(states[i]) for i in range(self.state.output_num)]
                    rr = self.client.write_coils(0, values)
                    if rr is None or rr.isError():
                        logger.error("DioLedDriver: LED 出力の一括書き込みに失敗")
                        success = False
                    else:
                        logger.info(f"DioLedDriver: LED 0～{self.state.output_num - 1} を一括更新")
                else:
                    for led_id, state in states.items():
                        rr = self.client.write_coil(led_id, bool(state))
                        if rr is None or rr.isError():
                            logger.error(f"DioLedDriver: write_coil({led_id}, {state}) に失敗")
                            success = False
                            break
                        logger.info(f"DioLedDriver: LED {led_id} → {state}")
            except Exception as e:
                logger.error(f"DioLedDriver: LED 書き込み中に例外発生: {e}")
                success = False

            power_updated = self._update_led_power()
            return success and power_updated

    def _update_led_power(self) -> bool:
        """LEDのコイル状態を確認する。実際の発光状態を検出するものではない。"""
        assert self.client is not None
        try:
            response = self.client.read_coils(0, count=self.state.output_num)
            if response is None or response.isError():
                logger.error("DioLedDriver: LED 出力状態の読み戻しに失敗")
                return False
            if len(response.bits) < self.state.output_num:
                logger.error("DioLedDriver: LED 出力状態の応答が不足しています")
                return False

            power_on = any(response.bits[:self.state.output_num])
            result = self.client.write_coil(self.state.led_power_output, power_on)
            if result is None or result.isError():
                logger.error("DioLedDriver: LED 元電源出力の更新に失敗")
                return False
            logger.info(f"DioLedDriver: LED 元電源 {self.state.led_power_output} → {power_on}")
            return True
        except Exception as e:
            logger.error(f"DioLedDriver: LED 元電源更新中に例外発生: {e}")
            return False

    def get_led_count(self) -> int:
        return self.state.output_num

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
