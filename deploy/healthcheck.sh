#!/usr/bin/env bash
# Light health check. Run from cron every 5 minutes (see DEPLOY.md):
#   */5 * * * * /opt/glazurdar/deploy/healthcheck.sh
# Checks the public URL end to end (Caddy -> web -> api -> database). Logs to syslog.
# Optional in deploy/.env: HEALTHCHECK_PING_URL (pinged when healthy), ALERT_URL (posted when not).
set -u
cd "$(dirname "$0")" || exit 2
get() { grep -E "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2- | sed 's/[[:space:]]*#.*$//'; }
DOMAIN="$(get DOMAIN)"; PING="$(get HEALTHCHECK_PING_URL)"; ALERT="$(get ALERT_URL)"
[ -n "$DOMAIN" ] || { logger -t glazurdar "healthcheck: DOMAIN missing in deploy/.env"; exit 2; }
FAILS_FILE="/tmp/glazurdar-health-fails"

if curl -fsS -m 10 "https://${DOMAIN}/api/healthz" > /dev/null 2>&1; then
  [ -f "$FAILS_FILE" ] && [ -n "$ALERT" ] && curl -fsS -m 10 -d "glazurdar: recovered" "$ALERT" > /dev/null 2>&1
  rm -f "$FAILS_FILE"
  [ -n "$PING" ] && curl -fsS -m 10 "$PING" > /dev/null 2>&1
  exit 0
fi
n=$(( $(cat "$FAILS_FILE" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAILS_FILE"
logger -t glazurdar "healthcheck: FAILED ($n in a row) https://${DOMAIN}/api/healthz"
# Alert on the 2nd failure in a row (10 minutes), not on a single blip.
if [ "$n" -eq 2 ] && [ -n "$ALERT" ]; then
  curl -fsS -m 10 -d "glazurdar: panel does not answer for 10 minutes (${DOMAIN})" "$ALERT" > /dev/null 2>&1
fi
exit 1
