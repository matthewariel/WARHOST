"""Start and Stop, updates of mods while a server runs, and the way between the page and PID 1.

Everything goes through PID 1's control socket, so these checks do not depend on how the page looks.
"""
import json
import time

from checks import BOTH, check
from checks.mods import OSLO, loads, lobby
from checks.restarting import leftovers, one_of_each
from common import expect, wait_for
from rig import LOBBY_OPEN, REPO

UNKNOWN = "3999999998"


@check("stop-and-start", "Stop ends the game server and frees its port, the page stays, and Start brings the same lobby back, three times in a row", BOTH)
def stop_and_start(rig):
    server = rig.server().start().ready()
    server.save(serverName="On and off")
    page = server.page_process()["pid"]
    for turn in range(3):
        begin = time.monotonic()
        state = server.told("stop", when="now")
        expect(state["state"] == "stopping", f"after Stop the state is {state['state']}")
        state = server.becomes("stopped", 10)
        rig.number("stop from the page", time.monotonic() - begin, "s")
        expect(server.game() is None and state["running"] is None, "a game process still runs")
        held = [item for item in server.processes() if ["tcp", server.game_port] in item["ports"] or ["udp", server.game_port] in item["ports"]]
        expect(not held, f"the game port is still held by {held}")
        expect(server.page_process()["pid"] == page, "the page was restarted")
        expect(server.told("start")["state"] == "starting", "Start did not start")
        server.becomes("lobby")
        server.ready()
        one_of_each(server, f"start {turn + 1}: ")
        expect(server.loaded().get("ServerName") == "On and off", f"the game server loaded {server.loaded().get('ServerName')}")


@check("auto-start-decides", "Auto start alone decides what runs after a reboot and an update, whatever was pressed before. Switching it touches no running server, "
       "a server that stays off says so in one line with the page's address, and docker stop ends its container at once", BOTH)
def auto_start_decides(rig):
    server = rig.server().start().ready()
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    server.again().ready()
    before = server.game()["pid"]
    state = server.told("about", auto_start=False)
    expect((state["state"], state["auto_start"], server.game()["pid"]) == ("lobby", False, before), f"without Auto start the running server is {state['state']}")
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    server.told("start")
    server.ready()
    server.replace().answering()
    expect(server.told("state")["state"] == "stopped" and not server.game(), "it was started without being asked")
    # The page says its address in a line of its own, which the log of a single server has, too.
    said = [line for line in server.logs().splitlines() if "stays off" in line]
    expect(len(said) == 1 and "press Start" in said[0] and str(server.web_port) in said[0], f"the log says {said}")
    code, seconds = server.stop()
    expect(code == 143 and seconds < 5, f"a stopped server's container ended with {code} after {seconds:.1f} s")
    server.start_again().answering()
    expect(server.told("about", auto_start=True)["state"] == "stopped" and not server.game(), "Auto start has started it right away")
    expect(LOBBY_OPEN not in server.log(), "a game server has run in between")
    server.told("start")
    server.ready()
    server.again().ready()


@check("stop-when-empty", "When everyone has left: a server with players goes on, stops by itself once they are gone, and can be told to stay")
def stop_when_empty(rig):
    server = rig.server(stub=True)
    server.play(2)
    server.start().ready()
    wait_for(lambda: server.told("state")["players"] == 2, 40, "two players in the state")
    expect(server.told("stop", when="empty")["stops_when_empty"], "the state does not say that it stops when empty")
    server.play(4, state=1)
    server.becomes("match", 40)
    time.sleep(15)
    expect(server.game() and server.told("state")["state"] == "match", "a running match was stopped")
    expect(not server.told("keep_running")["stops_when_empty"], "it could not be called off")
    server.play(0)
    server.becomes("lobby", 40)
    time.sleep(25)
    expect(server.game(), "it stopped although that was called off")
    server.told("stop", when="empty")
    server.becomes("stopped", 60)
    expect(not server.game(), "a game process still runs")


@check("restart-when-empty", "Restart when everyone has left: the match goes on, the next map is there once the last one has left, and it can be called off", BOTH)
def restart_when_empty(rig):
    server = rig.server(stub=True)
    server.play(4, state=1)
    server.start().ready()
    server.becomes("match", 40)
    before, state = server.game()["pid"], server.told("state")
    new = {**{name: value for name, value in state["saved"].items() if name not in ("ai", "other")}, "map": "_2x3_Ripple_2vs2_DEST", "combatRule": 1}
    state = server.told("restart", when="empty", lobby=new, revision=state["revision"])
    expect(state["restart_asked"] and state["restarts_when_empty"] and state["state"] == "match", f"the state is {state}")
    expect(not server.told("keep_running")["restart_asked"], "it could not be called off")
    server.told("restart", when="empty")
    time.sleep(25)
    expect(server.game()["pid"] == before, "the match was ended")
    server.play(0)
    wait_for(lambda: (game := server.game()) and game["pid"] != before, 60, "the restart of the empty server")
    server.becomes("lobby")
    expect(server.settings()["Map"] == "_2x3_Ripple_2vs2_DEST" and server.told("state")["running"]["map"] == "_2x3_Ripple_2vs2_DEST", "the old map is back")
    before = server.game()["pid"]
    time.sleep(25)
    expect(server.game()["pid"] == before, "it restarted a second time")


