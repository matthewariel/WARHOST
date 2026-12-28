"""First start, form fields, ports, disks, names."""
import json
import time

from checks import BOTH, check
from checks.mods import lobby
from common import expect, wait_for
from rig import KEY, LOBBY_OPEN, LOGIN, SETTINGS, docker

SEED = {"ServerName": "WARHOST - Default Server Name", "Map": "_3x3_Airport_3vs3_CONQ", "NbMaxPlayer": "6", "NbMinPlayer": "2",
        "MaxTeamSize": "3", "CombatRule": "2"}
OWN = ("variables.ini", "params_for_ai.json", "login.ini")


def is_seed(settings, where):
    for key, value in SEED.items():
        expect(settings.get(key) == value, f"{where} has {key} = {settings.get(key)!r}, not {value!r}")
    expect("ModList" not in settings, f"{where} has a mod list")


def own_files(server, port=None):
    """What an owner would miss, of one server. What WARHOST keeps for itself may change at any time."""
    return {path: about for path, about in server.prints(server.home(port)).items() if path.rsplit("/", 1)[-1] in OWN}


def states(server):
    return [slot["state"] for _, slot in sorted(server.slots().items())]


@check("new-install-stays-off", "A new install has one example server that nobody can see. It starts at no reboot and no update, only on Start, "
       "and the four free places write nothing", BOTH)
def new_install(rig):
    server = rig.server(layout="many").start(fresh=True).answering()
    for step in (None, server.again, server.replace):
        if step:
            step()
            server.answering()
        # The first process answers only after it has decided what to start.
        overview = server.told("servers")
        slots = {slot["port"]: slot for slot in overview["servers"]}
        ports = [server.game_port + number for number in range(5)]
        expect((overview["layout"], sorted(slots), states(server)) == ("many", ports, ["stopped", *["empty"] * 4]), f"the page has {overview}")
        first = slots[server.game_port]
        expect(first["example"] and not first["auto_start"], f"the first server is {first}")
        expect(not server.games(), f"a game server runs that nobody has started: {server.games()}")
        is_seed(server.settings(), "the example")
        others = [path for path in server.everything() if path.split("/")[0] not in (str(server.game_port), "warhost-servers.txt")]
        expect(not others, f"free places have written {others}")
    expect(LOBBY_OPEN not in server.old_logs + server.log(), "a game server has run in between")
    server.told("start")
    server.ready()
    state = server.told("state")
    expect(not state["example"] and not state["auto_start"], f"after Start the state is {state}")
    expect(sorted(server.games()) == [server.game_port], f"these run: {server.games()}")


@check("first-start", "Start on the example of a new install gives the documented default lobby, a running game server and a page that shows it", BOTH)
def first_start(rig):
    server = rig.server(layout="many").start(fresh=True).answering()
    expect(server.page.do("start").ok, "Start was refused")
    server.ready()
    is_seed(server.settings(), "the new variables.ini")
    loaded = server.loaded()
    expect(loaded.get("ServerName") == SEED["ServerName"] and loaded.get("Map") == SEED["Map"], f"the game server loaded {loaded}")
    lobby = server.page.lobby()
    expect((lobby["name"], lobby["map"], lobby["players"], lobby["mods"]) == (SEED["ServerName"], SEED["Map"], 6, []), f"the page shows {lobby}")
    login = server.read("login.ini") or ""
    expect(LOGIN in login and KEY in login, "login.ini does not hold the login and key from the form")
    expect(server.mode("login.ini") == ["600", "0"], f"login.ini has mode and owner {server.mode('login.ini')}, not 600 and root")
    game = server.game()
    expect(game, "no game process is running")
    ports = sorted(kind for kind, number in game["ports"] if number == server.game_port)
    expect(ports == ["tcp", "udp"], f"the game server holds its port for {ports}, not TCP and UDP")
    status = wait_for(server.status, 30, "the first status file")
    expect(status.get("GameState") == "0" and status.get("NbPlayersAndIA") == "0", f"the status file says {status}")


@check("page-off", "With the page turned off the game server runs, also without Auto start, and nothing listens on the page's port")
def page_off(rig):
    server = rig.server(env={"WEB_UI": "false"})
    server.write("variables.ini", lobby("", "By hand"))
    server.write("warhost.json", '{"auto_start": false}')
    server.start().ready()
    expect(server.game(), "no game process is running")
    open_ports = rig.python(f"import socket; print(socket.socket().connect_ex(('127.0.0.1', {server.web_port})))").strip()
    expect(open_ports != "0" and not server.page.answers(), "something answers on the page's port")


