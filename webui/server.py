#!/usr/bin/env python3
"""A stand-in for the page backend of 1.30, until that one is merged. It serves today's index.html.

PID 1 starts it with the environment warhost/page.py describes. It owns no settings: every question goes to PID 1
over the control socket, and the answers are turned into the fields the old page knows.
"""
import json
import os
import pwd
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTROL = os.environ.get("WARHOST_CONTROL", "/run/warhost/control.sock")
LIMIT = 65536
UNCHANGED = "No settings have changed, are you sure you want to restart the container?"
CHANGED = "Save these settings and restart the container? The current match will stop."
FIELDS = ("serverName", "map", "gameType", "combatRule", "initMoney", "timeLimit", "scoreLimit", "incomeRate", "upkeep", "players", "team",
          "minPlayers", "mods", "setup", "humanSide", "decks")


def ask(command, **fields):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(340)
        sock.connect(CONTROL)
        sock.sendall(json.dumps({"command": command, **fields}).encode() + b"\n")
        with sock.makefile("rb") as answers:
            return json.loads(answers.readline())


def old_fields(picture):
    """The old page's idea of a lobby."""
    lobby = picture["saved"]
    numbers = {mod["id"]: mod for mod in picture["mods"]}
    mods = [f"{mod}/{numbers[mod]['running']}" if numbers.get(mod, {}).get("running") else mod for mod in lobby["mods"]]
    people = min(lobby["minPlayers"], lobby["players"] - 1) if lobby["setup"] == "pve" else lobby["team"]
    return {**{name: lobby[name] for name in FIELDS if name != "mods"}, "humans": people, "ai": lobby["players"] - people if lobby["setup"] == "pve" else lobby["team"],
            "modList": "-".join(mods), "modTags": "", "gamePort": str(picture["ports"]["game"]), "webPort": str(picture["ports"]["page"])}


def new_fields(form):
    """What the old page posts, as a lobby for PID 1. A field it left empty stays as it is."""
    lobby = {name: form[name] for name in FIELDS if form.get(name) not in (None, "")}
    if form.get("setup") == "pve":
        people, computers = int(form["humans"]), int(form["ai"])
        lobby.update(players=people + computers, team=max(people, computers), minPlayers=people, humanSide=int(form["humanSide"]))
    return lobby


class Handler(BaseHTTPRequestHandler):
    server_version = "WARHOST"

    def log_message(self, *_):
        pass

    def send(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/scenarios.json":
            self.send(200, (ROOT / "scenarios.json").read_bytes())
        elif path == "/api/lobby":
            picture = ask("state")
            self.send(200, old_fields(picture)) if picture["ok"] else self.send(409, {"error": picture["error"]})
        else:
            self.send(404, {"error": "Not found."})

    def do_POST(self):
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if self.path.split("?", 1)[0] != "/api/lobby":
            self.send(404, {"error": "Not found."})
        elif self.headers.get("X-WARHOST-Request") != "1" or origin and origin not in (f"http://{host}", f"https://{host}"):
            self.send(403, {"error": "Open the WebUI and save from there."})
        else:
            try:
                length = int(self.headers.get("Content-Length") or 0)
                form = json.loads(self.rfile.read(length)) if 0 <= length <= LIMIT else None
                self.send(*self.change(form, new_fields(form)))
            except (ValueError, TypeError, KeyError, AttributeError):
                self.send(400, {"error": "The WebUI sent an unreadable save."})

    def change(self, form, lobby):
        action, picture = form.get("action"), ask("state")
        if action not in ("save", "restart"):
            raise ValueError
        changed = any(str(picture["saved"][name]) != str(value) for name, value in lobby.items())
        if action == "restart" and changed and form.get("confirmRestart") is not True:
            return 409, {"error": CHANGED, "confirmRestart": True}
        if action == "restart" and not changed and form.get("confirmUnchanged") is not True:
            return 409, {"error": UNCHANGED, "confirmUnchanged": True}
        answer = ask(action, lobby=lobby, revision=picture["revision"])
        if not answer["ok"]:
            return 400, {"error": answer["error"]}
        return 200, {**old_fields(answer), **({"restarted": True, "changed": changed} if action == "restart" else {})}


def main():
    if "WARHOST_SIGN_IN_FD" in os.environ:
        # Better no page than one that ignores the owner's password.
        print("warning: WebUI did not start: this development version has no sign-in yet, and a WebUI password is set.", file=sys.stderr, flush=True)
        return 1
    try:
        server = ThreadingHTTPServer(("0.0.0.0", int(os.environ["WARHOST_WEB_PORT"])), Handler)
    except OSError:
        return 3
    if os.geteuid() == 0:
        user = pwd.getpwnam("warhost-web")
        os.setgroups([])
        os.setresgid(user.pw_gid, user.pw_gid, user.pw_gid)
        os.setresuid(user.pw_uid, user.pw_uid, user.pw_uid)
    server.daemon_threads = True
    server.serve_forever(poll_interval=3600)
    return 0


if __name__ == "__main__":
    sys.exit(main())