@check("stop-when-empty-and-someone-comes", "When everyone has left: people who came in just before the button was pressed are not thrown out")
def someone_comes(rig):
    server = rig.server(stub=True).start().ready()
    time.sleep(25)
    server.play(4, state=1)
    # Asked in the moment the game server has written it, before the first process has looked.
    code = ("import time\nend = time.monotonic() + 30\n"
            f"while 'NbPlayersAndIA=4' not in open('{server.run_folder()}/status').read() and time.monotonic() < end: time.sleep(0.01)\n")
    server.exec("python3", "-I", "-", "--json", server.question("stop", when="empty"), user="warhost-web",
                stdin=code.encode() + (REPO / "tests/control_client.py").read_bytes())
    time.sleep(15)
    state = server.told("state")
    expect(server.game() and state["state"] == "match" and state["stops_when_empty"], f"the match was ended: {state['state']}")


@check("ai-server-cannot-be-empty", "On a server with computer players 'when everyone has left' is refused with the reason, because Eugen's server counts them too")
def ai_server(rig):
    server = rig.server(stub=True)
    server.write("variables.ini", lobby("").replace("ModList = \n", "CoopVsAI = 1\n"))
    server.write("params_for_ai.json", rig.sh("cat /server/warhost/sample_decks.json"))
    server.start().ready()
    answer = server.ask("stop", when="empty")
    expect(not answer["ok"] and "cannot tell when everyone has left" in answer["error"], f"the answer is {answer}")
    state = server.told("state")
    expect(state["counts_ai"] and not state["players_known"], "the state claims to know the players")


@check("failed-start-keeps-page", "A mod nobody knows the number of stops the game server and not the page, where the mod can be switched off again", BOTH)
def failed_start(rig):
    server = rig.server()
    server.write("variables.ini", lobby(UNKNOWN))
    server.steam.away()
    server.start()
    server.answering()
    state = server.becomes("failed")
    expect(state["problem_code"] == "mod" and UNKNOWN in state["problem"], f"the problem is {state['problem']}")
    expect(not leftovers(server), f"temporary folders were left: {leftovers(server)}")
    server.save(mods=[])
    server.told("start")
    server.ready()
    loads(server, "", "with the mod switched off")


@check("restart-checks-first", "Save and restart with a mod that cannot be looked up leaves the running match alone and tells why", BOTH)
def restart_checks_first(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    server.steam.away()
    now = server.told("state")
    answer = server.ask("restart", lobby={**now["saved"], "serverName": "Not yet", "mods": [UNKNOWN]}, revision=now["revision"])
    expect(not answer["ok"] and UNKNOWN in answer["error"], f"the answer is {answer}")
    state = server.told("state")
    expect(server.game()["pid"] == before and state["state"] == "lobby", "the running server was touched")
    expect(state["running"]["serverName"] != "Not yet" and state["saved"]["serverName"] == "Not yet", "the state mixes up what runs and what is saved")
    server.steam.away(False)
    server.steam.publish(UNKNOWN, 5, 1000)
    server.told("restart")
    server.ready()
    loads(server, f"{UNKNOWN}/5", "once Steam answers")


@check("save-during-restart", "A mod turned on from a second browser while the old server goes down gets its number too, or players could not join")
def save_during_restart(rig):
    server = rig.server().start().ready()
    server.steam.publish(OSLO, 14, 1000)
    # A game server that hears nothing goes down only by force, 2.5 seconds later. That is the time for the save.
    server.python(f"import os; os.killpg(os.getpgid({server.game()['pid']}), 19)")
    text = server.exec("python3", "-I", "-", user="warhost-web", stdin=f"""
import json, socket
sock = socket.socket(socket.AF_UNIX)
sock.connect("/run/warhost/control.sock")
answers = sock.makefile()
def ask(**question):
    sock.sendall(json.dumps({{**question, "server": {server.game_port}}}).encode() + b"\\n")
    return json.loads(answers.readline())
first = ask(command="restart")
second = ask(command="save", lobby={{**first["saved"], "mods": ["{OSLO}"]}}, revision=first["revision"])
print(first["state"], second["ok"], second["state"])
""".encode())
    expect(text.split() == ["stopping", "True", "stopping"], f"the save did not come while the old server went down: {text}")
    server.ready()
    loads(server, f"{OSLO}/14", "saved while the old server went down")


@check("mod-update-while-running", "A mod that is updated while the server runs is noticed. The server restarts for it once nobody is in, and never with players in it", BOTH)
def mod_update(rig):
    server = rig.server(stub=True, env={"WARHOST_MOD_CHECK": "10", "WARHOST_EMPTY_FOR": "15"})
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 14, 1000)
    server.play(2)
    server.start().ready()
    before = server.game()["pid"]
    server.steam.publish(OSLO, 17, 2000)

    def mod():
        return next(entry for entry in server.told("state")["mods"] if entry["id"] == OSLO)
    wait_for(lambda: mod()["pending"], 40, "the new version being noticed")
    expect((mod()["running"], mod()["latest"], mod()["built_for"]) == (14, 17, 201602), f"the state says {mod()}")
    expect(server.told("state")["restarts_when_empty"], "the state does not say that it restarts when empty")
    time.sleep(30)
    expect(server.game()["pid"] == before, "the server restarted with two players in it")
    server.play(0)
    wait_for(lambda: (game := server.game()) and game["pid"] != before, 90, "the restart of the empty server")
    server.becomes("lobby")
    expect(server.settings()["ModList"] == f"{OSLO}/17" and mod()["running"] == 17 and not mod()["pending"], f"it now runs {mod()}")
    expect([line for line in server.logs().splitlines() if "Highway to Oslo" in line and "14 to 17" in line and "Nobody is in" in line], "the log does not say why it restarted")
    server.steam.away()
    server.steam.forget_calls()
    wait_for(server.steam.calls, 40, "the next look for updates")
    expect(server.told("state")["state"] == "lobby", "a Steam that is away disturbed the server")


