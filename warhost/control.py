"""The socket the page talks to PID 1 through: one JSON object per line in, one per line out.

    /run/warhost/control.sock, mode 0660, root and the page's group

A thread per connection reads and checks the outer shape, puts a Request into the main thread's queue and
waits for its answer. What is in a lobby is checked by warhost/lobby.py on the main thread.
"""
import contextlib
import json
import os
import socket
import struct
import threading
import time

from warhost.form import is_number

LARGEST = 512 * 1024
MOST_VISITORS = 32
# A whole line has this long to arrive, and an open connection this long to say something.
LINE_TIME, IDLE_TIME = 10, 60
# A restart looks its mods up before it answers.
ANSWER_TIME = 330

# One without `server` in front is about all of them.
COMMANDS = {
    "servers": (),
    "state": (),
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


class Senseless(Exception):
    """Not a message the page sends."""


def check(message):
    """(command, server, {field: value}) of a message, or Senseless. Fields nobody knows are an error, so that a typing mistake shows."""
    if not isinstance(message, dict) or not isinstance(message.get("command"), str) or message["command"] not in COMMANDS:
        raise Senseless("This server does not know that command.")
    command = message["command"]
    given = {name: value for name, value in message.items() if name != "command"}
    server = given.pop("server", None)
    if command != "servers" and type(server) is not int or command == "servers" and server is not None:
        raise Senseless("The message does not say for which server it is.")
    if not set(given) <= set(COMMANDS[command]):
        raise Senseless(f"The command {command} does not take that.")
    if command in ("save", "restart") and ("lobby" in given or command == "save"):
        if not isinstance(given.get("lobby"), dict):
            raise Senseless("The settings to save are missing.")
        if not isinstance(given.get("revision"), str) or len(given["revision"]) > 200:
            raise Senseless("The settings came without the revision they are based on. Load the page again.")
    if (command == "stop" or command == "restart" and "when" in given) and given.get("when") not in ("now", "empty"):
        raise Senseless(f'The command {command} takes "now" or "empty".')
    if command == "about" and (not given or type(given.get("auto_start", True)) is not bool or not isinstance(given.get("nickname", ""), str)):
        raise Senseless("The command about takes a nickname, auto_start, or both.")
    if command == "mod":
        mod, version = given.get("id"), given.get("version")
        if not isinstance(mod, str) or not is_number(mod) or len(mod) > 20:
            raise Senseless("That is not the id of a Workshop mod.")
        if given.get("mode") not in ("follow", "pin"):
            raise Senseless("A mod can follow Steam or be pinned to a Version.")
        if given["mode"] == "pin":
            given["version"] = str(version) if type(version) is int else version
            if not isinstance(given["version"], str) or not is_number(given["version"]) or len(given["version"]) > 9:
                raise Senseless("A pinned mod needs its Version, a whole number.")
    return command, server, given


def refusal(sentence, code=""):
    return {"ok": False, "error": sentence, **({"error_code": code} if code else {})}


class Request:
    def __init__(self, command, server, fields):
        self.command, self.server, self.fields = command, server, fields
        self._answered, self._answer = threading.Event(), None

    def answer(self, answer):
        """The first answer counts."""
        if not self._answered.is_set():
            self._answer = answer
            self._answered.set()

    def wait(self):
        if self._answered.wait(ANSWER_TIME):
            return self._answer
        return refusal("The server did not answer in time. Look at its state before you try again.", "silent")


class Control:
    def __init__(self, path, group, users, hand_over):
        """`group` may open the socket, `users` may use it, `hand_over(request)` brings a request to the main thread."""
        self.users, self.hand_over = users, hand_over
        self.visitors = threading.BoundedSemaphore(MOST_VISITORS)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        # Nobody else for the moment between bind and chmod.
        before = os.umask(0o177)
        try:
            self.socket.bind(path)
        finally:
            os.umask(before)
        if group is not None:
            os.chown(path, 0, group)
        os.chmod(path, 0o660)
        self.socket.listen(128)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                visitor, _ = self.socket.accept()
            except OSError:
                # Out of file numbers, for example. The next one may get through.
                time.sleep(0.2)
                continue
            uid = struct.unpack("3i", visitor.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
            if uid not in self.users or not self.visitors.acquire(blocking=False):
                visitor.close()
                continue
            threading.Thread(target=self._serve, args=(visitor,), daemon=True).start()

    def _serve(self, visitor):
        try:
            with visitor:
                rest = b""
                while True:
                    line, rest = read_line(visitor, rest)
                    if line is None:
                        return
                    visitor.settimeout(LINE_TIME)
                    visitor.sendall(json.dumps(self._answer(line), separators=(",", ":")).encode() + b"\n")
        except (OSError, Senseless):
            pass
        finally:
            self.visitors.release()

    def _answer(self, line):
        try:
            asked = check(json.loads(line))
        except Senseless as problem:
            return refusal(str(problem), "senseless")
        except (ValueError, RecursionError):
            return refusal("The page sent something this server cannot read.", "senseless")
        request = Request(*asked)
        self.hand_over(request)
        return request.wait()


def read_line(visitor, rest):
    """(line, what came after it). The line is None at the end. A line that is too long or too slow ends the connection."""
    end = None
    while b"\n" not in rest:
        if len(rest) > LARGEST:
            raise Senseless
        if rest and end is None:
            end = time.monotonic() + LINE_TIME
        visitor.settimeout(IDLE_TIME if end is None else max(0.01, end - time.monotonic()))
        piece = visitor.recv(65536)
        if not piece:
            return None, b""
        rest += piece
    line, _, rest = rest.partition(b"\n")
    if len(line) > LARGEST:
        raise Senseless
    return line, rest
