"""Saving, Save and restart, stopping, and a game process that dies."""
import pathlib
import re
import time

from checks import BOTH, check
from common import expect, wait_for


def leftovers(server):
    return [name for name in server.files() if ".warhost-stage" in name]


def one_of_each(server, note=""):
    """Exactly one game process, one page, and no dead or forgotten process beside them."""
    everything = server.processes()
    names = [item["name"] for item in everything]
    expect(names.count("warno-server") == 1, f"{note}{names.count('warno-server')} game processes are running: {names}")
    dead = {item["pid"]: item["name"] for item in everything if item["state"] == "Z"}
    if dead:
        # The start script runs short helpers all the time, and each is dead for some milliseconds before
        # it is collected. Only one that is still there a second later was forgotten.
        time.sleep(1)
        dead = {item["pid"]: item["name"] for item in server.processes() if item["state"] == "Z" and item["pid"] in dead}
    expect(not dead, f"{note}dead processes were never collected: {sorted(dead.values())}")
    expect(not leftovers(server), f"{note}temporary folders were left: {leftovers(server)}")


@check("settings-survive", "Saved settings and hand-written extra lines survive a container restart and a new container on the same folder", BOTH)
def settings_survive(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", server.read() + "PlayerMinLevel = 3\n")
    reply = server.page.save(name="Kept through everything", map="_2x3_Ripple_2vs2_CONQ", money=1500, minimum=3)
    expect(reply.ok, f"the save was refused: {reply.error}")
    saved = server.settings()
    want = {"ServerName": "Kept through everything", "Map": "_2x3_Ripple_2vs2_CONQ", "InitMoney": "1500", "NbMinPlayer": "3", "PlayerMinLevel": "3"}
    for key, value in want.items():
        expect(saved.get(key) == value, f"after the save, {key} is {saved.get(key)!r} and not {value!r}")
    for step in (server.again, server.replace):
        step()
        server.ready()
        expect(server.settings() == saved, f"variables.ini changed from {saved} to {server.settings()}")
        loaded = server.loaded()
        expect(loaded.get("ServerName") == want["ServerName"] and loaded.get("InitMoney", "1500") == "1500", f"the game server loaded {loaded}")
        expect(server.page.lobby()["money"] == 1500, "the page forgot the saved money")


@check("save-keeps-match", "Save alone writes the settings and leaves the running game process alone", BOTH)
def save_keeps_match(rig):
    server = rig.server().start().ready()
    before = server.game()["pid"]
    reply = server.page.save(name="Saved only", map="_2x3_Ripple_2vs2_CONQ")
    expect(reply.ok, f"the save was refused: {reply.error}")
    expect(server.settings()["ServerName"] == "Saved only", "the save did not reach variables.ini")
    one_of_each(server)
    expect(server.game()["pid"] == before, "Save alone replaced the game process")


@check("save-and-restart", "Save and restart asks first, then replaces the game process with one that has the new settings, five times in a row", BOTH)
def save_and_restart(rig):
    server = rig.server().start().ready()
    for turn in range(5):
        name = f"Restarted {turn}"
        old, before = server.game()["pid"], server.read()
        asked = server.page.save_and_restart(confirm=False, name=name)
        expect(asked.asks, f"the page did not ask before a restart: {asked.status} {asked.text[:200]}")
        expect(server.read() == before and server.game()["pid"] == old, "asking alone already changed something")
        reply = server.page.save_and_restart(name=name)
        expect(reply.restarted, f"the restart was refused: {reply.status} {reply.text[:300]}")
        wait_for(lambda: (now := server.game()) and now["pid"] != old, 60, "a new game process")
        server.ready()
        one_of_each(server, f"restart {turn + 1}: ")
        expect(old not in [item["pid"] for item in server.processes()], "the old game process is still there")
        expect(server.loaded().get("ServerName") == name, f"the new game process loaded {server.loaded().get('ServerName')!r}, not {name!r}")


@check("restart-unchanged", "Save and restart with nothing changed asks, restarts, and leaves the settings file byte for byte")
def restart_unchanged(rig):
    server = rig.server().start().ready()
    server.write("variables.ini", server.read() + "PlayerMinLevel = 3\n")
    old, before = server.game()["pid"], server.read()
    expect(server.page.save_and_restart(confirm=False).asks, "the page did not ask before a restart")
    reply = server.page.save_and_restart()
    expect(reply.restarted, f"the restart was refused: {reply.text[:300]}")
    server.ready()
    expect(server.game()["pid"] != old, "the game process was not replaced")
    expect(server.read() == before, "the settings file was rewritten although nothing changed")


@check("page-has-no-rights", "The page runs as a user that cannot touch the settings or the game, and still saves and restarts through its helper", BOTH)
def page_has_no_rights(rig):
    server = rig.server().start().ready()
    process, game = server.page_process(), server.game()
    expect(process["uid"] != 0, "the process that answers the network runs as root")
    found = server.python(f"""
import os
for name in ("", "variables.ini", "login.ini", "params_for_ai.json"):
    path = "/server/settings/" + name
    if os.access(path, os.W_OK): print("can write", path)
if os.access("/server/settings/login.ini", os.R_OK): print("can read login.ini")
for pid in (1, {game["pid"]}):
    try:
        os.kill(pid, 0)
        print("can signal process", pid)
    except PermissionError:
        pass
""", user=f"{process['uid']}:{process['gid']}").strip()
    expect(not found, f"the page's user {found}")
    reply = server.page.save_and_restart(name="Through the helper")
    expect(reply.restarted, f"the page could not save and restart: {reply.status} {reply.text[:300]}")
    server.ready()
    expect(server.game()["pid"] != game["pid"] and server.loaded().get("ServerName") == "Through the helper", "the restart did not load the save")
    expect(server.page_process()["uid"] != 0, "after the restart the page runs as root")


@check("stop", "docker stop ends a running server well within 10 seconds, without a kill, and leaves no process or temporary folder", BOTH)
def stop(rig):
    server = rig.server().start().ready()
    server.page.save_and_restart(name="Stopped later")
    server.ready()
    ident = server.state()["Pid"]
    rig.number("stop", server.stopped_cleanly(), "s")
    expect(not leftovers(server), f"temporary folders were left: {leftovers(server)}")
    expect(not pathlib.Path(f"/proc/{ident}").exists(), "the container's first process still exists on the host")
    expect("Server will exit" in server.logs(), "the game server was not told to stop")
    server.start_again().ready()
    expect(server.page.lobby()["name"] == "Stopped later", "the settings were lost")


@check("stop-while-steam-hangs", "docker stop also works while a start waits for a Steam that does not answer")
def stop_while_steam_hangs(rig):
    server = rig.server()
    server.write("variables.ini", "ServerName = Waiting\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\nModList = 3474588989\n")
    before = server.read()
    server.steam.hang()
    server.start()
    wait_for(server.steam.calls, 30, "the first question to Steam")
    code, seconds = server.stop()
    expect(server.read() == before, "the settings file was damaged")
    expect(not leftovers(server), f"temporary folders were left: {leftovers(server)}")
    expect(code != 137 and seconds < 10, f"exit code {code} after {seconds:.1f} s")
    rig.number("stop while Steam hangs", seconds, "s")


@check("game-dies", "A game process that dies is named in the log and comes back by itself. After the third time in ten minutes it stays off, "
       "with the page up and a sentence why, until somebody presses Start", BOTH)
def game_dies(rig):
    server = rig.server().start().ready()
    for turn, pause in ((1, 5), (2, 20), (3, None)):
        old = server.game()["pid"]
        server.python(f"import os; os.kill({old}, 9)")
        state = server.becomes("failed", 10)
        expect(state["problem_code"] == "ended" and re.search("ended by itself.*on signal 9", state["problem"]), f"the problem is {state['problem']}")
        expect(re.search("server ended by itself", server.logs()), "the log says nothing about it")
        expect(server.page.answers(), "the page went away with the game server")
        if pause:
            begin = time.monotonic()
            server.ready()
            expect(time.monotonic() - begin > pause - 4, f"end {turn}: the new one came too early for a pause of {pause} s")
            one_of_each(server, f"end {turn}: ")
    time.sleep(8)
    expect(server.game() is None and "3 times within 10 minutes" in server.told("state")["problem"], "it was started again after the third end")
    server.told("start")
    server.ready()
    one_of_each(server, "after Start: ")


@check("game-dies-no-page", "Without a page a game process that dies ends the container, with its error code and a line that says so")
def game_dies_no_page(rig):
    server = rig.server(env={"WEB_UI": "false"}).start().ready()
    server.python(f"import os; os.kill({server.game()['pid']}, 9)")
    code = server.ended()
    last = [line for line in server.logs().splitlines() if line.strip()][-1]
    expect(code == 137 and "ended by itself" in last, f"exit code {code}, and the log ends with: {last}")
