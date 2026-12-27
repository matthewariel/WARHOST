"""Five servers in one container: what each has for itself, and that nothing meant for one ever reaches another."""
import json
import re
import time

from checks import BOTH, check
from checks.mods import OSLO, lobby
from checks.players import measure
from checks.starting import hold, is_seed, own_files, states
from checks.switching import UNKNOWN
from common import PATIENCE, expect, wait_for
from rig import SETTINGS

NAMES = ("Alpha", "Bravo", "Charlie", "Delta", "Echo")


def fill(server, count, auto_start=True):
    """Gives the first places on the page a server each, with a name of its own. Returns their game ports."""
    ports = [server.game_port + number for number in range(count)]
    for port, name in zip(ports, NAMES):
        server.write("variables.ini", lobby("", name), port)
        server.write("warhost.json", json.dumps({"auto_start": auto_start}), port)
    return ports


def expect_same(server, games, ports, when):
    now = server.games()
    gone = [port for port in ports if now.get(port, {}).get("pid") != games[port]["pid"]]
    expect(not gone, f"{when}, the servers on {gone} were disturbed")


@check("five-at-once", "Five servers in one container have a port, a name, files and a status of their own. One dies, one is stopped, one has a mod nobody knows, "
       "Steam is silent, and the others go on. docker stop ends them all in time", BOTH, limit=300)
def five_at_once(rig):
    server = rig.server(layout="many")
    ports = fill(server, 5)
    alpha, bravo, charlie, delta, echo = ports
    begin = time.monotonic()
    server.start()
    for port in ports:
        server.lobby(90, port)
    server.answering()
    rig.number("five servers open", time.monotonic() - begin, "s")
    games = server.games()
    expect(sorted(games) == ports, f"game servers run on {sorted(games)}")
    for port, name in zip(ports, NAMES):
        held = sorted(kind for kind, number in games[port]["ports"] if number == port)
        expect(held == ["tcp", "udp"], f"{name} holds its port for {held}")
        expect(server.loaded(port).get("ServerName") == name, f"port {port} loaded {server.loaded(port).get('ServerName')}, not {name}")
        expect(f"-statusfile={server.run_folder(port)}/status" in games[port]["args"], f"{name} was started with {games[port]['args']}")
    shown = {port: (tile["state"], tile["lobby"]["serverName"]) for port, tile in server.page.servers().items()}
    expect(shown == {port: ("lobby", name) for port, name in zip(ports, NAMES)}, f"the page shows {shown}")
    measure(rig, [server], seconds=12, what="container with five servers")
    for port in ports:
        status = wait_for(lambda: server.status(port), 30, f"the first status file of port {port}")
        expect(status.get("GameState") == "0", f"the status file of port {port} says {status}")
    expect_same(server, games, ports, "while nothing happened")

    server.kill(bravo)
    server.becomes("failed", 10, bravo)
    expect_same(server, games, (alpha, charlie, delta, echo), "when one died")
    server.told("stop", charlie, when="now")
    server.becomes("stopped", 10, charlie)
    server.steam.away()
    server.save(charlie, mods=[UNKNOWN])
    server.told("start", charlie)
    state = server.becomes("failed", port=charlie)
    expect(state["problem_code"] == "mod", f"the unknown mod is {state['problem']}")
    server.steam.away(False)
    server.steam.hang()
    server.steam.forget_calls()
    server.told("start", charlie)
    wait_for(server.steam.calls, 20, "the question to a silent Steam")
    begin = time.monotonic()
    server.told("restart", delta)
    server.lobby(20, delta)
    expect(server.told("state", charlie)["state"] == "starting", "the one that waits for Steam does not wait any more, so this shows nothing")
    expect(time.monotonic() - begin < 20 * PATIENCE, "a silent Steam has held up the restart of another server")
    server.lobby(30, bravo)
    expect_same(server, games, (alpha, echo), "after all that")
    rig.number("stop of five", server.stopped_cleanly(), "s")
    for port in (alpha, bravo, delta, echo):
        expect("Server will exit" in server.logs(port).rsplit("Overriding Server Properties", 1)[-1], f"the server on port {port} was not told to stop")


