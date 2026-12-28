#!/bin/sh
# The short check before a push to dev, about two minutes: the repository, the main paths of the page in Chromium, and the pictures of it,
# all three beside each other. The full suite comes before a release, see docs/TESTING.md.
#
#   sh scripts/check_quick.sh              the usual groups of the page
#   sh scripts/check_quick.sh mods,later   these groups instead, for a change that only touches them
#
# Exit 0 when all three passed. Otherwise it prints what failed. The whole output of each is in build/quick/.
set -u
cd "$(dirname "$0")/.." || exit 2
OUT=build/quick
mkdir -p "$OUT"
rm -f "$OUT"/*.log "$OUT"/*.failed
began=$(date +%s)

# Runs one of the three, says how long it took, and leaves a mark when it failed.
one() {
  name=$1
  shift
  if "$@" > "$OUT/$name.log" 2>&1; then word=passed; else word=FAILED; : > "$OUT/$name.failed"; fi
  echo "$word  $name, $(($(date +%s) - began)) s"
}
# On a machine with many processors more groups of the page fit beside each other than the usual four.
if [ "$(getconf _NPROCESSORS_ONLN)" -ge 8 ]; then export PAGE_JOBS="${PAGE_JOBS:-6}"; fi
one repository sh scripts/check_repo.sh &
one page sh scripts/check_page.sh "${1:-quick}" &
one pictures sh scripts/check_page.sh pictures &
wait

for failed in "$OUT"/*.failed; do
  [ -e "$failed" ] || exit 0
  name=$(basename "$failed" .failed)
  printf '\n%s, from %s/%s.log:\n' "$name" "$OUT" "$name"
  grep -A 3 -E '^(FAIL|FAILED|ERROR|Error)' "$OUT/$name.log" | head -n 40 || true
  tail -n 5 "$OUT/$name.log"
done
exit 1
