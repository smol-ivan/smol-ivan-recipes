#!/usr/bin/env sh
# Start everything needed to try the AI ingestion by hand: Postgres in Docker, the API outside
# Docker (the container has no AWS credentials) and the Astro dev server. Ctrl+C stops the API
# and the dev server it started; Postgres keeps running.
#
# Usage, from anywhere inside `nix develop`:
#   AWS_PROFILE=my-profile sh scripts/dev.sh            # http://localhost:4321/admin/ingesta
#   AWS_PROFILE=my-profile sh scripts/dev.sh --seed     # also load the sample recipes first
#
# Optional: API_PORT (default 8000) and WEB_PORT (default 4321). The compose `api` container is
# stopped only when it would take the API's port (API_PORT=8000).
set -eu

seed=false
for arg in "$@"; do
  case "$arg" in
    --seed) seed=true ;;
    -h | --help)
      sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $arg (try --help)" >&2
      exit 2
      ;;
  esac
done

repo=$(cd "$(dirname "$0")/.." && pwd)
api_port=${API_PORT:-8000}
web_port=${WEB_PORT:-4321}

for tool in docker uv pnpm aws curl; do
  command -v "$tool" > /dev/null || {
    echo "Missing '$tool'. Run this inside 'nix develop' (or 'direnv allow')." >&2
    exit 1
  }
done

# The profile is never written in the repository: it comes from your shell.
if [ -z "${AWS_PROFILE:-}" ]; then
  echo "Set AWS_PROFILE first, for example: AWS_PROFILE=my-profile sh scripts/dev.sh" >&2
  exit 1
fi
if ! aws sts get-caller-identity > /dev/null 2>&1; then
  echo "AWS credentials for profile '$AWS_PROFILE' do not work (expired session?)." >&2
  echo "Sign in with: aws login --profile $AWS_PROFILE   (or aws sso login --profile ...)" >&2
  exit 1
fi

cd "$repo"
echo "==> Postgres and migrations"
docker compose up -d --wait db
docker compose up migrate

if [ "$api_port" = "8000" ] && [ -n "$(docker compose ps --status running --quiet api)" ]; then
  echo "==> Stopping the compose api container (no AWS credentials in it) to free port 8000"
  docker compose stop api
fi

cd "$repo/services/api"
echo "==> API dependencies"
uv sync --quiet
if [ "$seed" = true ]; then
  echo "==> Seed"
  uv run python -m app.seed
fi

log=${TMPDIR:-/tmp}/smol-ivan-api.log
echo "==> API on http://localhost:$api_port (log: $log)"
CORS_ORIGINS="http://localhost:$web_port" \
  uv run uvicorn app.main:app --reload --port "$api_port" > "$log" 2>&1 &
api_pid=$!
trap 'kill "$api_pid" 2> /dev/null || true' EXIT INT TERM

healthy=false
for _ in $(seq 1 30); do
  if curl -sf "http://localhost:$api_port/health" > /dev/null; then
    healthy=true
    break
  fi
  kill -0 "$api_pid" 2> /dev/null || break
  sleep 1
done
if [ "$healthy" != true ]; then
  echo "The API did not become healthy. Last log lines:" >&2
  tail -n 20 "$log" >&2
  exit 1
fi

echo "==> Web on http://localhost:$web_port/admin/ingesta   (Ctrl+C to stop)"
cd "$repo/apps/web"
web_url="http://localhost:$web_port"
# Astro starts in the background by itself when an AI agent runs it; stop that server on exit too.
trap 'kill "$api_pid" 2> /dev/null || true; (cd "$repo/apps/web" && pnpm exec astro dev stop > /dev/null 2>&1) || true' EXIT INT TERM
API_URL="http://localhost:$api_port" PUBLIC_API_URL="http://localhost:$api_port" \
  pnpm exec astro dev --port "$web_port"

# Reached when `astro dev` returned right away (background mode): keep the script, and with it
# the API, alive while the web server answers.
while kill -0 "$api_pid" 2> /dev/null && curl -sf "$web_url/" > /dev/null; do
  sleep 2
done
