"""The other WARHOST servers on this machine.

With host networking every container's page is on 127.0.0.1. This finds them, keeps a short form of each for
the tiles at the top of the page, and passes requests on. A server that was seen once is remembered, so that
one whose container is off is still shown with its last known setup.
"""
import contextlib
import http.client
import io
import json
import os
import re
import socket
import threading
import time

from webui import control, log
from webui.wire import left, read_all

USUAL_PORTS = range(11400, 11410)
SCAN_EVERY = 60
LOOK_EVERY = 5
# A page that is just being started again is not worth a word.
PATIENCE = 10
MOST_SHOWN = 5
MOST_KNOWN = 20
LIMIT = 600 * 1024

# What a tile shows of a state, apart from its lobby.
SHOWN = ("state", "since", "step", "problem", "problem_code", "stops_when_empty", "restarts_when_empty", "players", "players_known", "counts_ai")
# What is still true when the server is off. All of a lobby that a tile shows.
LOBBY = ("serverName", "map", "gameType", "combatRule", "players", "team", "setup", "humanSide", "humans", "ai", "mods", "modList")

SENTENCES = {
    "unknown": "This page does not know that server.",
    "away": "That server's container is off. Start it, then try again.",
    "older": "That server runs an older WARHOST. Update its container, or open its own page.",
    "locked": "That server has a password of its own. Open its own page to sign in there.",
    "no_answer": "That server's page does not answer. Look at its state before you try again, because a change may still happen.",
    "nonsense": "That server gave an answer this page cannot read. It may run another version of WARHOST.",
}
STATUS = {"unknown": 404, "away": 503, "older": 409, "locked": 403, "no_answer": 504, "nonsense": 502}


class Trouble(Exception):
    def __init__(self, kind):
        super().__init__(SENTENCES[kind])
        self.kind, self.status = kind, STATUS[kind]


class _Received:
    """Bytes in the shape http.client reads from."""

    def __init__(self, raw):
        self.raw = raw

    def makefile(self, _mode):
        return io.BytesIO(self.raw)


def ask(port, method, path, seconds, headers=(), body=b""):
    """(status, server name, body) from a page on this machine. Trouble when it is off, too slow, or not speaking HTTP."""
    end = time.monotonic() + seconds
    head = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close", *headers]
    if method == "POST":
        head.append(f"Content-Length: {len(body)}")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=left(end)) as sock:
            sock.sendall("\r\n".join(head).encode("latin-1") + b"\r\n\r\n" + body)
            raw = read_all(sock, end, LIMIT)
        response = http.client.HTTPResponse(_Received(raw), method=method)
        response.begin()
        return response.status, response.headers.get("Server", ""), response.read()
    except ConnectionRefusedError:
        raise Trouble("away") from None
    except OSError:
        raise Trouble("no_answer") from None
    except (http.client.HTTPException, ValueError):
        raise Trouble("nonsense") from None


def hello(port):
    """What the server on this port says about itself. Trouble "away" when it is not WARHOST at all."""
    status, server, body = ask(port, "GET", "/api/hello", 2)
    if status == 200:
        with contextlib.suppress(ValueError, RecursionError):
            said = json.loads(body)
            if (isinstance(said, dict) and isinstance(said.get("warhost"), str) and said.get("port") == port
                    and isinstance(said.get("password"), bool)):
                return said
    elif server.startswith("WARHOST"):
        # Up to v1.22 the page signs its answers but knows no hello.
        raise Trouble("older")
    raise Trouble("away")


def cookie_header(cookies):
    """Only our own cookie goes on. The browser also sends those of other programs on this machine."""
    return ["Cookie: " + "; ".join(f"warhost={value}" for value in cookies)] if cookies else []


def read_answer(status, body):
    """The answer of a neighbour's page, checked like one from PID 1. Its own refusals pass, too."""
    if status == 401:
        raise Trouble("locked")
    try:
        answer = json.loads(body)
    except (ValueError, RecursionError):
        answer = None
    if not control.is_answer(answer):
        raise Trouble("nonsense")
    return answer


