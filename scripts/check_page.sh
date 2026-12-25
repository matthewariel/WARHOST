#!/bin/sh
# Drives the page in a real browser against made-up servers. No Docker, no game server, about two minutes.
#
#   sh scripts/check_page.sh              everything but the ten looks
#   sh scripts/check_page.sh all          the ten looks too
#   sh scripts/check_page.sh save,rules   some groups, see tests/ui/page_test.mjs
#   sh scripts/check_page.sh pictures     only the comparison with the approved pictures, see tests/ui/pictures.mjs
#   sh scripts/check_page.sh pictures --approve   the page is meant to look as it does now
#
# Exit 0 pass, 1 a check failed, 2 no browser. The first run installs the pinned Playwright.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
cd "${ROOT}/tests/ui"
if [ ! -d node_modules/playwright ] || [ ! -d node_modules/pngjs ]; then
  npm ci --ignore-scripts --no-audit --no-fund || exit 2
fi
# Does nothing when the browser is there already.
if ! said=$(node_modules/.bin/playwright install --only-shell chromium 2>&1); then
  printf '%s\n' "$said" >&2
  exit 2
fi
asked=${1:-flows}
case "$asked" in
  pictures) shift; exec node pictures.mjs "$@" ;;
  all|flows) ;;
  *) exec node page_test.mjs "$asked" ;;
esac
failed=0
node page_test.mjs "$asked" || failed=1
node pictures.mjs || failed=1
exit "$failed"
