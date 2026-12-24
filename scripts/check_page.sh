#!/bin/sh
# Drives the page in a real browser against made-up servers. No Docker, no game server, about two minutes.
#
#   sh scripts/check_page.sh              everything but the ten looks
#   sh scripts/check_page.sh all          the ten looks too
#   sh scripts/check_page.sh save,rules   some groups, see tests/ui/page_test.mjs
#
# Exit 0 pass, 1 a check failed, 2 no browser. The first run installs the pinned Playwright.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "${ROOT}/tests/ui"
if [ ! -d node_modules/playwright ]; then
  npm ci --ignore-scripts --no-audit --no-fund || exit 2
fi
# Does nothing when the browser is there already.
if ! said=$(node_modules/.bin/playwright install --only-shell chromium 2>&1); then
  printf '%s\n' "$said" >&2
  exit 2
fi
# Two runs at once would meet each other's made-up servers, because the ports are fixed. The second one waits.
if command -v flock >/dev/null; then
  exec flock "${TMPDIR:-/tmp}/warhost-page-test-$(id -u).lock" node page_test.mjs "${1:-flows}"
fi
exec node page_test.mjs "${1:-flows}"
