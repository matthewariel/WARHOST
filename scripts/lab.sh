#!/bin/sh
# Runs the test lab against one WARHOST image: the real game server, offline, in containers.
#
#   sh scripts/lab.sh --image REF [--suite quick|release|soak] [--only NAME] [--part N/M] [--list]
#
# Exit 0 pass, 1 a check failed, 2 the lab itself could not work. docs/TESTING.md explains the rest.
# Results go to build/lab/<time>/ (report.md, report.json, logs, screenshots).
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)

for tool in docker python3 node; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'INFRA %s is not installed\n' "$tool" >&2
    exit 2
  fi
done
if [ ! -d "${ROOT}/tests/ui/node_modules/playwright" ]; then
  printf 'Installing the pinned Playwright into tests/ui/node_modules.\n'
  if ! npm ci --prefix "${ROOT}/tests/ui" --ignore-scripts --no-audit --no-fund; then
    printf 'INFRA npm ci in tests/ui failed\n' >&2
    exit 2
  fi
fi

exec nice -n 10 python3 "${ROOT}/tests/lab/run.py" "$@"
