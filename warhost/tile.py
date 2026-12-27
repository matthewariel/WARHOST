"""The short form of a server's state, for its tile at the top of the page. See docs/CONTROL.md."""

SHOWN = ("state", "nickname", "auto_start", "example", "since", "step", "restarting", "problem", "problem_code", "starts_again_at",
         "stops_when_empty", "restarts_when_empty", "players", "players_known", "counts_ai")
# All of a lobby that a tile shows.
LOBBY = ("serverName", "map", "gameType", "combatRule", "players", "team", "setup", "humanSide", "ai", "mods")


def short(state):
    """`state` is a whole answer to the command state."""
    lobbies = [state["running"], state["saved"]]
    if state["state"] in ("stopped", "failed"):
        lobbies.reverse()
    lobby = next((entry for entry in lobbies if entry), {})
    return {"port": state["ports"]["game"], **{name: state[name] for name in SHOWN}, "lobby": {name: lobby[name] for name in LOBBY if name in lobby}}
