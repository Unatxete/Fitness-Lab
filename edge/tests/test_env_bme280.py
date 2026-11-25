import struct

import pytest
from agent.drivers.env_bme280 import (
    Bme280,
    Calibration,
    compensate_humidity,
    compensate_pressure,
    compensate_temperature,
    parse_calibration,
)

# Worked example from the Bosch BMP280 datasheet (section 3.11.3).
DS = Calibration(
    T1=27504,
    T2=26435,
    T3=-1000,
    P1=36477,
    P2=-10685,
    P3=3024,
    P4=2855,
    P5=140,
    P6=-7,
    P7=15500,
    P8=-14600,
    P9=6000,
)


def test_temperature_and_pressure_match_the_datasheet_example():
    t, t_fine = compensate_temperature(519888, DS)
    assert t == pytest.approx(25.08, abs=0.01)
    p = compensate_pressure(415148, t_fine, DS)
    assert p == pytest.approx(100653.27, abs=5.0)  # Pa


def test_humidity_is_clamped_and_monotonic():
    c = Calibration(**{**DS.__dict__, "H1": 75, "H2": 363, "H3": 0, "H4": 313, "H5": 50, "H6": 30})
    _, t_fine = compensate_temperature(519888, c)
    values = [compensate_humidity(a, t_fine, c) for a in (20000, 30000, 40000)]
    assert all(0.0 <= v <= 100.0 for v in values)
    assert values == sorted(values)
    assert compensate_humidity(0, t_fine, c) == 0.0  # clamped at the dry end


def _cal_block():
    return struct.pack(
        "<Hhh Hhhhhhhhh",
        DS.T1,
        DS.T2,
        DS.T3,
        DS.P1,
        DS.P2,
        DS.P3,
        DS.P4,
        DS.P5,
        DS.P6,
        DS.P7,
        DS.P8,
        DS.P9,
    )


def test_parse_calibration_roundtrip():
    assert parse_calibration(_cal_block()) == DS


class FakeBus:
    """Emulates the register map of a BMP280/BME280 returning the datasheet raw values."""

    def __init__(self, chip_id):
        self.chip_id, self.writes = chip_id, []

    def read_i2c_block_data(self, addr, reg, n):
        if reg == 0xD0:
            return [self.chip_id]
        if reg == 0x88:
            return list(_cal_block())
        if reg == 0xA1:
            return [75]
        if reg == 0xE1:
            return [0x6B, 0x01, 0x00, 0x13, 0x92, 0x03, 0x1E][:n]
        if reg == 0xF7:
            p, t = 415148, 519888
            d = [p >> 12, (p >> 4) & 0xFF, (p & 0xF) << 4, t >> 12, (t >> 4) & 0xFF, (t & 0xF) << 4]
            return (d + [0x75, 0x30])[:n]  # humidity raw 0x7530 on a BME280
        raise AssertionError(f"unexpected register 0x{reg:02x}")

    def write_byte_data(self, addr, reg, value):
        self.writes.append((reg, value))


def test_bmp280_has_no_humidity_and_reads_datasheet_values():
    s = Bme280(FakeBus(0x58))
    assert not s.has_humidity
    r = s.read()
    assert r["temperature_c"] == pytest.approx(25.08, abs=0.01)
    assert r["pressure_pa"] == pytest.approx(100653.3, abs=5.0)
    assert "humidity_pct" not in r


def test_bme280_reports_humidity_in_range():
    bus = FakeBus(0x60)
    r = Bme280(bus).read()
    assert 0.0 <= r["humidity_pct"] <= 100.0
    assert (0xF2, 0x01) in bus.writes  # humidity oversampling is configured before F4


def test_unknown_chip_is_rejected():
    with pytest.raises(OSError):
        Bme280(FakeBus(0x42))
