"""warhost.json: what has to outlive this container and stands in none of Eugen's files. One for each server, in its folder.

    auto_start    whether the server starts with the container. Nothing else decides that
    nickname      the owner's own name for it, which only the page shows
    example       whether it still has the settings WARHOST made up for a new server
    port          its game port, which counts more than the name of the folder
    mods          {id: {"pin", "time", "version", "built_for", "title", "checked"}}, each as text or a number
    restarts      [{"time", "mod", "version"}] of the last day, one entry per mod a restart was for
    other_setup   the player numbers of the setup that is not in use, player against player or against AI
    address       the public IP address the server had at its last start, when WARHOST has looked it up

A missing file or field has its default. A file that is there and cannot be read means that Auto start is off.
"""
import ipaddress
import json
import os
import unicodedata

from warhost import folder
from warhost.form import is_number
from warhost.log import say

FILE = "warhost.json"
DAY = 24 * 3600
MOD_TEXTS = ("pin", "time", "version", "built_for")
LONGEST_NICKNAME = 40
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


def clean_nickname(text):
    """The nickname as it is kept, or None for one that cannot be. Marks that turn the direction of writing would turn the
    sentences of the page around, too. Emoji need the joiners and the tags of flags."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    for sign in text:
        kind = unicodedata.category(sign)
        if kind in ("Cc", "Cs", "Zl", "Zp") or kind == "Cf" and sign not in "\u200c\u200d" and not "\U000e0020" <= sign <= "\U000e007f":
            return None
    return text if len(text) <= LONGEST_NICKNAME else None


def clean_address(text):
    try:
        return str(ipaddress.IPv4Address(text)) if isinstance(text, str) else ""
    except ValueError:
        return ""


class Memory:
    def __init__(self, settings, port=None, new=False, ran_before=True):
        """`new` is a server WARHOST makes up right now. `ran_before` says that a folder without the mark for Auto start
        belongs to a server that ran with its container, as every one did before 1.30."""
        self.settings, self.port = settings, port
        # `unsaved` while the disk does not take the file. `broken` when there was one nobody can read, `broken_text` until a copy of it is kept.
        self.unsaved, self.broken, self.broken_text = False, False, None
        found = {} if new else self._load()
        if found is None:
            self.broken, found = True, {"auto_start": False}
        self.ran_before, self.decided = ran_before, new or type(found.get("auto_start")) is bool
        if self.decided:
            self.auto_start = found.get("auto_start") is True
        else:
            # Builds of 1.30 before the first release remembered "stopped" instead.
            self.auto_start = ran_before and found.get("wanted") != "stopped"
        self.nickname, self.example = clean_nickname(found.get("nickname")) or "", new or found.get("example") is True
        mods, restarts, other = (found.get(name) for name in ("mods", "restarts", "other_setup"))
        self.mods = {mod: clean_mod(about) for mod, about in mods.items() if is_number(mod) and isinstance(about, dict)} if isinstance(mods, dict) else {}
        self.restarts = [entry for entry in restarts if clean_restart(entry)] if isinstance(restarts, list) else []
        self.other_setup = {name: value for name, value in other.items() if type(value) is int} if isinstance(other, dict) else {}
        self.address = clean_address(found.get("address"))
        # What is in the file, to write it only when that changes. What this start has decided is not in it yet.
        same = found.get("auto_start") is self.auto_start and found.get("port") == port and not self.broken and not new
        self._saved = self._as_text() if same else None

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
        return json.dumps({"auto_start": self.auto_start, "nickname": self.nickname, "example": self.example, "port": self.port, "mods": self.mods,
                           "restarts": self.restarts, "other_setup": self.other_setup, "address": self.address}, indent=2, sort_keys=True) + "\n"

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
                    "Auto start and the nickname may be forgotten when the container restarts. WARHOST goes on trying.")
            self.unsaved = True
            return
        if self.unsaved:
            say(f"{FILE} is saved now.")
        self._saved, self.unsaved = text, False

    def clear_older_release(self, names):
        """Removes the run files of v1.22. When there are any, that release has run this server since this one did, and it always
        starts it. An Auto start the owner has set himself still counts."""
        if folder.clear(self.settings, names) and self.ran_before and not self.auto_start and (self.broken or not self.decided):
            self.auto_start = True
            say("An older WARHOST has run this server last, so Auto start is on.")

    def about(self, mod):
        return self.mods.setdefault(mod, {})

    def pins(self):
        return {mod: about["pin"] for mod, about in self.mods.items() if "pin" in about}
