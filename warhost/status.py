"""The status file that Eugen's server rewrites every 10 seconds: who is in, and a line in the log when that changes."""
import os
import time
from typing import NamedTuple

from warhost import folder, ini
from warhost.form import is_number
from warhost.log import say

STALE_AFTER = 30
HISTORY_LIMIT = 1048576
KEYS = ("Timestamp", "GameState", "NbPlayersAndIA")


class Report(NamedTuple):
    """What the game server says about itself. `players` counts computer players too."""
    stamp: int
    playing: bool
    players: int
    fresh: bool


def without_own_file(arguments):
    """The container's arguments go to every server, but one file cannot be the status of several."""
    kept, skip = [], False
    for argument in arguments:
        if skip or argument == "-statusfile":
            skip = not skip
        elif not argument.startswith("-statusfile="):
            kept.append(argument)
    return kept


def arrange(form, arguments, place):
    """Which status file to watch, or None, and the argument the game server needs for it.

    An owner's own -statusfile stays as it is and is watched instead. `place` is a folder only root can write to,
    in memory or in the container, so that the owner's disks can sleep. Without one the settings folder has to do.
    """
    given = None
    rest = iter(arguments)
    for argument in rest:
        if argument == "-statusfile":
            given = next(rest, given or "")
        elif argument.startswith("-statusfile="):
            given = argument.partition("=")[2]
    if given is not None:
        if not given:
            say("warning: -statusfile needs a path, so lobby status is not reported.")
            return None, []
        # From where the server runs, see game.py.
        return os.path.join(f"{place}/settings" if form.many else form.settings, given), []
    if place:
        folder.remove_file(f"{place}/status")
        return f"{place}/status", [f"-statusfile={place}/status"]

    path = f"{form.settings}/.warhost-status"
    if os.path.islink(path):
        folder.remove_file(path)
        if os.path.islink(path):
            say(f"warning: {path} is a symlink and could not be removed, so lobby status is not reported. Remove that path and start the container again.")
            return None, []
    if os.path.isdir(path):
        say("warning: .warhost-status in the settings folder is a directory, so lobby status is not reported. Remove that path and start the container again.")
        return None, []
    # A file from the previous run is still fresh for 30 seconds and would be reported as the current lobby.
    if os.path.isfile(path):
        folder.remove_file(path)
        if os.path.isfile(path):
            say("warning: .warhost-status in the settings folder could not be removed, so lobby status is not reported. "
                "Remove that path and start the container again.")
            return None, []
    return path, [f"-statusfile={path}"]


def read(path):
    """The three known numbers as text, each "" when it is not there. None while the file is being rewritten."""
    found = dict.fromkeys(KEYS, "")
    looks = []
    for _ in range(2):
        file = folder.open_regular(path)
        if file is None:
            return found
        with file:
            try:
                looks.append(file.read(65537))
            except OSError:
                # A disk that has a bad moment must not end a match.
                return None
    if looks[0] != looks[1] or len(looks[0]) > 65536:
        return None
    for line in looks[0].replace(b"\0", b"").decode("latin-1").split("\n"):
        key, _, value = line.removesuffix("\r").partition("=")
        key, value = key.removesuffix(" "), value.removeprefix(" ")
        if key in found and is_number(value):
            found[key] = value
    return found


def describe(numbers, limits):
    """The line for the log. `limits` are the settings of the running lobby, by their names in variables.ini."""
    if not numbers["GameState"] or not numbers["NbPlayersAndIA"]:
        return "status: dedicated server has not reported yet"
    count = int(numbers["NbPlayersAndIA"])
    people = "1 player, including AI" if count == 1 else f"{numbers['NbPlayersAndIA']} players, including AI"
    least, most, warmup = (limits.get(key, "") for key in ("NbMinPlayer", "NbMaxPlayer", "WarmupCountdown"))
    most = f", maximum {most}" if most else ""
    if int(numbers["GameState"]):
        # Eugen documents 0 as "no game in progress" and does not define the other numbers.
        return f"status: GameState {numbers['GameState']}, {people}{most}"
    if least and count >= int(least):
        return f"status: lobby, {people}, minimum {least} reached{most}" + (f", warmup setting {warmup}s" if warmup else "")
    return f"status: lobby, {people}" + (f", minimum {least}" if least else "") + most


def report(numbers, fresh):
    if not numbers["GameState"] or not numbers["NbPlayersAndIA"]:
        return None
    return Report(int(numbers["Timestamp"] or 0), int(numbers["GameState"]) != 0, int(numbers["NbPlayersAndIA"]), fresh)


class Reporter:
    """Watches one run of the game server: prints a line when it changes, and again after every heartbeat."""

    def __init__(self, form, path, heartbeat, clock, variables):
        """`variables` is the text of variables.ini the server was started with."""
        self.path, self.heartbeat, self.clock = path, heartbeat, clock
        self.limits = {key: value for key, value in ini.read(variables)[0].items() if is_number(value)}
        self.history = f"{form.settings}/.warhost-status.log"
        self.last, self.printed, self.stale, self.warned = "", 0.0, False, False

    def look(self):
        """Returns a Report, or None when the server has not said anything that can be read."""
        numbers = read(self.path)
        if numbers is None:
            return None
        now, stamp = self.clock.steady(), int(numbers["Timestamp"] or 0)
        age = int(self.clock.now()) - stamp if stamp else 0
        if age > STALE_AFTER:
            if not self.stale:
                self.stale = True
                self._print("warning: dedicated server status is stale. It has not updated for more than 30 seconds.", now)
            return report(numbers, False)
        self.stale = False
        line = describe(numbers, self.limits)
        if line != self.last or now - self.printed >= self.heartbeat - 0.5:
            self._print(line, now)
        return report(numbers, bool(stamp) and abs(age) < STALE_AFTER)

    def _print(self, line, now):
        say(line)
        again, self.last, self.printed = line == self.last, line, now
        if again:
            # The same line every five minutes would keep a disk awake all night.
            return
        try:
            self._save(line)
        except OSError:
            # The line is in the container log. A full disk is no reason to end a match.
            pass

    def _save(self, line):
        if os.path.islink(self.history):
            return
        if os.path.isdir(self.history):
            self._warn(f"warning: {self.history} is a directory, so status history was not saved. Remove that path and start the container again.")
            return
        if os.path.isfile(self.history) and os.path.getsize(self.history) >= HISTORY_LIMIT:
            older = f"{self.history}.1"
            if os.path.isdir(older) and not os.path.islink(older):
                self._warn(f"warning: {older} is a directory, so status history was not rotated. Remove that path and start the container again.")
                return
            os.replace(self.history, older)
        handle = os.open(self.history, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(time.strftime("%Y-%m-%d %H:%M:%S %Z ", time.localtime(self.clock.now())) + line + "\n")

    def _warn(self, line):
        if not self.warned:
            self.warned = True
            say(line)
