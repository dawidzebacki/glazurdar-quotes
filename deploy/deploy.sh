#!/usr/bin/env bash
# Build, migrate, restart. Run on the server from anywhere:
#   deploy/deploy.sh            build the current checkout and start it
#   deploy/deploy.sh pull       git pull first, then deploy
#   deploy/deploy.sh rollback <tag>   start images built earlier (tags are git short hashes)
#   deploy/deploy.sh status     show containers and health
# First run: see DEPLOY.md. Stops before touching anything if the setup is incomplete.
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=(docker compose -f docker-compose.yml)
say() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

cmd="${1:-deploy}"
case "$cmd" in
  status) "${COMPOSE[@]}" ps; exit 0 ;;
  rollback) [ -n "${2:-}" ] || die "usage: deploy.sh rollback <tag>"; export TAG="$2"; SKIP_BUILD=1 ;;
  pull) git -C .. pull --ff-only ;;
  deploy) ;;
  *) die "unknown command: $cmd" ;;
esac

say "Checks"
command -v docker >/dev/null || die "docker is not installed (DEPLOY.md, step 3)"
[ -f .env ] || die "deploy/.env is missing: copy .env.example and fill it in"
perm="$(stat -c %a .env)"; [ "$perm" = "600" ] || die "deploy/.env must be chmod 600 (it is $perm)"
set -a; . ./.env; set +a
rates="${RATES_FILE:-./rates.private.yaml}"
[ -f "$rates" ] || die "rates file not found: $rates (copy rates.private.yaml to the server by hand)"
for v in DOMAIN ACME_EMAIL AUTH_SECRET AUTH_GOOGLE_ID AUTH_GOOGLE_SECRET ALLOWED_EMAILS API_TOKEN \
         CLIENT_DATA_KEY POSTGRES_PASSWORD BACKUP_AGE_RECIPIENT; do
  [ -n "${!v:-}" ] || die "$v is empty in deploy/.env"
done
[ -n "${ANTHROPIC_API_KEY:-}" ] || echo "WARNING: ANTHROPIC_API_KEY is empty. Drafts will fail until it is set."

export TAG="${TAG:-$(git -C .. rev-parse --short HEAD 2>/dev/null || echo latest)}"
say "Version $TAG"

if [ -z "${SKIP_BUILD:-}" ]; then
  say "Build (images: glazurdar-api, glazurdar-web, glazurdar-backup)"
  "${COMPOSE[@]}" build
  docker tag "glazurdar-api:$TAG" glazurdar-api:latest
fi

say "Database up"
"${COMPOSE[@]}" up -d db
until "${COMPOSE[@]}" exec -T db pg_isready -U glazurdar -d glazurdar >/dev/null 2>&1; do sleep 2; done

say "Migrations (idempotent)"
"${COMPOSE[@]}" run --rm --no-deps api python -m glazurdar_api.jobs migrate

say "Restart"
"${COMPOSE[@]}" up -d --remove-orphans

say "Waiting for health"
for _ in $(seq 1 40); do
  if "${COMPOSE[@]}" exec -T web node -e "fetch('http://127.0.0.1:3000/api/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" 2>/dev/null; then
    say "Healthy. https://${DOMAIN}  (version $TAG)"
    docker image prune -f >/dev/null
    exit 0
  fi
  sleep 3
done
"${COMPOSE[@]}" ps
die "the stack did not become healthy in 2 minutes. Logs: docker compose -f deploy/docker-compose.yml logs --tail=100"
