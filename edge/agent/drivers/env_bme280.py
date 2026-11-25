"""BME280 / BMP280 environment sensor over I2C (CLAUDE.md §3.1, §11).

Chip id 0x60 = BME280 (temperature, pressure, humidity); 0x58 = BMP280 (no humidity).
Compensation follows the Bosch datasheet (floating-point reference). Temperature and
pressure are checked against the datasheet worked example; humidity is only range
checked until it is compared with a real BME280 (section 15).
"""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass
from typing import Any, Protocol

CHIP_BME280, CHIP_BMP280 = 0x60, 0x58


class I2C(Protocol):
    def read_i2c_block_data(self, addr: int, reg: int, n: int) -> list[int]: ...
    def write_byte_data(self, addr: int, reg: int, value: int) -> None: ...


@dataclass(frozen=True)
class Calibration:
    T1: int
    T2: int
    T3: int
    P1: int
    P2: int
    P3: int
    P4: int
    P5: int
    P6: int
    P7: int
    P8: int
    P9: int
    H1: int = 0
    H2: int = 0
    H3: int = 0
    H4: int = 0
    H5: int = 0
    H6: int = 0


def compensate_temperature(adc_t: int, c: Calibration) -> tuple[float, float]:
    """Return (temperature in °C, t_fine)."""
    v1 = (adc_t / 16384.0 - c.T1 / 1024.0) * c.T2
    v2 = (adc_t / 131072.0 - c.T1 / 8192.0) ** 2 * c.T3
    t_fine = v1 + v2
    return t_fine / 5120.0, t_fine


def compensate_pressure(adc_p: int, t_fine: float, c: Calibration) -> float | None:
    """Pressure in Pa, or None if the calibration makes it undefined."""
    v1 = t_fine / 2.0 - 64000.0
    v2 = v1 * v1 * c.P6 / 32768.0
    v2 = v2 + v1 * c.P5 * 2.0
    v2 = v2 / 4.0 + c.P4 * 65536.0
    v1 = (c.P3 * v1 * v1 / 524288.0 + c.P2 * v1) / 524288.0
    v1 = (1.0 + v1 / 32768.0) * c.P1
    if v1 == 0:
        return None
    p = (1048576.0 - adc_p - v2 / 4096.0) * 6250.0 / v1
    v1 = c.P9 * p * p / 2147483648.0
    v2 = p * c.P8 / 32768.0
    return p + (v1 + v2 + c.P7) / 16.0


def compensate_humidity(adc_h: int, t_fine: float, c: Calibration) -> float:
    """Relative humidity in %, clamped to 0..100."""
    v = t_fine - 76800.0
    v = (adc_h - (c.H4 * 64.0 + c.H5 / 16384.0 * v)) * (
        c.H2 / 65536.0 * (1.0 + c.H6 / 67108864.0 * v * (1.0 + c.H3 / 67108864.0 * v))
    )
    v = v * (1.0 - c.H1 * v / 524288.0)
    return max(0.0, min(100.0, v))


def parse_calibration(block_88: bytes, h1: int | None = None, block_e1: bytes | None = None):
    """Registers 0x88..0x9F (24 bytes), plus 0xA1 and 0xE1..0xE7 on a BME280."""
    t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9 = struct.unpack("<Hhh Hhhhhhhhh", block_88[:24])
    kw: dict[str, int] = {}
    if h1 is not None and block_e1 is not None and len(block_e1) >= 7:
        h2 = struct.unpack("<h", block_e1[0:2])[0]
        h3 = block_e1[2]
        h4 = _s12((block_e1[3] << 4) | (block_e1[4] & 0x0F))
        h5 = _s12((block_e1[5] << 4) | (block_e1[4] >> 4))
        h6 = struct.unpack("<b", block_e1[6:7])[0]
        kw = {"H1": h1, "H2": h2, "H3": h3, "H4": h4, "H5": h5, "H6": h6}
    return Calibration(t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9, **kw)


def _s12(v: int) -> int:
    return v - 4096 if v & 0x800 else v


class Bme280:
    """Forced-mode reader. `bus` is anything with smbus2's read/write methods."""

    def __init__(self, bus: I2C | Any, address: int = 0x76) -> None:
        self.bus, self.addr = bus, address
        self.chip_id = bus.read_i2c_block_data(address, 0xD0, 1)[0]
        if self.chip_id not in (CHIP_BME280, CHIP_BMP280):
            raise OSError(f"unexpected chip id 0x{self.chip_id:02x} at 0x{address:02x}")
        self.has_humidity = self.chip_id == CHIP_BME280
        cal88 = bytes(bus.read_i2c_block_data(address, 0x88, 24))
        if self.has_humidity:
            h1 = bus.read_i2c_block_data(address, 0xA1, 1)[0]
            e1 = bytes(bus.read_i2c_block_data(address, 0xE1, 7))
            self.cal = parse_calibration(cal88, h1, e1)
        else:
            self.cal = parse_calibration(cal88)

    def read(self) -> dict[str, float]:
        if self.has_humidity:
            self.bus.write_byte_data(self.addr, 0xF2, 0x01)  # humidity oversampling x1
        self.bus.write_byte_data(self.addr, 0xF4, 0x25)  # T x1, P x1, forced mode
        time.sleep(0.015)
        n = 8 if self.has_humidity else 6
        d = self.bus.read_i2c_block_data(self.addr, 0xF7, n)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        temp, t_fine = compensate_temperature(adc_t, self.cal)
        out = {"temperature_c": round(temp, 2)}
        press = compensate_pressure(adc_p, t_fine, self.cal)
        if press is not None:
            out["pressure_pa"] = round(press, 1)
        if self.has_humidity:
            out["humidity_pct"] = round(
                compensate_humidity((d[6] << 8) | d[7], t_fine, self.cal), 2
            )
        return out
