"""From an old release to this image, from several containers to one, and back again."""
import json

from checks import BOTH, check
from checks.mods import OSLO, RAMSTEIN, loads, lobby
from checks.starting import own_files, states
from common import expect, wait_for
from rig import PUBLIC_IP


@check("upgrade-stuck-mod", "A folder from the old release, whose mod number stopped moving, is followed again after the update", BOTH, needs_old=True)
def upgrade_stuck_mod(rig):
    server = rig.server(image=rig.upgrade_from)
    server.write("variables.ini", lobby(OSLO, "From the old release"))
    server.steam.publish(OSLO, 14, 1000)
    server.start().ready()
    server.steam.publish(OSLO, 17, 2000)
    server.again().ready()
    stuck = server.loaded().get("ModList")
    rig.note(f"the old release loaded {stuck} while Steam had 17")
    before = server.settings()
    server.replace(rig.image)
    server.ready()
    loads(server, f"{OSLO}/17", "after the update")
    after = server.settings()
    expect({**after, "ModList": ""} == {**before, "ModList": ""}, f"the update changed other settings: {before} to {after}")
    expect(server.page.lobby()["name"] == "From the old release", "the page shows another name")


@check("rollback", "The old release still runs on a folder that this image has used, with the same lobby", needs_old=True)
def rollback(rig):
    server = rig.server(layout="one")
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 17, 1000)
    server.start().ready()
    reply = server.page.save_and_restart(name="[EU] Going back", money=1500)
    expect(reply.ok, f"the save was refused: {reply.error}")
    server.ready()
    server.replace(rig.upgrade_from)
    server.ready()
    loaded = server.loaded()
    expect(loaded.get("ServerName") == "[EU] Going back" and loaded.get("ModList") == f"{OSLO}/17", f"the old release loaded {loaded}")
    expect(server.page.lobby()["money"] == 1500, "the old page shows other settings")
    reply = server.page.save_and_restart(name="Back again")
    expect(reply.ok, f"the old page could not save: {reply.error}")
    server.ready()
    server.replace(rig.image)
    server.ready()
    expect(server.loaded().get("ServerName") == "Back again", "the way forward again lost the name")


@check("auto-start-after-update", "The update turns Auto start on for every server that ran with its container, and leaves one off that its owner had stopped. "
       "The owner's own choice outlives a visit to the old release", BOTH, needs_old=True)
def auto_start_after_update(rig):
    old_run, stopped = {".warhost-status": "GameState=0\n"}, {"warhost.json": '{"wanted": "stopped"}'}
    cases = (("never-asked", {}, True), ("of-the-old-release", old_run, True), ("stopped-then-old-release", {**old_run, **stopped}, True),
             ("stopped-in-a-dev-build", stopped, False), ("unreadable", {"warhost.json": '{"auto_start": tr'}, False))
    servers = []
    for name, files, on in cases:
        server = rig.server(name, layout="one", stub=True)
        for file, text in {"variables.ini": lobby("", name), **files}.items():
            server.write(file, text)
        servers.append((server.start(fresh=True), on))
    # A folder nobody has asked about yet, among those for five.
    found = rig.server("found", layout="many", stub=True)
    found.write("variables.ini", lobby("", "found"))
    servers.append((found.start(fresh=True), False))
    for server, on in servers:
        server.ready() if on else server.answering()
        state = server.told("state")
        expect((state["auto_start"], state["state"]) == (on, "lobby" if on else "stopped"), f"{server.name}: Auto start is {state['auto_start']}, and the server is {state['state']}")
        expect(json.loads(server.read("warhost.json")).get("auto_start") is on, f"{server.name}: warhost.json has {server.read('warhost.json')}")
        expect(state["saved"]["serverName"] == server.name, f"{server.name}: its name is {state['saved']['serverName']}")
    chosen = servers[0][0]
    chosen.told("about", auto_start=False)
    chosen.replace(rig.last_single).ready()
    wait_for(chosen.status_text, 30, "the old release writing its status")
    chosen.replace(rig.image).answering()
    expect(chosen.told("state")["state"] == "stopped" and not chosen.game(), "the owner had turned Auto start off, and the update has started the server")


@check("several-become-one", "Containers of the old release become one: after the update and with the Settings Folder one step up, the first one runs all servers "
       "with their names, maps, mods, pins and ports, and nothing was copied or moved", BOTH, limit=300, needs_old=True)
