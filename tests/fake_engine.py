#!/usr/bin/env python3
"""A stand-in for PID 1: speaks docs/CONTROL.md on its socket, without a game server.

The tests use `Engine` and `start_page`. By hand it starts whole servers with their pages, to look at the page in a browser:

    python3 tests/fake_engine.py --servers 5 --password secret --states lobby,stopped,stopped,match,failed
"""
import argparse
import contextlib
import hashlib
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.append(str(REPO))

from warhost import sign_in  # noqa: E402

KEY = "YOUR_EUGEN_DEDICATED_KEY_HERE"
LIMIT = 512 * 1024
SETUPS = [
    ("Friday 3v3 | Ramstein Air Base", "_2x2_Ramstein_Conquest", 6, 3, ["3705706772"]),
    ("Quick 2v2 | Jungle Law", "RDPort_JungleLaw_2v2_CONQ", 4, 2, ["3811913066"]),
    ("Big Team Night | Asgard 10v10", "RDPort_Asgard_10v10_CONQ", 20, 10, ["3811913066"]),
    ("Long Evening 2v2 | Paddy Field", "RDPort_PaddyField_2v2_CONQ", 4, 2, ["3811913066"]),
    ("Beginners | Hesse 2v2", "_2x2_Hesse_2vs2_CONQ", 4, 2, []),
]


def lobby(number=0):
    name, place, players, team, mods = SETUPS[number % len(SETUPS)]
    return {"serverName": name, "map": place, "gameType": 0, "combatRule": 2, "initMoney": 750, "timeLimit": 1200, "scoreLimit": 2000,
            "incomeRate": 3, "upkeep": 0, "players": players, "team": team, "minPlayers": 2, "mods": mods, "setup": "pvp", "humanSide": 1,
            "ai": players, "other": None, "decks": {"0": [], "1": []}}


