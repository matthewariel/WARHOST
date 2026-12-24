#!/bin/sh
# The container's first process. All of the work is in warhost/, see docs/PROJECT-MAP.md.
# Python gets this file's path, because the page's helper looks for its name in the process it signals.
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
  printf 'python3 was not found in this image. Update the container. If it still stops, open a GitHub issue.\n' >&2
  exit 1
fi
exec python3 -I -B -X utf8 "$here/warhost/__main__.py" "$here/$(basename "$0")" "$@"
