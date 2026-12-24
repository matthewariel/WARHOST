"""Players, computer players and what an idle server costs."""
import json
import re
import time

from checks import BOTH, check
from common import PATIENCE, expect, wait_for
from rig import moment


@check("stub-matches-real", "The lab's stand-in for the game server writes the same status file as the real one, as often")
def stub_matches_real(rig):
    pair = [rig.server("real").start(), rig.server("stub", stub=True).start()]
    seen = {server.name: {} for server in pair}
    for server in pair:
        server.ready()

    def enough():
        for server in pair:
            text = server.status_text()
            stamp = re.search(r"^Timestamp=(\d+)$", text, re.M)
            if stamp:
                seen[server.name][int(stamp[1])] = re.sub(r"\d+$", "N", text, flags=re.M)
        return all(len(texts) >= 4 for texts in seen.values())
    wait_for(enough, 60, "four status files from each server", every=0.5)
    shape = {name: set(texts.values()) for name, texts in seen.items()}
    expect(shape["real"] == shape["stub"], f"the files differ: {shape}")
    for name, texts in seen.items():
        stamps = sorted(texts)[:4]
        gaps = [later - earlier for earlier, later in zip(stamps, stamps[1:])]
        expect(all(8 <= gap <= 12 for gap in gaps), f"{name} wrote every {gaps} s, not every 10 s")
    for server in pair:
        ports = sorted(kind for kind, number in server.game()["ports"] if number == server.game_port)
        expect(ports == ["tcp", "udp"], f"{server.name} holds its port for {ports}")
        server.stopped_cleanly()


@check("players-in-log", "The container log tells how many players are in, follows changes, and says when the game server goes silent")
def players_in_log(rig):
    server = rig.server(stub=True)
    server.play(3)
    server.start().ready()

    def said(pattern):
        return lambda: re.search(pattern, server.logs(), re.I | re.M) or not server.still_up()
    wait_for(said(r"\b3 players\b"), 45, "a log line about 3 players")
    # Eugen gives no meaning to a GameState other than 0. 1 stands for "a match runs" here and is not measured.
    server.play(4, state=1)
    wait_for(said(r"\b4 players\b"), 45, "a log line about 4 players")
    server.play(4, state=1, frozen=True)
    wait_for(said(r"^.*(stale|not updated|silent|no answer|not responding).*$"), 90, "a log line about the silent game server")
    server.play(1)
    wait_for(said(r"\b1 player\b"), 45, "a log line about 1 player")


@check("players-vs-ai", "A players-against-AI lobby saved from the page opens with computer players")
def players_vs_ai(rig):
    decks = json.loads(rig.sh("cat /server/warhost/sample_decks.json"))
    server = rig.server()
    server.write("variables.ini", "ServerName = By hand\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\nCoopVsAI = 1\n")
    server.write("params_for_ai.json", json.dumps(decks))
    server.start().ready()
    count = server.loaded().get("NbPlayersAndIA")
    expect(count == "4", f"the control failed: with Eugen's own decks on both sides the server reports {count} computer players, not 4")
    status = wait_for(server.status, 30, "the first status file")
    expect(status["NbPlayersAndIA"] == "4", f"the status file says {status}")
    ours = [{"name": "Eugen's sample deck", "deckContent": decks["1"][0]["deckContent"], "iaLevel": 2}]
    server.write("params_for_ai.json", '{\n  "0": [],\n  "1": []\n}\n')
    reply = server.page.save_and_restart(name="From the page", setup="pve", people_side=1, players=4, decks={"0": [], "1": ours})
    expect(reply.ok, f"the page refused the lobby: {reply.error}")
    server.ready()
    expect(server.loaded().get("ServerName") == "From the page", "the restart did not load the save")
    loaded = server.loaded()
    expect((loaded.get("NbPlayersAndIA"), loaded.get("CoopVsAI")), f"the server opened as {loaded}")
    expect(server.page.state()["running"]["ai"] == 4, "the page tells another number of computer players")
    count = int(loaded.get("NbPlayersAndIA", 0))
    expect(count == 4, f"the server opened with {count} computer players, not 4")
    # The page was told that people play the first side. The server says for every computer player which side he is on.
    sides = set(re.findall(r'^Client \d+ variable PlayerAlliance set to "(\d)"', server.logs().rsplit("Overriding Server Properties", 1)[-1], re.M))
    expect(sides == {"1"}, f"the computer plays on side {sides}, not on side 1")


