#!/usr/bin/env python3
"""Shows that the page tests notice a broken page: breaks a copy of webui/ and expects red.

    python3 tests/ui/prove.py [--only WORDS] [--jobs 3]
    python3 tests/ui/prove.py --fits     only whether every fault still fits the code, in a moment. scripts/check_repo.sh does it

Each entry is a fault as it can happen in an ordinary change, with the group of scripts/check_page.sh that has to notice it.
Exit 0 when every fault was caught, 1 when one got through, 2 when an entry no longer fits the code. Too long for every push.
Three faults at a time, each with a copy of the page. After a rewrite of the page, write the same faults for the new code.
"""
import argparse
import concurrent.futures
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

REPO = pathlib.Path(__file__).resolve().parents[2]

# What an owner would suffer, [browser and] group, [(file, old text, new text)]
FAULTS = [
    ("Stop on a tile stops the server on show, not the one of the tile", "two",
     [("webui/js/servers.js", 'const send = (server, name, body) => post("/api/s/" + server.port', 'const send = (server, name, body) => post("/api/s/" + (name === "stop" ? page.current : server).port')]),
    ("the button for the large map does nothing", "controls",
     [("webui/js/plate.js", '  byId("enlarge").addEventListener("click", openLarge);\n', '')]),
    ("Undo leaves everything as it is", "controls",
     [("webui/js/servers.js", 'Object.assign(server, { draft: copyOf(server.base), sent: null, mistakes', 'Object.assign(server, { sent: null, mistakes')]),
    ("Stop when everyone has left stops at once", "start",
     [("webui/js/servers.js", 'send(server, "stop", { when: "empty" })', 'send(server, "stop", { when: "now" })')]),
    ("the chosen look is forgotten", "browser",
     [("webui/js/appearance.js", 'try { localStorage.setItem("warhost-look"', 'try { sessionStorage.setItem("warhost-look"')]),
    ("unsaved changes are lost at a reload", "browser",
     [("webui/js/main.js", '  keepDrafts();\n', '')]),
    ("a new button without a test", "controls",
     [("webui/index.html", '<span id="wh-version">', '<button type="button" id="brand-new">New</button><span id="wh-version">')]),
    ("the right arrow jumps over a map", "keyboard",
     [("webui/js/wall.js", 'ArrowRight: () => at + 1', 'ArrowRight: () => at + 2')]),
    ("the question takes an answer while a save is on its way, and nothing happens", "trouble",
     [("webui/js/question.js", 'disabled: Boolean(off), ', '')]),
    ("Undo takes the changes of the other servers too", "two",
     [("webui/js/servers.js", 'export function undo(server) {\n', 'export function undo(server) {\n  for (const one of servers) if (one.base) one.draft = copyOf(one.base);\n')]),
    ("opening another server drops the changes of the one before", "walker",
     [("webui/js/actions.js", '  page.current = server;\n', '  if (page.current !== server && page.current.base) servers.undo(page.current);\n  page.current = server;\n')]),
    ("a slow WARHOST is called silent", "early",
     [("webui/js/servers.js", '  if (silent && page.current && page.current.stateAskedAt && askedAt - page.current.stateAskedAt < 3 * EVERY) return;\n', '')]),
    ("zones have the colour of the other side", "wall",
     [("webui/js/sheet.js", 'nearest(pact, x, y) - nearest(nato, x, y)', 'nearest(nato, x, y) - nearest(pact, x, y)')]),
    ("a long start counts from its middle only", "wall",
     [("webui/js/sheet.js", '(start.d ? outline(start) : [[start.x, start.y]])', '[[start.x, start.y]]')]),
    ("the large view explains starts that are not there", "wall",
     [("webui/js/large.js", 'legend.hidden = !sheetOf(map)?.spawns.length', 'legend.hidden = !sheetOf(map)')]),
    ("a word is written over another one", "pictures mods",
     [("webui/app.css", '.mod-id .by', '.mod-id .by { margin-top: -14px; } .mod-id .by')]),
    ("the symbol of a state is missing", "pictures evening",
     [("webui/index.html", '<symbol id="g-match"', '<symbol id="g-lost"')]),
    ("the stylesheet with the colours is gone", "pictures stopped",
     [("webui/index.html", '<link rel="stylesheet" href="/themes.css">', '')]),
    ("the foot of a running server lost its colour", "pictures evening",
     [("webui/app.css", '.tile.live .t-foot { background: var(--live); color: var(--on-live);', '.tile.live .t-foot {')]),
    ("the save bar lost its place", "pictures unsaved",
     [("webui/app.css", '.dock { position: fixed; left: 0;', '.dock { left: 0;')]),
    ("a green is slightly different", "pictures evening",
     [("webui/themes.css", '--live: #2a6b43', '--live: #327950')]),
    ("the font did not come with the image", "pictures stopped",
     [("webui/app.css", '/fonts/encode-sans.woff2', '/fonts/lost.woff2')]),
    ("the tick in Appearance is gone", "pictures appearance",
     [("webui/index.html", '<symbol id="g-tick"', '<symbol id="g-tock"')]),
    ("the buttons of the save bar moved by 4 px", "pictures unsaved",
     [("webui/app.css", '.dock .acts { display: flex; gap: 8px; }', '.dock .acts { display: flex; gap: 12px; }')]),
    ("the legend of the large map is gone", "pictures large map",
     [("webui/js/large.js", 'legend.hidden = !sheetOf(map)?.spawns.length;', 'legend.hidden = true;')]),
    ("the columns of the mods collapse", "pictures mods",
     [("webui/app.css", '.mods .l-head, .mod { grid-template-columns:', '.mods .l-head { grid-template-columns:')]),
    ("the sign-in page lost its map", "pictures sign-in",
     [("webui/app.css", '.gate .cover { position: absolute; inset: 0; width: 100%; height: 100%;', '.gate .cover { position: absolute; inset: 0; width: 0; height: 100%;')]),
    ("a hairline between the rules is gone", "pictures rules",
     [("webui/app.css", 'gap: 1px; background: var(--hair); border: 1.5px solid var(--rule);', 'gap: 0; background: var(--hair); border: 1.5px solid var(--rule);')]),
    ("the zones on the maps are not drawn", "pictures lobby",
     [("webui/app.css", '.map .z-line { fill: none; stroke: var(--over);', '.map .z-line { fill: none; stroke: none;')]),
    ("the tabs of a phone leave a slit under the strip", "pictures among the maps",
     [("webui/app.css", 'top: calc(var(--strip-now) - 2px); z-index: 10;', 'top: var(--strip-now); z-index: 10;')]),
    ("a button on a tile lies on the state at 1024 px", "pictures unsaved",
     [("webui/app.css", ' .go.long { width: 5.75rem; }', '')]),
    ("the filters are wider than a small phone", "pictures stopped",
     [("webui/app.css", '.filters .seg label { flex: 1; padding: 4px; min-width: 0; }', '.filters .seg label { flex: 1; padding: 4px; min-width: 74px; }')]),
    ("a list on a phone cuts its words off", "pictures stopped",
     [("webui/app.css", 'text-overflow: ellipsis; }\n', '}\n'),
      ("webui/app.css", 'minmax(0, 1fr) minmax(0, 1fr); gap: 8px 10px;', 'minmax(0, 1.25fr) minmax(0, 1fr); gap: 8px 10px;')]),
    ("words of a button are cut off", "pictures question",
     [("webui/app.css", '.ask .btn { min-height: 46px; }', '.ask .btn { min-height: 46px; width: 92px; overflow: hidden; white-space: nowrap; }')]),
    ("large letters do not get the layout of a phone", "pictures evening",
     [("webui/app.css", '@media (max-width: 53.75em) {', '@media (max-width: 860px) {')]),
    ("a long notice pushes the question off the screen", "pictures question",
     [("webui/app.css", '.ask .acts { flex-direction: column; }', '.ask .acts { flex-direction: column; padding-bottom: 700px; }')]),
    ("copying works only over https", "save",
     [("webui/js/dom.js", 'try { done = document.execCommand("copy"); }', 'try { done = false; }')]),
    ("the page needs a function that a browser has only over https", "engines",
     [("webui/js/main.js", 'build();\nhello();', 'crypto.randomUUID();\nbuild();\nhello();')]),
    ("the page needs a function that only Chromium has", "webkit engines",
     [("webui/js/wall.js", 'else byId("wall").dataset.complete', 'else navigator.connection.effectiveType.length, byId("wall").dataset.complete')]),
    ("the page needs a function that Firefox does not have", "firefox keyboard",
     [("webui/js/main.js", 'function setTab(tab, focus) {', 'function setTab(tab, focus) {\n  byId("tab-" + tab).scrollIntoViewIfNeeded();')]),
    ("an iPhone zooms into fields with small letters", "webkit engines",
     [("webui/app.css", 'button, input, select { font: inherit;', 'button, input, select { font: inherit; font-size: 14px;')]),
    ("an iPhone zooms at a double tap", "webkit engines",
     [("webui/app.css", '{ touch-action: manipulation; }', '{ }')]),
    ("an old browser gets an empty page and no word", "firefox engines",
     [("webui/look.js", 'if (isOld) addEventListener', 'if (false) addEventListener')]),
    ("the save bar runs under the camera", "engines",
     [("webui/app.css", 'padding: 10px var(--gut-r) calc(10px + env(safe-area-inset-bottom, 0px)) var(--gut-l); --focus: var(--on-rev);', 'padding: 10px 16px; --focus: var(--on-rev);')]),
    ("the large map as wide as before, under the camera", "engines",
     [("webui/app.css", '.large { width: calc(100vw - var(--gut-l) - var(--gut-r)); } ', '')]),
    ("tiles that get the focus stay out of sight", "firefox keyboard",
     [("webui/js/tiles.js", 'scrollTo({ top: 0, behavior: "instant" }); });', '0; });')]),
    ("lists asked for twice", "firefox engines",
     [("webui/index.html", 'href="/scenarios.json" as="fetch" crossorigin', 'href="/scenarios.json" as="fetch"')]),
    ("a double tap is not held back", "firefox taps",
     [("webui/js/actions.js", 'quietUntil = performance.now() + 600;', 'quietUntil = 0;')]),
    ("the panel waits for a click an iPhone never sends", "webkit engines",
     [("webui/js/appearance.js", '"pointerdown"', '"click"')]),
    ("an impatient second press stops the server", "start",
     [("webui/js/words.js", 'CALM = 2500', 'CALM = 300')]),
    ("Set up stops the slot instead of making a server", "slots",
     [("webui/js/actions.js", 'if (act.key === "create") setUp(server, button);', 'if (act.key === "create") servers.stop(server);')]),
    ("a tap that only opens an empty slot makes a server", "slots",
     [("webui/js/actions.js", 'export function openServer(server) {\n', 'export function openServer(server) {\n  if (servers.isEmpty(server)) servers.create(server);\n')]),
    ("an empty slot says that it is in its lobby", "slots",
     [("webui/js/words.js", 'case "empty":\n', 'case "nothing":\n')]),
    ("empty slots are counted as servers", "slots",
     [("webui/js/tiles.js", 'setUp().map((server) => wordsOf(server))', 'servers.map((server) => wordsOf(server))')]),
    ("the first Start of the example puts it online under its own name", "slots",
     [("webui/js/actions.js", 'server.now.example && !server.toldExample', 'false')]),
    ("a first visit shows a stopped server while another one runs", "slots",
     [("webui/js/main.js", 'servers.find(isUp) || ', '')]),
    ("a slot whose port is taken offers Set up", "states",
     [("webui/js/words.js", ' || (state === "empty" && server.now.problem)) return null;', ') return null;')]),
    ("a server that another container runs has a Start button", "states",
     [("webui/js/words.js", 'if (["closed", "no_answer"', 'if (["no_answer"')]),
    ("each empty slot has a row of its own on a phone", "sizes",
     [("webui/js/tiles.js", 'shared = phone.matches && servers.some(isEmpty)', 'shared = false')]),
    ("Start gets no click when it is pressed right after a nickname was typed", "leaving",
     [("webui/js/strip.js", '  if (actsNow === actsKey) return;\n', '')]),
    ("Save gets no click when leaving the field changes the list beside it", "leaving",
     [("webui/js/savebar.js", 'if (parts && actsNow === actsKey && dock', 'if (false && dock')]),
    ("Save and start on another tile does nothing and says nothing", "two",
     [("webui/js/servers.js", 'if (server !== page.current) server.told = { title: "Nothing', 'if (false) server.told = { title: "Nothing')]),
    ("a refused nickname is swallowed by the press that opens another server", "leaving",
     [("webui/js/actions.js", '!uncertain && !(told && told.field)', '!uncertain')]),
    ("an empty slot says that something is wrong with a server it does not have", "states",
     [("webui/js/notices.js", 'server.now.problem && !isEmpty(server)', 'server.now.problem')]),
    ("a nickname lands on the server that was opened with the next tap", "about",
     [("webui/js/about.js", 'change(owner, "nickname", value)', 'change(page.current, "nickname", value)')]),
    ("an older answer turns a nickname and Auto start back", "about",
     [("webui/js/servers.js", '({ ...server.about, ...server.wish })', 'server.about')]),
    ("a nickname is not saved when the field is left", "leaving",
     [("webui/js/about.js", '    if (isTyped) keep();\n    owner = null;', '    owner = null;')]),
    ("a nickname from another device is written over what somebody types", "about",
     [("webui/js/about.js", 'if (!owner && field.value !== nickname)', 'if (field.value !== nickname)')]),
    ("Escape keeps the nickname that was typed", "about",
     [("webui/js/about.js", 'e.key === "Escape"', 'e.key === "Backspace"')]),
    ("a nickname whose answer got lost is dropped without a word", "about",
     [("webui/js/servers.js", 'else server.told = { field, title', 'else server.lost = { field, title')]),
    ("the second of two quick nicknames never gets sent", "about",
     [("webui/js/servers.js", '  sendWishes(server); // what the owner has changed since then has not been sent yet\n', '')]),
    ("friends get the nickname to look for in the server list", "about",
     [("webui/js/servers.js", 'export const publicName = (server) => saved(server).serverName;', 'export const publicName = (server) => nameOf(server);')]),
    ("after Stop nothing says that the server comes back with the container", "about",
     [("webui/js/words.js", 'return isResting(server) ? "Off for now.', 'return false ? "Off for now.')]),
    ("an iPhone zooms into the nickname", "about",
     [("webui/app.css", '.about .text { min-height: 40px;', '.about .text { font-size: var(--t-s); min-height: 40px;')]),
    ("the name players see is gone from a tile with a nickname", "pictures evening",
     [("webui/js/tiles.js", 'tile.under.hidden = !under;', 'tile.under.hidden = true;')]),
    ("the server name at the top: the tick saves the picked map as well", "name",
     [("webui/js/servers.js", 'const stored = { ...copyOf(server.base), serverName: server.draft.serverName };', 'const stored = copyOf(server.draft);')]),
    ("the server name at the top: the cross leaves what was typed as a change", "name",
     [("webui/js/naming.js", 'if (open.isTyped) server.draft.serverName =', 'if (!open.isTyped) server.draft.serverName =')]),
    ("the server name at the top: a map pack stays on for a map that was dropped again", "name",
     [("webui/js/settings.js", '  if (mine.auto) result.auto = mine.auto.filter((id) => !isOn(theirs, id));\n', '')]),
    ("the sizes of a large map come back on a small one", "rules",
     [("webui/js/settings.js", 'if (mine.sizes && result.setup !== theirs.setup)', 'if (mine.sizes)')]),
    ("the server name at the top: a double click on the pencil closes the field again", "name",
     [("webui/js/naming.js", '    hushHere();\n', '')]),
    ("the server name at the top: the pencil does nothing right after a nickname was typed", "name",
     [("webui/js/naming.js", '  byId("name-edit").addEventListener("mousedown", (e) => e.preventDefault());\n', '')]),
    ("the server name at the top: the field opens by itself once an empty slot has a server", "name",
     [("webui/js/naming.js", 'if (page.naming && (page.naming !== server || isEmpty(server) || isClosed(server)))', 'if (page.naming && page.naming !== server)')]),
    ("the server name at the top: players are said to see a name that waits for the next start", "name",
     [("webui/js/about.js", 'isUp(server) ? facing(server).serverName : publicName(server)', 'publicName(server)')]),
    ("the server name at the top: a phone does not show the name that waits", "name",
     [("webui/js/naming.js", 'classList.toggle("waits", says.startsWith("From"))', 'classList.toggle("waits", false)')]),
    ("the server name at the top: typing far down moves the page up", "name",
     [("webui/app.css", 'html:has(#name-edit:focus, #naming :focus) { scroll-padding-top: 0; }', '')]),
    ("unsaved changes are dropped while WARHOST is silent", "container",
     [("webui/js/servers.js", 'if (isGone(tile)) clear(server);', 'if (isGone(tile) || tile.state === "no_answer") clear(server);')]),
    ("a newer WARHOST is never mentioned", "container",
     [("webui/js/notices.js", 'else if (page.updated)', 'else if (page.newer)')]),
    ("nobody learns that the container has room for five", "container",
     [("webui/js/container.js", 'else if (page.layout === "one")', 'else if (page.layout === "single")')]),
    ("other containers are not mentioned", "container",
     [("webui/js/container.js", 'if (page.others.length) slips', 'if (page.other) slips')]),
]


