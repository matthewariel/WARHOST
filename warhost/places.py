"""Finds the servers in the Settings Folder, and makes a place for new ones.

    one     the folder holds the files of one server itself, as in every container before 1.30
    many    it holds a folder for each server: <port>/settings/, or <port>/ from an older compose file

Everything here is root's work on a share, so a link between the Settings Folder and a server's files is never followed.
"""
import json
import os
import re
import stat
from typing import NamedTuple

from warhost import folder, ini, lobby, mods
from warhost.form import LAST_GAME_PORT
from warhost.log import Refused

MOST = 5
# Any of these makes a folder a server's. variables.ini alone would not do: owners delete it to get a new one.
FILES = ("variables.ini", "warhost.json", "params_for_ai.json", "login.ini", mods.SAVED_FILE, ".warhost-status.log")
# Of the names nobody chose for a server, only a folder with one of these counts. Other programs have a login.ini, too.
SURE = FILES[:2]
# At the top of the Settings Folder these say, too, that a container from before 1.30 has run its server right in there. It has to go on
# doing so, also when its owner has deleted the settings to get new ones.
OLDER = (".warhost-status", "variables.ini.bak")
# The lock alone does not: v1.22 also left it when it refused to start. The ban list is from Eugen's server, so with both of them one has run.
OLDER_TOGETHER = ("warhost.lock", "banned_clients.ini")
# How many folders are named to the owner. Nobody reads more, and the page takes an answer of 512 KB at most.
MOST_STRAYS = 20
# In a folder for many servers. Without it, files that a visit to v1.22 left at the top would look like a folder for one.
MARKER = "warhost-servers.txt"
MARKER_TEXT = """WARHOST keeps its servers in this folder, one folder for each game port, such as 10400/settings.
Please leave this file here. It tells WARHOST that files right beside it do not belong to a server.
"""


class Found(NamedTuple):
    port: int
    folder: str     # below the Settings Folder, "" for the folder itself
    settings: str
    auto_start: bool = False


class Layout(NamedTuple):
    many: bool
    servers: tuple      # of Found, at most one for each port
    doubles: dict       # game port -> the folders that claim it
    strays: tuple       # of (folder, why), a server WARHOST does not use
    loose: bool         # files of a server at the top of a folder for many


def holds(path, names=FILES):
    return any(os.path.lexists(f"{path}/{name}") for name in names)


def has_run_one(mount):
    return holds(mount, (*FILES, *OLDER)) or all(os.path.lexists(f"{mount}/{name}") for name in OLDER_TOGETHER)


def only_looked_in(mount, first_port):
    """Whether v1.22 left the files at the top when it was only started there for a moment. That happens to an owner who changes
    Settings Folder to the folder above first and updates afterwards. Then the server with the form's own port is still below, and
    the one at the top has the name every new one gets."""
    below = any(is_folder(f"{mount}/{first_port}") and is_folder(f"{mount}/{place}") and holds(f"{mount}/{place}") for place in (f"{first_port}/settings", first_port))
    return below and ini.read(folder.read_text(f"{mount}/variables.ini") or "")[0].get("ServerName", lobby.DEFAULT_NAME) == lobby.DEFAULT_NAME


def has_servers(path):
    """Whether there are servers in the folders below this one, apart from its own settings/."""
    try:
        names = [name for name in os.listdir(path) if name != "settings"]
    except OSError:
        return False
    return any(holds(f"{path}/{name}{below}", SURE) for name in names for below in ("", "/settings"))


def shown(path):
    """A folder's name for a sentence. On a share it can hold anything, and a line break in it would look like a line of WARHOST's own."""
    return "".join(sign if sign.isprintable() else "?" for sign in path)


def is_folder(path):
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def as_port(text):
    """The game port a folder is named after, or None."""
    return int(text) if re.fullmatch(r"[1-9][0-9]{0,4}", text) and int(text) <= LAST_GAME_PORT else None


def remembered(settings):
    """(port, auto_start) out of warhost.json, for a first look before anybody holds the folder."""
    try:
        found = json.loads(folder.read_text(f"{settings}/warhost.json") or "{}")
    except (ValueError, RecursionError, MemoryError):
        found = {}
    found = found if isinstance(found, dict) else {}
    port = found.get("port")
    return port if type(port) is int and 1 <= port <= LAST_GAME_PORT else None, found.get("auto_start") is True


