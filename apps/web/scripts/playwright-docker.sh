#!/usr/bin/env sh
# Run Playwright inside the official Docker image, so no browsers have to be installed on the
# host (they do not run on NixOS as downloaded). The image tag follows the installed
# @playwright/test version, which keeps the browsers and the test runner in step.
#
# Usage (from apps/web): sh scripts/playwright-docker.sh <playwright args>
#   pnpm screenshots:docker                         # every screenshot, both projects
#   SCREENSHOTS_LABEL=before pnpm screenshots:docker
#   pnpm screenshots:docker --project desktop
#   pnpm screenshots:docker:ui                      # UI mode on http://localhost:8080
#
# The container shares the host network (Linux), so it reaches a dev server or the API on
# localhost. If no server answers on the base URL, Playwright starts `astro dev` inside the
# container (see playwright.config.ts).
set -eu

web_dir=$(cd "$(dirname "$0")/.." && pwd)
repo_dir=$(cd "$web_dir/../.." && pwd)
cd "$web_dir"

version=$(node -p "require('@playwright/test/package.json').version" 2>/dev/null) || {
  echo "Cannot find @playwright/test. Run 'pnpm install' first." >&2
  exit 1
}
image="mcr.microsoft.com/playwright:v${version}-noble"

# Allocate a terminal only when there is one, so the script also works from CI and other tools.
tty_flag=""
if [ -t 0 ] && [ -t 1 ]; then
  tty_flag="-it"
fi

# shellcheck disable=SC2086 # tty_flag is empty or one flag.
exec docker run --rm $tty_flag --init \
  --network host --ipc host \
  --user "$(id -u):$(id -g)" \
  --env HOME=/tmp \
  --env PLAYWRIGHT_DOCKER=1 \
  --env CI \
  --env SCREENSHOTS_LABEL \
  --env PLAYWRIGHT_BASE_URL \
  --env E2E_COGNITO_DOMAIN \
  --env E2E_ISSUER \
  --volume "$repo_dir:$repo_dir" \
  --workdir "$web_dir" \
  "$image" \
  node_modules/.bin/playwright "$@"
