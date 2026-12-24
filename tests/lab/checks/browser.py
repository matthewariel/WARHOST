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


@check("ui-map-pack", "Picking a map of a pack switches the pack on, and both are saved")
def ui_map_pack(rig):
    server = rig.server().start().ready()
    chosen = browse(rig, server, "map-pack", **PACK)["chosen"]
    settings = server.settings()
    expect(settings["Map"] == chosen and settings.get("ModList", "").split("/")[0] == OSLO, f"variables.ini has {settings}")


@check("ui-restart", "Save and restart in the browser asks nothing when nobody is in, and the game server runs again with the new settings", BOTH)
def ui_restart(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    browse(rig, server, "restart", name="Restarted by a click")
    server.ready()
    expect(server.game()["pid"] != before, "the page says restarted, and the old game process still runs")
    expect(server.loaded().get("ServerName") == "Restarted by a click", f"the game server loaded {server.loaded().get('ServerName')!r}")


@check("ui-cancel", "With people in, a restart asks first and names how many. Cancel changes nothing")
def ui_cancel(rig):
    server = rig.server(stub=True)
    server.play(3)
    server.start().ready()
    before, text = server.game()["pid"], server.read()
    browse(rig, server, "cancel", name="Never saved", players=3)
    expect(server.game()["pid"] == before and server.read() == text, "Cancel still restarted the server or changed its settings")


@check("ui-stop-start", "Stop and Start in the browser stop and start the real game server", BOTH)
def ui_stop_start(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    browse(rig, server, "stop-start")
    expect(server.game()["pid"] != before, "the old game process still runs")
    expect(server.told("state")["state"] == "lobby", "the server is not in its lobby again")


@check("ui-five-servers", "Five real servers on one page: one sign-in, one stopped and another changed, all from the page of the first", limit=300)
def ui_five_servers(rig):
    servers = rig.neighbourhood(5, env={"WEB_PASSWORD": "one for all"})
    for number, server in enumerate(servers, 1):
        server.write("variables.ini", f"ServerName = Evening {number}\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\n")
        server.start()
    for server in servers:
        server.ready(120)
    browse(rig, servers[0], "several", password="one for all", ports=[server.web_port for server in servers], stop=servers[1].web_port,
           rename=servers[3].web_port, name="Changed from afar")
    servers[1].becomes("stopped", 10)
    expect(servers[3].settings()["ServerName"] == "Changed from afar", f"the fourth server is called {servers[3].settings()['ServerName']}")


@check("ui-broken-file", "A line in variables.ini that stops the game server is named in the page, and a save mends it")
def ui_broken_file(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", "this is not a setting\n" + server.read())
    browse(rig, server, "broken-file", name="Mended")
    expect(server.settings()["ServerName"] == "Mended", f"variables.ini has {server.settings()}")
    server.again().ready()


@check("ui-lists", "The last entry of every list can be reached with the mouse wheel and clicked, from 1366x650 down to a phone", limit=300)
def ui_lists(rig):
    browse(rig, rig.server().start().ready(), "lists", **PACK)


@check("ui-accessibility", "axe-core finds no accessibility failure, and the keyboard reaches the maps", limit=240)
def ui_accessibility(rig):
    browse(rig, rig.server().start().ready(), "accessibility", **PACK)


@check("ui-pictures", "Screenshots at 1440 and 390 pixels, where nothing is wider than the screen")
def ui_pictures(rig):
    browse(rig, rig.server().start().ready(), "pictures", **PACK)
