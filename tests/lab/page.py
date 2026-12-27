"""How the lab talks to the WebUI without a browser.

The only Python file that knows the page's addresses and field names. When its API changes, change this file and
tests/ui/page-object.mjs. The checks use the names below: name, map, players, team, minimum, mods, money, and so on.
"""
import json

from common import expect, http

# Neutral name -> field of a lobby, see docs/CONTROL.md.
FIELDS = {
    "name": "serverName", "map": "map", "opposition": "gameType", "rule": "combatRule", "money": "initMoney",
    "time": "timeLimit", "score": "scoreLimit", "income": "incomeRate", "upkeep": "upkeep", "players": "players",
    "team": "team", "minimum": "minPlayers", "mods": "mods", "setup": "setup", "people_side": "humanSide", "decks": "decks",
}
MARKER = {"X-WARHOST-Request": "1", "Content-Type": "application/json"}


class Reply:
    def __init__(self, status, text, headers=None):
        self.status, self.text, self.headers = status, text, headers or {}
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        self.data = data if isinstance(data, dict) else {}
        self.ok = status == 200
        self.error, self.code = self.data.get("error", ""), self.data.get("error_code", "")
        self.restarted = self.ok and self.data.get("state") in ("stopping", "starting")


class Page:
    """The page of one container, as one visitor sees it. After sign_in() he keeps his cookie, as a browser does.

    Its servers are known by their game ports. `port` is the first one, and is meant wherever none is given."""

    def __init__(self, base, port, cookie=""):
        self.base, self.port, self.cookie = base, port, cookie

    @property
    def headers(self):
        """What the page's own script sends with a change."""
        return {**MARKER, "Origin": self.base, **self.visitor()}

    def visitor(self):
        return {"Cookie": self.cookie} if self.cookie else {}

    def get(self, path, **headers):
        return Reply(*http(self.base + path, headers={**self.visitor(), **headers}))

    def post(self, path, body, headers=None):
        """Whatever a visitor sends, senseless or not. Bytes go out as they are."""
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        # A restart with new mods answers when they have been looked up.
        return Reply(*http(self.base + path, body, self.headers if headers is None else headers, timeout=120))

    def answers(self):
        return self.get("/api/hello").ok

    # One server

    def address(self, command, port=None):
        return f"/api/s/{port or self.port}/{command}"

    def state(self, port=None):
        """The full state. A Failed when the page cannot give it."""
        reply = self.get(self.address("state", port))
        expect(reply.ok, f"the page gave no state: {reply.status} {reply.text[:200]}")
        return reply.data

    def do(self, command, port=None, **fields):
        return self.post(self.address(command, port), fields)

    def lobby(self, port=None):
        """The saved lobby under neutral names."""
        state = self.state(port)
        return {**{name: state["saved"][field] for name, field in FIELDS.items()},
                "game_port": state["ports"]["game"], "web_port": state["ports"]["page"]}

    def _with(self, command, changes, port=None):
        state = self.state(port)
        return self.do(command, port, lobby={**state["saved"], **{FIELDS[name]: value for name, value in changes.items()}}, revision=state["revision"])

    def save(self, port=None, **changes):
        return self._with("save", changes, port)

    def save_and_restart(self, port=None, **changes):
        return self._with("restart", changes, port)

    # All of them

    def overview(self):
        """The tiles, and what stands beside them: other containers, folders that are no server, and so on."""
        reply = self.get("/api/servers")
        expect(reply.ok, f"the page gave no servers: {reply.status} {reply.text[:200]}")
        return reply.data

    def servers(self):
        """Game port -> tile."""
        return {tile["port"]: tile for tile in self.overview()["servers"]}

    # Signing in

    def sign_in(self, password):
        reply = self.post("/api/sign-in", {"password": password})
        if reply.ok:
            self.cookie = reply.headers.get("Set-Cookie", "").partition(";")[0]
        return reply

    def sign_out(self):
        reply = self.post("/api/sign-out", {})
        self.cookie = reply.headers.get("Set-Cookie", "").partition(";")[0]
        return reply

    def every_address(self):
        """Every address a curious visitor could try. Used to look for secrets."""
        return ("/", "/index.html", "/js/main.js", "/scenarios.json", "/api/hello", "/api/servers", self.address("state"), self.address("state") + "?file=login.ini",
                "/api/s/../login.ini", "/login.ini", "/settings/login.ini", "/../settings/login.ini", "/fonts/../../settings/login.ini",
                "/fonts/%2e%2e/%2e%2e/settings/login.ini", "/api/login", "/variables.ini", "/server.py", "/proc/self/environ", "/api/lobby")


class OldPage:
    """The page of the releases that the upgrade checks start from, v1.20 and v1.22. It has one address for everything and asks before a restart."""

    def __init__(self, base, port, cookie=""):
        self.base, self.cookie = base, ""

    def answers(self):
        return http(self.base + "/")[0] == 200

    def lobby(self):
        status, text, _ = http(self.base + "/api/lobby")
        expect(status == 200, f"the old page gave no lobby: {status} {text[:200]}")
        data = json.loads(text)
        fields = {name: field for name, field in FIELDS.items() if name not in ("setup", "people_side", "decks")}
        return {**{name: data[field] for name, field in fields.items() if field in data}, "mods": [part.split("/")[0] for part in data["modList"].split("-") if part]}

    def save_and_restart(self, **changes):
        form = {FIELDS[name]: value for name, value in {**self.lobby(), **changes}.items()}
        body = {**form, "action": "restart", "setup": "pvp", "confirmRestart": True, "confirmUnchanged": True}
        return Reply(*http(self.base + "/api/lobby", json.dumps(body).encode(), MARKER))
