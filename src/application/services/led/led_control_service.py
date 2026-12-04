from domain.interfaces.i_led_driver import ILedDriver
from logging import Logger


class LedControlService:

    def __init__(self, led_driver: ILedDriver, logger: Logger):
        self.led_driver = led_driver
        self.logger = logger

    def turn_only(self, led_id: int) -> bool:
        """指定した LED だけを点灯させる"""
        self.logger.info(f"LedControlService: LED {led_id} のみ点灯開始")

        if not 0 <= led_id < self.led_driver.get_led_count():
            self.logger.error(f"LedControlService: LED {led_id} は範囲外です")
            return False

        states = dict.fromkeys(range(self.led_driver.get_led_count()), False)
        states[led_id] = True
        result = self.led_driver.set_led_states(states)

        if result:
            self.logger.info(f"LedControlService: LED {led_id} のみ点灯成功")
        else:
            self.logger.error(f"LedControlService: LED {led_id} の点灯に失敗")

        return result

    def turn_on_all(self) -> bool:
        """すべての LED を点灯"""
        self.logger.info("LedControlService: 全 LED 点灯開始")

        if not self.led_driver.set_led_states(
            dict.fromkeys(range(self.led_driver.get_led_count()), True)
        ):
            self.logger.error("LedControlService: 全 LED 点灯または元電源更新に失敗")
            return False

        self.logger.info("LedControlService: 全 LED 点灯成功")
        
        return True

    def turn_off_only(self, led_id: int) -> bool:
        """指定した LED だけを消灯させる（他は点灯したままにする）"""
        self.logger.info(f"LedControlService: LED {led_id} のみ消灯開始")
        
        result = self.led_driver.set_led(led_id, False)
        
        if result:
            self.logger.info(f"LedControlService: LED {led_id} のみ消灯成功")
        else:
            self.logger.error(f"LedControlService: LED {led_id} の消灯に失敗")
        
        return result

    def turn_off_all(self) -> bool:
        """すべての LED を消灯"""
        self.logger.info("LedControlService: 全 LED 消灯開始")

        if not self.led_driver.set_led_states(
            dict.fromkeys(range(self.led_driver.get_led_count()), False)
        ):
            self.logger.error("LedControlService: 全 LED 消灯または元電源更新に失敗")
            return False

        self.logger.info("LedControlService: 全 LED 消灯成功")
        return True
