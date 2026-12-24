"""Five servers on one host network, the most that Eugen allows one account, and what their pages know of each other."""
import time

from checks import BOTH, check
from checks.players import measure
from common import expect, wait_for

PASSWORD = "one for all"


def shows(server, port, state, seconds=30):
    """Waits until a server's page shows the one on `port` in this state, and returns its tile."""
    return wait_for(lambda: (tile := server.page.servers().get(port, {})).get("state") == state and tile, seconds,
                    f"the page of {server.name} showing port {port} as {state}", every=0.5)


@check("five-servers", "Five servers side by side each have their own page, settings and game process, and do not disturb each other", limit=300)
def five_servers(rig):
    servers = rig.neighbourhood(5)
    for server in servers:
        server.start()
    for server in servers:
        server.ready(120)
    for number, server in enumerate(servers, 1):
        reply = server.page.save_and_restart(name=f"Server number {number}")
        expect(reply.ok, f"{server.name}: {reply.error}")
    for server in servers:
        server.ready(120)
    alive = {}
    for number, server in enumerate(servers, 1):
        lobby = server.page.lobby()
        expect(lobby["name"] == f"Server number {number}", f"the page of {server.name} shows {lobby['name']}")
        expect(lobby["game_port"] == server.game_port, f"the page of {server.name} names port {lobby['game_port']}")
        expect(server.loaded().get("ServerName") == f"Server number {number}", f"{server.name} loaded {server.loaded().get('ServerName')}")
        alive[server.name] = server.game()["pid"]
    measure(rig, servers)
    rig.number("five servers together", 5 * rig.numbers["memory per server"]["value"], "MiB")
    second, third = servers[1], servers[2]
    expect(second.page.save_and_restart(name="Only this one").ok, "the second server did not restart")
    second.ready()
    third.stopped_cleanly()
    for server in (servers[0], servers[3], servers[4]):
        expect(server.game()["pid"] == alive[server.name] and server.page.answers(), f"{server.name} was disturbed by its neighbours")
        expect(server.page.lobby()["name"].startswith("Server number"), f"{server.name} took another server's settings")
    third.start_again().ready()
    expect(third.page.lobby()["name"] == "Server number 3", "the third server came back with other settings")


@check("one-sign-in", "Five servers find each other. One sign-in opens all of them, and each can be seen, stopped, started and changed from the page of any other", BOTH, limit=300)
def one_sign_in(rig):
    servers = rig.neighbourhood(5, env={"WEB_PASSWORD": PASSWORD})
    for number, server in enumerate(servers, 1):
        server.write("variables.ini", f"ServerName = Evening {number}\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\n")
        server.start()
    for server in servers:
        server.ready(120)
    expect(servers[0].page.sign_in(PASSWORD).ok, "the sign-in was refused")
    ports = [server.web_port for server in servers]
    for server in servers:
        # What a browser does with a cookie: the same one goes to every port of that host.
        server.page.cookie = servers[0].page.cookie
        tiles = wait_for(lambda: sorted(tiles := server.page.servers()) == ports and all(tile["state"] == "lobby" for tile in tiles.values()) and tiles, 40,
                         f"all five on the page of {server.name}", every=0.5)
        names = [tile["lobby"]["serverName"] for _, tile in sorted(tiles.items())]
        expect(names == [f"Evening {number}" for number in range(1, 6)], f"the page of {server.name} shows {names}")
        expect([port for port, tile in tiles.items() if tile["self"]] == [server.web_port], f"the page of {server.name} takes another one for itself")
    alive = {server.name: server.game()["pid"] for server in servers}
    # Every server is asked once by another one: the first by the second, and so on round.
    for asked, asks in zip(servers, [*servers[1:], servers[0]]):
        far = asked.web_port
        reply = asks.page.do("stop", far, when="now")
        expect(reply.data.get("state") == "stopping" and reply.data["ports"]["page"] == far, f"{asks.name} asked {asked.name} to stop: {reply.status} {reply.text[:200]}")
        asked.becomes("stopped", 10)
        shows(asks, far, "stopped", 10)
        shows(servers[0], far, "stopped", 10)
        expect(asks.page.save(far, name=f"Changed by {asks.name}").ok, f"{asks.name} cannot save the settings of {asked.name}")
        reply = asks.page.do("start", far)
        expect(reply.data.get("state") == "starting", f"{asks.name} asked {asked.name} to start: {reply.status} {reply.text[:200]}")
        asked.becomes("lobby")
        expect(shows(asks, far, "lobby", 15)["lobby"]["serverName"] == f"Changed by {asks.name}", "the tile shows other settings")
        others = [server for server in servers if server is not asked and server.name in alive]
        expect(all(server.game()["pid"] == alive[server.name] for server in others), f"stopping {asked.name} disturbed another server")
        del alive[asked.name]
    reply = servers[4].page.save_and_restart(servers[2].web_port, name="Restarted from afar")
    expect(reply.restarted, f"the restart from another page was refused: {reply.text[:200]}")
    servers[2].becomes("lobby")
    expect(servers[2].told("state")["running"]["serverName"] == "Restarted from afar", "it runs with other settings")
    stranger = servers[3].page
    stranger.cookie = ""
    expect(stranger.do("stop", ports[0], when="now").status == 401 and servers[0].game(), "a stranger got through to a neighbour")


