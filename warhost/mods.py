"""ModList: the Version number that players' games compare, looked up for every mod at every start.

A number belongs to WARHOST when the last start wrote it, and then it follows Steam. Any other
number was typed by the owner: it is a pin and stays.
"""
import re
from typing import NamedTuple

from warhost import folder
from warhost.form import is_number
from warhost.log import Refused, complain, say
from warhost.steam import About

SAVED_FILE = "warhost-workshop-versions.txt"


def parts(mods):
    """The entries of a ModList as text. Eugen's server takes spaces around them."""
    return [part.strip(" \t") for part in mods.split("-")] if mods.strip(" \t") else []


def entry(part):
    """(id, number or "") of one entry, or None when it is not one."""
    found = re.fullmatch(r"([0-9]{1,20})(?:/([0-9]{1,20}))?", part)
    return (found[1], found[2] or "") if found else None


def odd_parts(mods):
    """The entries nobody can read, such as two mods with a comma between them."""
    return [part for part in parts(mods) if not entry(part)]


def split(mods):
    """[(id, number or "")] of a ModList. Entries nobody can read are left out."""
    return [found for part in parts(mods) if (found := entry(part))]


def join(entries):
    return "-".join(f"{mod}/{number}" if number else mod for mod, number in entries)


class Saved(NamedTuple):
    """One line of the saved file: "id time_updated Version", with " pin" at the end for a typed number."""
    time: str = ""
    version: str = ""
    mark: str = ""


def read_saved(settings):
    """What the last start knew. The last good line of a mod counts."""
    found = {}
    for line in (folder.read_text(f"{settings}/{SAVED_FILE}") or "").split("\n"):
        parts = re.split(r"[ \t]+", line.strip(" \t"), maxsplit=3)
        if len(parts) >= 3 and is_number(parts[1]) and is_number(parts[2]):
            found[parts[0]] = Saved(*parts[1:])
    return found


def is_pin(number, saved):
    """Whether a number in ModList was typed by the owner, there or on the page."""
    return bool(number) and (number != saved.version or saved.mark == "pin")


def marked_as_pin(settings, mod, number):
    """The saved file with the mark at this mod, or None when it needs none. Without it, a pin to the number that WARHOST
    wrote itself would look like a followed mod. The mark is in this file because v1.22 knows it too."""
    text = folder.read_text(f"{settings}/{SAVED_FILE}")
    saved = read_saved(settings).get(mod)
    if not saved or saved.version != number or saved.mark == "pin":
        return None
    lines = (line for line in text.split("\n") if line.split()[:1] != [mod])
    return "\n".join([f"{mod} {saved.time} {number} pin", *lines])


def newer(saved, about):
    """The better of what the last start wrote down and what a check found since then, as (time, version)."""
    time, version = about.get("time", ""), about.get("version", "")
    if version and (not saved.version or int(time or 0) > int(saved.time or 0)):
        return time, version
    return saved.time, saved.version


