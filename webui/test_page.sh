#!/bin/sh
# Checks the page's lists and markup. What the page does is tested by tests/start_code_test.py and the test lab.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

python3 "${ROOT}/webui/make_catalog.py" --check
python3 - "$ROOT" << 'PY' || fail "workshop author credit check failed"
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
data = json.loads((root / "webui/scenarios.json").read_text())
expected = {
    "3811913066": "Zim",
    "3363584349": "Silver",
    "3474588989": "Kel",
    "3705706772": "Kel",
    "3415339374": "Kel",
    "3762638679": "Silver",
    "3595948209": "BiometricNuke",
    "3388575848": "etouf fement",
}
found = {}
for group in data["groups"]:
    mod_id = (group.get("modList") or "").split("/", 1)[0]
    author = group.get("author") or ""
    if not mod_id:
        if str(author).strip():
            raise SystemExit("base game has an author")
        continue
    found[mod_id] = author
for mod in data["mods"]:
    found[str(mod["id"])] = mod.get("author") or ""
if found != expected:
    raise SystemExit("workshop authors %s" % found)
html = (root / "webui/index.html").read_text()
start = html.index("function creditText")
body = html[start:html.index("function renderChecks", start)]
if 'return text ? "by " + text : "";' not in body:
    raise SystemExit("creditText does not omit a blank author")
if "creditText(row.author)" not in html or 'className = "mod-author"' not in html:
    raise SystemExit("checklist does not place the author next to the name")
if 'author: found ? found.author : ""' not in html:
    raise SystemExit("an unknown workshop id would invent an author")
if 'id="other-checks"' not in html or "Full conversions and other mods" not in html:
    raise SystemExit("other mods checklist is missing")
packs = html[html.index("function mapPackMods"):html.index("function otherMods")]
if "catalog.forEach" not in packs or "extraMods" in packs:
    raise SystemExit("map packs are not taken from catalog groups")
others = html[html.index("function otherMods"):html.index("function creditText")]
if "extraMods.forEach" not in others or "catalog.forEach" in others:
    raise SystemExit("other mods are not taken from the catalog mods array")
render = html[html.index("function renderChecks"):html.index("function fillSelect")]
if 'getElementById("mod-checks"), packs' not in render or 'getElementById("other-checks"), others, unknown' not in render:
    raise SystemExit("renderChecks does not split the two lists")
if "enabledIds().filter((id) => !known.has(id))" not in render:
    raise SystemExit("an unknown workshop id is not kept on the other-mods list")
handler = html[html.index('querySelector(".workshop")'):html.index('getElementById("save")')]
if "#mod-checks input, #other-checks input" not in handler:
    raise SystemExit("a checkbox change does not read both lists")
if "enabledIds().filter((id) => checked.has(id))" not in handler:
    raise SystemExit("a checkbox change does not keep the previous workshop id order")
PY
printf 'ok scenario catalog matches the README\n'
printf 'ok workshop authors sit next to the checklist names\n'
printf 'ok map packs and other mods are separate checklists\n'