@check("own-files-kept", "With Write Config From Form off, a start leaves the owner's own three files byte for byte")
def own_files_kept(rig):
    server = rig.server(env={"WRITE_CONFIG": "false", "EUGEN_LOGIN": "", "EUGEN_DEDICATED_KEY": ""})
    files = {"login.ini": f'login="{LOGIN}"\ndedicated_key="{KEY}"\n',
             "variables.ini": "ServerName = Mine\nMap = _2x3_Ripple_2vs2_CONQ\nNbMaxPlayer = 4\nMyOwnKey = 7\nModList = 3474588989/14\n",
             "params_for_ai.json": '{"0": [],   "1": []}\n'}
    for name, text in files.items():
        server.write(name, text)
    server.start().ready()
    for name, text in files.items():
        expect(server.read(name) == text, f"{name} was changed")
    expect(server.loaded().get("ServerName") == "Mine", "the game server did not load the owner's file")
    expect(not server.steam.calls(), "Steam was asked although WARHOST may not write the answer down")


@check("own-files-first", "With Write Config From Form off, a new install writes no settings, and every place on the page says that the files are the owner's to bring")
def own_files_first(rig):
    server = rig.server(layout="many", env={"WRITE_CONFIG": "false"}).start(fresh=True).answering()
    slots = server.slots()
    expect(states(server) == ["empty"] * 5 and {slot["problem_code"] for slot in slots.values()} == {"settings"}, f"the page has {slots}")
    answer = server.ask("create")
    expect(not answer["ok"] and answer["error_code"] == "settings", f"Set up got {answer}")
    rig.sh(f"touch {server.host}/of-the-lab")
    left = set(server.everything(seeing="of-the-lab")) - {"of-the-lab", "warhost-servers.txt"}
    expect(not left, f"WARHOST has written {left}")


@check("wrong-login", "A missing or impossible login field stops the start with a sentence that names the field and hides the value")
def wrong_login(rig):
    cases = (("no-login", {"EUGEN_LOGIN": ""}, "login"), ("no-key", {"EUGEN_DEDICATED_KEY": ""}, "key"),
             ("space", {"EUGEN_LOGIN": "SPACED OUT"}, "login"), ("quote", {"EUGEN_DEDICATED_KEY": 'QUO"TED'}, "key"),
             ("short", {"EUGEN_DEDICATED_KEY": "XQZ"}, "key"), ("two-lines", {"EUGEN_DEDICATED_KEY": "FIRST\nSECOND"}, "key"),
             ("space-ip", {"EXPOSEDIP": "203.0.113.10 203.0.113.20"}, "ip"), ("bad-port", {"EXPOSEDPORT": "ten"}, "port"),
             ("high-port", {"EXPOSEDPORT": "40000"}, "port"))
    servers = [(rig.server(name, env=env).start(), env, word) for name, env, word in cases]
    for server, env, word in servers:
        code = server.ended()
        log = server.log()
        expect(code != 0, f"{server.name}: the container ended with code 0, which looks like success")
        expect(word in log.lower(), f"{server.name}: the log does not name the field: {server.last_words()}")
        value = next(iter(env.values()))
        expect(word in ("ip", "port") or not value or value not in log, f"{server.name}: the log repeats the rejected value")
        written = [path for path in server.everything(seeing=f"{server.home()}/warhost.json") if path.endswith("login.ini")]
        expect(not written, f"{server.name}: {written} was written from a rejected form")


def address_given(server):
    """What Eugen's server was started with. The stand-in for it has no arguments, only the variable they are made from."""
    name = "EXPOSEDIP=" if server.stub else "-ip="
    return next((line.removeprefix(name) for line in server.given(server.game()["pid"]).splitlines() if line.startswith(name)), "nothing")


@check("public-address", "With Public WAN IP empty Eugen's server gets the address that was looked up. The log does not name it, because people post their logs", BOTH)
def public_address(rig):
    # The example text of old compose files counts as empty.
    server = rig.server(env={"EXPOSEDIP": "YOUR_PUBLIC_IP_HERE" if rig.layout == "one" else ""})
    server.steam.public_address("203.0.113.77")
    server.start().ready()
    expect(address_given(server) == "203.0.113.77", f"it was started with -ip={address_given(server)}")
    expect("has looked up the public address" in server.log() and "203.0.113.77" not in server.log(), f"the log says {server.last_words()}")
    server.steam.public_address("<html>Sign in</html>")
    server.again().ready()
    expect(address_given(server) == "203.0.113.77", "the address of the last start is lost when nobody answers")


