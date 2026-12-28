#!/usr/bin/env python3
"""A stand-in for PID 1: speaks docs/CONTROL.md on its socket, without a game server. The settings go through the real warhost/lobby.py.

The tests use `Engine` and `start_page`. By hand it starts one container with up to five servers and its page, to look at in a browser:

    python3 tests/fake_engine.py --servers 5 --password secret --states lobby,stopped,example,match,failed

The page is on --port, and the game ports begin 1000 below it. What --servers leaves of the five slots is empty.

Besides PID 1's own states, a server can be `eugen` (up, and cannot reach Eugen), `crashed` (starts again by itself), `ai` (computer
players in the lobby), or `example` (WARHOST's own settings, never started). A slot can be `empty`, or empty and not to be set up:
`taken` (its game port is), `bring` (Write Config From Form is off). Or WARHOST leaves its server alone: `held` (by another container),
`double` (two folders with one port), `folder` (one it cannot use).

While it runs it takes one JSON object per line on its standard input. tests/ui/page_test.mjs drives it that way. "server" is the
place among the five, from 0:

    {"server": 0, "state": "match", "players": 4}       {"server": 0, "mood": "slow"}        {"server": 3, "state": "taken"}
    {"server": 0, "save": {"serverName": "Theirs"}}     {"server": 0, "mod": {"id": "3705706772", "latest": 14, "pending": true}}
    {"server": 0, "fresh": true, "state": "lobby"}      {"server": 0, "show": true}, which prints the whole state instead of "done"
    {"server": 0, "do": {"command": "about", "nickname": "Friday", "auto_start": true}}, which PID 1 does without the page
    {"server": 0, "more": {"restarting": true}}, fields of the state that are to be something else, until the next "state"

Without "server" a line is about the whole container:

    {"page": "off"}      {"mood": "silent"}, for every question, also the one behind the tiles      {"layout": "one"}
    {"others": ["newer", "older"]}, other containers with a page on the next ports. The page is started again, so that it looks at once
    {"more": {"left_out": [{"port": 20410, "folder": "20410/settings"}]}}, fields of the answer to `servers`
    {"fresh": true}, all of this as it began      {"show": true}, which prints the answer to `servers`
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
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.append(str(REPO))

from warhost import catalog, ini, lobby as lobbies, sign_in  # noqa: E402
from warhost.log import Refused  # noqa: E402
from warhost.tile import short  # noqa: E402

KEY = "YOUR_EUGEN_DEDICATED_KEY_HERE"
LIMIT = 512 * 1024
CATALOG = catalog.load(REPO / "webui/scenarios.json")
# Eugen's own sample decks are only in the image. This stands in for them.
SAMPLE = '{"0": [{"deckContent": "SAMPLEDECKONE", "iaLevel": 3}], "1": [{"deckContent": "SAMPLEDECKTWO", "iaLevel": 3}]}'
# A server starts out as the first lobby of a new install, which is a 3v3.
TWO_ON_TWO = {"players": 4, "team": 2}
SETUPS = [
    {"serverName": "Friday 3v3 | Ramstein Air Base", "map": "_2x2_Ramstein_Conquest", "players": 6, "team": 3, "mods": ["3705706772"],
     "initMoney": 1500, "timeLimit": 2400, "upkeep": 5},
    {"serverName": "Quick 2v2 | Jungle Law", "map": "RDPort_JungleLaw_2v2_CONQ", **TWO_ON_TWO, "mods": ["3811913066"], "initMoney": 1000, "scoreLimit": 1000, "upkeep": 5},
    {"serverName": "Big Team Night | Asgard 10v10", "map": "RDPort_Asgard_10v10_CONQ", "players": 20, "team": 10, "mods": ["3811913066"],
     "initMoney": 2000, "timeLimit": 3600, "scoreLimit": 4000, "upkeep": 7},
    {"serverName": "Long Evening 2v2 | Paddy Field", "map": "RDPort_PaddyField_2v2_CONQ", **TWO_ON_TWO, "mods": ["3811913066"], "initMoney": 3000,
     "timeLimit": 0, "scoreLimit": 4000, "upkeep": 7},
    {"serverName": "Beginners | Hesse 2v2", "map": "_2x2_Hesse_2vs2_CONQ", **TWO_ON_TWO, "initMoney": 1000, "timeLimit": 3600},
]
AGAINST_AI = {"setup": "pve", "humanSide": 1, "decks": {"0": [], "1": [{"name": "PACT starter armour", "deckContent": "FBKxYRAHgqTQxNpEXicHUD", "iaLevel": 2}]}}
# Mod id -> [Version that runs and is the latest, the game it was built for]. As read on 2026-12-23, see docs/EVIDENCE.md.
VERSIONS = {"3811913066": [27, 201602], "3363584349": [1043, 217301], "3474588989": [17, 217301], "3705706772": [14, 217301], "3415339374": [23, 217301],
            "3762638679": [46, 217301], "3595948209": [16, 201602], "3388575848": [9, 217301]}


# State that is no server's -> [what PID 1 calls it, problem_code, problem]. "{port}" is the game port.
NO_SERVER = {
    "empty": ["empty", "", ""],
    "taken": ["empty", "port", "Game port {port} is in use by another container or program."],
    "bring": ["empty", "settings", "Write Config From Form is off, so the settings of this server are yours to bring, in the folder {port}."],
    "held": ["closed", "held", "Another container runs this server. WARHOST looks every 30 seconds whether it is free."],
    "double": ["closed", "double", "Two folders have the game port {port}: {port}/settings and warno-pve. Take one of them away."],
    "folder": ["closed", "folder", "WARHOST cannot use the folder {port}/settings."],
}
# Command -> the fields it takes. All but the first also take `server`.
FIELDS = {"servers": (), "state": (), "create": (), "about": ("nickname", "auto_start"), "save": ("lobby", "revision"), "start": (), "stop": ("when",),
          "keep_running": (), "restart": ("lobby", "revision", "when"), "mod": ("id", "mode", "version"), "check_mods": ()}
MOODS = ("good", "slow", "silent", "stuck", "cut", "nonsense", "other", "huge", "refuse", "no_mod", "looking")
SLOTS = 5
LONGEST_NICKNAME = 40


def refusal(sentence, code=""):
    return {"ok": False, "error": sentence, "error_code": code}


def checked_nickname(text):
    """As PID 1 wants it. A direction mark could turn the words around it on the page."""
    text = text.strip()
    marks = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
    if len(text) > LONGEST_NICKNAME or any(unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") or char in marks for char in text):
        raise Refused(f"A nickname has at most {LONGEST_NICKNAME} characters, and no line breaks or marks that cannot be seen.")
    return text


class Server:
    """One of the five slots, with the server it pretends to run. `mood` is how it answers what is asked about it, see Engine."""

    def __init__(self, number, port, page_port, state="lobby", step_seconds=0.05):
        self.number, self.port, self.page_port, self.step_seconds = number, port, page_port, step_seconds
        self.lock, self.job = threading.RLock(), 0
        self.had = []  # every setting it had since somebody asked for the whole state, see main()
        self.forget_all()
        self.be(state)

    def forget_all(self):
        """The settings it began with, and nothing known of any mod."""
        self.files, self.other, self.pins, self.mood = [None, None], {}, {}, "good"
        self.nickname, self.auto_start, self.example = "", self.number < 2, False
        self.known = {}  # mod id -> what WARHOST has found out about it, which is nothing until a start or check_mods
        self.versions, self.running = {}, None
        self.store(SETUPS[self.number])

    # The settings, kept as Eugen's two files.

    @property
    def saved(self):
        return lobbies.read(*self.files, self.other)

    def store(self, new):
        """A Refused when they cannot be."""
        text, decks, self.other = lobbies.save(new, *self.files, CATALOG, SAMPLE, self.other, self.pins)
        self.files = [text, decks or self.files[1]]
        self.example = False
        self.remember()

    def store_example(self):
        self.files, self.other, self.pins = [lobbies.SEED, None], {}, {}
        self.nickname, self.auto_start, self.example = "", False, True
        self.remember()

    def remember(self):
        self.had.append({"saved": self.saved, "pins": dict(self.pins), "nickname": self.nickname, "auto_start": self.auto_start})

    def write(self, line):
        """A line somebody has written into variables.ini by hand."""
        key, _, value = line.partition("=")
        self.files[0] = ini.put(self.files[0], key.strip(), value.strip())

    # The server it pretends to run.

    def be(self, word, players=0):
        """One of the words of the command line's --states."""
        if word in NO_SERVER:
            state, code, problem = NO_SERVER[word]
            self.set(state, problem=problem.format(port=self.port), problem_code=code)
        elif word == "example":
            self.store_example()
            self.set("stopped")
        elif word == "eugen":
            self.set("lobby", problem="The server cannot reach Eugen's matchmaking, so nobody can find it.", problem_code="eugen", matchmaking="failing")
        elif word == "crashed":
            self.set("failed", problem="The game server ended by itself with signal 11. WARHOST starts it again in 20 seconds.", starts_again_at=int(time.time()) + 20)
        elif word == "ai":
            self.store(AGAINST_AI)
            self.set("lobby")
        elif word == "starting":
            self.begin()
        elif word == "match":
            self.set(word, players, since=int(time.time()) - 23 * 60 - 5)
        elif word in ("lobby", "stopping", "stopped", "failed"):
            self.set(word, players)
        else:
            raise ValueError(f"no state is called {word}")

    def set(self, state, players=0, **more):
        """`more` are fields of the state as they are in docs/CONTROL.md."""
        with self.lock:
            self.more = more
            self.job += 1
            self.state, self.since, self.step, self.leaves, self.restarts = state, int(time.time()), "", False, False
            self.players = players
            self.problem, self.code = ("The game server ended by itself.", "ended") if state == "failed" else ("", "")
            if state in ("stopped", "failed", "empty", "closed"):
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
        self.example = False
        self.set("starting")
        self.step = "mods"
        self.later(("starting", "starting"), ("starting", "opening"), ("lobby", ""))

    def look_up(self, goes_on):
        """New mods for a restart, while the server runs on. Whether something else has happened to it before that was done."""
        job, self.more = self.job, {**self.more, "restarting": True}
        while goes_on():
            time.sleep(0.05)
        self.more.pop("restarting", None)
        return self.job != job

    def people_leave(self, left):
        self.players = left
        if not left and self.restarts:
            self.begin()

    def revision(self):
        return hashlib.sha256(json.dumps([self.files, self.pins], sort_keys=True).encode()).hexdigest()[:16]

    def snapshot(self):
        """The whole state."""
        is_there = self.state not in ("empty", "closed")
        saved, running = (self.saved, self.running) if is_there else (None, None)
        found = self.mods(saved, running) if is_there else []
        up = self.state in ("lobby", "match")
        counts_ai = bool(up and running["setup"] == "pve")
        return {"ok": True, "state": self.state, "nickname": self.nickname if is_there else "", "auto_start": self.auto_start and is_there,
                "example": self.example and is_there, "since": self.since, "step": self.step, "restarting": False,
                "problem": self.problem, "problem_code": self.code, "problem_mod": "", "starts_again_at": None,
                "stops_when_empty": self.leaves, "restarts_when_empty": up and not counts_ai and not self.leaves and (self.restarts or any(mod["pending"] for mod in found)),
                "restart_asked": self.restarts, "address_changed": False, "players": running["ai"] if counts_ai else self.players,
                "players_known": up and not counts_ai, "counts_ai": counts_ai,
                "matchmaking": "connected" if up else "unknown", "running": running, "saved": saved,
                "revision": self.revision() if is_there else "", "unsaved_note": lobbies.kept_unseen(*self.files) if is_there else "",
                "mods": found, "last_mod_check": max((mod["checked"] for mod in found if mod["checked"]), default=None),
                "versions": {"warhost": "1.30", "game": 217301, "game_name": "Nemesis #9"},
                "ports": {"game": self.port, "page": self.page_port}, "address": "192.0.2.50", "host": "unraid", "container": "WARHOST", **self.more}

    def mods(self, saved, running):
        ids = dict.fromkeys([*CATALOG.mods, *saved["mods"], *(running["mods"] if running else ())])
        runs = self.versions if running else {}
        found = []
        for mod in ids:
            listed, about = CATALOG.mods.get(mod), self.known.get(mod, {})
            found.append({"id": mod, "name": listed.name if listed else "", "author": listed.author if listed else "", "kind": listed.kind if listed else "mod",
                          "on": mod in saved["mods"], "mode": "pin" if mod in self.pins else "follow", "pinned": self.pins.get(mod), "running": runs.get(mod),
                          "latest": None, "built_for": None, "pending": bool(runs.get(mod) and mod not in self.pins and runs[mod] != about.get("latest")),
                          "checked": None, "note": "", **about})
        return found

    # What the page may ask.

    def do(self, command, fields):
        """Does it. A Refused when it cannot be."""
        with self.lock:
            if command == "create":
                self.create()
            elif command != "state" and self.state in ("empty", "closed"):
                raise Refused("There is no server on this game port that WARHOST could do this with.", "not_set_up")
            elif command != "state":
                getattr(self, "do_" + command)(**fields)
            return self.snapshot()

    def create(self):
        """Nothing at all when there is a server by now."""
        now = self.snapshot()
        if self.state == "closed" or self.state == "empty" and now["problem"]:
            raise Refused(now["problem"], "not_set_up" if self.state == "closed" else now["problem_code"])
        if self.state == "empty":
            self.store_example()
            self.set("stopped")

    def do_about(self, **fields):
        if not fields or type(fields.get("auto_start", False)) is not bool or not isinstance(fields.get("nickname", ""), str):
            raise Refused("The command about takes a nickname, auto_start, or both.", "senseless")
        self.nickname = checked_nickname(fields.get("nickname", self.nickname))
        self.auto_start = fields.get("auto_start", self.auto_start)
        self.remember()

    def do_save(self, lobby=None, revision=None):
        if revision != self.revision():
            raise Refused("Somebody else has changed these settings.", "changed_elsewhere")
        self.store(lobby)

    def do_start(self):
        if self.state not in ("lobby", "match", "starting"):
            self.begin()

    def do_restart(self, when="now", **settings):
        if settings:
            self.do_save(**settings)
        if when == "empty" and self.players:
            self.leaves, self.restarts = False, True
        else:
            self.begin()

    def do_stop(self, when=None):
        if when not in ("now", "empty"):
            raise Refused('The command stop takes "now" or "empty".', "senseless")
        if when == "empty" and self.players:
            self.leaves, self.restarts = True, False
        elif self.state in ("failed", "stopped"):
            self.set("stopped")
        else:
            self.set("stopping")
            self.later(("stopped", ""))

    def do_keep_running(self):
        self.leaves = self.restarts = False

    def do_check_mods(self):
        self.learn(CATALOG.mods)

    def do_mod(self, id=None, mode=None, version=None):
        if mode == "pin":
            self.pins[id] = version
        else:
            self.pins.pop(id, None)
        self.remember()

    def show(self):
        """The state, and every setting it had since the last time."""
        with self.lock:
            had, self.had = self.had, []
            return {**self.snapshot(), "had": had}


