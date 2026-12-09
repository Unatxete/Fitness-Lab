#!/usr/bin/env bash
# Create/update infra/mosquitto/passwd. Passwords come from the environment, never from argv.
#   MQTT_CORE_PASSWORD=... ./infra/scripts/mosquitto_passwd.sh core
#   MQTT_PASSWORD=...      ./infra/scripts/mosquitto_passwd.sh pi5     (station id as username)
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
user="${1:?usage: $0 <username>   (password in MQTT_PASSWORD, or MQTT_CORE_PASSWORD for core)}"
var=MQTT_PASSWORD
[ "$user" = core ] && var=MQTT_CORE_PASSWORD
[ -n "${!var:-}" ] || { echo "set $var" >&2; exit 1; }
dir="$(cd "$(dirname "$0")/../mosquitto" && pwd)"
file="$dir/passwd"
touch "$file"
# -e passes the variable by name, so the secret never appears in the process list.
# Mount the directory (mosquitto_passwd writes a temp file next to the target).
# Run as the host user so it can write the bind mount; :z relabels it for SELinux (Fedora).
export MQTT_USER_TO_SET="$user" MQTT_PW_TO_SET="${!var}"
docker run -i --rm -u "$(id -u):$(id -g)" -e MQTT_USER_TO_SET -e MQTT_PW_TO_SET \
  -v "$dir:/d:z" eclipse-mosquitto:2@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4 \
  sh -c 'mosquitto_passwd -b /d/passwd "$MQTT_USER_TO_SET" "$MQTT_PW_TO_SET"' </dev/null
# The broker runs as another uid inside its container and must be able to read the file.
# It only holds salted PBKDF2-SHA512 hashes, never plaintext.
chmod 644 "$file"
echo "ok: $user"
