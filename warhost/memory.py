"""warhost.json: what has to outlive this container and stands in none of Eugen's files.

    wanted               "running" or "stopped", as the owner last chose
    stopping_when_empty  whether he wants it stopped once everyone has left
    mods                 {id: {"pin", "time", "version", "built_for", "title", "checked"}}, each as text or a number
    restarts             [{"time", "mod", "version"}] of the last day, one entry per mod a restart was for
    other_setup          the player numbers of the setup that is not in use, player against player or against AI

A missing file or field has its default, so an older WARHOST can use the same folder and leave the file behind.
"""
import json

from warhost import folder
from warhost.form import is_number
from warhost.log import say

FILE = "warhost.json"
DAY = 24 * 3600
MOD_TEXTS = ("pin", "time", "version", "built_for")


def clean_mod(found):
    kept = {name: found[name] for name in MOD_TEXTS if isinstance(found.get(name), str) and is_number(found[name])}
    if isinstance(found.get("title"), str):
        kept["title"] = found["title"][:80]
    if type(found.get("checked")) in (int, float):
        kept["checked"] = found["checked"]
    return kept


def clean_restart(found):
    return isinstance(found, dict) and type(found.get("time")) in (int, float) and all(isinstance(found.get(name), str) for name in ("mod", "version"))


class Memory:
    def __init__(self, settings):
        self.settings = settings
        found = {}
        text = folder.read_text(f"{settings}/{FILE}")
        if text is not None:
            try:
                found = json.loads(text)
            except (ValueError, RecursionError):
                found = None
            if not isinstance(found, dict):
                say(f"warning: {FILE} in the settings folder cannot be read, so WARHOST starts as if it were new. Your lobby settings are not in that file.")
                found = {}
        self.wanted = "stopped" if found.get("wanted") == "stopped" else "running"
        self.stopping_when_empty = found.get("stopping_when_empty") is True and self.wanted == "stopped"
        mods, restarts, other = (found.get(name) for name in ("mods", "restarts", "other_setup"))
        self.mods = {mod: clean_mod(about) for mod, about in mods.items() if is_number(mod) and isinstance(about, dict)} if isinstance(mods, dict) else {}
        self.restarts = [entry for entry in restarts if clean_restart(entry)] if isinstance(restarts, list) else []
        self.other_setup = {name: value for name, value in other.items() if type(value) is int} if isinstance(other, dict) else {}
        self._saved = self._as_text()

    def _as_text(self):
        return json.dumps({"wanted": self.wanted, "stopping_when_empty": self.stopping_when_empty, "mods": self.mods, "restarts": self.restarts,
                           "other_setup": self.other_setup}, indent=2, sort_keys=True) + "\n"

    def save(self):
        """Writes the file when something changed. A disk that is full must not keep a server from starting or stopping."""
        text = self._as_text()
        if text == self._saved:
            return True
        try:
            folder.write_whole(self.settings, FILE, text)
        except (OSError, folder.Refused) as problem:
            say(f"warning: Could not save {FILE} in the settings folder ({getattr(problem, 'strerror', None) or problem}). "
                "After a restart of the container this server may not be in the state you left it in.")
            return False
        self._saved = text
        return True

    def about(self, mod):
        return self.mods.setdefault(mod, {})

    def pins(self):
        return {mod: about["pin"] for mod, about in self.mods.items() if "pin" in about}
