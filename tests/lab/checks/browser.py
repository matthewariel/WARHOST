"""The page in a real browser. tests/ui/flows.mjs does the clicking, this file looks at what it did to the server."""
import json
import os
import re
import subprocess

from checks import BOTH, check
from checks.mods import OSLO, lobby
from checks.several import expect_same, fill
from checks.starting import SEED
from checks.switching import UNKNOWN
from common import Infra, expect
from rig import REPO, docker

PACK = {"pack": "Highway to Oslo"}


def browse(rig, server, flow, acts=None, **asked):
    """Runs one flow and passes its verdict on. Returns what the flow reported.

    `acts` has what the flow may ask the lab to do in between: name -> function."""
    out = rig.out / "screenshots" / rig.check
    out.mkdir(parents=True, exist_ok=True)
    browser = subprocess.Popen(["node", str(REPO / "tests/ui/flows.mjs"), flow, server.page.base, str(out), json.dumps(asked)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "NO_COLOR": "1"})
    result, noise = None, []
    try:
        # The time limit of the check ends this loop when the browser hangs.
        for line in browser.stdout:
            said = json.loads(line) if line.startswith("{") else noise.append(line)
            if said and "do" in said:
                acts[said["do"]]()
                browser.stdin.write("done\n")
                browser.stdin.flush()
            elif said:
                result = said
    finally:
        browser.kill()
        browser.communicate()
    if not result:
        raise Infra(f"the browser flow {flow} gave no result: {''.join(noise).strip()[-400:]}")
    rig.pictures += [os.path.relpath(picture, rig.out) for picture in result["pictures"]]
    for note in result["notes"]:
        rig.note(note)
    if result["status"] == "infra":
        raise Infra(result["message"])
    expect(result["status"] != "fail", result["message"])
    return result


@check("ui-load", "The page opens in a browser, shows this server's lobby and calls no other address. It has five places. With the Settings Folder "
       "of one server it has that one, and says how to get five", BOTH)
def ui_load(rig):
    for layout in ("many", "one"):
        server = rig.server(layout, layout=layout).start().ready()
        server.page.save(name='<b>Bold</b> & "quoted" 2v2')
        browse(rig, server, "load", name='<b>Bold</b> & "quoted" 2v2', map=SEED["Map"],
               places=[server.game_port + number for number in range(5 if layout == "many" else 1)], hint=layout == "one")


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


@check("ui-set-up", "A new install in the browser: the example says what it is and is off, a free place gets a server with a nickname and Auto start, "
       "and that one alone is back after an update", BOTH, limit=300)
def ui_set_up(rig):
    server = rig.server(layout="many").start(fresh=True).answering()
    free = server.game_port + 1
    browse(rig, server, "set-up", first=server.game_port, free=free, name="Made in the browser", nickname="For the club")
    server.lobby(port=free)
    expect(sorted(server.games()) == [free], f"game servers run on {sorted(server.games())}")
    expect(server.loaded(free).get("ServerName") == "Made in the browser", f"the game server loaded {server.loaded(free).get('ServerName')!r}")
    state = server.told("state", free)
    expect(state["nickname"] == "For the club" and state["auto_start"], f"the new server has nickname {state['nickname']!r} and Auto start {state['auto_start']}")
    server.replace().answering()
    server.lobby(port=free)
    expect(sorted(server.games()) == [free], f"after an update these run: {sorted(server.games())}")


@check("ui-five-servers", "Five real servers on one page: one sign-in, one stopped, one stopped and started again on its tile, and another changed", limit=300)
def ui_five_servers(rig):
    server = rig.server(layout="many", env={"WEB_PASSWORD": "one for all"})
    ports = fill(server, 5)
    server.start()
    for port in ports:
        server.lobby(120, port)
    before = server.games()
    browse(rig, server, "several", password="one for all", ports=ports, stop=ports[1], again=ports[4], rename=ports[3], name="Changed from its tile")
    server.becomes("stopped", 10, ports[1])
    expect(server.game(ports[4])["pid"] != before[ports[4]]["pid"], "the fifth server was not stopped and started")
    expect_same(server, before, (ports[0], ports[2], ports[3]), "when others were stopped and changed")
    names = [server.settings(port)["ServerName"] for port in ports]
    expect(names == ["Alpha", "Bravo", "Charlie", "Changed from its tile", "Echo"], f"the servers are called {names}")


@check("ui-stop-with-people", "Stop with people in asks first. Each of the three answers does what it says, and waiting ends the server once the last one has left", limit=300)
def ui_stop_with_people(rig):
    server = rig.server(stub=True)
    server.play(3)
    server.start().ready()
    browse(rig, server, "stop-with-people", {"everyone leaves": lambda: server.play(0), "four play a match": lambda: server.play(4, state=1)})
    expect(server.told("state")["state"] == "stopped" and server.game() is None, "a game process still runs")


@check("ui-next-map", "During a match the next map is picked, waits until everyone has left, and then plays. Nobody has to watch for that moment", BOTH, limit=300)
def ui_next_map(rig):
    server = rig.server(stub=True)
    server.play(4, state=1)
    server.start().ready()
    before = server.game()["pid"]
    browse(rig, server, "next-map", {"everyone leaves": lambda: server.play(0)}, map="_2x3_Ripple_2vs2_DEST")
    server.becomes("lobby")
    expect(server.game()["pid"] != before and server.settings()["Map"] == "_2x3_Ripple_2vs2_DEST", f"variables.ini has {server.settings()}")


