"""Host health for the heartbeat: CPU temperature, throttling, clock offset (CLAUDE.md §11)."""

from __future__ import annotations

import subprocess
from pathlib import Path


def _run(*cmd: str) -> str | None:
    try:
        out = subprocess.run(list(cmd), capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def cpu_temp_c() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000.0
    except (OSError, ValueError):
        return None


def throttled() -> str | None:
    """`vcgencmd get_throttled` -> '0x0' means no power/thermal problems."""
    out = _run("vcgencmd", "get_throttled")
    return out.split("=", 1)[1] if out and "=" in out else None


def parse_chrony_offset_ms(csv: str) -> float | None:
    """`chronyc -c tracking` -> absolute system-time offset in ms (field 5, seconds)."""
    fields = csv.strip().split(",")
    if len(fields) < 5:
        return None
    try:
        return abs(float(fields[4])) * 1000.0
    except ValueError:
        return None


def clock_offset_ms() -> float | None:
    out = _run("chronyc", "-c", "tracking")
    return parse_chrony_offset_ms(out) if out else None