@check("set-up-a-free-place", "Set up puts the example into a free place and starts nothing, also after a reboot with Auto start on. Named and started it runs beside the first server, "
       "and stays off after a reboot until Auto start is on. A place whose port is taken cannot be set up", BOTH)
def free_place(rig):
    server = rig.server(layout="many")
    port, taken = server.game_port + 1, server.game_port + 2
    hold(rig, "DGRAM", taken)
    server.start().ready()
    expect(states(server) == ["lobby", *["empty"] * 4] and server.slots()[taken]["problem_code"] == "port", f"the page has {server.slots()}")
    for command, fields in (("start", {}), ("stop", {"when": "now"}), ("about", {"auto_start": True})):
        reply = server.page.do(command, port, **fields)
        expect(not reply.ok and reply.code == "not_set_up", f"{command} for a free place got {reply.status} {reply.text[:200]}")
    expect(not server.page.do("create", taken).ok, "a place whose port is taken was set up")
    state = server.page.do("create", port).data
    expect((state.get("state"), state.get("example"), state.get("auto_start"), state.get("ports", {}).get("game")) == ("stopped", True, False, port), f"Set up got {state}")
    is_seed(server.settings(port), "the new server")
    kept = server.prints(server.home(port))
    expect(server.page.do("create", port).ok and server.prints(server.home(port)) == kept, "a second Set up has changed the server")
    expect(not [path for path in server.everything() if path.startswith(str(taken))], "the taken place has files")
    server.told("about", port, auto_start=True)
    server.again().ready().answering()
    state = server.told("state", port)
    expect(state["state"] == "stopped" and state["example"], f"with Auto start on, after a reboot the example is {state}")
    server.told("about", port, auto_start=False)
    before = server.game()["pid"]
    reply = server.page.save(port, name="The second one", map="_2x3_Ripple_2vs2_CONQ")
    expect(reply.ok and not reply.data["example"], f"the save got {reply.text[:300]}")
    expect(server.page.do("start", port).ok, "Start was refused")
    server.lobby(port=port)
    expect(server.loaded(port).get("ServerName") == "The second one" and server.loaded(port).get("Map") == "_2x3_Ripple_2vs2_CONQ", f"it loaded {server.loaded(port)}")
    expect(server.game()["pid"] == before, "the first server was disturbed")
    server.again().ready()
    expect(server.told("state", port)["state"] == "stopped" and sorted(server.games()) == [server.game_port], f"after a reboot these run: {sorted(server.games())}")
    server.told("about", port, auto_start=True)
    server.again().ready().lobby(port=port)


@check("save-goes-to-the-right-folder", "Whatever is saved, pinned, named, restarted or stopped for one server changes the files and the game process of that one and of no other", BOTH)
def right_folder(rig):
    server = rig.server(layout="many")
    ports = fill(server, 3)
    server.steam.publish(OSLO, 14, 1000)
    server.start()
    for port in ports:
        server.lobby(90, port)
    look = server.answering().page
    acts = {"a save": lambda port: look.save(port, name=f"Saved on {port}"), "a pin": lambda port: look.do("mod", port, id=OSLO, mode="pin", version=9),
            "a nickname": lambda port: look.do("about", port, nickname=f"Mine {port}")}
    for port in reversed(ports):
        for what, act in acts.items():
            before = server.prints()
            reply = act(port)
            expect(reply.ok and reply.data["ports"]["game"] == port, f"{what} on port {port} got {reply.status} {reply.text[:200]}")
            after = server.prints()
            changed = {path for path in {*before, *after} if before.get(path) != after.get(path)}
            expect(changed and all(path.startswith(f"{port}/") for path in changed), f"{what} on port {port} has changed {changed}")
    for port in reversed(ports):
        games = server.games()
        reply = look.save_and_restart(port, money=1500)
        expect(reply.restarted, f"the restart on port {port} got {reply.status} {reply.text[:200]}")
        server.lobby(port=port)
        expect(server.loaded(port).get("ServerName") == f"Saved on {port}", f"port {port} loaded {server.loaded(port)}")
        expect_same(server, games, [other for other in ports if other != port], f"with the restart on port {port}")
        expect(server.games()[port]["pid"] != games[port]["pid"], f"the server on port {port} was not restarted")
    for port in reversed(ports):
        games = server.games()
        expect(look.do("stop", port, when="now").ok, f"Stop on port {port} was refused")
        server.becomes("stopped", 10, port)
        expect(sorted(server.games()) == sorted(set(games) - {port}), f"after Stop on port {port} these run: {sorted(server.games())}")


