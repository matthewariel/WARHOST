"""ModList: the Version number that players' games compare, looked up for every mod at every start.

A number belongs to WARHOST when the last start wrote it, and then it follows Steam. Any other
number was typed by the owner: it is a pin and stays.
"""
import re
from typing import NamedTuple

from warhost import folder
from warhost.form import is_number
from warhost.log import Refused, complain, say
from warhost.steam import Steam

SAVED_FILE = "warhost-workshop-versions.txt"


def is_valid(mods):
    return not mods or re.fullmatch(r"[0-9]+(/[0-9]+)?(-[0-9]+(/[0-9]+)?)*", mods) is not None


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


def listed_version(catalog, mod):
    """The number this image was built with for a mod in the page's lists, or ""."""
    found = re.search(rf'"modList": "{mod}/([0-9]+)"', folder.read_text(catalog) or "")
    return found[1] if found else ""


class Lookup:
    """Resolves mod lists for one start. `lines` is what the next start finds in the saved file."""

    def __init__(self, form, environment, pause, catalog):
        self.steam, self.catalog = Steam(form, environment, pause), catalog
        self.saved = read_saved(form.settings)
        self.lines, self.known = [], {}

    def resolve(self, mods):
        """Returns the list with every number filled in, and the same list with followed mods bare,
        for the warnings that are about numbers somebody typed. Only the latest list is remembered."""
        self.lines, self.known = [], {}
        if not mods:
            return "", ""
        resolved, typed = [], []
        for entry in mods.split("-"):
            mod, _, number = entry.partition("/")
            saved = self.saved.get(mod, Saved())
            if number and (number != saved.version or saved.mark == "pin"):
                self._check_pin(mod, number, saved)
                resolved.append(entry)
                typed.append(entry)
            else:
                resolved.append(f"{mod}/{self._follow(mod, saved)}")
                typed.append(mod)
        return "-".join(resolved), "-".join(typed)

    def _remember(self, mod, time, version, mark=""):
        self.lines.append(f"{mod} {time} {version}" + (f" {mark}" if mark else ""))
        self.known[mod] = version
        return version

    def _follow(self, mod, saved):
        if mod in self.known:
            return self.known[mod]
        updated = self.steam.updated(mod, waits=not saved.version)
        if saved.version and updated == saved.time:
            say(f"Workshop item {mod} is unchanged on Steam since the last check. Version {saved.version}.")
            return self._remember(mod, saved.time, saved.version)
        if saved.version and not updated:
            say(f"warning: Steam gave no update time for Workshop item {mod}, so Version {saved.version} from the last check is used. "
                "If the author has published since, players are refused until a later start reads the new Version.")
            return self._remember(mod, saved.time, saved.version)

        fallback = saved.version or listed_version(self.catalog, mod)
        if self.steam.left <= 0 or self.steam.no_downloads and fallback:
            version, why, log = "", "An earlier download in this start failed, so this one was not tried.", []
        else:
            version, why, log = self.steam.version(mod, waits=not saved.version)
        if version:
            say(f"Workshop item {mod} is Version {version}, read from its Config.ini.")
            if saved.version and saved.version != version:
                say(f"Workshop item {mod} went from Version {saved.version} to {version}.")
            return self._remember(mod, updated or "0", version)
        for line in log:
            complain(f"DepotDownloader: {line}")
        if saved.version:
            say(f"warning: Could not read Config.ini for Workshop item {mod}. {why} Version {saved.version} from the last check is used, "
                "and the next start tries again.")
            return self._remember(mod, saved.time, saved.version)
        if fallback:
            say(f"warning: Could not read the current Version of Workshop item {mod}. {why} Version {fallback} from this image is used. "
                "If the author has published since, players are refused until a later start reads the new Version.")
            return self._remember(mod, "0", fallback)
        raise Refused(f"Could not read Version for Workshop item {mod}. {why} No earlier Version is saved for it, so the server does not start. "
                      "Check the id and the connection to Steam, then start the container again, or pin the number as "
                      f"{mod}/<Version from that mod's Config.ini>.")

    def _check_pin(self, mod, pin, saved):
        """Looks up the current Version of a pinned mod, only to say in the log when the pin is behind. Never stops the start."""
        if not self.steam.can_download():
            return
        time, version = saved.time, saved.version
        updated = self.steam.updated(mod)
        if updated and updated != time and not self.steam.no_downloads:
            current, _, _ = self.steam.version(mod)
            if current:
                time, version = updated, current
        # Nothing better is known, so the typed number is the one to fall back on if the pin is removed while Steam is away.
        if not version or time == "0":
            time, version = "0", pin
        self._remember(mod, time, version, "pin")
        if version != pin:
            say(f"warning: Workshop item {mod} is pinned at Version {pin}, and Steam has Version {version}. Players with the current mod are refused. "
                f"To follow updates, remove /{pin} from ModList in variables.ini. For a mod in the WebUI's lists, Save and restart there does the same.")