@check("ai-lobby-of-v1.22", "A lobby against AI that the page of v1.22 saved opens without computer players. The owner is told so, and Save and restart repairs it")
def old_ai_lobby(rig):
    decks = json.loads(rig.sh("cat /server/warhost/sample_decks.json"))
    server = rig.server()
    server.write("variables.ini", "ServerName = Old\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\nCoopVsAI = 1\n")
    server.write("params_for_ai.json", json.dumps({"0": [], "1": decks["1"]}))
    server.start().ready()
    expect(server.loaded().get("CoopVsAI") == "0", f"Eugen's server does not turn the AI off any more: {server.loaded()}")
    state = server.told("state")
    expect((state["counts_ai"], state["running"]["ai"]) == (False, 0), f"the state speaks of computer players: {state['running']}")
    for said in (state["unsaved_note"], server.logs()):
        expect("turns the AI off" in said and "Save and restart" in said, f"the owner is not told: {said[-300:]}")
    reply = server.page.save_and_restart()
    expect(reply.ok, f"the restart was refused: {reply.error}")
    server.ready()
    state = server.told("state")
    expect(server.loaded().get("NbPlayersAndIA") == "4" and state["running"]["ai"] == 4 and not state["unsaved_note"], f"it was not repaired: {server.loaded()}")


@check("own-spelling", "Values in quotes and decks the page cannot show mean the same to the page as to Eugen's server, and a save of the name leaves them alone")
def own_spelling(rig):
    code = json.loads(rig.sh("cat /server/warhost/sample_decks.json"))
    long_name = {"name": "x" * 90, **code["0"][0]}
    decks = json.dumps({"0": [long_name], "1": [{**code["1"][0], "iaLevel": 0}]})
    text = ('ServerName = "By hand"\nMap = "_2x2_Hesse_2vs2_CONQ"\nNbMaxPlayer = "6"\nNbMinPlayer = 2\nMaxTeamSize = "3"\nInitMoney = "2000"\n'
            'CoopVsAI = "1"\nModList = "3474588989/14"\n')
    server = rig.server()
    server.write("variables.ini", text)
    server.write("params_for_ai.json", decks)
    server.start().ready()
    for name in ("By hand", "Another name"):
        loaded, shown = server.loaded(), server.told("state")["running"]
        expect((loaded["ServerName"], loaded["NbPlayersAndIA"], loaded["InitMoney"], loaded["ModList"]) == (name, "6", "2000", "3474588989/14"), f"the server has {loaded}")
        expect((shown["serverName"], shown["ai"], shown["initMoney"], shown["mods"], shown["setup"]) == (name, 6, 2000, ["3474588989"], "pve"), f"the page has {shown}")
        reply = server.page.save_and_restart(name="Another name")
        expect(reply.ok, f"the restart was refused: {reply.error}")
        server.ready()
    expect(server.read() == text.replace('"By hand"', "Another name"), f"the save changed more than the name: {server.read()}")
    expect(server.read("params_for_ai.json") == decks, "the save changed the decks")


@check("idle-cost", "What one idle server costs, running and stopped, as numbers. It fails only on an absurd amount", BOTH)
def idle_cost(rig):
    server = rig.server().start()
    wait_for(lambda: server.page.answers() or not server.still_up(), 60, "an answer from the page", every=0.02)
    rig.number("page answers after the container's start", time.time() - moment(server.state()["StartedAt"]), "s")
    server.ready()
    measure(rig, [server])
    took = []
    for _ in range(50):
        begin = time.monotonic()
        server.page.state()
        took.append(time.monotonic() - begin)
    rig.number("state on the page, middle of 50", 1000 * sorted(took)[25], "ms")
    server.told("stop", when="now")
    server.becomes("stopped", 10)
    measure(rig, [server], what="stopped server")


def measure(rig, servers, seconds=20, what="server"):
    """CPU time and memory of idle servers, from their own cgroups, so a busy machine changes little."""
    before, begin = [server.cpu_seconds() for server in servers], time.monotonic()
    time.sleep(seconds)
    after, end = [server.cpu_seconds() for server in servers], time.monotonic()
    memory = [server.memory_mib() for server in servers]
    cpu = [100 * (late - early) / (end - begin) for early, late in zip(before, after)]
    rig.number(f"idle CPU per {what}", sum(cpu) / len(cpu), "% of one core")
    rig.number(f"memory per {what}", sum(memory) / len(memory), "MiB")
    expect(max(cpu) < 40 * PATIENCE and max(memory) < 300, f"idle servers use {cpu} % CPU and {memory} MiB")
