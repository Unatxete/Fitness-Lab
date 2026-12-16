#!/usr/bin/env bash
# Register a Raspberry Pi as a lab station and configure it over SSH (idempotent: re-run to update).
#   ./infra/scripts/add_station.sh <station_id> <user@pi-ip> [--sim] [--verify]
# Needs SSH access to the Pi (key), docker access here, and the stack running.
# --sim  uses the simulated camera (test the whole circuit without a camera)
# --verify also runs the hardware checks on the Pi and stores the log there
# Enabling I2C needs a reboot: if /dev/i2c-1 is missing afterwards the Pi is rebooted once.
# Several network cards here? Export LAN_IP=<the lab address> first.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
# shellcheck source=infra/scripts/lib.sh
. "$(dirname "$0")/lib.sh"

[ $# -ge 2 ] || die "usage: $0 <station_id> <user@pi-ip> [--sim] [--verify]"
station="$1" target="$2"
shift 2
cam=pi verify=""
for a in "$@"; do
  case "$a" in
    --sim) cam=sim ;;
    --verify) verify=--verify ;;
    *) die "unknown option $a" ;;
  esac
done
[[ "$station" =~ ^[A-Za-z0-9_-]{1,64}$ ]] || die "station_id must match [A-Za-z0-9_-]{1,64}"
docker info >/dev/null 2>&1 || die "no access to docker (log out and in again, or use sudo)"
cd "$REPO"
load_env
lan=$(lan_ip)
[ -n "$lan" ] || die "could not detect the LAN IP"
ssh_cmd() { ssh "${SSH_OPTS[@]}" "$target" "$@"; }

work=$(mktemp -d /tmp/fitlab.XXXXXX)
trap 'ssh -O exit -o ControlPath="$work/ctl" "$target" 2>/dev/null; rm -rf "$work"' EXIT
chmod 700 "$work"
SSH_OPTS=(-o ControlMaster=auto -o ControlPath="$work/ctl" -o ControlPersist=120
  -o StrictHostKeyChecking=accept-new)

info "checking SSH access to $target"
if ! err=$(ssh_cmd true 2>&1); then
  echo "$err" >&2
  case "$err" in
    *"HOST IDENTIFICATION HAS CHANGED"*) echo "hint: Pi re-flashed? run: ssh-keygen -R ${target#*@}" >&2 ;;
    *"Permission denied"*) echo "hint: copy your key first: ssh-copy-id $target" >&2 ;;
  esac
  die "cannot reach $target over SSH"
fi

info "MQTT credentials for $station"
pw=$(openssl rand -hex 24)   # a new password on every run keeps the bundle and the broker in sync
MQTT_PASSWORD="$pw" ./infra/scripts/mosquitto_passwd.sh "$station"
# Refresh the broker's private copy of passwd, then reload users without dropping other stations.
docker compose exec -T mosquitto install -o mosquitto -g mosquitto -m 0700 -t /mosquitto/config /mosquitto/src/passwd >/dev/null 2>&1
docker compose kill -s HUP mosquitto >/dev/null 2>&1

umask 077
cat > "$work/agent.env" <<ENV
STATION_ID=$station
MQTT_HOST=$lan
MQTT_PORT=8883
MQTT_TLS=true
MQTT_CA_FILE=/etc/fitlab/ca.crt
MQTT_PASSWORD=$pw
API_URL=https://$lan:8000
API_CA_FILE=/etc/fitlab/ca.crt
API_KEY=$API_KEY
DEFAULT_PROFILE=jumps
CAMERA_DRIVER=$cam
ENV
cp infra/certs/ca.crt "$work/ca.crt"   # never ca.key

info "copying code and credentials to $target"
ssh_cmd 'rm -rf "$HOME/fitlab-src" "$HOME/fitlab-bundle" && mkdir -p "$HOME/fitlab-src" && (umask 077; mkdir "$HOME/fitlab-bundle")'
tar -C "$REPO" --exclude=__pycache__ --exclude=.venv -czf - sdk edge infra/chrony \
  | ssh_cmd 'tar -xzf - -C "$HOME/fitlab-src"'
tar -C "$work" -czf - agent.env ca.crt | ssh_cmd 'tar -xzf - -C "$HOME/fitlab-bundle"'

info "installing on the Pi (it may ask for the sudo password)"
ssh -t "${SSH_OPTS[@]}" "$target" "sudo bash \"\$HOME/fitlab-src/edge/deploy/setup_pi.sh\" $lan \"\$HOME/fitlab-bundle\""

# /dev/i2c-1 only appears after a reboot once I2C has been enabled (environment sensor).
if [ "$cam" = pi ] && ! ssh_cmd 'test -e /dev/i2c-1'; then
  info "rebooting the Pi once to enable I2C"
  ssh -t "${SSH_OPTS[@]}" "$target" 'sudo systemctl reboot' || true   # the connection drops
  ssh -O exit -o ControlPath="$work/ctl" "$target" 2>/dev/null || true
  host="${target#*@}"
  sleep 15
  for _ in $(seq 60); do
    timeout 2 bash -c "</dev/tcp/$host/22" 2>/dev/null && break
    sleep 3
  done
  sleep 5   # sshd answers a little before logins work
  ssh_cmd true || die "the Pi did not come back over SSH after the reboot"
fi

if [ -n "$verify" ]; then
  info "hardware checks on the Pi (log in /var/log/fitlab)"
  ssh -t "${SSH_OPTS[@]}" "$target" 'sudo bash "$HOME/fitlab-src/edge/deploy/verify.sh"'
fi

info "waiting for $station to report in"
for _ in $(seq 60); do
  row=$(api "https://$lan:8000/api/v1/stations" | jq -c --arg s "$station" '.[] | select(.id==$s)') || row=""
  seen=$(jq -r '.last_seen // empty' <<<"$row" 2>/dev/null || true)
  if [ -n "$seen" ]; then
    [[ "$seen" =~ (Z|[+-][0-9:]+)$ ]] || seen="${seen}Z"
    age=$(( $(date +%s) - $(date -d "$seen" +%s) ))
    if [ "$age" -lt 20 ]; then
      off=$(jq -r '.clock_offset_ms // "?"' <<<"$row")
      echo "OK: $station online, clock offset ${off} ms"
      echo "Next: ./infra/scripts/lab_check.sh $station$([ "$cam" = sim ] && echo ' --sim')"
      exit 0
    fi
  fi
  sleep 1
done
die "$station did not report in within 60 s (on the Pi: journalctl -u fitlab-agent -n 50)"
