import numpy as np
import pytest
from fitlab_sdk.timing import analyse_pts, clock_offset_ns, monotonic_to_utc_ns

DT = 8_333_333  # ns at 120 fps


def test_clean_stream_has_no_gaps():
    pts = np.arange(1000) * DT
    r = analyse_pts(pts)
    assert r.missing_frames == 0
    assert r.dropped_pct == 0.0
    assert r.real_fps == pytest.approx(120.0, rel=1e-6)


def test_dropped_frames_are_counted_from_real_pts():
    pts = np.arange(1000) * DT
    pts = np.delete(pts, [100, 500, 501])  # 1-frame gap and a 2-frame gap
    r = analyse_pts(pts)
    assert r.missing_frames == 3
    assert r.gap_sizes == (1, 2)
    assert r.dropped_pct == pytest.approx(100 * 3 / 1000)


def test_real_fps_is_not_the_nominal_one():
    pts = np.arange(500) * int(1e9 / 100)
    assert analyse_pts(pts).real_fps == pytest.approx(100.0, rel=1e-6)


def test_non_monotonic_rejected():
    with pytest.raises(ValueError):
        analyse_pts([0, 10, 5, 20])


def test_clock_offset_roundtrip():
    off = clock_offset_ns(monotonic_ns=1_000, realtime_ns=1_700_000_000_000_001_000)
    assert monotonic_to_utc_ns(1_000, off) == 1_700_000_000_000_001_000