def _plain(value):
    """Small values only: this is kept, and it came from another program."""
    if isinstance(value, list):
        return [item for item in value[:50] if isinstance(item, str) and len(item) <= 40]
    return value if value is None or isinstance(value, (bool, int)) or isinstance(value, str) and len(value) <= 500 else None


def short(state):
    """A full state in the short form for a tile."""
    lobbies = [state.get(name) for name in ("running", "saved")]
    if state["state"] in ("stopped", "failed"):
        lobbies.reverse()
    lobby = next((entry for entry in lobbies if isinstance(entry, dict)), {})
    ports = state.get("ports")
    return {
        **{name: _plain(state[name]) for name in SHOWN if name in state},
        "lobby": {name: _plain(lobby[name]) for name in LOBBY if name in lobby},
        "game_port": _plain(ports.get("game")) if isinstance(ports, dict) else None,
        "container": _plain(state.get("container")) or "",
    }


class Neighbour:
    def __init__(self, port, setup=None):
        self.port, self.tile = port, setup or {}
        self.password = None
        self.met = False  # whether it has answered since this page was started
        self.trouble, self.trouble_since = "", 0
        self.asked_at, self.busy = float("-inf"), False
        self.tile_from = float("-inf")  # when the question behind `tile` was asked

    def setup(self):
        """What is remembered of it."""
        return {"port": self.port, **{name: self.tile[name] for name in ("lobby", "game_port", "container") if name in self.tile}}

    def shown(self, now):
        certain = self.trouble in ("locked", "older") or not self.met
        if self.trouble and (certain or now - self.trouble_since > PATIENCE):
            state = "no_answer" if self.trouble == "nonsense" else self.trouble
            return {**self.setup(), "self": False, "state": state}
        # Until its first answer there is only what is remembered.
        return {"state": "asking", **self.tile, "port": self.port, "self": False}


