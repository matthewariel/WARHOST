"""Workshop mods: the number a joining player needs, whatever Steam does."""
import time

from checks import BOTH, check
from common import PATIENCE, expect, wait_for

OSLO, RAMSTEIN, ARSENAL = "3474588989", "3705706772", "3415339374"
# Every mod in the page's lists on 2026-12-23. The page has no more than these eight.
LISTED = ("3811913066", "3363584349", OSLO, RAMSTEIN, ARSENAL, "3762638679", "3595948209", "3388575848")


def lobby(mods, name="Mods"):
    return (f"ServerName = {name}\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\nGameType = 0\nCombatRule = 2\n"
            f"ModList = {mods}\nInitMoney = 750\nTimeLimit = 1200\nScoreLimit = 2000\nIncomeRate = 3\nUpkeep = 0\n")


def loads(server, wanted, why):
    """What counts is the list Eugen's server read, because players are refused on any other number."""
    got = server.loaded().get("ModList", "")
    expect(got == wanted, f"{why}: the game server loaded ModList {got}, not {wanted}")


@check("mods-follow-steam", "A mod that is updated again and again is followed at every start and at every Save and restart", BOTH)
def mods_follow_steam(rig):
    server = rig.server()
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 14, 1000)
    server.start().ready()
    loads(server, f"{OSLO}/14", "first start")
    for version in (17, 18):
        server.steam.publish(OSLO, version, version * 1000)
        server.again().ready()
        loads(server, f"{OSLO}/{version}", "after an update between two starts")
    server.steam.publish(OSLO, 21, 21000)
    reply = server.page.save_and_restart()
    expect(reply.ok, f"the restart was refused: {reply.error}")
    server.ready()
    loads(server, f"{OSLO}/21", "after an update and Save and restart")
    expect(server.page.lobby()["mods"] == [OSLO], "the page lost the mod")


@check("mod-turned-on", "A mod turned on from the page gets its current number at the restart")
def mod_turned_on(rig):
    server = rig.server()
    server.steam.publish(RAMSTEIN, 14, 1000)
    server.start().ready()
    reply = server.page.save_and_restart(mods=[RAMSTEIN], map="_2x2_Ramstein_Conquest")
    expect(reply.ok, f"the restart was refused: {reply.error}")
    server.ready()
    loads(server, f"{RAMSTEIN}/14", "turned on from the page")


@check("mods-looked-up-for-the-page", "A stopped server asks Steam about every mod once somebody looks at them, by itself never, and starts with what it found")
def looked_up_for_the_page(rig):
    server = rig.server().start().ready()
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    for number, mod in enumerate(LISTED):
        server.steam.publish(mod, 60 + number, 1000)
    server.steam.forget_calls()
    time.sleep(5)
    expect(not server.steam.calls(), "it asked Steam although nobody looked")
    expect(server.told("check_mods")["state"] == "stopped", "the look changed the state")

    def latest():
        return [mod["latest"] for mod in server.told("state")["mods"] if mod["id"] in LISTED]
    wait_for(lambda: None not in latest(), 60, "the newest version of every mod")
    expect(sorted(latest()) == [60 + number for number in range(len(LISTED))], f"the state says {latest()}")
    server.steam.forget_calls()
    server.told("check_mods")
    time.sleep(3)
    expect(not server.steam.calls(), "a second look right after the first asked Steam again")
    state = server.told("state")
    server.told("restart", lobby={"mods": [OSLO]}, revision=state["revision"])
    server.ready()
    loads(server, f"{OSLO}/{60 + LISTED.index(OSLO)}", "after the look")


@check("mod-pinned", "A number the owner typed stays, and the log says when Steam is ahead of it")
def mod_pinned(rig):
    server = rig.server()
    server.write("variables.ini", lobby(f"{OSLO}/9"))
    server.steam.publish(OSLO, 17, 1000)
    for step in (server.start, server.again):
        step().ready()
        loads(server, f"{OSLO}/9", "a typed number")
        expect([line for line in server.logs().splitlines() if OSLO in line and "17" in line], "the log does not mention the newer number")


