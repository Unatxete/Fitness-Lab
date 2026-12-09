#!/usr/bin/env bash
# Shared helpers for the lab scripts. Source it; do not run it.
# shellcheck shell=bash

die() { echo "error: $*" >&2; exit 1; }
info() { printf '\033[1m>> %s\033[0m\n' "$*"; }

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# LAN address of this machine: $LAN_IP if set (several network cards, no default route...),
# otherwise the address of the interface that routes to the outside.
lan_ip() {
  if [ -n "${LAN_IP:-}" ]; then echo "$LAN_IP"; return; fi
  ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p'
}
# lan_subnet [ip]: subnet of the interface that owns <ip> (default: lan_ip), so --lan-ip and
# LAN_IP pick the right card even when the default route goes through another one.
lan_subnet() {
  local ip="${1:-$(lan_ip)}" cidr dev
  cidr=$(ip -o -4 addr show | awk -v ip="$ip" '{split($4, a, "/"); if (a[1] == ip) { print $4; exit }}')
  if [ -z "$cidr" ]; then
    dev=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* dev \([^ ]*\).*/\1/p')
    cidr=$(ip -o -4 addr show dev "$dev" | awk '{print $4; exit}')
  fi
  python3 -c 'import ipaddress,sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$cidr"
}

# Loads .env into the environment (API_KEY, passwords...).
load_env() {
  [ -f "$REPO/.env" ] || die ".env not found: run sudo ./infra/setup_server.sh first"
  set -a
  # shellcheck disable=SC1091
  . "$REPO/.env"
  set +a
}

# api <curl args...>  — HTTPS call to the lab API, trusting the lab CA. The key goes in a
# header read from a pipe so it never shows up in a process list.
api() {
  curl -fsS --cacert "$REPO/infra/certs/ca.crt" -H @<(printf 'X-API-Key: %s\n' "$API_KEY") "$@"
}
