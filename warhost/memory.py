"""warhost.json: what has to outlive this container and stands in none of Eugen's files.

    wanted               "running" or "stopped", as the owner last chose
    stopping_when_empty  whether he wants it stopped once everyone has left
    mods                 {id: {"pin", "time", "version", "built_for", "title", "checked"}}, each as text or a number
    restarts             [{"time", "mod", "version"}] of the last day, one entry per mod a restart was for
    other_setup          the player numbers of the setup that is not in use, player against player or against AI
    neighbours           [{"port", "game_port", "container", "lobby"}] of the other servers on this machine, as the page last saw them

A missing file or field has its default, so an older WARHOST can use the same folder and leave the file behind.
A file that is there and cannot be read means "stopped", because a server its owner stopped never starts by itself.
"""
import json
import os

from warhost import folder
from warhost.form import is_number
from warhost.log import say

FILE = "warhost.json"
DAY = 24 * 3600
MOD_TEXTS = ("pin", "time", "version", "built_for")
MOST_NEIGHBOURS = 20
# Far beyond any real time. A hand edit can hold NaN and numbers without an end.
LAST_TIME = 2 ** 40


def is_time(value):
    return type(value) in (int, float) and 0 <= value <= LAST_TIME


def clean_mod(found):
    kept = {name: found[name] for name in MOD_TEXTS if isinstance(found.get(name), str) and is_number(found[name]) and len(found[name]) <= 20}
    if isinstance(found.get("title"), str):
        kept["title"] = found["title"][:80]
    if is_time(found.get("checked")):
        kept["checked"] = found["checked"]
    return kept


def clean_restart(found):
    return isinstance(found, dict) and is_time(found.get("time")) and all(isinstance(found.get(name), str) for name in ("mod", "version"))


def is_small(value):
    """What the page may keep here comes from other programs, so nothing large and nothing deep."""
    if isinstance(value, list):
        return len(value) <= 50 and all(isinstance(item, str) and len(item) <= 40 for item in value)
    return value is None or isinstance(value, (bool, int)) or isinstance(value, str) and len(value) <= 500


def is_neighbour(found):
    """The page sends and gets exactly this, see webui/neighbours.py."""
    if not isinstance(found, dict) or not set(found) <= {"port", "game_port", "container", "lobby"}:
        return False
    port, lobby = found.get("port"), found.get("lobby", {})
    return (type(port) is int and 1 <= port <= 65535 and is_small(found.get("game_port")) and is_small(found.get("container"))
            and isinstance(lobby, dict) and len(lobby) <= 20 and all(len(name) <= 40 and is_small(value) for name, value in lobby.items()))


class Memory:
    def __init__(self, settings):
        self.settings = settings
        # `unsaved` while the disk does not take the file. `broken` when there was one nobody can read, `broken_text` until a copy of it is kept.
        self.unsaved, self.broken, self.broken_text = False, False, None
        found = self._load()
        if found is None:
            self.broken, found = True, {"wanted": "stopped"}
        self.wanted = "stopped" if found.get("wanted") == "stopped" else "running"
        self.stopping_when_empty = found.get("stopping_when_empty") is True and self.wanted == "stopped"
        mods, restarts, other = (found.get(name) for name in ("mods", "restarts", "other_setup"))
        self.mods = {mod: clean_mod(about) for mod, about in mods.items() if is_number(mod) and isinstance(about, dict)} if isinstance(mods, dict) else {}
        self.restarts = [entry for entry in restarts if clean_restart(entry)] if isinstance(restarts, list) else []
        self.other_setup = {name: value for name, value in other.items() if type(value) is int} if isinstance(other, dict) else {}
        others = found.get("neighbours")
        self.neighbours = [entry for entry in others if is_neighbour(entry)][:MOST_NEIGHBOURS] if isinstance(others, list) else []
        self._saved = None if self.broken else self._as_text()

    def _load(self):
        """What is in the file, {} without one, or None when it cannot be read."""
        path = f"{self.settings}/{FILE}"
        text = folder.read_text(path)
        if text is None:
            return None if os.path.isfile(path) and not os.path.islink(path) else {}
        try:
            found = json.loads(text)
        except (ValueError, RecursionError):
            found = None
        if isinstance(found, dict):
            return found
        self.broken_text = text
        say(f"warning: {FILE} in the settings folder cannot be read. What is in it is kept as {FILE}.broken. Your lobby settings are not in that file.")
        return None

    def _as_text(self):
        return json.dumps({"wanted": self.wanted, "stopping_when_empty": self.stopping_when_empty, "mods": self.mods, "restarts": self.restarts,
                           "other_setup": self.other_setup, "neighbours": self.neighbours}, indent=2, sort_keys=True) + "\n"

    def save(self):
        """Writes the file when something changed. A disk that is full must not keep a server from starting or stopping,
        so then `unsaved` stays set, and the engine calls this again."""
        text = self._as_text()
        try:
            if self.broken_text is not None:
                folder.write_whole(self.settings, f"{FILE}.broken", self.broken_text)
                self.broken_text = None
            if text != self._saved:
                folder.write_whole(self.settings, FILE, text)
        except (OSError, folder.Refused) as problem:
            if not self.unsaved:
                say(f"warning: Could not save {FILE} in the settings folder ({getattr(problem, 'strerror', None) or problem}). "
                    "After a restart of the container this server may not be in the state you left it in. WARHOST goes on trying.")
            self.unsaved = True
            return
        if self.unsaved:
            say(f"{FILE} is saved now.")
        self._saved, self.unsaved = text, False

    def clear_older_release(self, names):
        """Removes the run files of v1.22. When there are any, that release has run on this folder since this one, and it
        knows no "stopped": the owner had a running server, and an update must not switch it off."""
        if folder.clear(self.settings, names) and self.wanted == "stopped":
            self.wanted, self.stopping_when_empty = "running", False
            say("An older WARHOST has run this server since it was stopped here, so it is started.")
            self.save()

    def about(self, mod):
        return self.mods.setdefault(mod, {})

    def pins(self):
        return {mod: about["pin"] for mod, about in self.mods.items() if "pin" in about}