@check("neighbour-off", "A server whose container is off stays in the list with its last setup and its container's name, also after an update of the others, "
       "until it comes back or is taken off", BOTH)
def neighbour_off(rig):
    here, there = rig.neighbourhood(2)
    there.extra["HOST_CONTAINERNAME"] = "WARHOST-2"
    here.start(), there.start()
    here.ready(), there.ready()
    there.page.save(name="Big team night")
    wait_for(lambda: here.page.servers().get(there.web_port, {}).get("lobby", {}).get("serverName") and shows(here, there.web_port, "lobby"), 40, "the first page finding the second")
    # While it runs the tile shows what runs. The saved name counts once it is stopped.
    here.page.do("stop", there.web_port, when="now")
    there.becomes("stopped")
    shows(here, there.web_port, "stopped")
    there.stop()
    tile = shows(here, there.web_port, "away", 40)
    want = ("Big team night", "WARHOST-2", there.game_port)

    def setup(of):
        return of["lobby"].get("serverName"), of["container"], of["game_port"]
    expect(setup(tile) == want, f"the tile shows {tile}")
    reply = here.page.do("start", there.web_port)
    expect((reply.status, reply.code) == (503, "away") and "container is off" in reply.error, f"Start on it got {reply.status} {reply.text[:200]}")
    here.replace().ready()
    expect(setup(shows(here, there.web_port, "away", 40)) == want, "the new container has forgotten the setup")
    there.start_again()
    shows(here, there.web_port, "stopped", 90)
    there.stop()
    shows(here, there.web_port, "away", 40)
    expect(here.page.forget(there.web_port).ok and list(here.page.servers()) == [here.web_port], "it could not be taken off the list")
    time.sleep(6)
    expect(list(here.page.servers()) == [here.web_port], "it came back although it is off")


@check("older-neighbour", "A server with an older WARHOST beside this one is shown as older, is not touched, and one with another password stays closed", needs_old=True)
def older_neighbour(rig):
    here, old, closed = rig.neighbourhood(3)
    old.image = rig.upgrade_from
    closed.extra["WEB_PASSWORD"] = "its own"
    for server in (here, old, closed):
        server.start()
    for server in (here, old, closed):
        server.ready(90)
    shows(here, old.web_port, "older", 40)
    shows(here, closed.web_port, "locked", 40)
    for server, status, code in ((old, 409, "older"), (closed, 403, "locked")):
        reply = here.page.do("stop", server.web_port, when="now")
        expect((reply.status, reply.code) == (status, code) and server.game(), f"Stop for {server.name} got {reply.status} {reply.text[:200]}")
    # Only ports of known servers, whatever else listens there.
    expect(here.page.do("start", here.game_port).status == 404, "a port that is no server was tried")
    before = old.game()["pid"]
    old.replace(rig.image).ready()
    expect(old.game()["pid"] != before and shows(here, old.web_port, "lobby", 90), "after its update it is not shown as a server like any other")