class Lookup:
    """Resolves mod lists for one start. `lines` is what the next start finds in the saved file, `found` what warhost.json gets to know.

    `about` is what warhost.json knows of every mod. This runs beside the main thread, so it is a copy.
    """

    def __init__(self, settings, steam, catalog, about, page=False):
        self.steam, self.catalog, self.about, self.page = steam, catalog, about, page
        self.saved = read_saved(settings)
        self.lines, self.known, self.found, self.details = [], {}, {}, {}

    def resolve(self, mods):
        """Returns the list with every number filled in, and the same list with followed mods bare,
        for the warnings that are about numbers somebody typed. Only the latest list is remembered."""
        self.lines, self.known, self.found = [], {}, {}
        if not mods:
            return "", ""
        entries = split(mods)
        pins = {(mod, number) for mod, number in entries if is_pin(number, self.saved.get(mod, Saved()))}
        asked = [entry[0] for entry in entries if entry not in pins or self.steam.can_download()]
        new = [mod for mod in dict.fromkeys(asked) if mod not in self.details]
        if new:
            waits = any(not newer(self.saved.get(mod, Saved()), self.about.get(mod, {}))[1] for mod in new)
            self.details.update(dict.fromkeys(new, About("")))
            self.details.update(self.steam.updated(new, waits) or {})
        resolved, typed = [], []
        for mod, number in entries:
            if (mod, number) in pins:
                self._check_pin(mod, number)
                resolved.append((mod, number))
                typed.append((mod, number))
            else:
                resolved.append((mod, self._follow(mod)))
                typed.append((mod, ""))
        return join(resolved), join(typed)

    def _remember(self, mod, time, version, pin="", built_for=""):
        self.lines.append(f"{mod} {time} {version}" + (" pin" if pin else ""))
        self.known[mod] = version
        self.found[mod] = {"time": time, "version": version, "pin": pin, "title": self.details[mod].title, "built_for": built_for}
        return version

    def _name(self, mod):
        name = self.catalog.name(mod) or self.details[mod].title or self.about.get(mod, {}).get("title", "")
        return f"{mod} ({name})" if name and self.page else mod

    def _follow(self, mod):
        if mod in self.known:
            return self.known[mod]
        time, version = newer(self.saved.get(mod, Saved()), self.about.get(mod, {}))
        updated = self.details[mod].updated
        if version and updated == time:
            say(f"Workshop item {mod} is unchanged on Steam since the last check. Version {version}.")
            return self._remember(mod, time, version)
        if version and not updated:
            say(f"warning: Steam gave no update time for Workshop item {mod}, so Version {version} from the last check is used. "
                "If the author has published since, players are refused until a later start reads the new Version.")
            return self._remember(mod, time, version)

        fallback = version or self.catalog.version(mod)
        if self.steam.left <= 0 or self.steam.no_downloads and fallback:
            new, why, log, built_for = "", "An earlier download in this start failed, so this one was not tried.", (), ""
        else:
            new, built_for, why, log = self.steam.config(mod, waits=not version)
        if new:
            say(f"Workshop item {mod} is Version {new}, read from its Config.ini.")
            if version and version != new:
                say(f"Workshop item {mod} went from Version {version} to {new}.")
            return self._remember(mod, updated or "0", new, built_for=built_for)
        for line in log:
            complain(f"DepotDownloader: {line}")
        if version:
            say(f"warning: Could not read Config.ini for Workshop item {mod}. {why} Version {version} from the last check is used, "
                "and the next start tries again.")
            return self._remember(mod, time, version)
        if fallback:
            say(f"warning: Could not read the current Version of Workshop item {mod}. {why} Version {fallback} from this image is used. "
                "If the author has published since, players are refused until a later start reads the new Version.")
            return self._remember(mod, "0", fallback)
        what_to_do = ("Turn this mod off on the page, or check its id and the connection to Steam and press Start again." if self.page else
                      "Check the id and the connection to Steam, then start the container again, or pin the number as "
                      f"{mod}/<Version from that mod's Config.ini>.")
        raise Refused(f"Could not read Version for Workshop item {self._name(mod)}. {why} No earlier Version is saved for it, so the server does not start. "
                      f"{what_to_do}", "mod", mod=mod)

    def _check_pin(self, mod, pin):
        """Looks up the current Version of a pinned mod, only to say in the log when the pin is behind. Never stops the start."""
        if not self.steam.can_download():
            self.found[mod] = {"pin": pin}
            return
        time, version = newer(self.saved.get(mod, Saved()), self.about.get(mod, {}))
        updated, built_for = self.details[mod].updated, ""
        if updated and updated != time and not self.steam.no_downloads and self.steam.left > 0:
            current = self.steam.config(mod)
            if current.version:
                time, version, built_for = updated, current.version, current.built_for
        # Nothing better is known, so the typed number is the one to fall back on if the pin is removed while Steam is away.
        if not version or time == "0":
            time, version = "0", pin
        self._remember(mod, time, version, pin, built_for)
        if version != pin:
            say(f"warning: Workshop item {mod} is pinned at Version {pin}, and Steam has Version {version}. Players with the current mod are refused. "
                f"To follow updates, remove /{pin} from ModList in variables.ini, or let this mod follow Steam on the page.")


def look_again(steam, mods, about):
    """One check while the server runs. Returns {id: what is new about it}, or None when Steam did not answer.

    The Version is read only when Steam's update time has moved, or when nothing is known yet that only Config.ini tells.
    """
    details = steam.updated(mods)
    if details is None:
        return None
    found = {}
    for mod in mods:
        if mod not in details:
            found[mod] = {"note": "Steam does not show this mod."}
            continue
        known, updated = about.get(mod, {}), details[mod].updated
        found[mod] = {"title": details[mod].title, "note": ""}
        if updated == known.get("time") and known.get("version") and known.get("built_for"):
            continue
        config = steam.config(mod) if steam.left > 0 and not steam.no_downloads else None
        if config and config.version:
            found[mod].update(time=updated, version=config.version, built_for=config.built_for)
        elif updated != known.get("time"):
            found[mod]["note"] = "This mod was updated, but its new Version could not be read yet. WARHOST tries again at the next check."
    return found
