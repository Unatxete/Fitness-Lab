#!/usr/bin/env bash
# Server checks (copy the output into CLAUDE.md §15). Exit code = number of failed checks.
#   ./infra/scripts/verify_server.sh [lan-ip]
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -uo pipefail
# shellcheck source=infra/scripts/lib.sh
. "$(dirname "$0")/lib.sh"
host="${1:-$(lan_ip)}"
fails=0
ok() { printf '  PASS  %s\n' "$*"; }
bad() { printf '  FAIL  %s\n' "$*"; fails=$((fails + 1)); }
warn() { printf '  WARN  %s\n' "$*"; }
cd "$REPO" || exit 1

echo "== Hardware"
echo "  $(. /etc/os-release && echo "$PRETTY_NAME"), $(nproc) CPUs, $(free -g | awk '/Mem:/ {print $2}') GB RAM, $(df -h --output=avail . | tail -1 | tr -d ' ') free here"
if command -v nvidia-smi >/dev/null; then
  ok "GPU: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader)"  # real VRAM, not assumed
  if docker run --rm --gpus all ubuntu:24.04 nvidia-smi -L >/dev/null 2>&1; then ok "GPU visible from containers"
  else warn "GPU not usable from containers (needed from phase 3)"; fi
else
  warn "nvidia-smi not found (needed from phase 3)"
fi

echo "== Time"
if t=$(chronyc tracking 2>/dev/null); then ok "chrony: $(echo "$t" | awk -F': ' '/Leap status/ {print $2}'), $(echo "$t" | awk -F': ' '/System time/ {print $2}')"
else bad "chrony is not running"; fi

echo "== Services"
while read -r svc state health; do
  if [ "$state" = running ] && [ "${health:-healthy}" = healthy ]; then ok "$svc: $state ${health}"; else bad "$svc: $state ${health}"; fi
done < <(docker compose ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null)

echo "== Network"
load_env
if out=$(api "https://$host:8000/api/v1/modules" 2>&1); then
  n=$(echo "$out" | jq length)
  [ "$n" -ge 3 ] && ok "API over HTTPS with the lab CA: $n modules" || bad "API answers but lists $n modules"
else bad "API over HTTPS at $host:8000 ($out)"; fi
if echo | openssl s_client -connect "$host:8883" -CAfile infra/certs/ca.crt -verify_return_error >/dev/null 2>&1; then
  ok "MQTT TLS at $host:8883 verified with the lab CA"
else bad "MQTT TLS at $host:8883"; fi
exit "$fails"
