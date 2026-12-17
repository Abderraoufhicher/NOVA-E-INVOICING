#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

usage() {
  cat <<'EOF'
Usage: scripts/restore-postgres.sh BACKUP_FILE --confirm-database DATABASE_NAME

Destructively restores the custom-format dump into the Compose db service.
The confirmation name must exactly match POSTGRES_DB inside that service.
This operation replaces matching objects in the target database. Take a fresh
backup first, stop application writers, and verify the target environment.
EOF
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then usage; exit 0; fi
if [[ "$#" -ne 3 || "$2" != "--confirm-database" || -z "$3" ]]; then
  usage >&2
  exit 2
fi

backup_file="$1"
confirmed_database="$3"
[[ -f "$backup_file" && -s "$backup_file" ]] || { echo "Backup file does not exist or is empty: $backup_file" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "docker is required" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose v2 is required" >&2; exit 1; }

target_database="$(docker compose exec -T db sh -ec 'printf "%s" "${POSTGRES_DB:?POSTGRES_DB is missing}"')"
[[ "$confirmed_database" == "$target_database" ]] || {
  echo "Confirmation mismatch: target database is '$target_database', not '$confirmed_database'." >&2
  exit 1
}

echo "WARNING: this will replace database objects in '$target_database'."
docker compose exec -T db pg_restore --list < "$backup_file" >/dev/null
docker compose exec -T db sh -ec '
  export PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is missing}"
  exec pg_restore --exit-on-error --single-transaction --clean --if-exists --no-owner --no-acl --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"
' < "$backup_file"
echo "Restore completed. Verify application health and data before reopening traffic."