def several_become_one(rig):
    first = rig.at_home("first", image=rig.last_single)
    # As docker-compose.yml had it, and one whose owner has changed only the port later on.
    second = rig.at_home("second", 1, image=rig.last_single, folder="first", home="10401", env={"EUGEN_LOGIN": "ANOTHER_LOGIN"})
    third = rig.at_home("third", 7, image=rig.last_single, folder="first", home="10402/settings")
    every = (first, second, third)
    text = {first: lobby(f"{OSLO}/9", "[EU] First"), second: lobby(RAMSTEIN, "Second").replace("_2x2_Hesse_2vs2_CONQ", "_2x2_Ramstein_Conquest"),
            third: lobby("", "Third").replace("_2x2_Hesse_2vs2_CONQ", "_2x3_Ripple_2vs2_DEST")}
    for server in every:
        first.homes[server.game_port] = server.home()
        server.write("variables.ini", text[server])
        for mod in (OSLO, RAMSTEIN):
            server.steam.publish(mod, 14, 1000)
        server.start()

    def lobbies(who):
        return {server.game_port: {key: who(server).get(key) for key in ("ServerName", "Map", "ModList")} for server in every}
    for server in every:
        server.ready(90)
    before = lobbies(lambda server: server.loaded())
    expect(before[10400]["ModList"] == f"{OSLO}/9" and before[10401]["ModList"] == f"{RAMSTEIN}/14" and before[10407]["ServerName"] == "Third", f"the old release loaded {before}")
    for server in every:
        server.replace(rig.image)
    for server in every:
        server.ready(90)
    second.stop(), third.stop()
    tops = {path.split("/")[0] for path in first.everything()}
    first.replace(layout="many")
    for port in before:
        first.lobby(90, port)
    first.answering()
    after = lobbies(lambda server: first.loaded(server.game_port))
    expect(after == before, f"the servers were {before} and now are {after}")
    expect(sorted(first.games()) == sorted(before), f"game servers run on {sorted(first.games())}")
    slots = first.slots()
    expect({port: slot["auto_start"] for port, slot in slots.items() if slot["state"] != "empty"} == dict.fromkeys(before, True) and len(slots) == 5, f"the page has {slots}")
    for port, mod, want in ((10400, OSLO, ("pin", 9)), (10401, RAMSTEIN, ("follow", None))):
        entry = next(entry for entry in first.told("state", port)["mods"] if entry["id"] == mod)
        expect((entry["mode"], entry["pinned"]) == want, f"on port {port} the mod is {entry}")
    expect({path.split("/")[0] for path in first.everything()} == {*tops, "warhost-servers.txt"}, f"there are new folders: {first.everything()}")
    expect("ANOTHER_LOGIN" not in first.read("login.ini", 10401), "the second server still has the login of its old container")
    # The folder of the third server has the name of a free game port.
    kept = own_files(first, 10407)
    expect(10402 not in slots and not first.ask("create", 10402)["ok"], "the page offers to set up a server on port 10402, in the folder of the third")
    expect(own_files(first, 10407) == kept, "the third server's files were changed")


@check("old-one-still-runs", "A server that still runs in a container of its own is left alone, and its place says so. Once that container ends it is there by itself, "
       "running if it had Auto start", needs_old=True)
def old_one_still_runs(rig):
    here = rig.server("here", layout="many")
    updated = rig.server("updated", folder="here", game_port=here.game_port + 1, layout="one")
    old = rig.server("old", folder="here", game_port=here.game_port + 2, image=rig.last_single)
    others = {updated.game_port: updated, old.game_port: old}
    for server in (here, updated, old):
        server.write("variables.ini", lobby("", f"Server {server.name}"))
    updated.start(fresh=True), old.start()
    updated.ready(), old.ready()
    before = {port: (server.game()["pid"], own_files(here, port)) for port, server in others.items()}
    here.start().ready()
    for port, server in others.items():
        state = here.told("state", port)
        expect((state["state"], state["problem_code"], state["starts_again_at"], state["saved"]) == ("closed", "held", None, None), f"the place of {server.name} is {state}")
        for command, fields in (("start", {}), ("stop", {"when": "now"}), ("create", {}), ("about", {"auto_start": True})):
            answer = here.ask(command, port, **fields)
            expect(not answer["ok"] and answer["error_code"] == "not_set_up", f"{command} for {server.name} got {answer}")
        expect((server.game()["pid"], own_files(here, port)) == before[port], f"{server.name} was disturbed")
    own = here.game()["pid"]
    updated.stop(), old.stop()
    here.lobby(60, updated.game_port)
    expect(here.loaded(updated.game_port).get("ServerName") == "Server updated", f"it came with {here.loaded(updated.game_port)}")
    # This one never had an update, so nobody has written down that it starts with its container.
    state = here.becomes("stopped", 60, old.game_port)
    expect(state["saved"]["serverName"] == "Server old" and not state["auto_start"], f"the old one is {state}")
    expect(here.game()["pid"] == own, "the first server was started anew")


@check("old-mount-as-before", "With the Settings Folder of one server everything is as it was: where the game server runs, what it is given, its status file, "
       "a log without port numbers, and no new file for five servers", BOTH)
