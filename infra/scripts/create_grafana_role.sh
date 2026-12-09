#!/usr/bin/env bash
# Create/refresh the read-only Postgres role Grafana uses (idempotent).
#   set -a; . ./.env; set +a; ./infra/scripts/create_grafana_role.sh
# Needs POSTGRES_USER, POSTGRES_DB and GRAFANA_DB_PASSWORD in the environment. The password
# goes to psql on stdin, so it never appears in a process list.
# Launched with sh (dash)? Re-run under bash, which these scripts need.
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -euo pipefail
: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}" "${GRAFANA_DB_PASSWORD:?}"
[[ "$GRAFANA_DB_PASSWORD" =~ ^[A-Za-z0-9._-]{12,}$ ]] || {
  echo "GRAFANA_DB_PASSWORD must be >=12 chars of [A-Za-z0-9._-] (e.g. openssl rand -hex 16)" >&2
  exit 1
}
docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q <<SQL
\set pw '$GRAFANA_DB_PASSWORD'
SELECT format('CREATE ROLE grafana_ro LOGIN PASSWORD %L', :'pw')
  WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_ro') \gexec
SELECT format('ALTER ROLE grafana_ro PASSWORD %L', :'pw') \gexec
GRANT USAGE ON SCHEMA public TO grafana_ro;
-- only what the lab dashboard reads; extend deliberately when adding panels
GRANT SELECT ON stations, timeseries TO grafana_ro;
SQL
echo "ok: grafana_ro (SELECT on stations, timeseries)"
