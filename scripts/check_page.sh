#!/bin/sh
# Drives the page in a real browser against made-up servers. No game server, about six minutes.
#
#   sh scripts/check_page.sh              everything but the ten looks, and in Chromium the comparison with the approved pictures
#   sh scripts/check_page.sh all          the ten looks too
#   sh scripts/check_page.sh quick        what a push to dev has to pass. scripts/check_quick.sh runs it with the rest of the short check
#   sh scripts/check_page.sh save,rules   some groups, see tests/ui/page_test.mjs
#   sh scripts/check_page.sh pictures     only the pictures, see tests/ui/pictures.mjs. Always in the pinned Chromium
#   sh scripts/check_page.sh pictures --approve    the page is meant to look as it does now
#   sh scripts/check_page.sh walker --minutes 20   the clumsy visitor alone, with new walks for that long. Always in Chromium
#
#   PAGE_BROWSER=firefox                  or webkit, the engine of Safari. chromium when it is not set
#   PAGE_NEWEST=1                         the newest Playwright and its browsers instead of the pinned ones
#   PAGE_VERSION=1.41.0                   another Playwright from 1.41 on, to look for a fault in an older browser
#
# Playwright's WebKit runs only on Debian, Ubuntu, and macOS. Elsewhere it runs in Playwright's own container, and so does every
# browser of PAGE_VERSION. That needs Docker.
# Exit 0 pass, 1 a check failed, 2 no browser. The first run installs what it needs.
set -eu

# The made-up servers use fixed ports, so two runs in one network would meet each other's. Where Linux lets anybody make a network, each
# run gets one of its own, with one address like in a home network. Several can go at once then, also beside the lab: a network that
# Docker makes or removes cuts what a browser is loading, but not in there. Elsewhere, for example on GitHub, the second run waits.
LOCK="${TMPDIR:-/tmp}/warhost-page-test-$(id -u).lock"
waiting() { if command -v flock > /dev/null; then flock "$LOCK" "$@"; else "$@"; fi; }
NETWORK='ip link set lo up && ip link add home0 type dummy && ip addr add 10.99.0.1/24 dev home0 && ip link set home0 up'
alone() {
  if unshare -Urn sh -c "$NETWORK" 2> /dev/null; then
    # Making the address takes root's rights in there. The tests get the user's own ones back.
    unshare -Urn sh -c "$NETWORK"' && exec unshare -U --map-user="$0" --map-group="$1" sh -c '\''shift; exec "$@"'\'' sh "$@"' "$(id -u)" "$(id -g)" "$@"
  else
    waiting "$@"
  fi
}

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
[ $# -gt 0 ] || set -- flows
BROWSER=${PAGE_BROWSER:-chromium}
VERSION=${PAGE_VERSION:-}
TESTS="${ROOT}/tests/ui"
FOLDER=$TESTS

# These two only know Chromium.
case "$1 ${2:-}" in pictures* | walker\ --*) BROWSER=chromium ;; esac

if [ ! -d "${TESTS}/node_modules/playwright" ] || [ ! -d "${TESTS}/node_modules/pngjs" ]; then
  npm ci --prefix "$TESTS" --ignore-scripts --no-audit --no-fund || exit 2
fi
if [ "${PAGE_NEWEST:-}" = 1 ]; then
  VERSION=$(npm view playwright version) || exit 2
fi
if [ -n "$VERSION" ]; then
  FOLDER="${ROOT}/build/playwright-${VERSION}"
  mkdir -p "$FOLDER"
  printf '{ "private": true }\n' > "${FOLDER}/package.json"
  npm install --prefix "$FOLDER" --no-save --ignore-scripts --no-audit --no-fund "playwright@${VERSION}" || exit 2
fi
VERSION=$(node -p 'require(process.argv[1]).version' "${FOLDER}/node_modules/playwright/package.json")
echo "${BROWSER} of Playwright ${VERSION}"
export PAGE_PLAYWRIGHT="$FOLDER"

runs_here() {
  [ -z "${PAGE_VERSION:-}" ] || return 1
  [ "$BROWSER" = webkit ] && [ -r /etc/os-release ] || return 0
  # shellcheck disable=SC1091
  case $(. /etc/os-release && echo "$ID") in debian | ubuntu) return 0 ;; *) return 1 ;; esac
}

if runs_here; then
  options=
  if [ "$BROWSER" = chromium ]; then options=--only-shell; fi
  if [ "${GITHUB_ACTIONS:-}" = true ]; then options="$options --with-deps"; fi # the system's libraries, which needs sudo
  # Does nothing when the browser is there already.
  # shellcheck disable=SC2086
  if ! said=$("${FOLDER}/node_modules/.bin/playwright" install $options "$BROWSER" 2>&1); then
    printf '%s\n' "$said" >&2
    exit 2
  fi
  case "$1 ${2:-}" in
    pictures*) shift; alone node "${TESTS}/pictures.mjs" "$@"; exit ;;
    walker\ --*) shift; alone node "${TESTS}/walker.mjs" "$@"; exit ;;
  esac
  failed=0
  alone node "${TESTS}/page_test.mjs" "$@" || failed=1
  # Another browser, or another version of this one, draws letters a little differently.
  if [ "$BROWSER" = chromium ] && [ "$FOLDER" = "$TESTS" ]; then
    case "$1" in all | flows) alone node "${TESTS}/pictures.mjs" || failed=1 ;; esac
  fi
  exit "$failed"
fi

# The browser in the container, the checks and the made-up servers out here.
name="warhost-page-$$"
port=$((21700 + $$ % 200))
trap 'docker rm --force "$name" > /dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM
serve() {
  docker run --detach --rm --init --name "$name" --label scope=warhost-browsers --network host --cpus 4 --memory 4g \
    --volume "${FOLDER}/node_modules:/tests/node_modules:ro" "mcr.microsoft.com/playwright:v${VERSION}$1" \
    node /tests/node_modules/playwright/cli.js run-server --host 127.0.0.1 --port "$port" > /dev/null
}
serve -noble || serve "" || exit 2 # the old ones are not built on Ubuntu 24.04
export PAGE_SERVER="ws://127.0.0.1:${port}/"
waiting node "${TESTS}/page_test.mjs" "$@"