@check("page-comes-back", "A page that dies is started again within seconds, and the match goes on", BOTH)
def page_comes_back(rig):
    server = rig.server().start().ready()
    before, page = server.game()["pid"], server.page_process()["pid"]
    for _ in range(3):
        server.python(f"import os; os.kill({page}, 9)")
        wait_for(lambda: server.page.answers(), 30, "the page answering again")
        now = server.page_process()
        expect(now["pid"] != page and now["uid"] != 0, f"the page is process {now['pid']} of user {now['uid']}")
        page = now["pid"]
    expect(server.game()["pid"] == before, "the game server was restarted with the page")
    expect("WebUI ended by itself" in server.log(), "the log says nothing about the page")
    one_of_each(server)


@check("socket-is-the-pages", "Only the page's user can talk to the first process, and his user cannot replace anything root runs", BOTH)
def socket_is_the_pages(rig):
    server = rig.server().start().ready()
    try_it = "QUESTION = " + repr(server.question("state")) + """
import json, os, socket
sock = socket.socket(socket.AF_UNIX)
try:
    sock.connect("/run/warhost/control.sock")
    sock.sendall(QUESTION.encode() + b"\\n")
    print("answer", json.loads(sock.makefile().readline())["ok"])
except OSError as problem:
    print("no", problem.strerror)
found = [os.path.join(place, name) for top in ("/server", "/run/warhost") for place, folders, names in os.walk(top) for name in [*folders, *names]
         if os.access(os.path.join(place, name), os.W_OK) and not os.path.islink(os.path.join(place, name))]
print(json.dumps(found))
"""
    answer, writable = server.python(try_it, user="warhost-web").splitlines()
    expect(answer == "answer True", f"the page's user gets: {answer}")
    expect(set(json.loads(writable)) == {"/run/warhost/control.sock"}, f"the page's user can write {writable}")
    answer, writable = server.python(try_it, user="65534:65534").splitlines()
    expect(answer.startswith("no") and writable == "[]", f"another user gets: {answer}, and can write {writable}")
    for message in ({"command": "exec"}, {"command": "state", "file": "/server/settings/login.ini"}, {"command": "stop", "when": "now", "server": "../10400"}):
        expect(not server.ask(**message)["ok"], f"{message} was accepted")
    expect(server.game(), "one of them stopped the server")


@check("disks-can-sleep", "An idle server writes nothing into the settings folder")
def disks_can_sleep(rig):
    server = rig.server(env={"WARHOST_STATUS_HEARTBEAT": "5"}).start().ready()
    wait_for(server.status, 30, "the first status file")
    time.sleep(8)

    def times():
        return rig.sh(f"find {server.host} -printf '%P %T@ %s\\n'")
    server.everything()
    before = times()
    time.sleep(35)
    expect(times() == before, f"something was written: {before} became {times()}")


@check("eugen-unreachable", "A server that cannot reach Eugen's matchmaking says so in its state, and what still is an example in the form is named in the log")
def eugen_unreachable(rig):
    server = rig.server(env={"HOST_OS": "Unraid"}).start().ready()
    state = wait_for(lambda: (now := server.told("state"))["matchmaking"] == "failing" and now, 40, "the state naming the failed connection")
    expect(state["state"] == "lobby" and state["host"] == "unraid", f"the state is {state['state']} on {state['host']}")
    state = wait_for(lambda: (now := server.told("state"))["problem"] and now, 90, "a sentence about it", every=2)
    expect(state["problem_code"] == "eugen" and "nobody can find it" in state["problem"], f"the problem is {state['problem']}")
    for field in ("Eugen login", "Eugen dedicated key"):
        expect(f"{field} still has the example text" in server.log(), f"the log does not name {field}")
