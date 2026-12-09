#!/usr/bin/env bash
# Run the CLAUDE.md §15 hardware checks on the Pi and keep the log in /var/log/fitlab.
#   sudo ./edge/deploy/verify.sh        (add_station.sh --verify calls it after the I2C reboot)
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
install -d /var/log/fitlab
bash "$here/../scripts/verify_hardware.sh" 2>&1 | tee "/var/log/fitlab/verify_$(date +%F).log"