@check("run-folder-holds-links", "The folder a server runs in has only links into the owner's folder, so whatever Eugen's server writes there is kept, such as the list "
       "of banned players", BOTH)
def run_folder(rig):
    server = rig.server(layout="many")
    server.write("variables.ini", lobby("", "Linked"))
    server.write("own-notes.txt", "mine\n")
    server.write("variables.ini", lobby("", "The second one"), server.game_port + 1)
    server.write("warhost.json", '{"auto_start": true}', server.game_port + 1)
    server.start().ready()
    server.lobby(port=server.game_port + 1)
    expect(server.page.save(name="Saved, so there is a copy").ok, "the save was refused")
    place = server.run_folder()

    def look(port=None):
        place = server.run_folder(port)
        found = json.loads(server.python(f"""
import json, os
place = {place!r}
print(json.dumps({{name: os.readlink(f"{{place}}/settings/{{name}}") if os.path.islink(f"{{place}}/settings/{{name}}") else None for name in os.listdir(f"{{place}}/settings")}}))
"""))
        expect(None not in found.values(), f"these files are no links, and would be lost with the container: {[name for name, to in found.items() if to is None]}")
        astray = {name: to for name, to in found.items() if to != server.inside(name, port)}
        expect(not astray, f"these lead somewhere else: {astray}")
        ours = [name for name in found if re.match(r"\.?warhost", name) or name.endswith((".bak", ".broken"))]
        expect(not ours, f"files of WARHOST are among them: {ours}")
        missing = {"variables.ini", "params_for_ai.json", "login.ini", "banned_clients.ini", *(() if port else ("own-notes.txt",))} - set(found)
        expect(not missing, f"{missing} is not there")
    look()
    look(server.game_port + 1)
    game = server.game()
    expect(game["cwd"] == f"{place}/settings", f"the game server runs in {game['cwd']}")
    expect(server.exec("readlink", f"{place}/warno-server").strip() == "/server/warno-server", "the link to the game server leads somewhere else")
    expect("variables.ini.bak" in server.files(), "there is no copy of variables.ini, so the look for it shows nothing")
    expect("banned_clients.ini" in server.files(), f"the list Eugen's server has made is not in the owner's folder: {server.files()}")
    # It reads a ban that ends in the year 2100, and writes the list anew in its own way. That has to land in the owner's folder.
    server.write("banned_clients.ini", "1234567 = 4102444800\n")
    for step in (lambda: server.told("restart"), server.replace):
        step()
        server.ready()
        look()
        bans = server.read("banned_clients.ini")
        expect("[bans]" in bans and "1234567 = 4102444800" in bans, f"the owner's list of banned players is {bans!r}")


@check("two-folders-one-port", "A copy of a server's folder leaves the server alone. When nobody can tell which of two folders is meant, both are left alone, and the page "
       "names them. Nothing is ever set up over a folder that is there, and once one of the two is gone the other can be used")
