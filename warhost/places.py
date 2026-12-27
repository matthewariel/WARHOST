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

from warhost import folder, mods
from warhost.form import LAST_GAME_PORT
from warhost.log import Refused

MOST = 5
# Any of these makes a folder a server's. variables.ini alone would not do: owners delete it to get a new one.
FILES = ("variables.ini", "warhost.json", "params_for_ai.json", "login.ini", mods.SAVED_FILE, ".warhost-status.log")
# Of the names nobody chose for a server, only a folder with one of these counts. Other programs have a login.ini, too.
SURE = FILES[:2]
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
    except (ValueError, RecursionError):
        found = {}
    found = found if isinstance(found, dict) else {}
    port = found.get("port")
    return port if type(port) is int and 1 <= port <= LAST_GAME_PORT else None, found.get("auto_start") is True


def look(mount, first_port):
    """What is in the Settings Folder. Changes nothing."""
    many = os.path.lexists(f"{mount}/{MARKER}")
    if not many and holds(mount):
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
                why = "nested"
            elif not holds(path, FILES if as_port(name) else SURE):
                continue
            elif not is_folder(f"{mount}/{name}") or not is_folder(path):
                why = "link"
            port, auto_start = remembered(path) if not why else (None, False)
            # settings/ was the template's folder before 1.00. It is also what is found when the Settings Folder is .../10400.
            port = port or as_port(name) or (first_port if place == "settings" else None)
            if why or not port:
                strays.append((place, why or "name"))
            else:
                claims.setdefault(port, []).append(Found(port, place, path, auto_start))
    return Layout(True, tuple(found[0] for _, found in sorted(claims.items()) if len(found) == 1),
                  {port: tuple(one.folder for one in found) for port, found in claims.items() if len(found) > 1}, tuple(strays), many and holds(mount))


def choose(servers, first_port):
    """(the at most five to use, the others). What the owner most likely means comes first."""
    def rank(server):
        return server.port != first_port, not server.auto_start, not first_port <= server.port < first_port + MOST, server.port
    ranked = sorted(servers, key=rank)
    return sorted(ranked[:MOST], key=lambda one: one.port), sorted(ranked[MOST:], key=lambda one: one.port)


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
    if not is_folder(path):
        raise Refused(f"{path} is not a folder of its own but a link or a file. Put a real folder there.", "folder")


def mark(mount):
    """Leaves the marker in a folder for many servers. A Refused when nobody can write there."""
    if not os.path.lexists(f"{mount}/{MARKER}"):
        try:
            os.makedirs(mount, exist_ok=True)
            folder.sweep(mount)
            folder.write_whole(mount, MARKER, MARKER_TEXT, 0o644)
        except OSError as problem:
            raise Refused(f"Could not write into the Settings Folder: {problem.strerror}. Check that it exists, is writable and has free space.",
                          "folder") from None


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
