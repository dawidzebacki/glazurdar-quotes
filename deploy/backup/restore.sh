#!/bin/sh
# Restore into the running database. Needs the PRIVATE age key, passed as a file you bring along:
#   docker compose exec -T backup restore.sh /backups/glazurdar-XXXX.sql.gz.age < ~/age-key.txt
# The key is read from stdin, never stored on the server.
set -eu
(set -o pipefail) 2>/dev/null && set -o pipefail
FILE="${1:?usage: restore.sh <backup file> < age-key.txt}"
KEY="$(mktemp)"
trap 'rm -f "$KEY"' EXIT
cat > "$KEY"
age -d -i "$KEY" "$FILE" | gunzip | psql -v ON_ERROR_STOP=1 --quiet
echo "restore: done from $(basename "$FILE")"