class Neighbours:
    def __init__(self, own_port, has_password, ports=USUAL_PORTS, store=None, clock=time.monotonic):
        self.own_port, self.has_password, self.store, self.clock = own_port, has_password, store, clock
        self.lock, self.known, self.remembered = threading.RLock(), {}, None
        self.scanned = threading.Event()
        self.ports = [port for port in ports if port != own_port]
        for setup in self._load():
            port = setup.pop("port")
            if port != own_port:
                self.known[port] = Neighbour(port, setup)

    # Finding them, and asking how they are.

    def scan_for_ever(self, cookie):
        """`cookie` gives a cookie of this server's own, good for every server with the same password."""
        begin = self.clock()
        while True:
            self.scan(cookie())
            self.scanned.set()
            # After a reboot all containers start at the same time, so the others may be seconds behind.
            time.sleep(LOOK_EVERY if self.clock() - begin < SCAN_EVERY else SCAN_EVERY)

    def scan(self, cookies):
        with self.lock:
            new = [port for port in self.ports if port not in self.known]
        _side_by_side([(self._meet, port) for port in new], 5)
        self.refresh(cookies, 0, 5)

    def _meet(self, port):
        found = Neighbour(port)
        try:
            found.password = hello(port)["password"]
        except Trouble as trouble:
            if trouble.kind != "older":
                return
            self._note_trouble(found, "older")
        with self.lock:
            if len(self.known) < MOST_KNOWN:
                self.known.setdefault(port, found)
        self._remember()

    def refresh(self, cookies, older_than, wait):
        """Asks every neighbour whose last look is `older_than` seconds ago, and waits a moment for the answers."""
        with self.lock:
            now = self.clock()
            due = [one for one in self.known.values() if not one.busy and now - one.asked_at >= older_than]
            for one in due:
                one.busy, one.asked_at = True, now
        _side_by_side([(self._look, one, cookies) for one in due], wait)

    def _look(self, one, cookies):
        asked = self.clock()
        try:
            status, _, body = ask(one.port, "GET", f"/api/s/{one.port}/state", 4, self._cookie_for(one, cookies))
            answer = read_answer(status, body)
            if not answer["ok"]:
                raise Trouble("no_answer")
            self._note_answer(one, answer, asked)
        except Trouble as trouble:
            self._note_trouble(one, trouble.kind)
        finally:
            one.busy = False

    def _cookie_for(self, one, cookies):
        """The header that opens this neighbour. One without a password has no use for a cookie, so it does not get it."""
        if one.password is None or one.trouble:
            one.password = hello(one.port)["password"]
        if one.password and not self.has_password:
            # Everybody may see this page, so it must not show what the other one protects.
            raise Trouble("locked")
        return cookie_header(cookies) if one.password else []

    def _note_answer(self, one, answer, asked):
        with self.lock:
            if asked < one.tile_from:
                # A slow answer from before the last click would show the old state again.
                return
            one.tile, one.tile_from, one.met, one.trouble = short(answer), asked, True, ""
        self._remember()

    def _note_trouble(self, one, kind):
        with self.lock:
            if not one.trouble:
                one.trouble_since = self.clock()
            one.trouble = kind

    # What the page asks for.

    def tiles(self, cookies):
        self.scanned.wait(1)
        self.refresh(cookies, LOOK_EVERY - 0.5, 1)
        with self.lock:
            tiles = [one.shown(self.clock()) for one in self.known.values()]
        # Five is the limit. Those that are off give way first.
        tiles.sort(key=lambda tile: (tile["state"] == "away", tile["port"]))
        return tiles[:MOST_SHOWN - 1]

    def pass_on(self, port, command, body, cookies):
        """Passes one request on and gives back (status, answer). The other server checks the cookie and the request itself."""
        with self.lock:
            one = self.known.get(port)
        if one is None:
            raise Trouble("unknown")
        headers = [*self._cookie_for(one, cookies), "X-WARHOST-Passed-On: 1"]
        method, asked = "GET" if command == "state" else "POST", self.clock()
        if method == "POST":
            headers += ["X-WARHOST-Request: 1", f"Origin: http://127.0.0.1:{port}", "Content-Type: application/json"]
        try:
            status, _, raw = ask(port, method, f"/api/s/{port}/{command}", control.seconds_for(command) + 2, headers, body)
            answer = read_answer(status, raw)
        except Trouble as trouble:
            if trouble.kind == "nonsense":
                log.now_and_then("neighbour nonsense", f"the server on port {port} gave an answer this page cannot read.")
            raise
        if answer["ok"]:
            self._note_answer(one, answer, asked)
        return status, answer

    def forget(self, port):
        with self.lock:
            if self.known.pop(port, None) is None:
                raise Trouble("unknown")
        self._remember()

    # Remembering them while this page is not running.

    def _load(self):
        if self.store is None:
            return []
        try:
            entries = json.loads(self.store.read_bytes())
        except (OSError, ValueError, RecursionError):
            return []
        good = []
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and type(entry.get("port")) is int and 1 <= entry["port"] <= 65535 and isinstance(entry.get("lobby", {}), dict):
                good.append({name: entry[name] for name in ("port", "lobby", "game_port", "container") if name in entry})
        return good[:MOST_KNOWN]

    def _remember(self):
        """Written only when a setup has changed, so that disks can sleep."""
        with self.lock:
            setups = [one.setup() for _, one in sorted(self.known.items())]
            if self.store is None or setups == self.remembered:
                return
            self.remembered = setups
            fresh = self.store.with_name(self.store.name + ".new")
            try:
                fresh.write_text(json.dumps(setups))
                os.replace(fresh, self.store)
            except OSError as problem:
                log.now_and_then("store", f"the other servers cannot be remembered ({problem.strerror or problem}).")


def _side_by_side(jobs, wait):
    """Runs every (function, arguments) in a thread of its own and waits `wait` seconds for all of them together."""
    threads = [threading.Thread(target=job, args=args, daemon=True) for job, *args in jobs]
    for thread in threads:
        thread.start()
    end = time.monotonic() + wait
    for thread in threads:
        thread.join(max(0, end - time.monotonic()))


def ports_from(text):
    """A range such as 11400-11409, for tests that must not touch a real server on the same machine."""
    found = re.fullmatch(r"([0-9]{1,5})-([0-9]{1,5})", text)
    return range(int(found[1]), int(found[2]) + 1) if found else USUAL_PORTS
