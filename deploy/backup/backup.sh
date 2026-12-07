#!/bin/sh
# One backup: pg_dump -> age (public key only) -> /backups -> rclone upload -> prune old files.
# The private age key is NOT on the server. Without it the files cannot be read.
set -eu
(set -o pipefail) 2>/dev/null && set -o pipefail
: "${BACKUP_AGE_RECIPIENT:?}"
DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="/backups/glazurdar-${STAMP}.sql.gz.age"

pg_dump --no-owner --clean --if-exists | gzip -9 | age -r "$BACKUP_AGE_RECIPIENT" > "${OUT}.part"
mv "${OUT}.part" "$OUT"
echo "backup: wrote $(basename "$OUT") ($(wc -c < "$OUT") bytes)"

if [ -n "${BACKUP_REMOTE:-}" ]; then
  rclone copyto "$OUT" "${BACKUP_REMOTE%/}/$(basename "$OUT")"
  # Rotation off the server too: delete remote copies older than the retention window.
  rclone delete "${BACKUP_REMOTE%/}" --min-age "${DAYS}d" --include 'glazurdar-*.sql.gz.age'
  echo "backup: uploaded to the remote, older than ${DAYS} days deleted"
else
  echo "backup: WARNING BACKUP_REMOTE is empty, the copy stays on this server only" >&2
fi
find /backups -name 'glazurdar-*.sql.gz.age' -mtime "+${DAYS}" -delete
[ -z "${BACKUP_PING_URL:-}" ] || curl -fsS -m 10 --retry 3 "$BACKUP_PING_URL" > /dev/null || true
