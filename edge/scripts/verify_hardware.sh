#!/usr/bin/env bash
# Fitness Lab — hardware checks from CLAUDE.md §15. Run on the Raspberry Pi 5.
# Usage: bash verify_hardware.sh 2>&1 | tee verify_$(date +%F).log
set -u

section() { printf '\n==== %s ====\n' "$1"; }

pts_report() {
python3 - "$1" <<'EOF'
import statistics as s, sys
t = [float(l) for l in open(sys.argv[1]) if l[:1].isdigit()]
if len(t) < 3:
    print(f"{sys.argv[1]}: too few frames ({len(t)})"); raise SystemExit
d = [b - a for a, b in zip(t, t[1:])]
m = s.median(d)
gaps = sum(x > 1.5 * m for x in d)
print(f"{sys.argv[1]}: {len(t)} frames, {1000/m:.1f} real fps, {gaps} gaps ({100*gaps/len(d):.2f} %)")
EOF
}

section "0. Board"
tr -d '\0' < /proc/device-tree/model; echo
free -h | sed -n 1,2p

section "1. Camera and modes"
rpicam-hello --list-cameras

section "2. 120 fps uncompressed (5 s to RAM, ~0.8 GB)"
rpicam-vid --codec yuv420 --framerate 120 --width 1280 --height 720 \
  --denoise cdn_off --save-pts /dev/shm/ts_raw.txt -n -t 5000 -o /dev/shm/prueba.yuv
pts_report /dev/shm/ts_raw.txt

section "3. 120 fps software H.264 (5 s) — watch CPU with htop in another terminal"
rpicam-vid --codec libav --libav-format h264 --framerate 120 --width 1280 --height 720 \
  --denoise cdn_off --save-pts /dev/shm/ts_h264.txt -n -t 5000 -o /dev/shm/prueba.h264
pts_report /dev/shm/ts_h264.txt
rm -f /dev/shm/prueba.* /dev/shm/ts_raw.txt /dev/shm/ts_h264.txt

section "4. Temperature and throttling (0x0 = OK)"
vcgencmd measure_temp
vcgencmd get_throttled

section "5. BME280 or BMP280 (enable I2C first: raspi-config)"
if command -v i2cdetect >/dev/null; then
  i2cdetect -y 1
  for a in 0x76 0x77; do
    id=$(i2cget -y 1 $a 0xD0 2>/dev/null) && echo "addr $a chip id: $id (0x60=BME280 with humidity, 0x58=BMP280)"
  done
else
  echo "i2c-tools missing: sudo apt install -y i2c-tools"
fi

section "6. USB devices (Wi-Fi adapter chipset)"
lsusb

section "7. Chrony offset (if installed)"
command -v chronyc >/dev/null && chronyc tracking || echo "chrony not installed"
