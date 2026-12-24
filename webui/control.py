"""Asks PID 1, which runs the game server and owns the settings. One JSON object per line in, one per line out."""
import contextlib
import json
import socket
import threading
import time

from webui import log
from webui.wire import left, read_all

LIMIT = 512 * 1024
STATES = ("lobby", "match", "starting", "stopping", "stopped", "failed")
# What a visitor may ask for -> the fields it may have. PID 1 checks what is in them.
COMMANDS = {
    "save": ("lobby", "revision"),
    "start": (),
    "stop": ("when",),
    "keep_running": (),
    "restart": ("lobby", "revision", "when"),
    "mod": ("id", "mode", "version"),
    "check_mods": (),
}
# A save waits for the disk. A restart with new mods first downloads them, and only then answers. PID 1 gives up after 330.
SECONDS = {"state": 5, "save": 30, "restart": 335}
# PID 1 hangs up on the seventeenth connection.
MOST_AT_ONCE = 14


def seconds_for(command):
    return SECONDS.get(command, 15)


class Trouble(Exception):
    """No answer the page could use. The message is a sentence for the owner."""

    def __init__(self, message, code, status):
        super().__init__(message)
        self.code, self.status = code, status


SILENT = "The answer takes too long. Look at the server's state before you try again, because the change may still happen."


def is_answer(answer):
    """Whether this is an answer to a command: the state, or a refusal with its sentence."""
    if not isinstance(answer, dict):
        return False
    if answer.get("ok") is True:
        return answer.get("state") in STATES
    return answer.get("ok") is False and isinstance(answer.get("error"), str)


def is_neighbours(answer):
    return isinstance(answer, dict) and answer.get("ok") is True and isinstance(answer.get("servers"), list)


def one_line(message):
    """A ValueError when it cannot be sent as it is: half a character, or too much."""
    line = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    if len(line) > LIMIT:
        raise ValueError("the message is too large")
    return line


class Control:
    def __init__(self, path):
        self.path, self.turns = path, threading.BoundedSemaphore(MOST_AT_ONCE)

    def neighbours(self, servers=None):
        """The other servers as PID 1 keeps them for this page, after replacing them with `servers`."""
        return self.ask("neighbours", None if servers is None else {"servers": servers}, is_neighbours)["servers"]

    def ask(self, command, fields=None, fits=is_answer, seconds=None):
        """PID 1's answer. Trouble when there is none within `seconds`, or none that `fits`."""
        try:
            line = one_line({**(fields or {}), "command": command})
        except (ValueError, RecursionError):
            raise Trouble("The page sent something this server cannot read.", "unreadable", 400) from None
        end = time.monotonic() + (seconds or seconds_for(command))
        try:
            with self._turn(end), socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(left(end))
                sock.connect(self.path)
                sock.sendall(line)
                raw = read_all(sock, end, LIMIT, until=b"\n")
        except TimeoutError:
            log.now_and_then("control silent", "the part that runs the game server did not answer in time.")
            raise Trouble(SILENT, "silent", 504) from None
        except OSError as problem:
            log.now_and_then("control gone", f"the part that runs the game server cannot be reached ({problem.strerror or problem}).")
            raise Trouble("The part of WARHOST that runs the game server does not answer. If this stays, restart this container.",
                          "no_engine", 503) from None
        except ValueError:
            raw = b""
        try:
            line, whole, _ = raw.partition(b"\n")
            answer = json.loads(line) if whole else None
        except (ValueError, RecursionError):
            answer = None
        if not fits(answer):
            if is_answer(answer) and not answer["ok"]:
                raise Trouble(answer["error"], str(answer.get("error_code") or "refused"), 503)
            log.now_and_then("control nonsense", "the part that runs the game server gave an answer the page cannot read.")
            raise Trouble("The part of WARHOST that runs the game server gave an answer this page cannot read. If this stays, restart this container.",
                          "nonsense", 502)
        return answer

    @contextlib.contextmanager
    def _turn(self, end):
        if not self.turns.acquire(timeout=max(0, end - time.monotonic())):
            raise TimeoutError
        try:
            yield
        finally:
            self.turns.release()
