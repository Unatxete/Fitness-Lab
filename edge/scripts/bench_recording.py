#!/usr/bin/env python3
"""Recording benchmark for the Raspberry Pi 5 (CLAUDE.md §3.2).

Compares, at 1280x720 @ 120 fps:
  A  libav H.264 (software, ultrafast)
  B  MJPEG (software)
  C  raw Y plane in RAM (/dev/shm), short takes only

Reports dropped frames (from SensorTimestamp), CPU, temperature and throttling.
Acceptance: 0 % dropped frames over 60 s with stable temperature.

Run on the Pi:  python3 bench_recording.py --option A --seconds 60
                python3 bench_recording.py --all --out bench.json
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import statistics
import subprocess
import threading
import time
from itertools import pairwise
from pathlib import Path

W, H, FPS = 1280, 720, 120
BUF_DIR = Path("/dev/shm/fitlab_bench")
RAW_MAX_S = 10  # 4 GB Pi: raw Y plane is ~110 MB/s


def vcgencmd(*args: str) -> str:
    try:
        return subprocess.run(["vcgencmd", *args], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        return "n/a"


def cpu_times() -> tuple[float, float]:
    with open("/proc/stat") as f:
        v = [float(x) for x in f.readline().split()[1:]]
    return sum(v) - v[3] - v[4], sum(v)  # busy, total


class Monitor(threading.Thread):
    """Samples CPU % and temperature once per second."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.cpu: list[float] = []
        self.temp: list[float] = []

    def run(self) -> None:
        b0, t0 = cpu_times()
        while not self.stop.wait(1.0):
            b1, t1 = cpu_times()
            self.cpu.append(100 * (b1 - b0) / max(t1 - t0, 1))
            b0, t0 = b1, t1
            txt = vcgencmd("measure_temp")  # temp=51.0'C
            with contextlib.suppress(IndexError, ValueError):
                self.temp.append(float(txt.split("=")[1].split("'")[0]))


def analyse(ts_ns: list[int], seconds: float) -> dict:
    if len(ts_ns) < 3:
        return {"frames": len(ts_ns), "error": "too few frames"}
    d = [(b - a) / 1e6 for a, b in pairwise(ts_ns)]  # ms
    med = statistics.median(d)
    gaps = [x for x in d if x > 1.5 * med]
    # Frames missing = sum of (round(gap/median) - 1) over gaps
    missing = sum(round(x / med) - 1 for x in gaps)
    expected = len(ts_ns) + missing
    return {
        "frames": len(ts_ns),
        "real_fps": round(1000 / med, 2),
        "expected_frames": expected,
        "missing_frames": missing,
        "dropped_pct": round(100 * missing / expected, 3),
        "max_gap_ms": round(max(d), 2),
        "elapsed_s": seconds,
    }


def run_option(opt: str, seconds: int) -> dict:
    from picamera2 import Picamera2
    from picamera2.encoders import LibavH264Encoder, MJPEGEncoder
    from picamera2.outputs import FileOutput

    if opt == "C" and seconds > RAW_MAX_S:
        print(f"[C] limiting to {RAW_MAX_S} s (RAM budget)")
        seconds = RAW_MAX_S

    shutil.rmtree(BUF_DIR, ignore_errors=True)
    BUF_DIR.mkdir(parents=True)

    cam = Picamera2()
    frame_us = int(1e6 / FPS)
    # Same as the agent: YUV420 main stream and the 1536x864 sensor mode pinned. RGB888 without a
    # pinned mode stalls the ISP at 120 fps ("Camera frontend has timed out").
    cfg = cam.create_video_configuration(
        main={"size": (W, H), "format": "YUV420"},
        sensor={"output_size": (1536, 864), "bit_depth": 10},
        controls={
            "FrameDurationLimits": (frame_us, frame_us),
            "ExposureTime": 1500,
            "AnalogueGain": 4.0,
            "NoiseReductionMode": 0,  # off
        },
        buffer_count=12,
    )
    cam.configure(cfg)

    ts_ns: list[int] = []
    cam.pre_callback = None

    def on_request(request) -> None:  # runs for every completed request
        ts_ns.append(request.get_metadata()["SensorTimestamp"])

    cam.post_callback = on_request

    mon = Monitor()
    out = BUF_DIR / f"take_{opt}"
    encoder = None
    enc_out = None
    if opt == "A":
        encoder = LibavH264Encoder(bitrate=12_000_000, repeat=True)
        out = out.with_suffix(".h264")
        enc_out = FileOutput(str(out))
    elif opt == "B":
        encoder = MJPEGEncoder(bitrate=40_000_000)
        out = out.with_suffix(".mjpeg")
        enc_out = FileOutput(str(out))

    throttled_before = vcgencmd("get_throttled")
    mon.start()
    t0 = time.monotonic()
    if encoder is not None:
        cam.start_recording(encoder, enc_out)
        time.sleep(seconds)
        cam.stop_recording()
    else:  # raw Y plane: copy luminance of each frame to a file in RAM
        cam.start()
        with open(out.with_suffix(".y"), "wb") as f:
            end = t0 + seconds
            while time.monotonic() < end:
                arr = cam.capture_array("main")
                f.write(arr[:H].tobytes())  # Y plane of the YUV420 buffer
        cam.stop()
        out = out.with_suffix(".y")
    elapsed = round(time.monotonic() - t0, 2)
    mon.stop.set()
    mon.join()
    cam.close()

    size_mb = round(os.path.getsize(out) / 1e6, 1)
    res = analyse(ts_ns, elapsed)
    # Gaps are only measured between frames received: a capture that stalls midway shows 0 gaps.
    # Require the frames to span the measured time (startup tolerance 0.5 s).
    span_s = (ts_ns[-1] - ts_ns[0]) / 1e9 if len(ts_ns) > 1 else 0.0
    covered = span_s >= elapsed - 0.5
    res["span_s"] = round(span_s, 2)
    res.update(
        option=opt,
        file_mb=size_mb,
        cpu_mean_pct=round(statistics.mean(mon.cpu), 1) if mon.cpu else None,
        cpu_max_pct=round(max(mon.cpu), 1) if mon.cpu else None,
        temp_max_c=max(mon.temp) if mon.temp else None,
        throttled_before=throttled_before,
        throttled_after=vcgencmd("get_throttled"),
        passes=(res.get("dropped_pct", 100) == 0 and elapsed >= min(seconds, 60) - 1 and covered),
    )
    shutil.rmtree(BUF_DIR, ignore_errors=True)
    return res


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--option", choices=["A", "B", "C"])
    p.add_argument("--all", action="store_true", help="run A, B and C (C limited to 10 s)")
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--cooldown", type=int, default=60, help="seconds between options")
    p.add_argument("--out", default="bench_recording.json")
    args = p.parse_args()
    if not args.option and not args.all:
        p.error("use --option A|B|C or --all")

    options = ["A", "B", "C"] if args.all else [args.option]
    results = []
    for i, opt in enumerate(options):
        if i:
            print(f"cooling down {args.cooldown} s ...")
            time.sleep(args.cooldown)
        print(f"== option {opt} ({args.seconds} s) ==")
        r = run_option(opt, args.seconds)
        print(json.dumps(r, indent=2))
        results.append(r)

    Path(args.out).write_text(json.dumps(results, indent=2))
    print(f"\nSaved {args.out}")
    print("Send the JSON (and `vcgencmd get_throttled`) back so the ADR can be written.")


if __name__ == "__main__":
    main()