class Engine:
    """Answers like PID 1, or badly: `mood` is good, slow, silent, cut, nonsense, other, huge, or refuse."""

    def __init__(self, path, number=0, state="lobby", step_seconds=0.05, page_port=None):
        self.path, self.mood, self.step_seconds = str(path), "good", step_seconds
        self.lock, self.asked, self.closed, self.job = threading.RLock(), [], False, 0
        self.saved, self.running = lobby(number), None
        self.pins, self.neighbours = {}, []
        self.port = page_port or 11400 + number
        self.set(state)
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)
        self.socket.bind(self.path)
        self.socket.listen(64)
        threading.Thread(target=self.accept, daemon=True).start()

    def close(self):
        self.closed = True
        self.socket.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)

    # The server it pretends to run.

    def set(self, state, players=0):
        with self.lock:
            self.job += 1
            self.state, self.since, self.step, self.leaves = state, int(time.time()), "", False
            self.players = players
            self.problem, self.code = ("The game server ended by itself.", "ended") if state == "failed" else ("", "")
            if state in ("stopped", "failed"):
                self.running = None
            elif state != "stopping":
                self.running = json.loads(json.dumps(self.saved))

    def later(self, *steps):
        """Goes through (state, step) pairs, one after every `step_seconds`, until something else happens."""
        job = self.job

        def go():
            nonlocal job
            for state, step in steps:
                time.sleep(self.step_seconds)
                with self.lock:
                    if self.job != job:
                        return
                    if state != self.state:
                        self.set(state)
                        job = self.job
                    self.step = step
        threading.Thread(target=go, daemon=True).start()

    def begin(self):
        self.set("starting")
        self.step = "mods"
        self.later(("starting", "starting"), ("starting", "opening"), ("lobby", ""))

    def revision(self):
        return hashlib.sha256(json.dumps([self.saved, self.pins], sort_keys=True).encode()).hexdigest()[:16]

    def snapshot(self):
        mods = [{"id": "3811913066", "name": "Red Dragon map pack", "author": "Zim", "kind": "maps", "on": "3811913066" in self.saved["mods"],
                 "mode": "pin" if "3811913066" in self.pins else "follow", "pinned": self.pins.get("3811913066"), "running": 27, "latest": 27, "built_for": 201602, "pending": False,
                 "checked": int(time.time()) - 300, "note": ""}]
        return {"ok": True, "state": self.state, "since": self.since, "step": self.step, "restarting": False,
                "problem": self.problem, "problem_code": self.code, "starts_again_at": None,
                "stops_when_empty": self.leaves, "restarts_when_empty": False, "players": self.players, "players_known": True, "counts_ai": False,
                "matchmaking": "connected" if self.state in ("lobby", "match") else "unknown", "running": self.running, "saved": self.saved,
                "revision": self.revision(), "unsaved_note": "", "mods": mods, "last_mod_check": int(time.time()) - 300,
                "versions": {"warhost": "1.30", "game": 217301, "game_name": "Nemesis #9"},
                "ports": {"game": self.port - 1000, "page": self.port}, "address": "192.0.2.50", "host": "unraid",
                "container": f"WARHOST-{self.port - 11399}" if self.port >= 11400 else "WARHOST"}

    def do(self, message):
        """The answer to one command."""
        command = message.get("command")
        with self.lock:
            if command in ("save", "restart") and "lobby" in message:
                if message.get("revision") != self.revision():
                    return {"ok": False, "error": "Somebody else has changed these settings.", "error_code": "changed_elsewhere"}
                if not isinstance(message["lobby"], dict) or not message["lobby"].get("serverName"):
                    return {"ok": False, "error": "Server name is empty."}
                self.saved = {**self.saved, **message["lobby"]}
            if command in ("start", "restart"):
                self.begin()
            elif command == "stop" and message.get("when") == "empty" and self.players:
                self.leaves = True
            elif command == "stop":
                self.set("stopping")
                self.later(("stopped", ""))
            elif command == "keep_running":
                self.leaves = False
            elif command == "mod":
                if message.get("mode") == "pin":
                    self.pins[message.get("id")] = message.get("version")
                else:
                    self.pins.pop(message.get("id"), None)
            elif command not in ("state", "save"):
                return {"ok": False, "error": "This server does not know that command."}
            return self.snapshot()

    # The socket.

    def accept(self):
        while True:
            try:
                visitor, _ = self.socket.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(visitor,), daemon=True).start()

    def serve(self, visitor):
        with visitor, contextlib.suppress(OSError):
            file = visitor.makefile("rb")
            while line := file.readline(LIMIT + 1):
                self.reply(visitor, json.loads(line))

    def reply(self, visitor, message):
        if message["command"] == "neighbours":
            # The page asks this on its own, so it is not counted among what visitors asked for.
            self.neighbours = message.get("servers", self.neighbours)
            visitor.sendall(json.dumps({"ok": True, "servers": self.neighbours}).encode() + b"\n")
            return
        self.asked.append(message)
        mood = self.mood
        if mood == "silent":
            time.sleep(1000)
        if mood == "slow":
            time.sleep(1.5)
        if mood == "refuse":
            answer = {"ok": False, "error": "The disk is full."}
        else:
            answer = self.do(message)
        line = json.dumps(answer).encode() + b"\n"
        if mood == "nonsense":
            line = b"<html>\n"
        elif mood == "other":
            line = b'{"ok": true, "state": "dancing"}\n'
        elif mood == "huge":
            line = b'{"ok": true, "state": "' + b"x" * 2 * LIMIT + b'"}\n'
        elif mood == "cut":
            line = line[:len(line) // 2]
        visitor.sendall(line)
        if mood == "cut":
            visitor.shutdown(socket.SHUT_RDWR)


def start_page(port, control, password="", key=KEY, handed_over=None, starter=(sys.executable,), **environment):
    """Starts the page as PID 1 does. `handed_over` replaces what goes through the pipe."""
    environment = {"WARHOST_WEB_PORT": str(port), "WARHOST_VERSION": "1.30", "WARHOST_CONTROL": str(control), "PATH": os.environ["PATH"], **environment}
    ends = ()
    if password or handed_over is not None:
        ends = os.pipe()
        os.write(ends[1], sign_in.derive(password, key) if handed_over is None else handed_over)
        os.close(ends[1])
        environment["WARHOST_SIGN_IN_FD"] = str(ends[0])
    try:
        return subprocess.Popen([*starter, "-I", "-B", "-X", "utf8", str(REPO / "webui/server.py")], env=environment, pass_fds=ends[:1],
                                stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
    finally:
        if ends:
            os.close(ends[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=11400, help="page port of the first server")
    parser.add_argument("--servers", type=int, default=1, choices=range(1, 6))
    parser.add_argument("--states", default="lobby", help="one state per server, joined with commas. The rest is stopped")
    parser.add_argument("--players", type=int, default=2, help="how many people are in the first server")
    parser.add_argument("--password", default="")
    chosen = parser.parse_args()
    states = [*chosen.states.split(","), *["stopped"] * 5]
    with tempfile.TemporaryDirectory(prefix="warhost-fake-") as folder:
        pages = []
        for number in range(chosen.servers):
            port, path = chosen.port + number, pathlib.Path(folder, f"{number}.sock")
            engine = Engine(path, number, states[number], step_seconds=3, page_port=port)
            engine.players = chosen.players if engine.state in ("lobby", "match") and not number else 0
            pages.append(start_page(port, path, chosen.password, WARHOST_PAGE_PORTS=f"{chosen.port}-{chosen.port + 9}"))
            print(f"{states[number]}: http://127.0.0.1:{port}/", flush=True)
        try:
            signal.pause()
        except KeyboardInterrupt:
            pass
        finally:
            for page in pages:
                page.terminate()


if __name__ == "__main__":
    main()