class Engine:
    """PID 1 with its socket and five slots. `states` has a word for each, see Server.be(), and the rest is empty.

    It answers well, or badly: `mood` is one of MOODS, here for every question, or at one server for what is asked about that one.
    Stuck is silent until the mood changes. Looking is good, but a restart takes until the mood changes, as with new mods on a slow line.
    """

    def __init__(self, path, *states, page_port=11400, step_seconds=0.05):
        self.path, self.page_port, self.asked, self.closed = str(path), page_port, [], False
        words = [*(states or ["lobby"]), *["empty"] * SLOTS][:SLOTS]
        self.servers = [Server(number, page_port - 1000 + number, page_port, word, step_seconds) for number, word in enumerate(words)]
        self.forget_all()
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)
        self.socket.bind(self.path)
        self.socket.listen(64)
        threading.Thread(target=self.accept, daemon=True).start()

    def forget_all(self):
        """Only of the container. Each server has its own."""
        self.mood, self.layout = "good", "many"
        self.more = {}  # fields of the answer to `servers` that a test wants to be something else

    def close(self):
        self.closed = True
        self.socket.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)

    def shown(self):
        return self.servers if self.layout == "many" else self.servers[:1]

    def server_at(self, port):
        return next((server for server in self.shown() if server.port == port), None)

    def snapshot(self, number=0):
        return self.servers[number].snapshot()

    def all(self):
        """The answer to `servers`."""
        states = [server.snapshot() for server in self.shown()]
        return {"ok": True, "servers": [short(state) for state in states], "layout": self.layout, "folder": "" if self.layout == "many" else "/mnt/user/appdata/warno",
                "left_out": [], "strays": [], "page": self.page_port, **{name: states[0][name] for name in ("address", "host", "container", "versions")}, **self.more}

    def do(self, message):
        """The answer to one message. Whatever is not in docs/CONTROL.md is refused, so that a mistake of the page shows."""
        command, fields = message.get("command"), {name: value for name, value in message.items() if name not in ("command", "server")}
        if command not in FIELDS or not set(fields) <= set(FIELDS[command]):
            return refusal("This server does not know that command.", "senseless")
        if (command == "servers") == ("server" in message):
            return refusal("Every command but servers needs the game port of its server.", "senseless")
        if command == "servers":
            return self.all()
        server = self.server_at(message["server"])
        if not server:
            return refusal("WARHOST has no server on that game port.", "unknown_server")
        try:
            return server.do(command, fields)
        except Refused as problem:
            return refusal(str(problem), problem.code)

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
        self.asked.append(message)
        server = self.server_at(message.get("server"))
        whose = server if server and self.mood == "good" else self
        mood = whose.mood
        if mood == "silent":
            time.sleep(1000)
        if mood == "stuck":
            while whose.mood == "stuck":
                time.sleep(0.05)
            return
        if mood == "slow":
            time.sleep(1.5)
        called_off = mood == "looking" and message["command"] == "restart" and server and server.look_up(lambda: whose.mood == "looking")
        if called_off:
            answer = refusal("The restart was called off, because the server was stopped.", "called_off")
        elif mood == "refuse":
            answer = refusal("The disk is full.")
        elif mood == "no_mod" and message["command"] == "restart":
            answer = refusal("DepotDownloader exited with status 1.", "mod")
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


