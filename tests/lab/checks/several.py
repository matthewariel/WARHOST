"""Five servers on one host network, the most that Eugen allows one account."""
from checks import check
from checks.players import measure
from common import expect


@check("five-servers", "Five servers side by side each have their own page, settings and game process, and do not disturb each other", limit=300)
def five_servers(rig):
    servers = [rig.server(f"s{number}") for number in range(1, 6)]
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
        expect(str(lobby.get("game_port", server.game_port)) == str(server.game_port), f"the page of {server.name} names port {lobby.get('game_port')}")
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
