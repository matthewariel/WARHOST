"""Asks PID 1, which runs the game servers and owns their settings. One JSON object per line in, one per line out. See docs/CONTROL.md."""
import contextlib
import json
import socket
import threading
import time

from webui import log
from webui.wire import left, read_all

LIMIT = 512 * 1024
STATES = ("lobby", "match", "starting", "stopping", "stopped", "failed", "empty", "closed")
MOST_SERVERS = 5
# What a visitor may ask of one server -> the fields it may have. PID 1 checks what is in them.
COMMANDS = {
    "create": (),
    "about": ("nickname", "auto_start"),
    "save": ("lobby", "revision"),
    "start": (),
    "stop": ("when",),
    "keep_running": (),
    "restart": ("lobby", "revision", "when"),
    "mod": ("id", "mode", "version"),
    "check_mods": (),
}
# The browser takes a page that says nothing for 6 seconds for gone, so the question behind the tiles gives up sooner. What writes waits
# for the disk. A restart with new mods first downloads them, and only then answers. PID 1 gives up after 330.
SECONDS = {"servers": 2.5, "state": 5, "create": 30, "about": 30, "save": 30, "restart": 335}
# PID 1 hangs up on the thirty-third connection, and may see the end of an old one a moment late.
MOST_AT_ONCE = 28


def seconds_for(command):
    return SECONDS.get(command, 15)


class Trouble(Exception):
    """No answer the page could use. The message is a sentence for the owner."""

    def __init__(self, message, code, status):
        super().__init__(message)
        self.code, self.status = code, status


SILENT = "The answer takes too long."
SILENT_CHANGE = f"{SILENT} Look at the server's state before you try again, because the change may still happen."
IF_IT_STAYS = "If this stays, restart this container. That stops all its servers."


def is_answer(answer):
    """Whether this is an answer to a command: the state, or a refusal with its sentence."""
    if not isinstance(answer, dict):
        return False
    if answer.get("ok") is True:
        return answer.get("state") in STATES
    return answer.get("ok") is False and isinstance(answer.get("error"), str) and isinstance(answer.get("error_code", ""), str)


def is_servers(answer):
    """Whether this is the answer to `servers`, with all that the page cannot do without."""
    if not isinstance(answer, dict) or answer.get("ok") is not True or answer.get("layout") not in ("one", "many"):
        return False
    tiles, left_out, strays = (answer.get(name) for name in ("servers", "left_out", "strays"))
    if not all(isinstance(found, list) and all(isinstance(entry, dict) for entry in found) for found in (tiles, left_out, strays)):
        return False
    if not all(type(tile.get("port")) is int and tile.get("state") in STATES and isinstance(tile.get("lobby"), dict) for tile in tiles):
        return False
    return 1 <= len(tiles) <= MOST_SERVERS and len({tile["port"] for tile in tiles}) == len(tiles) and all(
        isinstance(entry.get("folder"), str) for entry in (*left_out, *strays))


def one_line(message):
    """A ValueError when it cannot be sent as it is: half a character, or too much."""
    line = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    if len(line) > LIMIT:
        raise ValueError("the message is too large")
    return line


class Control:
    def __init__(self, path):
        self.path, self.turns = path, threading.BoundedSemaphore(MOST_AT_ONCE)

    def servers(self):
        """All servers in short."""
        return self.ask("servers", fits=is_servers)

    def ask(self, command, server=None, fields=None, fits=is_answer):
        """PID 1's answer. Trouble when it takes too long, or does not `fit`. `server` is the game port, and only `servers` goes without."""
        whose = {} if server is None else {"server": server}
        try:
            line = one_line({**(fields or {}), **whose, "command": command})
        except (ValueError, RecursionError):
            raise Trouble("The page sent something this server cannot read.", "unreadable", 400) from None
        end = time.monotonic() + seconds_for(command)
        try:
            with self._turn(end), socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(left(end))
                sock.connect(self.path)
                sock.sendall(line)
                raw = read_all(sock, end, LIMIT, until=b"\n")
        except TimeoutError:
            log.now_and_then("control silent", "the part that runs the game servers did not answer in time.")
            raise Trouble(SILENT_CHANGE if command in COMMANDS else SILENT, "silent", 504) from None
        except OSError as problem:
            log.now_and_then("control gone", f"the part that runs the game servers cannot be reached ({problem.strerror or problem}).")
            raise Trouble(f"The part of WARHOST that runs the game servers does not answer. {IF_IT_STAYS}", "no_engine", 503) from None
        except ValueError:
            raw = b""
        try:
            line, whole, _ = raw.partition(b"\n")
            answer = json.loads(line) if whole else None
        except (ValueError, RecursionError):
            answer = None
        if not fits(answer):
            if is_answer(answer) and not answer["ok"]:
                raise Trouble(answer["error"], answer.get("error_code") or "refused", 503)
            log.now_and_then("control nonsense", "the part that runs the game servers gave an answer the page cannot read.")
            raise Trouble(f"The part of WARHOST that runs the game servers gave an answer this page cannot read. {IF_IT_STAYS}", "nonsense", 502)
        return answer

    @contextlib.contextmanager
    def _turn(self, end):
        if not self.turns.acquire(timeout=max(0, end - time.monotonic())):
            raise TimeoutError
        try:
            yield
        finally:
            self.turns.release()
