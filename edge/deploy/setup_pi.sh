#!/usr/bin/env bash
# Configure a Raspberry Pi 5 as a lab station (idempotent). Normally launched by
# infra/scripts/add_station.sh from the server; it can also be run by hand:
#   sudo ./edge/deploy/setup_pi.sh <server-ip> <bundle-dir> [--verify]
# <bundle-dir> holds agent.env and ca.crt (created by add_station.sh). It is deleted at the end.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
server="${1:?usage: $0 <server-ip> <bundle-dir> [--verify]}"
bundle="${2:?usage: $0 <server-ip> <bundle-dir> [--verify]}"
verify="${3:-}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
info() { printf '\033[1m>> %s\033[0m\n' "$*"; }
[ -f "$bundle/agent.env" ] && [ -f "$bundle/ca.crt" ] || { echo "bundle needs agent.env and ca.crt" >&2; exit 1; }
[[ "$server" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "bad server address" >&2; exit 1; }

grep -q "Raspberry Pi 5" /proc/device-tree/model 2>/dev/null || echo "WARN: this is not a Raspberry Pi 5" >&2
[ "$(uname -m)" = aarch64 ] || { echo "a 64-bit OS is required" >&2; exit 1; }

info "I2C (environment sensor)"
command -v raspi-config >/dev/null && raspi-config nonint do_i2c 0
[ -e /dev/i2c-1 ] || echo "WARN: /dev/i2c-1 does not exist yet: REBOOT the Pi once (sudo reboot) so I2C is enabled" >&2

info "agent: packages, user, venv, systemd unit"
bash "$here/install.sh"

info "time: the lab server is the only source"
mkdir -p /etc/chrony/conf.d
sed "s/SERVER_IP/$server/" "$repo/infra/chrony/chrony-client.conf" > /etc/chrony/conf.d/fitlab.conf
# turn off the default public pools so only the lab server is used
sed -i -E 's/^(pool|server) /#fitlab-off \1 /' /etc/chrony/chrony.conf
grep -q 'conf.d' /etc/chrony/chrony.conf || echo 'confdir /etc/chrony/conf.d' >> /etc/chrony/chrony.conf
systemctl restart chrony
chronyc waitsync 30 0.01 >/dev/null || echo "WARN: clock not yet within 10 ms of the server (check the network)" >&2

others=$(chronyc -n sources | awk 'NR>3 {print $2}' | grep -vxF "$server" || true)
[ -z "$others" ] || echo "WARN: chrony also uses other sources ($others): check /etc/chrony/sources.d and DHCP NTP" >&2

info "station credentials"
install -m 640 -o root -g fitlab "$bundle/agent.env" /etc/fitlab/agent.env
install -m 644 -o root -g fitlab "$bundle/ca.crt" /etc/fitlab/ca.crt
rm -rf "$bundle"

if ! grep -q '^CAMERA_DRIVER=sim' /etc/fitlab/agent.env; then
  rpicam-hello --list-cameras 2>&1 | grep -q imx708 \
    || echo "WARN: no IMX708 camera detected (cable? reboot after enabling the camera)" >&2
fi

info "starting the agent"
systemctl restart fitlab-agent
sleep 15
if ! systemctl is-active --quiet fitlab-agent || [ "$(systemctl show -p NRestarts --value fitlab-agent)" != 0 ]; then
  journalctl -u fitlab-agent -n 40 --no-pager >&2
  echo "the agent is not stable (see the log above)" >&2
  exit 1
fi
echo "agent running"

if [ "$verify" = --verify ]; then
  install -d /var/log/fitlab
  bash "$repo/edge/scripts/verify_hardware.sh" 2>&1 | tee "/var/log/fitlab/verify_$(date +%F).log"
fi
