#!/usr/bin/env bash
# Generate a private lab CA and a broker certificate for MQTT over TLS (port 8883).
#   ./infra/scripts/gen_certs.sh <server-hostname-or-ip> [more names/IPs ...]
# Always includes localhost and 127.0.0.1. Copy infra/certs/ca.crt to each Raspberry Pi
# (never ca.key). Re-running keeps the existing CA so already-deployed Pis keep working.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
[ "$#" -ge 1 ] || { echo "usage: $0 <hostname-or-ip> [...]" >&2; exit 1; }
dir="$(cd "$(dirname "$0")/.." && pwd)/certs"
mkdir -p "$dir"
chmod 700 "$dir"   # other local users cannot reach the files by path
cd "$dir"

# Python >= 3.13 verifies strictly: a CA without basicConstraints/keyUsage is rejected.
if [ -f ca.crt ] && [ -z "$(openssl x509 -in ca.crt -noout -ext keyUsage 2>/dev/null)" ]; then
  echo "WARN: old CA without keyUsage; regenerating it (stations must get the new ca.crt)" >&2
  rm -f ca.key ca.crt
fi
if [ ! -f ca.key ]; then
  openssl ecparam -name prime256v1 -genkey -noout -out ca.key
  openssl req -x509 -new -key ca.key -sha256 -days 3650 -subj "/CN=Fitness Lab CA" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -out ca.crt
  chmod 600 ca.key
fi

san="DNS:localhost,IP:127.0.0.1"
for n in "$@"; do
  if [[ "$n" =~ ^[0-9.]+$ ]]; then san="$san,IP:$n"; else san="$san,DNS:$n"; fi
done

openssl ecparam -name prime256v1 -genkey -noout -out server.key
openssl req -new -key server.key -subj "/CN=$1" -out server.csr
printf 'subjectAltName=%s\nextendedKeyUsage=serverAuth\n' "$san" > server.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days 825 -sha256 -extfile server.ext -out server.crt
rm -f server.csr server.ext

# The broker runs as another uid inside its container, so the key must be readable by it.
# The directory stays 700, which keeps other host users away; a bind-mounted file is
# checked on its own mode, not its parent's.
chmod 644 server.key server.crt ca.crt
echo "ok: $dir/{ca.crt,server.crt,server.key}  SAN: $san"
