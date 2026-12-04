from dataclasses import dataclass

@dataclass
class DioState:
    """output_numはLED数。追加I/Oのうちled_power_outputだけを元電源として制御する。"""

    host: str = "169.254.136.100"
    timeout: float = 1.0
    output_num: int = 48
    led_power_output: int = 63