@check("steam-away", "With Steam away a server starts on the last known numbers, and a listed mod it never looked up starts too", BOTH)
def steam_away(rig):
    server = rig.server()
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 14, 1000)
    server.start().ready()
    server.steam.publish(OSLO, 17, 2000)
    server.steam.away()
    server.again().ready()
    loads(server, f"{OSLO}/14", "Steam away")
    reply = server.page.save_and_restart(mods=[OSLO, RAMSTEIN])
    expect(reply.ok, f"the restart was refused: {reply.error}")
    server.ready()
    got = server.loaded().get("ModList", "").split("-")
    expect(got[0] == f"{OSLO}/14" and len(got) == 2 and got[1].startswith(f"{RAMSTEIN}/"), f"the game server loaded {got}")
    server.steam.away(False)
    server.steam.publish(RAMSTEIN, 15, 3000)
    server.again().ready()
    loads(server, f"{OSLO}/17-{RAMSTEIN}/15", "Steam back again")


@check("one-refused-mod", "One mod that Steam refuses does not hold back the updates of the others")
def one_refused_mod(rig):
    server = rig.server()
    mods = (RAMSTEIN, OSLO, ARSENAL)
    server.write("variables.ini", lobby("-".join(mods)))
    for mod in mods:
        server.steam.publish(mod, 10, 1000)
    server.start().ready()
    for mod in mods:
        server.steam.publish(mod, 11, 2000)
    server.steam.refuse(RAMSTEIN)
    server.again().ready()
    loads(server, f"{RAMSTEIN}/10-{OSLO}/11-{ARSENAL}/11", "with Ramstein refused")
    server.steam.refuse(RAMSTEIN, False)
    server.again().ready()
    loads(server, "-".join(f"{mod}/11" for mod in mods), "once Steam allows it again")


@check("eight-mods-steam-hangs", "Eight known mods and a Steam that never answers delay a start by at most 90 seconds", limit=240)
def eight_mods_steam_hangs(rig):
    server = rig.server()
    server.write("variables.ini", lobby("-".join(LISTED)))
    for mod in LISTED:
        server.steam.publish(mod, 30, 1000)
    server.start().ready()
    wanted = "-".join(f"{mod}/30" for mod in LISTED)
    loads(server, wanted, "first start")
    server.steam.hang()
    begin = time.monotonic()
    server.again().lobby(120)
    seconds = time.monotonic() - begin
    rig.number("start with a hanging Steam", seconds, "s")
    expect(seconds < 90 * PATIENCE, f"the start took {seconds:.0f} s")
    loads(server, wanted, "Steam hangs")


@check("new-mods-steam-hangs", "Eight mods that were never looked up and a Steam that never answers: the log says what the start waits for, "
       "and the server opens within 90 seconds", limit=300)
def new_mods_steam_hangs(rig):
    server = rig.server()
    server.write("variables.ini", lobby("-".join(LISTED)))
    server.steam.hang()
    begin = time.monotonic()
    server.start()
    wait_for(lambda: [line for line in server.logs().splitlines() if "Steam" in line and "wait" in line.lower()], 20, "a log line about the wait for Steam")
    server.lobby(120)
    seconds = time.monotonic() - begin
    rig.number("first start with a hanging Steam", seconds, "s")
    expect(seconds < 90 * PATIENCE, f"the start took {seconds:.0f} s")
    got = [part.split("/")[0] for part in server.loaded().get("ModList", "").split("-")]
    expect(got == list(LISTED), f"the game server loaded {got}")


@check("steam-gets-no-secrets", "The program that talks to Steam gets neither the Eugen login nor the key")
def steam_gets_no_secrets(rig):
    server = rig.server()
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 14, 1000)
    server.start().ready()
    calls = server.steam.calls()
    expect(f"download {OSLO}" in calls, f"the fake Steam was never asked for the mod, so this check shows nothing: {calls}")
    expect(f"secret {OSLO}" not in calls, "the download got the Eugen login or key in its environment")
