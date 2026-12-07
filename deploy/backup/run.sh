#!/bin/sh
# Wait for the hour in BACKUP_HOUR_UTC, back up, repeat daily. A failure is logged and retried next day.
set -u
HOUR="${BACKUP_HOUR_UTC:-2}"
while true; do
  now=$(date -u +%s)
  next=$(date -u -d "$(date -u +%Y-%m-%d) ${HOUR}:15:00" +%s 2>/dev/null || echo $((now + 3600)))
  [ "$next" -le "$now" ] && next=$((next + 86400))
  echo "backup: next run at $(date -u -d @"$next" +%FT%TZ)"
  sleep $((next - now))
  backup.sh || echo "backup: FAILED" >&2
done
