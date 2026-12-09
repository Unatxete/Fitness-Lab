#!/usr/bin/env bash
# Install and start the whole Fitness Lab server on Ubuntu 24.04 (Server or Desktop; idempotent).
#   sudo ./infra/setup_server.sh [--lan-ip IP] [--no-gpu]
# --lan-ip (or the LAN_IP variable) is needed when the machine has several network cards.
# If the IP changes, run it again: the certificate is reissued and the services restarted.
# Safe to re-run after `git pull`. If an NVIDIA driver has to be installed it stops and asks
# for a reboot; run it again afterwards.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
# shellcheck source=infra/scripts/lib.sh
. "$(dirname "$0")/scripts/lib.sh"

lan="" gpu=1
while [ $# -gt 0 ]; do
  case "$1" in
    --lan-ip) lan="${2:?--lan-ip needs a value}"; shift 2 ;;
    --no-gpu) gpu=0; shift ;;
    *) die "usage: sudo $0 [--lan-ip IP] [--no-gpu]" ;;
  esac
done
[ "$(id -u)" -eq 0 ] || die "run as root: sudo $0"
# shellcheck disable=SC1091
. /etc/os-release
[ "${ID:-}" = ubuntu ] || die "this script targets Ubuntu (found ${ID:-unknown})"
owner="${SUDO_USER:-root}"
lan="${lan:-$(lan_ip)}"
[ -n "$lan" ] || die "could not detect the LAN IP; pass --lan-ip"
subnet=$(lan_subnet "$lan") || subnet=""
[ -n "$subnet" ] || die "could not detect the LAN subnet"
info "server $(hostname) at $lan, lab network $subnet"
export DEBIAN_FRONTEND=noninteractive

info "base packages"
apt-get update -qq
apt-get install -y -qq git openssl chrony jq curl ca-certificates gnupg pciutils

info "Docker Engine"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
[ "$owner" = root ] || usermod -aG docker "$owner"

if [ "$gpu" -eq 1 ]; then
  info "NVIDIA GPU"
  if lspci | grep -qi nvidia; then
    # The binary can exist without a working driver (that is what happened on the real server):
    # test that nvidia-smi answers, not just that it is installed.
    if ! nvidia-smi >/dev/null 2>&1; then
      apt-get install -y -qq ubuntu-drivers-common
      ubuntu-drivers install
      echo "NVIDIA driver installed. REBOOT, then run this script again." >&2
      echo "(Secure Boot on? accept the 'Enroll MOK' prompt at boot, or the driver will not load.)" >&2
      exit 0
    fi
    if ! dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
      curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
        | gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
      curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
        | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
        > /etc/apt/sources.list.d/nvidia-container-toolkit.list
      apt-get update -qq
      apt-get install -y -qq nvidia-container-toolkit
    fi
    nvidia-ctk runtime configure --runtime=docker >/dev/null
    systemctl restart docker
    # Compose does not use the GPU yet: that arrives with the biomech worker (CLAUDE.md §22.5).
  else
    echo "no NVIDIA GPU detected, skipping (use --no-gpu to silence)"
  fi
fi

info "time server (chrony)"
conf=/etc/chrony/conf.d/fitlab.conf
mkdir -p /etc/chrony/conf.d
grep -q 'conf.d' /etc/chrony/chrony.conf || echo 'confdir /etc/chrony/conf.d' >> /etc/chrony/chrony.conf
{ sed -e '/^allow/d' -e '/^pool/d' -e '/^makestep/d' "$REPO/infra/chrony/chrony-server.conf"
  echo "allow $subnet"; } > "$conf.new"
if ! cmp -s "$conf.new" "$conf"; then mv "$conf.new" "$conf"; systemctl restart chrony; else rm -f "$conf.new"; fi
if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then
  ufw allow from "$subnet" to any port 123 proto udp >/dev/null
fi

cd "$REPO"
info "secrets (.env)"
if [ ! -f .env ]; then
  while IFS= read -r line; do
    if [[ "$line" =~ ^([A-Z_]+)=change-me ]]; then echo "${BASH_REMATCH[1]}=$(openssl rand -hex 24)"; else echo "$line"; fi
  done < .env.example > .env
  echo "created .env with random secrets"
fi
chmod 600 .env
load_env

info "TLS certificates"
reissued=0
if [ ! -f infra/certs/server.crt ]; then
  ./infra/scripts/gen_certs.sh "$(hostname)" "$lan"
# Exact match (dots escaped, delimited): 10.10.10.8 must not count as 10.10.10.82.
elif ! openssl x509 -in infra/certs/server.crt -noout -ext subjectAltName \
    | grep -qE "(IP Address|DNS):${lan//./\\.}(,| |$)"; then
  ./infra/scripts/gen_certs.sh "$(hostname)" "$lan"
  reissued=1
fi

info "MQTT user for the core"
[ -f infra/mosquitto/passwd ] && grep -q '^core:' infra/mosquitto/passwd \
  || ./infra/scripts/mosquitto_passwd.sh core

info "starting the stack"
docker compose up -d --build --wait
# Compose does not notice a new certificate file (same mount): restart so it is loaded.
if [ "$reissued" = 1 ]; then
  docker compose restart mosquitto api
  docker compose up -d --wait
fi
./infra/scripts/create_grafana_role.sh

# Hand the generated files to the human user so they can run the other scripts without sudo.
[ "$owner" = root ] || chown -R "$owner": .env infra/certs infra/mosquitto/passwd

./infra/scripts/verify_server.sh "$lan" || true
cat <<MSG

Server ready. Next, for each Raspberry Pi (from this machine):
  ./infra/scripts/add_station.sh pi5 pi@<pi-ip>
Log out and back in once so '$owner' can use docker without sudo.
MSG
