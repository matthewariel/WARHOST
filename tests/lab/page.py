"""How the lab talks to the WebUI without a browser.

The only Python file that knows today's addresses and field names. When the page or
its API is redesigned, change this file and tests/ui/page-object.mjs. The checks use
the names below: name, map, players, team, minimum, mods, money, and so on.
"""
import json

from common import expect, http

# Neutral name -> field in today's JSON.
FIELDS = {
    "name": "serverName", "map": "map", "opposition": "gameType", "rule": "combatRule", "money": "initMoney",
    "time": "timeLimit", "score": "scoreLimit", "income": "incomeRate", "upkeep": "upkeep", "players": "players",
    "team": "team", "minimum": "minPlayers", "game_port": "gamePort", "web_port": "webPort",
}
HEADERS = {"X-WARHOST-Request": "1", "Content-Type": "application/json"}


class Reply:
    def __init__(self, status, text):
        self.status, self.text = status, text
        try:
            self.data = json.loads(text)
        except ValueError:
            self.data = {}
        self.ok = status == 200
        self.error = self.data.get("error", "") if isinstance(self.data, dict) else ""
        # The page wants a second, confirmed request before it restarts anything.
        self.asks = status == 409 and bool(self.data.get("confirmRestart") or self.data.get("confirmUnchanged"))
        self.restarted = self.ok and self.data.get("restarted") is True


class Page:
    def __init__(self, base):
        self.base = base

    def get(self, path):
        return http(self.base + path)

    def answers(self):
        return self.get("/")[0] == 200

    def lobby(self):
        """The saved lobby under neutral names. A Failed when the page cannot give it."""
        status, text = self.get("/api/lobby")
        expect(status == 200, f"the page gave no lobby: {status} {text[:200]}")
        data = json.loads(text)
        lobby = {name: data[field] for name, field in FIELDS.items() if field in data}
        lobby["mods"] = [part.split("/")[0] for part in data["modList"].split("-") if part]
        return lobby

    def _post(self, action, changes, confirm=()):
        form = self.lobby()
        form.update(changes)
        body = {FIELDS[name]: value for name, value in form.items() if name in FIELDS and not name.endswith("_port")}
        body.update({"action": action, "mods": form["mods"], "setup": "pvp"})
        if "ai" in form:
            # Humans on side 1, as the page's first choice does, with decks for the side it asks for.
            body.update({"setup": "pve", "humanSide": 1, "humans": form["humans"], "ai": form["ai"], "decks": {"0": [], "1": form["decks"]}})
        body.update({question: True for question in confirm})
        return Reply(*http(self.base + "/api/lobby", json.dumps(body).encode(), HEADERS))

    def post_raw(self, body, headers=HEADERS):
        """Whatever a broken or hostile client sends to the address that takes a save."""
        return Reply(*http(self.base + self.SAVE_ADDRESS, body, headers))

    def save(self, **changes):
        return self._post("save", changes)

    def save_and_restart(self, confirm=True, **changes):
        """Returns the page's question when confirm is off, and the answer after it otherwise."""
        first = self._post("restart", changes)
        if not confirm or not first.asks:
            return first
        return self._post("restart", changes, [key for key in ("confirmRestart", "confirmUnchanged") if first.data.get(key)])

    # Every address a curious visitor could try. Used to look for secrets.
    ADDRESSES = ("/", "/index.html", "/scenarios.json", "/api/lobby", "/login.ini", "/settings/login.ini", "/../settings/login.ini",
                 "/previews/../../settings/login.ini", "/previews/%2e%2e/%2e%2e/settings/login.ini", "/previews/index.json",
                 "/api/login", "/variables.ini", "/.warhost-webui.log", "/proc/self/environ", "/api/lobby?file=login.ini")
    SAVE_ADDRESS = "/api/lobby"


# The page of the release that the upgrade checks start from. Keep this class for it when Page changes.
OldPage = Page
