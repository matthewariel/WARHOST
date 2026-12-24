"""The page in a real browser. tests/ui/flows.mjs does the clicking, this file looks at what it did to the server."""
import json
import os
import subprocess

from checks import BOTH, check
from checks.mods import OSLO
from common import PATIENCE, Failed, Infra, expect
from rig import REPO

PACK = {"pack": "Highway to Oslo"}


def browse(rig, server, flow, **asked):
    """Runs one flow and passes its verdict on. Returns what the flow reported."""
    out = rig.out / "screenshots" / rig.check
    out.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run(["node", str(REPO / "tests/ui/flows.mjs"), flow, server.page.base, str(out), json.dumps(asked)],
                              capture_output=True, text=True, timeout=150 * PATIENCE, env={**os.environ, "NO_COLOR": "1"})
    except subprocess.TimeoutExpired:
        raise Failed(f"the browser flow {flow} did not finish within {150 * PATIENCE:.0f} s") from None
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        raise Infra(f"the browser flow {flow} gave no result: {done.stderr.strip()[-400:]}")
    result = json.loads(lines[-1])
    rig.pictures += [os.path.relpath(picture, rig.out) for picture in result["pictures"]]
    for note in result["notes"]:
        rig.note(note)
    if result["status"] == "infra":
        raise Infra(result["message"])
    expect(result["status"] != "fail", result["message"])
    if result["status"] == "known":
        rig.known = result["message"]
    return result


@check("ui-load", "The page opens in a browser, shows this server's lobby and calls no other address", BOTH)
def ui_load(rig):
    server = rig.server().start().ready()
    server.page.save(name='<b>Bold</b> & "quoted" 2v2')
    browse(rig, server, "load", name='<b>Bold</b> & "quoted" 2v2', map="_2x2_Hesse_2vs2_CONQ")


@check("ui-find-map", "Search, size and rule narrow the map list, and clearing them brings every map back")
def ui_find_map(rig):
    browse(rig, rig.server().start().ready(), "find-map")


@check("ui-save", "Picking a map, changing the match settings and Save write exactly that, and the match goes on", BOTH)
def ui_save(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    browse(rig, server, "save", name="From the browser", map="_2x3_Ripple_2vs2_DEST", opposition="PACT vs PACT",
           settings={"money": 1500, "time": 2400, "score": 4000, "income": 4, "upkeep": 5, "minimum": 2})
    settings = server.settings()
    want = {"ServerName": "From the browser", "Map": "_2x3_Ripple_2vs2_DEST", "CombatRule": "1", "GameType": "2", "InitMoney": "1500",
            "TimeLimit": "2400", "ScoreLimit": "4000", "IncomeRate": "4", "Upkeep": "5", "NbMaxPlayer": "4", "NbMinPlayer": "2"}
    for key, value in want.items():
        expect(settings.get(key) == value, f"variables.ini has {key} = {settings.get(key)!r}, not {value!r}")
    expect(server.game()["pid"] == before, "Save replaced the game process")


@check("ui-map-pack", "Turning a map pack on shows its maps, and picking one of them saves the map together with its mod")
def ui_map_pack(rig):
    server = rig.server().start().ready()
    chosen = browse(rig, server, "map-pack", **PACK)["chosen"]
    settings = server.settings()
    expect(settings["Map"] == chosen and settings.get("ModList", "").split("/")[0] == OSLO, f"variables.ini has {settings}")


@check("ui-restart", "Save and restart in the browser asks, and after Yes the game server runs again with the new settings", BOTH)
def ui_restart(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    browse(rig, server, "restart", name="Restarted by a click")
    server.ready()
    expect(server.game()["pid"] != before, "the page says restarted, and the old game process still runs")
    expect(server.loaded().get("ServerName") == "Restarted by a click", f"the game server loaded {server.loaded().get('ServerName')!r}")


@check("ui-cancel", "Cancel at the question before a restart changes nothing")
def ui_cancel(rig):
    server = rig.server().start().ready()
    before, text = server.game()["pid"], server.read()
    browse(rig, server, "cancel", name="Never saved")
    expect(server.game()["pid"] == before and server.read() == text, "Cancel still restarted the server or changed its settings")


@check("ui-unreadable", "A settings file nobody can read shows an error in the page and turns saving off")
def ui_unreadable(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", "this is not a setting\n")
    browse(rig, server, "unreadable")


@check("ui-lists", "The last entry of every list can be reached with the mouse wheel and clicked, from 1366x650 down to a phone", limit=300)
def ui_lists(rig):
    browse(rig, rig.server().start().ready(), "lists", **PACK)


@check("ui-accessibility", "axe-core finds no accessibility failure that is not on the list of known ones", limit=240)
def ui_accessibility(rig):
    browse(rig, rig.server().start().ready(), "accessibility", **PACK)


@check("ui-pictures", "Screenshots at 1440 and 390 pixels, where nothing is wider than the screen")
def ui_pictures(rig):
    browse(rig, rig.server().start().ready(), "pictures", **PACK)