def look(mount, first_port):
    """What is in the Settings Folder. Changes nothing."""
    many = os.path.lexists(f"{mount}/{MARKER}")
    if not many and has_run_one(mount) and not only_looked_in(mount, first_port):
        # The form's port counts, as it always did.
        return Layout(False, (Found(first_port, "", mount, remembered(mount)[1]),), {}, (), False)
    claims, strays = {}, []
    try:
        names = sorted(os.listdir(mount))
    except OSError:
        names = []
    for name in names:
        for place in (f"{name}/settings", name):
            path, why = f"{mount}/{place}", ""
            if os.path.lexists(f"{path}/{MARKER}"):
                # It was a Settings Folder itself once. When it was .../10400 by mistake, it has nothing in it but this server's settings/.
                if place == name and not has_servers(path):
                    continue
                why = "nested"
            elif not holds(path, FILES if as_port(name) else SURE):
                continue
            elif not is_folder(f"{mount}/{name}") or not is_folder(path):
                why = "link"
            port, auto_start = remembered(path) if not why else (None, False)
            # settings/ was the template's folder before 1.00. It is also what is found when the Settings Folder is .../10400.
            port = port or as_port(name) or (first_port if place == "settings" else None)
            if why or not port:
                strays.append((shown(place), why or "name"))
            else:
                claims.setdefault(port, []).append(Found(port, place, path, auto_start))
    for port, found in claims.items():
        named = [one for one in found if as_port(one.folder.split("/")[0]) == port]
        if len(found) > 1 and len(named) == 1:
            # The one that is named after the port is the server. A copy beside it, for example a backup, must not keep it from starting.
            strays += [(shown(one.folder), "copy") for one in found if one is not named[0]]
            claims[port] = named
    return Layout(True, tuple(found[0] for _, found in sorted(claims.items()) if len(found) == 1),
                  {port: tuple(shown(one.folder) for one in found) for port, found in claims.items() if len(found) > 1}, tuple(strays[:MOST_STRAYS]),
                  holds(mount))


def choose(servers, first_port, most=MOST):
    """(the ones to use, the others). What the owner most likely means comes first."""
    def rank(server):
        return server.port != first_port, not server.auto_start, not first_port <= server.port < first_port + MOST, server.port
    ranked = sorted(servers, key=rank)
    return sorted(ranked[:most], key=lambda one: one.port), sorted(ranked[most:], key=lambda one: one.port)


def free_ports(mount, first_port, used, count):
    """The next `count` game ports for new servers. `used` also has the page's port."""
    found = []
    for port in range(first_port, LAST_GAME_PORT + 1):
        if len(found) >= count:
            break
        if port not in used and not is_another_s(mount, port):
            found.append(port)
    return found


def is_another_s(mount, port):
    """Whether the folder with this port's name has a server of another port, or several. A copy still says the port of the one it was made from."""
    for path in (f"{mount}/{port}/settings", f"{mount}/{port}"):
        if os.path.lexists(f"{path}/{MARKER}") or holds(path) and remembered(path)[0] not in (None, port):
            return True
    return False


def new_place(mount, port):
    return Found(port, f"{port}/settings", f"{mount}/{port}/settings")


def make(mount, place):
    """Makes the folders of a new server. A Refused when something else is in the way."""
    levels = levels_of(mount, place)
    if any(holds(f"{mount}/{where}", (*FILES, MARKER)) for where in (f"{place.port}/settings", place.port)):
        raise Refused(f"There are a server's files in {mount}/{place.port} already. Nothing was changed. Move that folder away, then try again.", "folder")
    try:
        for path in levels:
            if not os.path.lexists(path):
                os.mkdir(path, 0o755)
            # Before the next one is made in it.
            need_folder(path)
    except OSError as problem:
        raise Refused(f"Could not make the folder {path}: {problem.strerror}. Check that the Settings Folder is writable and has free space.",
                      "folder") from None


def check(mount, place):
    """Before anything is read or written there: a link on the way could lead root's files anywhere."""
    for path in levels_of(mount, place):
        need_folder(path)


def levels_of(mount, place):
    """Every folder between the Settings Folder and the server's files, from the top."""
    names = place.folder.split("/") if place.folder else []
    return ["/".join([mount, *names[:number + 1]]) for number in range(len(names))]


def need_folder(path):
    if not os.path.lexists(path):
        raise Refused(f"The folder {path} is gone. Put it back, or restart the container to set the server up again. That stops all its servers.", "folder")
    if not is_folder(path):
        raise Refused(f"{path} is not a folder of its own but a link or a file. Put a real folder there.", "folder")


def mark(mount):
    """Leaves the marker in a folder for many servers. A Refused when nobody can write there."""
    cannot = "Could not write into the Settings Folder: {}. Check that it exists, is writable and has free space."
    if os.path.lexists(f"{mount}/{MARKER}"):
        if not os.access(mount, os.W_OK):
            raise Refused(cannot.format("Permission denied"), "folder")
    else:
        try:
            os.makedirs(mount, exist_ok=True)
            folder.sweep(mount)
            folder.write_whole(mount, MARKER, MARKER_TEXT, 0o644)
        except OSError as problem:
            raise Refused(cannot.format(problem.strerror), "folder") from None


def folder_for_five(mount, table="/proc/self/mountinfo"):
    """What Settings Folder has to be on Unraid so that this container can run all five, or "" when nobody can tell from in here."""
    try:
        with open(table, encoding="utf-8", errors="replace") as file:
            rows = [line.split() for line in file]
    except OSError:
        return ""
    for row in reversed(rows):
        if len(row) > 6 and row[4] == mount and "-" in row and row[row.index("-") + 1] == "fuse.shfs":
            path = re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), row[3])
            above = re.fullmatch(r"(/.+?)/[1-9][0-9]{0,4}(/settings)?", path)
            return f"/mnt/user{above[1]}" if above else ""
    return ""
