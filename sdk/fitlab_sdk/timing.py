"""Frame timing helpers (CLAUDE.md §0, §11).

Never assume nominal fps: always derive time from the real per-frame pts.
All times are integer nanoseconds (``ts_ns``).
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass

import numpy as np


def clock_offset_ns(monotonic_ns: int | None = None, realtime_ns: int | None = None) -> int:
    """Offset to add to a CLOCK_MONOTONIC timestamp (SensorTimestamp) to get UTC ns.

    Call it once at the start of every clip and store the result.
    """
    m = time.monotonic_ns() if monotonic_ns is None else monotonic_ns
    r = time.time_ns() if realtime_ns is None else realtime_ns
    return r - m


def monotonic_to_utc_ns(sensor_ts_ns: int, offset_ns: int) -> int:
    return sensor_ts_ns + offset_ns


@dataclass(frozen=True)
class GapReport:
    frames: int
    median_dt_ns: int
    real_fps: float
    missing_frames: int
    dropped_pct: float
    max_gap_ns: int
    gap_indices: tuple[int, ...]  # index i means a gap between frame i and i+1
    gap_sizes: tuple[int, ...]  # missing frames in each gap


def analyse_pts(pts_ns: np.ndarray | list[int], tol: float = 1.5) -> GapReport:
    """Detect dropped frames from real timestamps."""
    t = np.asarray(pts_ns, dtype=np.int64)
    if t.size < 3:
        raise ValueError("need at least 3 timestamps")
    dt = np.diff(t)
    if np.any(dt <= 0):
        raise ValueError("timestamps must be strictly increasing")
    med = int(statistics.median(dt.tolist()))
    idx = np.flatnonzero(dt > tol * med)
    sizes = np.rint(dt[idx] / med).astype(int) - 1
    missing = int(sizes.sum())
    expected = t.size + missing
    return GapReport(
        frames=int(t.size),
        median_dt_ns=med,
        real_fps=1e9 / med,
        missing_frames=missing,
        dropped_pct=100.0 * missing / expected,
        max_gap_ns=int(dt.max()),
        gap_indices=tuple(int(i) for i in idx),
        gap_sizes=tuple(int(s) for s in sizes),
    )