class OtherPage(BaseHTTPRequestHandler):
    """As much of the page of another container as this one sees of it. Up to v1.22 it signs its answers and knows no hello."""
    server_version, sys_version = "WARHOST", ""

    def do_GET(self):
        if self.server.is_older or self.path != "/api/hello":
            self.send_error(404)
            return
        body = json.dumps({"warhost": "1.30", "port": self.server.server_port, "password": False}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


class Machine:
    """One container with its page, and the pages of other containers on the ports after it."""

    def __init__(self, folder, port, password, states, step_seconds):
        self.port, self.password, self.page, self.others = port, password, None, []
        self.engine = Engine(pathlib.Path(folder) / "0.sock", *states, page_port=port, step_seconds=step_seconds)
        self.turn_page("on")

    def turn_page(self, how):
        if how not in ("on", "off"):
            raise ValueError("a page is on or off")
        if self.page:
            self.page.terminate()
            self.page.wait()
            self.page.stderr.close()
            self.page = None
        if how == "on":
            self.page = start_page(self.port, self.engine.path, self.password, WARHOST_PAGE_PORTS=f"{self.port}-{self.port + 9}")

    def meet(self, kinds):
        """`kinds` has "newer" or "older" for each of them."""
        for page in self.others:
            page.shutdown()
            page.server_close()
        self.others = []
        for number, kind in enumerate(kinds, 1):
            page = ThreadingHTTPServer(("0.0.0.0", self.port + number), OtherPage)
            page.is_older = kind == "older"
            threading.Thread(target=page.serve_forever, args=(0.05,), daemon=True).start()
            self.others.append(page)
        if self.page:
            self.turn_page("on")

    def end(self):
        self.turn_page("off")
        self.meet([])

    def obey(self, wish):
        """One line of the standard input, and what to print for it."""
        known = ["fresh", "mood", "more", "show", "page", *(["server", "save", "write", "mod", "do", "state", "players"] if "server" in wish else ["layout", "others"])]
        if not set(wish) <= set(known):
            raise ValueError(f"only {', '.join(known)} can be here")
        if wish.get("mood", "good") not in MOODS:
            raise ValueError("no such mood")
        if "server" in wish:
            shown = self.obey_for_one(self.engine.servers[wish["server"]], wish)
        else:
            shown = self.obey_for_all(wish)
        if "page" in wish:
            self.turn_page(wish["page"])
        return json.dumps(shown()) if wish.get("show") else "done"

    def obey_for_all(self, wish):
        engine = self.engine
        if wish.get("fresh"):
            engine.forget_all()
            if not self.page:
                self.turn_page("on")
        if wish.get("layout", engine.layout) not in ("one", "many"):
            raise ValueError("a layout is one or many")
        engine.mood, engine.layout = wish.get("mood", engine.mood), wish.get("layout", engine.layout)
        engine.more = {**engine.more, **wish.get("more", {})}
        if "others" in wish or wish.get("fresh") and self.others:
            self.meet(wish.get("others", []))
        return engine.all

    def obey_for_one(self, server, wish):
        with server.lock:
            if wish.get("fresh"):
                server.forget_all()
            server.mood = wish.get("mood", server.mood)
            if "save" in wish:
                server.store(wish["save"])
            if "write" in wish:
                server.write(wish["write"])
            if "mod" in wish:
                server.known.setdefault(wish["mod"]["id"], {}).update(wish["mod"])
        if "do" in wish:
            command, fields = wish["do"]["command"], {name: value for name, value in wish["do"].items() if name != "command"}
            answer = self.engine.do({"command": command, "server": server.port, **fields})
            if not answer["ok"]:
                raise ValueError(answer["error"])
        if "state" in wish:
            server.be(wish["state"], wish.get("players", 0))
        elif "players" in wish:
            server.people_leave(wish["players"])
        server.more = {**server.more, **wish.get("more", {})}
        return server.show


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=11400, help="port of the page. The first game port is 1000 less")
    parser.add_argument("--servers", type=int, default=1, choices=range(1, SLOTS + 1), help="how many slots --states and --players are about")
    parser.add_argument("--states", default="lobby", help="one state per server, joined with commas. The rest is stopped")
    parser.add_argument("--players", type=int, default=2, help="how many people are in the first server")
    parser.add_argument("--layout", default="many", choices=("many", "one"), help="one: the Settings Folder of a container from before 1.30")
    parser.add_argument("--password", default="")
    parser.add_argument("--step", type=float, default=3, help="seconds for each step of a start")
    chosen = parser.parse_args()
    states = [*chosen.states.split(","), *["stopped"] * SLOTS][:chosen.servers]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix="warhost-fake-") as folder:
        machine = Machine(folder, chosen.port, chosen.password, states, chosen.step)
        try:
            machine.engine.layout = chosen.layout
            if states[0] in ("lobby", "match"):
                machine.engine.servers[0].players = chosen.players
            for server, state in zip(machine.engine.servers, states):
                print(f"{state}: game port {server.port}, http://127.0.0.1:{chosen.port}/", flush=True)
            for line in sys.stdin:
                try:
                    print(machine.obey(json.loads(line)), flush=True)
                except (ValueError, KeyError, IndexError, TypeError, OSError, Refused) as problem:
                    print(f"not done: {type(problem).__name__} {problem}", flush=True)
            signal.pause()
        except KeyboardInterrupt:
            pass
        finally:
            machine.end()


if __name__ == "__main__":
    main()
