#!/usr/bin/env bash
# Install the Fitness Lab edge agent on a Raspberry Pi 5 (Raspberry Pi OS Lite 64-bit).
#   sudo ./edge/deploy/install.sh        (run from a checkout of the repository)
# Idempotent: safe to re-run after `git pull` to update the code.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
repo="$(cd "$(dirname "$0")/../.." && pwd)"
dest=/opt/fitlab

apt-get update -qq
apt-get install -y --no-install-recommends python3-venv python3-picamera2 python3-av python3-lgpio i2c-tools chrony

id fitlab >/dev/null 2>&1 || useradd --system --create-home --home-dir "$dest" --shell /usr/sbin/nologin fitlab
for g in video render i2c gpio; do getent group "$g" >/dev/null && usermod -aG "$g" fitlab; done

# --system-site-packages: picamera2 comes from apt and is not installable from PyPI on the Pi
[ -d "$dest/venv" ] || python3 -m venv --system-site-packages "$dest/venv"
"$dest/venv/bin/pip" install --quiet --upgrade pip
"$dest/venv/bin/pip" install --quiet "$repo/sdk" "$repo/edge[pi]"
# After a git pull the version number is the same and pip would keep the old code: reinstall
# the two local packages (without their dependencies, already installed above).
"$dest/venv/bin/pip" install --quiet --force-reinstall --no-deps "$repo/sdk" "$repo/edge"
chown -R fitlab:fitlab "$dest"

install -d -m 750 -o root -g fitlab /etc/fitlab
if [ ! -f /etc/fitlab/agent.env ]; then
  install -m 640 -o root -g fitlab "$repo/edge/deploy/agent.env.example" /etc/fitlab/agent.env
  echo ">> Edit /etc/fitlab/agent.env (passwords, API key, server address) and copy ca.crt to /etc/fitlab/"
fi

install -m 644 "$repo/edge/deploy/fitlab-agent.service" /etc/systemd/system/fitlab-agent.service
systemctl daemon-reload
systemctl enable fitlab-agent.service
echo "Installed. After editing /etc/fitlab/agent.env:  sudo systemctl restart fitlab-agent && journalctl -u fitlab-agent -f"
