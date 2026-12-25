#!/usr/bin/env python3
"""A stand-in for PID 1: speaks docs/CONTROL.md on its socket, without a game server. The settings go through the real warhost/lobby.py.

The tests use `Engine` and `start_page`. By hand it starts whole servers with their pages, to look at the page in a browser:

    python3 tests/fake_engine.py --servers 5 --password secret --states lobby,stopped,stopped,match,failed

Besides PID 1's own states, a server can be `eugen` (up, and cannot reach Eugen), `crashed` (starts again by itself), `ai` (computer
players in the lobby), or one whose page is missing or strange: `off`, `older`, `locked`, `silent`.

While it runs it takes one JSON object per line on its standard input. tests/ui/page_test.mjs drives it that way:

    {"server": 0, "state": "match", "players": 4}       {"server": 0, "mood": "slow"}        {"server": 1, "page": "off"}
    {"server": 0, "save": {"serverName": "Theirs"}}     {"server": 0, "mod": {"id": "3705706772", "latest": 14, "pending": true}}
    {"server": 0, "fresh": true, "state": "lobby"}      {"server": 0, "show": true}, which prints the whole state instead of "done"
    {"server": 0, "do": {"command": "stop", "when": "empty"}}, which PID 1 does without the page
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.append(str(REPO))

from warhost import catalog, ini, lobby as lobbies, sign_in  # noqa: E402
from warhost.log import Refused  # noqa: E402

KEY = "YOUR_EUGEN_DEDICATED_KEY_HERE"
LIMIT = 512 * 1024
CATALOG = catalog.load(REPO / "webui/scenarios.json")
# Eugen's own sample decks are only in the image. This stands in for them.
SAMPLE = '{"0": [{"deckContent": "SAMPLEDECKONE", "iaLevel": 3}], "1": [{"deckContent": "SAMPLEDECKTWO", "iaLevel": 3}]}'
SETUPS = [
    {"serverName": "Friday 3v3 | Ramstein Air Base", "map": "_2x2_Ramstein_Conquest", "players": 6, "team": 3, "mods": ["3705706772"],
     "initMoney": 1500, "timeLimit": 2400, "upkeep": 5},
    {"serverName": "Quick 2v2 | Jungle Law", "map": "RDPort_JungleLaw_2v2_CONQ", "mods": ["3811913066"], "initMoney": 1000, "scoreLimit": 1000, "upkeep": 5},
    {"serverName": "Big Team Night | Asgard 10v10", "map": "RDPort_Asgard_10v10_CONQ", "players": 20, "team": 10, "mods": ["3811913066"],
     "initMoney": 2000, "timeLimit": 3600, "scoreLimit": 4000, "upkeep": 7},
    {"serverName": "Long Evening 2v2 | Paddy Field", "map": "RDPort_PaddyField_2v2_CONQ", "mods": ["3811913066"], "initMoney": 3000, "timeLimit": 0,
     "scoreLimit": 4000, "upkeep": 7},
    {"serverName": "Beginners | Hesse 2v2", "initMoney": 1000, "timeLimit": 3600},
]
AGAINST_AI = {"setup": "pve", "humanSide": 1, "decks": {"0": [], "1": [{"name": "PACT starter armour", "deckContent": "FBKxYRAHgqTQxNpEXicHUD", "iaLevel": 2}]}}
# Mod id -> [Version that runs and is the latest, the game it was built for]. As read on 2026-12-23, see docs/EVIDENCE.md.
VERSIONS = {"3811913066": [27, 201602], "3363584349": [1043, 217301], "3474588989": [17, 217301], "3705706772": [14, 217301], "3415339374": [23, 217301],
            "3762638679": [46, 217301], "3595948209": [16, 201602], "3388575848": [9, 217301]}


class Engine:
    """Answers like PID 1, or badly: `mood` is good, slow, silent, stuck, cut, nonsense, other, huge, refuse, or no_mod. Stuck is silent until the mood changes."""

    def __init__(self, path, number=0, state="lobby", step_seconds=0.05, page_port=None):
        self.path, self.mood, self.step_seconds = str(path), "good", step_seconds
        self.lock, self.asked, self.closed, self.job = threading.RLock(), [], False, 0
        self.neighbours, self.versions, self.running = [], {}, None
        self.leaves = self.restarts = False
        self.more = {}  # fields of the state that a test wants to be something else
        self.port, self.number = page_port or 11400 + number, number
        self.had = []  # every setting it had since somebody asked for the whole state, see main()
        self.forget_all()
        self.set(state)
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)
        self.socket.bind(self.path)
        self.socket.listen(64)
        threading.Thread(target=self.accept, daemon=True).start()

    def forget_all(self):
        """The settings it began with, and nothing known of any mod."""
        self.files, self.other, self.pins, self.mood = [None, None], {}, {}, "good"
        self.known = {}  # mod id -> what WARHOST has found out about it, which is nothing until a start or check_mods
        self.store(SETUPS[self.number % len(SETUPS)])

    # The settings, kept as Eugen's two files.

    @property
    def saved(self):
        return lobbies.read(*self.files, self.other)

    def store(self, new):
        """A Refused when they cannot be."""
        text, decks, self.other = lobbies.save(new, *self.files, CATALOG, SAMPLE, self.other, self.pins)
        self.files = [text, decks or self.files[1]]
        self.remember()

    def remember(self):
        self.had.append({"saved": self.saved, "pins": dict(self.pins)})

    def write(self, line):
        """A line somebody has written into variables.ini by hand."""
        key, _, value = line.partition("=")
        self.files[0] = ini.put(self.files[0], key.strip(), value.strip())

    def close(self):
        self.closed = True
        self.socket.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)

    # The server it pretends to run.

    def set(self, state, players=0, **more):
        """`more` are fields of the state as they are in docs/CONTROL.md."""
        with self.lock:
            self.more = more
            self.job += 1
            self.state, self.since, self.step, self.leaves, self.restarts = state, int(time.time()), "", False, False
            self.players = players
            self.problem, self.code = ("The game server ended by itself.", "ended") if state == "failed" else ("", "")
            if state in ("stopped", "failed"):
                self.running = None
            elif state != "stopping":
                self.running = self.saved
                self.learn(self.running["mods"])
                self.versions = {mod: self.pins.get(mod) or self.known.get(mod, {}).get("latest") for mod in self.running["mods"]}

    def learn(self, mods):
        """What Steam says of these mods, without anything a test has said of them."""
        for mod in mods:
            if mod in VERSIONS:
                self.known[mod] = {"latest": VERSIONS[mod][0], "built_for": VERSIONS[mod][1], "checked": int(time.time()), **self.known.get(mod, {})}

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
        return hashlib.sha256(json.dumps([self.files, self.pins], sort_keys=True).encode()).hexdigest()[:16]

    def snapshot(self):
        saved, running = self.saved, self.running
        ids = dict.fromkeys([*CATALOG.mods, *saved["mods"], *(running["mods"] if running else ())])
        runs = self.versions if running else {}
        found = []
        for mod in ids:
            listed, about = CATALOG.mods.get(mod), self.known.get(mod, {})
            found.append({"id": mod, "name": listed.name if listed else "", "author": listed.author if listed else "", "kind": listed.kind if listed else "mod",
                          "on": mod in saved["mods"], "mode": "pin" if mod in self.pins else "follow", "pinned": self.pins.get(mod), "running": runs.get(mod),
                          "latest": None, "built_for": None, "pending": bool(runs.get(mod) and mod not in self.pins and runs[mod] != about.get("latest")),
                          "checked": None, "note": "", **about})
        up = self.state in ("lobby", "match")
        counts_ai = bool(up and running["setup"] == "pve")
        return {"ok": True, "state": self.state, "since": self.since, "step": self.step, "restarting": False,
                "problem": self.problem, "problem_code": self.code, "problem_mod": "", "starts_again_at": None,
                "stops_when_empty": self.leaves, "restarts_when_empty": up and not counts_ai and not self.leaves and (self.restarts or any(mod["pending"] for mod in found)),
                "restart_asked": self.restarts,
                "players": running["ai"] if counts_ai else self.players, "players_known": up and not counts_ai, "counts_ai": counts_ai,
                "matchmaking": "connected" if up else "unknown", "running": running, "saved": saved,
                "revision": self.revision(), "unsaved_note": lobbies.kept_unseen(*self.files), "mods": found, "last_mod_check": max((mod["checked"] for mod in found if mod["checked"]), default=None),
                "versions": {"warhost": "1.30", "game": 217301, "game_name": "Nemesis #9"},
                "ports": {"game": self.port - 1000, "page": self.port}, "address": "192.0.2.50", "host": "unraid",
                "container": f"WARHOST-{self.port - 11399}" if self.port >= 11400 else "WARHOST", **self.more}

    def do(self, message):
        """The answer to one command."""
        command = message.get("command")
        with self.lock:
            if command in ("save", "restart") and "lobby" in message:
                if message.get("revision") != self.revision():
                    return {"ok": False, "error": "Somebody else has changed these settings.", "error_code": "changed_elsewhere"}
                try:
                    self.store(message["lobby"])
                except Refused as problem:
                    return {"ok": False, "error": str(problem)}
            if command == "restart" and message.get("when") == "empty" and self.players:
                self.leaves, self.restarts = False, True
            elif command in ("start", "restart"):
                self.begin()
            elif command == "stop" and message.get("when") == "empty" and self.players:
                self.leaves, self.restarts = True, False
            elif command == "stop" and self.state in ("failed", "stopped"):
                self.set("stopped")
            elif command == "stop":
                self.set("stopping")
                self.later(("stopped", ""))
            elif command == "keep_running":
                self.leaves = self.restarts = False
            elif command == "check_mods":
                self.learn(CATALOG.mods)
            elif command == "mod":
                if message.get("mode") == "pin":
                    self.pins[message.get("id")] = message.get("version")
                else:
                    self.pins.pop(message.get("id"), None)
                self.remember()
            elif command not in ("state", "save"):
                return {"ok": False, "error": "This server does not know that command."}
            return self.snapshot()

    def show(self):
        """The state, and every setting it had since the last time."""
        with self.lock:
            had, self.had = self.had, []
            return {**self.snapshot(), "had": had}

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
        if mood == "stuck":
            while self.mood == "stuck":
                time.sleep(0.05)
            return
        if mood == "slow":
            time.sleep(1.5)
        if mood == "refuse":
            answer = {"ok": False, "error": "The disk is full."}
        elif mood == "no_mod" and message["command"] == "restart":
            answer = {"ok": False, "error": "DepotDownloader exited with status 1.", "error_code": "mod"}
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


class OldPage(BaseHTTPRequestHandler):
    """As much of the page of v1.22 as another page sees of it."""
    server_version, sys_version = "WARHOST", ""

    def do_GET(self):
        self.send_error(404)

    def log_message(self, *_args):
        pass


class Machine:
    """Up to five servers with their pages on one machine."""

    def __init__(self, folder, first_port, password, step_seconds):
        self.folder, self.first_port, self.password, self.step_seconds = pathlib.Path(folder), first_port, password, step_seconds
        self.engines, self.pages = [], []

    def add(self, state, players):
        number = len(self.engines)
        engine = Engine(self.folder / f"{number}.sock", number, "stopped", self.step_seconds, self.first_port + number)
        self.engines.append(engine)
        self.pages.append(None)
        self.change(number, "on" if state not in ("off", "older", "locked") else state, state, players)

    def change(self, number, page=None, state=None, players=0):
        """`state` as in the command line's --states, `page` is on, off, older, or locked."""
        engine = self.engines[number]
        since = int(time.time()) - 23 * 60 - 5
        if state == "eugen":
            engine.set("lobby", problem="The server cannot reach Eugen's matchmaking, so nobody can find it.", problem_code="eugen", matchmaking="failing")
        elif state == "crashed":
            engine.set("failed", problem="The game server ended by itself with signal 11. WARHOST starts it again in 20 seconds.", starts_again_at=int(time.time()) + 20)
        elif state == "ai":
            engine.store(AGAINST_AI)
            engine.set("lobby")
        elif state == "silent":
            engine.mood = "silent"
        elif state in ("match", "lobby", "starting", "stopping", "stopped", "failed"):
            engine.set(state, players, **({"since": since} if state == "match" else {}))
            if state == "starting":
                engine.begin()
        if page:
            self.end_page(number)
            port = self.first_port + number
            if page == "older":
                self.pages[number] = ThreadingHTTPServer(("0.0.0.0", port), OldPage)
                threading.Thread(target=self.pages[number].serve_forever, daemon=True).start()
            elif page != "off":
                password = "another password" if page == "locked" else self.password
                self.pages[number] = start_page(port, engine.path, password, WARHOST_PAGE_PORTS=f"{self.first_port}-{self.first_port + 9}")

    def end_page(self, number):
        page, self.pages[number] = self.pages[number], None
        if isinstance(page, ThreadingHTTPServer):
            page.shutdown()
            page.server_close()
        elif page:
            page.terminate()
            page.wait()
            page.stderr.close()

    def obey(self, wish):
        """One line of the standard input."""
        engine = self.engines[wish["server"]]
        with engine.lock:
            if wish.get("fresh"):
                engine.forget_all()
            engine.mood = wish.get("mood", engine.mood)
            if "save" in wish:
                engine.store(wish["save"])
            if "write" in wish:
                engine.write(wish["write"])
            if "mod" in wish:
                engine.known.setdefault(wish["mod"]["id"], {}).update(wish["mod"])
        if "do" in wish:
            engine.do(wish["do"])
        if "page" in wish or "state" in wish:
            self.change(wish["server"], wish.get("page"), wish.get("state"), wish.get("players", 0))
        elif "players" in wish:
            engine.players = wish["players"]
            if not engine.players and engine.restarts:
                engine.begin()
        engine.more.update(wish.get("more", {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=11400, help="page port of the first server")
    parser.add_argument("--servers", type=int, default=1, choices=range(1, 6))
    parser.add_argument("--states", default="lobby", help="one state per server, joined with commas. The rest is stopped")
    parser.add_argument("--players", type=int, default=2, help="how many people are in the first server")
    parser.add_argument("--password", default="")
    parser.add_argument("--step", type=float, default=3, help="seconds for each step of a start")
    chosen = parser.parse_args()
    states = [*chosen.states.split(","), *["stopped"] * 5]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix="warhost-fake-") as folder:
        machine = Machine(folder, chosen.port, chosen.password, chosen.step)
        try:
            for number in range(chosen.servers):
                machine.add(states[number], 0 if number else chosen.players)
                print(f"{states[number]}: http://127.0.0.1:{chosen.port + number}/", flush=True)
            for line in sys.stdin:
                try:
                    wish = json.loads(line)
                    machine.obey(wish)
                    print(json.dumps(machine.engines[wish["server"]].show()) if wish.get("show") else "done", flush=True)
                except (ValueError, KeyError, IndexError, Refused) as problem:
                    print(f"not done: {type(problem).__name__} {problem}", flush=True)
            signal.pause()
        except KeyboardInterrupt:
            pass
        finally:
            for number in range(len(machine.pages)):
                machine.end_page(number)


if __name__ == "__main__":
    main()