@check("public-address-changes", "A new public address: a server with people in goes on and the page says why nobody new gets in. Once it is empty it restarts with the new one")
def public_address_changes(rig):
    server = rig.server(stub=True, env={"EXPOSEDIP": "", "WARHOST_ADDRESS_CHECK": "5", "WARHOST_EMPTY_FOR": "15"})
    server.steam.public_address("203.0.113.77")
    server.play(2)
    server.start().ready()
    before = server.game()["pid"]
    server.steam.public_address("203.0.113.88")
    wait_for(lambda: server.told("state")["address_changed"], 40, "the news about the address")
    time.sleep(20)
    expect(server.game()["pid"] == before, "it was restarted with people in")
    server.play(0)
    wait_for(lambda: (game := server.game()) and game["pid"] != before, 90, "the restart of the empty server")
    server.becomes("lobby")
    expect(address_given(server) == "203.0.113.88" and not server.told("state")["address_changed"], f"it was started with -ip={address_given(server)}")


@check("no-public-address", "Nobody tells the public address at the first start: the page says what to do, and the server starts by itself once it is known")
def no_public_address(rig):
    server = rig.server(env={"EXPOSEDIP": ""})
    state = server.start().becomes("failed", 60)
    expect(state["problem_code"] == "address" and "Public WAN IP" in state["problem"] and state["starts_again_at"], f"the state is {state}")
    server.steam.public_address("203.0.113.77")
    server.becomes("lobby", 100)
    expect(address_given(server) == "203.0.113.77", f"it was started with -ip={address_given(server)}")


@check("name-as-address", "A name as public address does not keep a server from starting, as in v1.22, and the log says what is wrong with it")
def name_as_address(rig):
    server = rig.server(env={"EXPOSEDIP": "my.name.example"}).start().ready()
    expect("warning: Public WAN IP my.name.example" in server.log(), "the log does not warn about the name")


@check("taken-game-port", "A game port that something else holds stops the start with a sentence that names the port, in the log and on the page")
def taken_game_port(rig):
    for kind in ("STREAM", "DGRAM"):
        server = rig.server(kind.lower())
        hold(rig, kind, server.game_port)
        state = server.start().becomes("failed")
        for said in (server.logs(), state["problem"]):
            expect(f"{server.game_port}" in said and "in use" in said, f"{kind}: {said[-300:]}")
        expect(state["problem_code"] == "port" and not server.game(), f"{kind}: {state}")
        server.answering()
        alone = rig.server(f"{kind.lower()}-no-page", env={"WEB_UI": "false"}, game_port=server.game_port)
        code = alone.start().ended()
        expect(code != 0 and "in use" in alone.log(), f"{kind}, no page: exit code {code}, log: {alone.last_words()}")


@check("port-comes-free", "A game port that is taken for a while holds the server up and no longer: it starts by itself once the port is free")
def port_comes_free(rig):
    server = rig.server()
    hold(rig, "DGRAM", server.game_port)
    state = server.start().becomes("failed")
    expect(state["starts_again_at"], f"the state does not say that it goes on by itself: {state}")
    rig.sh(f"touch /lab/release-{server.game_port}")
    server.ready()
    expect(server.told("state")["problem"] == "", "the problem is still shown")


@check("full-disk", "On a full disk a crashed server comes back, a stop works, Auto start is remembered once there is room, and the page says what is wrong")
def full_disk(rig):
    server = pressed(rig.server(layout="many", settings=f"type=tmpfs,dst={SETTINGS},tmpfs-size=262144"))
    server.exec("sh", "-c", f"cat /dev/zero > {SETTINGS}/filler 2>/dev/null; true")
    server.kill()
    server.becomes("failed", 10)
    server.ready(30)
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    server.told("about", auto_start=True)
    state = server.told("state")
    expect(state["auto_start"], "Auto start was not taken")
    expect(state["problem_code"] == "settings" and "cannot write" in state["problem"], f"the page says nothing of the disk: {state['problem']}")
    server.exec("rm", f"{SETTINGS}/filler")
    wait_for(lambda: not server.told("state")["problem"], 45, "the problem going away")
    expect(json.loads(server.exec("cat", server.inside("warhost.json")))["auto_start"] is True, "Auto start was not saved")


def pressed(server):
    """For a settings folder that nothing can be prepared in: the example of a new install, started as its owner does."""
    server.start().answering()
    server.told("start")
    return server.ready()


@check("plain-docker-volume", "A new named Docker volume gets the documented default lobby, and not the examples in Eugen's image")
def plain_volume(rig):
    volume = f"{rig.name}-{rig.turn}-plain"
    docker("volume", "create", *rig.labels, volume)
    server = pressed(rig.server(layout="many", settings=f"type=volume,src={volume},dst={SETTINGS}"))
    loaded = server.loaded()
    expect((loaded.get("ServerName"), loaded.get("Map")) == (SEED["ServerName"], SEED["Map"]), f"the game server loaded {loaded}")