def play(copy, run):
    """The first failed check, or "" when all passed. The rest of the run is not waited for."""
    browser, _, group = run.partition(" ") if run.split(" ")[0] in ("firefox", "webkit") else ("chromium", "", run)
    words = ["pictures", group.partition(" ")[2]] if group.startswith("pictures ") else [group]
    running = subprocess.Popen(["sh", "scripts/check_page.sh", *words], cwd=copy, env={**os.environ, "PAGE_BROWSER": browser},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    said = []
    try:
        for line in running.stdout:
            said.append(line)
            if line.startswith("FAIL"):
                return line[4:].strip()
        if running.wait() != 0:
            raise RuntimeError("the test did not run:\n" + "".join(said[-20:]))
        return ""
    finally:
        if running.poll() is None:
            os.killpg(running.pid, signal.SIGTERM)
            running.wait()


def main():
    options = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    options.add_argument("--only", default="", help="only the faults with these words in their name")
    options.add_argument("--jobs", type=int, default=3, help="how many faults at a time, 3 when nothing is said")
    options.add_argument("--fits", action="store_true", help="plant nothing, only see whether each fault still fits the code")
    given = options.parse_args()
    only = given.only
    chosen = [fault for fault in FAULTS if only in fault[0]]
    stale = [f"{what}: {file} no longer has {old!r}" for what, _, edits in chosen for file, old, _ in edits if old not in (REPO / file).read_text()]
    if stale or not chosen:
        print("\n".join(stale) or f"no fault has {only!r} in its name", file=sys.stderr)
        return 2
    if given.fits:
        print(f"all {len(chosen)} faults fit the code")
        return 0
    missed, places, one_line = [], threading.local(), threading.Lock()
    with tempfile.TemporaryDirectory(prefix="warhost-prove-", dir="/var/tmp") as folder:
        def try_one(fault):
            what, run, edits = fault
            if not hasattr(places, "copy"):
                copy = places.copy = pathlib.Path(tempfile.mkdtemp(dir=folder))
                for part in ("scripts", "tests", "warhost"):
                    shutil.copytree(REPO / part, copy / part, symlinks=True, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
                (copy / "tests/ui/node_modules").symlink_to(REPO / "tests/ui/node_modules")
            copy = places.copy
            shutil.rmtree(copy / "webui", ignore_errors=True)
            shutil.copytree(REPO / "webui", copy / "webui")
            for file, old, new in edits:
                (copy / file).write_text((copy / file).read_text().replace(old, new))
            began = time.monotonic()
            red = play(copy, run)
            with one_line:
                print(f"{'caught' if red else 'MISSED'}  {what}  ({run}, {time.monotonic() - began:.0f} s)" + (f"\n        {red[:200]}" if red else ""), flush=True)
                if not red:
                    missed.append(what)

        # On most machines WebKit runs in Docker, and there only one run at a time can go. So its faults have a queue of their own.
        def queue_of(fault):
            return webkit if fault[1].startswith("webkit") else pool
        with concurrent.futures.ThreadPoolExecutor(given.jobs) as pool, concurrent.futures.ThreadPoolExecutor(1) as webkit:
            for done in [queue_of(fault).submit(try_one, fault) for fault in chosen]:
                done.result()
    print(f"\n{len(chosen) - len(missed)} of {len(chosen)} faults were caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