def old_mount(rig):
    server = rig.server(layout="one")
    server.write("variables.ini", lobby("", "As before"))
    server.start(fresh=True).ready()
    game, port = server.game(), server.game_port
    given = game["args"]
    expect(given[0] == "../warno-server" and given[-1] == "-statusfile=/run/warhost/status", f"the command line is {given}")
    expect({f"-listenport={port}", f"-ip={PUBLIC_IP}", f"-port={port}", "-ipmms"} <= set(given), f"the command line is {given}")
    expect(game["cwd"] == "/server/settings", f"it runs in {game['cwd']}")
    environment = [line for line in server.given(game["pid"]).splitlines() if line.startswith(("EXPOSEDPORT=", "EXPOSEDIP=", "OLDPWD="))]
    expect(sorted(environment) == [f"EXPOSEDIP={PUBLIC_IP}", f"EXPOSEDPORT={port}", "OLDPWD=/server"], f"its variables are {environment}")
    status = wait_for(server.status, 30, "the first status file")
    expect(status.get("GameState") == "0", f"the status file says {status}")
    overview = server.told("servers")
    expect((overview["layout"], [slot["port"] for slot in overview["servers"]], overview["servers"][0]["state"]) == ("one", [port], "lobby"), f"the page has {overview}")
    expect("Overriding Server Properties" in server.log(), "the log does not have the lines of Eugen's server")
    marked = [line for line in server.log().splitlines() if line.startswith(f"[{port}]")]
    expect(not marked, f"the log has {marked[:3]}")
    beside = sorted(path for path in server.everything() if "/" not in path or path.count("/") > 2 or "servers.txt" in path)
    expect(beside == [str(port)], f"there are new files: {beside}")
    server.stopped_cleanly()


@check("folder-changed-first", "The owner changes the Settings Folder before the update, so the old release makes a stray server of its own in it. After the update "
       "the page has the owner's servers, both off, and the stray one does not run", needs_old=True)
def folder_changed_first(rig):
    server = rig.server(layout="one", image=rig.last_single)
    second = server.game_port + 1
    for port, name in ((server.game_port, "First"), (second, "Second")):
        server.write("variables.ini", lobby("", name), port)
    server.start().ready()
    before = server.prints(f"{server.game_port}", f"{second}")
    server.replace(layout="many").ready()
    expect(server.loaded().get("ServerName") == "WARHOST - Default Server Name", f"the old release loaded {server.loaded()}")
    server.replace(rig.image).answering()
    overview = server.told("servers")
    expect((overview["layout"], states(server)) == ("many", ["stopped", "stopped", "empty", "empty", "empty"]), f"the page has {overview}")
    expect([server.told("state", port)["saved"]["serverName"] for port in (server.game_port, second)] == ["First", "Second"], "the page has other servers")
    expect(not server.games(), f"game servers run: {server.games()}")
    expect("There are settings of a server right in the Settings Folder" in server.log(), "the log does not mention the stray one")
    after = server.prints(f"{server.game_port}", f"{second}")
    changed = [path for path in before if path.endswith("variables.ini") and after.get(path) != before[path]]
    expect(not changed, f"these were changed: {changed}")
    server.told("start")
    server.lobby()
    expect(server.loaded().get("ServerName") == "First", f"Start loaded {server.loaded()}")


@check("there-and-back", "The old release on the folder for five starts a stray server of its own and touches none of the five. Forward again they are all there, "
       "the stray files are no server, and with the old Settings Folder the old release runs the right one", limit=300, needs_old=True)
def there_and_back(rig):
    server = rig.server(layout="many")
    second = server.game_port + 1
    for port, name in ((server.game_port, "First"), (second, "Second")):
        server.write("variables.ini", lobby("", name), port)
        server.write("warhost.json", '{"auto_start": true}', port)
    server.start().ready().lobby(port=second)
    server.stop()
    before = server.prints(f"{server.game_port}", f"{second}")
    server.replace(rig.last_single).ready()
    expect(server.loaded().get("ServerName") == "WARHOST - Default Server Name", f"the old release loaded {server.loaded()}")
    server.stop()
    expect(server.prints(f"{server.game_port}", f"{second}") == before, "the old release has touched the files of the five")
    expect("variables.ini" in server.everything(), "the old release has left nothing at the top, so what follows shows nothing")
    # With a name of its own the stray one looks like a server that has always been there. Only the marker tells.
    rig.sh(f"sed -i 's/^ServerName = .*/ServerName = Named on the old page/' {server.host}/variables.ini")
    server.replace(rig.image).ready().lobby(port=second)
    names = [server.loaded(port).get("ServerName") for port in (server.game_port, second)]
    expect(names == ["First", "Second"], f"these came back: {names}")
    overview = server.told("servers")
    expect(states(server) == ["lobby", "lobby", "empty", "empty", "empty"] and not overview["strays"] and not overview["left_out"], f"the page has {overview}")
    server.replace(rig.last_single, layout="one").ready()
    expect(server.loaded().get("ServerName") == "First", f"the old release loaded {server.loaded()}")
    server.replace(rig.image, layout="many").ready().lobby(port=second)
    expect(server.loaded().get("ServerName") == "First", f"the way forward again loaded {server.loaded()}")