def two_folders(rig):
    server = rig.server(layout="many")
    first, second = fill(server, 2)
    third, evening, free = second + 1, second + 2, second + 3
    # What an owner gets who copies a server's folder to make another one. The port of the server comes along in warhost.json.
    server.write("variables.ini", lobby("", "Copy"), third)
    server.write("warhost.json", json.dumps({"auto_start": True, "port": second}), third)
    # Two folders that both could be it, because neither is named after the port.
    server.homes[evening] = "evening/settings"
    server.write("variables.ini", lobby("", "Evening"), evening)
    server.write("warhost.json", json.dumps({"auto_start": True, "port": evening}), evening)
    rig.sh(f"cp -a {server.host}/evening {server.host}/evening-too")
    unused = (server.home(third), "evening", "evening-too")
    before = server.prints(*unused)
    server.start().ready()
    server.lobby(port=second).answering()
    expect(server.loaded(second).get("ServerName") == "Bravo", f"port {second} loaded {server.loaded(second).get('ServerName')}")
    overview = server.page.overview()
    expect([(entry["folder"], entry["why"]) for entry in overview["strays"]] == [(server.home(third), "copy")], f"these are strays: {overview['strays']}")
    state = server.told("state", evening)
    expect((state["state"], state["problem_code"]) == ("closed", "double") and all(folder in state["problem"] for folder in ("evening/settings", "evening-too/settings")),
           f"the page says {state}")
    expect(third not in server.slots(), "the page offers to set up a server where the copy is")
    for port in (third, evening):
        for command in ("create", "start"):
            expect(not server.ask(command, port)["ok"], f"{command} on port {port} was not refused")
    expect(server.prints(*unused) == before, "one of the folders that are not used was changed")
    server.write("variables.ini", lobby("", "Brought along"), free)
    state = server.told("create", free)
    expect(state["saved"]["serverName"] == "Brought along" and state["state"] == "stopped", f"Set up over a folder that was put there meanwhile gave {state}")
    games = server.games()
    expect(sorted(games) == [first, second], f"these run: {sorted(games)}")
    rig.sh(f"mv {server.host}/evening-too /lab/{server.key}/elsewhere")
    server.lobby(60, evening)
    expect(server.loaded(evening).get("ServerName") == "Evening", f"port {evening} loaded {server.loaded(evening).get('ServerName')}")
    expect_same(server, games, [first, second], "with the other folder gone")


@check("more-than-five", "With more than five folders the first game port, those with Auto start, and the nearest ports are used. The rest is named on the page and not touched, "
       "and so are folders whose name is no game port, links, and a folder with servers of its own")
def more_than_five(rig):
    server = rig.server(layout="many", stub=True)
    port = server.game_port
    for number, on in ((0, False), (1, False), (2, False), (3, False), (40, True), (50, False), (51, False)):
        server.write("variables.ini", lobby("", f"Number {number}"), port + number)
        server.write("warhost.json", json.dumps({"auto_start": on}), port + number)
    extra = {"warno-pve": "warno-pve/settings", "friends": f"friends/{port}/settings"}
    for folder in extra.values():
        rig.sh(f"mkdir -p {server.host}/{folder} && cat > {server.host}/{folder}/variables.ini", stdin=lobby("", "Not used").encode())
    rig.sh(f"touch {server.host}/friends/warhost-servers.txt && ln -s warno-pve/settings {server.host}/{port + 4}")
    before = server.prints(f"{port + 50}", f"{port + 51}", *extra)
    server.start().lobby(port=port + 40).answering()
    overview = server.page.overview()
    expect([tile["port"] for tile in overview["servers"]] == [port, port + 1, port + 2, port + 3, port + 40], f"these are used: {overview['servers']}")
    left = [(entry["port"], entry["folder"]) for entry in overview["left_out"]]
    expect(left == [(port + 50, f"{port + 50}/settings"), (port + 51, f"{port + 51}/settings")], f"these are left out: {left}")
    strays = {entry["folder"].split("/")[0]: entry["why"] for entry in overview["strays"]}
    expect(strays == {"warno-pve": "name", "friends": "nested", str(port + 4): "link"}, f"these are strays: {strays}")
    expect(sorted(server.games()) == [port + 40], f"these run: {sorted(server.games())}")
    expect(server.ask("state", port + 50)["error_code"] == "unknown_server", "one that is left out has a state")
    expect(server.prints(f"{port + 50}", f"{port + 51}", *extra) == before, "a folder that is not used was changed")