@check("other-user", "A container that runs as another user, as with --user in Unraid's Extra Parameters, has its page, and Save and restart works")
def other_user(rig):
    server = rig.server(user="99:100")
    server.write("warhost.json", '{"auto_start": true}')
    rig.sh(f"chown -R 99:100 {server.host}")
    server.start().ready()
    reply = server.page.save_and_restart(name="As 99")
    expect(reply.ok, f"the restart was refused: {reply.error}")
    server.ready()
    expect(server.loaded().get("ServerName") == "As 99", f"the game server loaded {server.loaded()}")


@check("taken-page-port", "A page port that something else holds does not stop the game server, and the log says so")
def taken_page_port(rig):
    server = rig.server()
    hold(rig, "STREAM", server.web_port)
    server.start().lobby()
    expect(server.game(), "no game process is running")
    said = [line for line in server.log().splitlines() if str(server.web_port) in line and "in use" in line]
    expect(said, "the log does not say that the page's port is in use")


def hold(rig, kind, port):
    """Another program on the same host network holds a port, until there is a file /lab/release-<port>."""
    code = f"import os,socket,time; s=socket.socket(socket.AF_INET, socket.SOCK_{kind}); s.bind(('0.0.0.0', {port})); " + (
        "s.listen(); " if kind == "STREAM" else "") + f"print('held', flush=True); [time.sleep(0.2) for _ in iter(lambda: os.path.exists('/lab/release-{port}'), True)]"
    rig.sh(f"python3 -I -c \"{code}\" > /lab/held-{port} 2>&1 & while ! grep -q held /lab/held-{port}; do sleep 0.1; done")


@check("shared-folder", "A second container on the folder of a server that runs starts nothing and says why, on its page or by ending without one. "
       "The first keeps running, and nothing in its folder changes")
def shared_folder(rig):
    first = rig.server("first", layout="one").start().ready()
    pid, before = first.game()["pid"], own_files(first)
    second = rig.server("second", folder="first", layout="one", home=first.home()).start().answering()
    state = second.told("state")
    expect((state["state"], state["problem_code"]) == ("closed", "held"), f"the second container says {state}")
    for command in ("start", "create"):
        expect(not second.ask(command)["ok"], f"the second container took {command}")
    third = rig.server("third", folder="first", layout="one", home=first.home(), env={"WEB_UI": "false"}).start()
    expect(third.ended() != 0 and "already used by a running container" in third.log(), f"without a page it said: {third.last_words()}")
    expect(not second.games(), "a game server runs in the second container")
    expect(first.game() and first.game()["pid"] == pid and first.page.answers() and own_files(first) == before, "the first server was disturbed")


NAMES = ("[EU] Friday Night", "My Server [EU]", "A = B", "NATO; PACT", "Пехота 2v2 | été #1", "WARHOST - it's fine: 24/7", 'The "Best" Server')


@check("server-names", "Every name the page accepts reaches the game server whole, also names with [ ] = and ; that used to stop it", BOTH)
def server_names(rig):
    server = rig.server().start().ready()
    for name in NAMES:
        reply = server.page.save_and_restart(name=name)
        expect(reply.ok, f"{name}: the page refused it: {reply.error}")
        server.ready()
        shown, loaded = server.page.lobby()["name"], server.loaded().get("ServerName")
        expect(shown == name, f"{name}: the page shows {shown}")
        expect(loaded == name, f"{name}: the game server loaded {loaded}")
    kept = server.read()
    reply = server.page.save(name='The "Best" [EU]')
    expect(not reply.ok and "name" in reply.error.lower() and server.read() == kept, "a name the server cannot hold was not refused cleanly")


@check("stuck-name", "A server that is already stuck on such a name in variables.ini starts again without help")
def stuck_name(rig):
    server = rig.server()
    server.write("variables.ini", "ServerName = [EU] Friday Night\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\n")
    server.start().ready()
    expect(server.loaded().get("ServerName") == "[EU] Friday Night", f"the game server loaded {server.loaded()}")
    expect(server.page.lobby()["name"] == "[EU] Friday Night", "the page shows another name")


@check("unreadable-settings", "A line in the settings file that stops Eugen's server is named to the owner, and the next save makes it harmless and loses nothing")
def unreadable_settings(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", server.read() + "this is not a setting\n")
    note = server.told("state")["unsaved_note"]
    expect("line 21 cannot be read" in note, f"the owner is told: {note}")
    server.told("restart")
    state = server.becomes("failed")
    expect("ended by itself" in state["problem"] and "Line 21" in state["problem"], f"the problem is: {state['problem']}")
    server.save(serverName="Mended")
    expect("; this is not a setting\n" in server.read(), "the line is gone")
    server.told("start")
    server.becomes("lobby")
    expect(server.loaded().get("ServerName") == "Mended", f"the game server loaded {server.loaded()}")
