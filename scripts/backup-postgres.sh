#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

usage() {
  cat <<'EOF'
Usage: scripts/backup-postgres.sh [output-file]

Creates a PostgreSQL custom-format dump from the Docker Compose db service.
The default output is backups/nova-e-invoicing-UTC_TIMESTAMP.dump.
Keep backups encrypted and copy them off-host; this script does not provide
off-site storage, encryption-at-rest, scheduling, or retention management.
EOF
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then usage; exit 0; fi
if [[ "$#" -gt 1 ]]; then usage >&2; exit 2; fi
command -v docker >/dev/null 2>&1 || { echo "docker is required" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is required" >&2; exit 1; }

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="${1:-backups/nova-e-invoicing-${timestamp}.dump}"
mkdir -p "$(dirname "$output")"
[[ ! -e "$output" ]] || { echo "Refusing to overwrite existing backup: $output" >&2; exit 1; }

tmp="${output}.partial.$$"
cleanup() { rm -f "$tmp"; }
trap cleanup EXIT

docker compose exec -T db sh -ec '
  : "${POSTGRES_USER:?POSTGRES_USER is missing}"
  : "${POSTGRES_DB:?POSTGRES_DB is missing}"
  export PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is missing}"
  exec pg_dump --format=custom --no-owner --no-acl --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"
' > "$tmp"

[[ -s "$tmp" ]] || { echo "Dump is empty; refusing to keep it" >&2; exit 1; }
docker compose exec -T db pg_restore --list < "$tmp" >/dev/null
chmod 600 "$tmp"
# Create the final name atomically without replacing a concurrently-created file.
ln -- "$tmp" "$output"
rm -- "$tmp"
trap - EXIT
printf 'Backup created and archive-validated: %s\n' "$output"