@check("ui-prepared", "A stopped server gets another map and starts with it, in one press", BOTH)
def ui_prepared(rig):
    server = rig.server().start().ready()
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    browse(rig, server, "prepared", map="_2x3_Ripple_2vs2_DEST")
    server.ready()
    expect(server.loaded().get("Map") == "_2x3_Ripple_2vs2_DEST", f"the game server loaded {server.loaded()}")


@check("ui-failed-start", "A server that cannot start says why and where to repair it, and a game that ends by itself is named with the time and comes back")
def ui_failed_start(rig):
    server = rig.server()
    server.write("variables.ini", lobby(UNKNOWN))
    server.steam.away()
    server.start()
    server.answering()
    server.becomes("failed")
    browse(rig, server, "failed", {"the game dies": server.kill}, mod=UNKNOWN)
    expect(not server.settings().get("ModList"), f"variables.ini still has ModList {server.settings().get('ModList')}")


@check("ui-mod-update", "A mod update that waits for people to leave is shown with both versions, and Restart now brings it")
def ui_mod_update(rig):
    server = rig.server(stub=True, env={"WARHOST_MOD_CHECK": "10", "WARHOST_EMPTY_FOR": "15"})
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 14, 1000)
    server.play(2)
    server.start().ready()
    server.steam.publish(OSLO, 17, 2000)
    browse(rig, server, "mod-update", mod="Highway to Oslo", now=14, next=17)
    expect(server.settings()["ModList"].split("/")[1:] == ["17"], f"variables.ini has {server.settings()['ModList']}")


@check("ui-against-ai", "Players vs AI set up in the browser with a deck: the real game server fills the lobby with computer players on the other side", BOTH)
def ui_against_ai(rig):
    deck = json.loads(rig.sh("cat /server/warhost/sample_decks.json"))["1"][0]["deckContent"]  # Eugen's sample, from the image
    server = rig.server().start().ready()
    browse(rig, server, "against-ai", deck=deck)
    loaded = server.loaded()
    expect(loaded.get("NbPlayersAndIA") == "6", f"the server opened as {loaded}")
    sides = set(re.findall(r'^Client \d+ variable PlayerAlliance set to "(\d)"', server.logs().rsplit("Overriding Server Properties", 1)[-1], re.M))
    expect(sides == {"1"}, f"people play NATO, and the computer plays on side {sides}, not on side 1")
    expect(server.told("state")["running"]["decks"]["1"][0]["deckContent"] == deck, "the deck did not arrive")


@check("ui-two-owners", "Two people change the same server at once: both see it, nothing is overwritten in silence, and either side can be kept")
def ui_two_owners(rig):
    server = rig.server().start().ready()
    browse(rig, server, "two-owners", name="From the other one")
    settings = server.settings()
    want = {"ServerName": "From the other one", "ScoreLimit": "4000", "Upkeep": "7", "IncomeRate": "0"}
    expect({key: settings.get(key) for key in want} == want, f"variables.ini has {settings}")


@check("ui-gone-and-back", "When WARHOST or its engine does not answer, the page says so, shows no old numbers and offers nothing. "
       "It recovers by itself, and unsaved changes outlive that and a reload", limit=240)
def ui_gone_and_back(rig):
    server = rig.server(stub=True)
    server.play(2)
    server.start().ready()
    browse(rig, server, "gone-and-back", {
        "the machine hangs": lambda: docker("pause", server.container), "the machine goes on": lambda: docker("unpause", server.container),
        "the engine is gone": lambda: server.exec("mv", "/run/warhost/control.sock", "/run/warhost/away"),
        "the engine is back": lambda: server.exec("mv", "/run/warhost/away", "/run/warhost/control.sock"),
    }, name="Typed and not saved", trouble=True)
    expect(server.settings()["ServerName"] == "Typed and not saved", "the change never reached the server")


@check("ui-broken-file", "A line in variables.ini that stops the game server is named in the page, and a save mends it")
def ui_broken_file(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", "this is not a setting\n" + server.read())
    browse(rig, server, "broken-file", name="Mended")
    expect(server.settings()["ServerName"] == "Mended", f"variables.ini has {server.settings()}")
    server.again().ready()


@check("ui-lists", "The last entry of every list can be reached and used with the mouse wheel, a finger and the keyboard, from 1366x650 down to a phone", limit=420)
def ui_lists(rig):
    browse(rig, rig.server().start().ready(), "lists", **PACK)


@check("ui-accessibility", "axe-core finds no accessibility failure, and the keyboard reaches the maps", limit=240)
def ui_accessibility(rig):
    browse(rig, rig.server().start().ready(), "accessibility", **PACK)


@check("ui-looks", "All ten looks can be chosen, are remembered, and have nothing for axe-core to find", limit=420)
def ui_looks(rig):
    browse(rig, rig.server().start().ready(), "looks")


@check("ui-pictures", "Screenshots at 1440 and 390 pixels, where nothing is wider than the screen")
def ui_pictures(rig):
    browse(rig, rig.server().start().ready(), "pictures", **PACK)