@check("no-page-many", "Without a page the server on the first game port runs, and the others with Auto start. One that dies does not end them, and the last one ends the container. "
       "The example of a new install is written and not started, the log says what to do, and the container stays")
def no_page_many(rig):
    server, new = rig.server("server", layout="many", env={"WEB_UI": "false"}), rig.server("new", layout="many", env={"WEB_UI": "false"})
    first, second, third = fill(server, 3, auto_start=False)
    server.write("warhost.json", '{"auto_start": true}', second)
    server.start(), new.start(fresh=True)
    server.ready().lobby(port=second)
    expect(sorted(server.games()) == [first, second], f"these run: {sorted(server.games())}")
    expect("Auto start" in server.logs(third), f"the log says of the third server: {server.logs(third)}")
    before = server.games()
    server.kill(first)
    wait_for(lambda: "ended by itself" in server.logs(first) or not server.still_up(), 20, "a line about the server that died")
    expect_same(server, before, [second], "when the first server died")
    server.kill(second)
    code = server.ended()
    expect(code == 137, f"the container ended with code {code} after its last server died")
    said = wait_for(lambda: [line for line in new.log().splitlines() if "example" in line and "WebUI" in line] or not new.still_up(), 30, "a line about the example")
    expect(f"{SETTINGS}/{new.game_port}/settings/variables.ini" in said[0], f"the log does not say which file to change: {said}")
    is_seed(new.settings(), "the example")
    expect(not new.games() and new.still_up(), "the example was started")
    new.stopped_cleanly()
    # Whoever changes the file by hand has made it his own.
    new.write("variables.ini", lobby("", "By hand"))
    new.start_again().ready()
    expect(new.loaded().get("ServerName") == "By hand", f"the game server loaded {new.loaded()}")


@check("nickname", "A nickname is on the page only: not in Eugen's files, the game server, the log or the greeting. It lasts through an update, and marks that nobody can see are refused")
def nickname(rig):
    server = rig.server().start().ready()
    name = "Friday \u2605 2v2 \U0001f1e9\U0001f1ea"
    pid = server.game()["pid"]
    expect(server.page.do("about", nickname=f"  {name} ").data.get("nickname") == name, "the nickname was not taken")
    for wrong in ("a" * 41, "turned \u202e around", "two\nlines"):
        reply = server.page.do("about", nickname=wrong)
        expect(not reply.ok and reply.error, f"the nickname {wrong!r} got {reply.status} {reply.text[:200]}")
    server.told("restart")
    server.ready()
    expect(server.game()["pid"] != pid, "the server was not restarted")
    server.replace().ready()
    expect(server.page.servers()[server.game_port]["nickname"] == name, "the nickname did not last")
    holders = [path.rsplit("/", 1)[-1] for path in rig.sh(f"grep -rl Friday {server.host} || true").split()]
    expect(holders == ["warhost.json"], f"the nickname is in {holders}")
    for where, text in (("the log", server.old_logs + server.log()), ("the greeting", server.page.get("/api/hello").text)):
        expect("Friday" not in text, f"the nickname is in {where}")


@check("other-containers", "The page names the other WARHOST containers of this machine with the ports of their pages, those with an older WARHOST and with a password included, "
       "and touches none of them", needs_old=True)
def other_containers(rig):
    locked, old = rig.at_home("locked", 5, env={"WEB_PASSWORD": "its own"}), rig.at_home("old", 6, image=rig.last_single)
    locked.start(), old.start()
    locked.ready(), old.ready()
    here = rig.at_home("here").start().ready()
    others = wait_for(lambda: here.page.overview()["others"], 90, "the other containers on the page", every=1)
    expect(others == [{"page_port": 11405, "older": False}, {"page_port": 11406, "older": True}], f"the page names {others}")
    for port in (10405, 10406, 11405):
        expect(here.page.do("stop", port, when="now").status == 404, f"Stop for port {port} of another container was tried")
    expect(locked.game() and old.game(), "another container was disturbed")
