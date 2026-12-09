#!/usr/bin/env bash
# End-to-end check of the lab (CLAUDE.md §14 phase 0 "done when"): records a short session on a
# station and verifies the clip, the dropped-frame report and the playback. Exit code = failures.
#   ./infra/scripts/lab_check.sh <station_id> [--sim] [--no-env]   (DURATION=10 seconds by default)
# --sim: the station uses the simulated camera, so its fake video cannot be played back.
# --no-env: the environment sensor (BME280) is not mounted yet; do not fail for it.
# LAB_HOST (or LAN_IP) overrides the server address when this machine has several cards.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -uo pipefail
# shellcheck source=infra/scripts/lib.sh
. "$(dirname "$0")/lib.sh"

station="${1:?usage: $0 <station_id> [--sim] [--no-env]}"
shift
sim=0 noenv=0
for a in "$@"; do
  case "$a" in
    --sim) sim=1 ;;
    --no-env) noenv=1 ;;
    *) echo "unknown option $a" >&2; exit 2 ;;
  esac
done
dur="${DURATION:-10}"
fails=0
ok() { printf '  PASS  %s\n' "$*"; }
bad() { printf '  FAIL  %s\n' "$*"; fails=$((fails + 1)); }
warn() { printf '  WARN  %s\n' "$*"; }
load_env
base="https://${LAB_HOST:-$(lan_ip)}:8000/api/v1"
post() { api -X POST -H 'Content-Type: application/json' "$@"; }

echo "== Station $station"
row=$(api "$base/stations" | jq -c --arg s "$station" '.[] | select(.id==$s)') || row=""
[ -n "$row" ] || { bad "station is not registered (run add_station.sh)"; exit 1; }
seen=$(jq -r '.last_seen // empty' <<<"$row")
[[ "$seen" =~ (Z|[+-][0-9:]+)$ ]] || seen="${seen}Z"
age=$(( $(date +%s) - $(date -d "${seen:-1970-01-01Z}" +%s) ))
[ "$age" -lt 30 ] && ok "online (last heartbeat ${age} s ago)" || { bad "no heartbeat for ${age} s"; exit 1; }
off=$(jq -r '.clock_offset_ms // empty' <<<"$row")
if [ -z "$off" ]; then warn "clock offset not reported yet"
elif awk -v o="$off" 'BEGIN {exit !((o < 0 ? -o : o) <= 5)}'; then ok "clock offset ${off} ms"
else warn "clock offset ${off} ms (above 5 ms)"; fi

echo "== Recording ${dur} s"
athlete=$(api "$base/athletes" | jq -r '[.[] | select(.alias=="smoke-test")][0].id // empty')
[ -n "$athlete" ] || athlete=$(post "$base/athletes" -d '{"alias":"smoke-test"}' | jq -r .id)
sid=$(post "$base/sessions" -d "$(jq -nc --arg a "$athlete" --arg s "$station" '{athlete_id:$a,station_id:$s,module_id:"jumps"}')" | jq -r .id)
[ -n "$sid" ] && [ "$sid" != null ] || { bad "could not create the session"; exit 1; }
post "$base/sessions/$sid/start" >/dev/null && ok "session $sid started" || { bad "start failed"; exit 1; }
sleep "$dur"
closed=$(post "$base/sessions/$sid/stop") || { bad "stop failed"; exit 1; }
[ "$(jq -r .status <<<"$closed")" = closed ] && ok "session closed" || bad "session status $(jq -r .status <<<"$closed")"
if [ "$(jq '.env_summary | length' <<<"$closed")" -gt 0 ]; then ok "environment data: $(jq -c .env_summary <<<"$closed")"
elif [ "$sim" -eq 1 ]; then warn "no environment data (simulated station)"
elif [ "$noenv" -eq 1 ]; then warn "no environment data (skipped with --no-env)"
else bad "no environment data: check the BME280 wiring and that I2C is enabled on the Pi"; fi

echo "== Clip"
n=0
for _ in $(seq 30); do
  media=$(api "$base/media?session_id=$sid") && n=$(jq length <<<"$media") && [ "$n" -ge 1 ] && break
  sleep 1
done
[ "$n" -ge 1 ] && ok "$n segment(s) uploaded" || { bad "no segment arrived within 30 s"; exit "$fails"; }
# Uploads can lag behind the recording (Wi-Fi, long takes): wait until the video received covers
# it, otherwise the report would judge only the first segments. The camera needs ~5 s to open.
want=$((dur - 5))
for _ in $(seq 45); do
  rep=$(api "$base/sessions/$sid/pts-report") || rep="{}"
  secs=$(jq -r 'if (.real_fps // 0) > 0 then (.frames / .real_fps) else 0 end' <<<"$rep")
  awk -v s="$secs" -v w="$want" 'BEGIN {exit !(s >= w)}' && break
  sleep 2
done
frames=$(jq -r '.frames // 0' <<<"$rep")
if [ "$frames" -gt 0 ] && awk -v d="$(jq -r '.dropped_pct // 100' <<<"$rep")" 'BEGIN {exit !(d < 1)}'; then
  ok "pts: $frames frames ($(awk -v s="$secs" 'BEGIN {printf "%.0f", s}') s of ${dur} s), $(jq -r .real_fps <<<"$rep") fps, $(jq -r .dropped_pct <<<"$rep") % dropped (< 1 %)"
else bad "pts report: $(jq -c . <<<"$rep")"; fi
awk -v s="$secs" -v w="$want" 'BEGIN {exit !(s < w)}' && bad "only $(awk -v s="$secs" 'BEGIN {printf "%.0f", s}') s of video arrived for a ${dur} s recording (uploads too slow or segments lost)"
if [ "$sim" -eq 1 ]; then warn "playback skipped (simulated camera)"
else
  mid=$(jq -r '.[0].id' <<<"$media")
  ctype=$(api -o /dev/null -w '%{content_type}' "$base/media/$mid/playback") || ctype=""
  [ "$ctype" = video/mp4 ] && ok "playback gives video/mp4" || bad "playback failed (content type '$ctype')"
fi
echo
[ "$fails" -eq 0 ] && echo "LAB OK" || echo "$fails check(s) FAILED"
exit "$fails"
