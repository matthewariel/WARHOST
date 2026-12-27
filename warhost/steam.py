"""The two questions to Steam: when were these mods updated, and what does the Config.ini of one of them say.

A start waits for these answers, so a Steam that does not answer may only cost so much time. A Steam
that answers slowly may take longer.
"""
import json
import os
import re
import shutil
import subprocess
import time
from typing import NamedTuple

from warhost import folder, programs
from warhost.form import is_number, without_secrets
from warhost.log import say

APP = "1611600"
DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
# All waiting that brought no answer, in one start or one check, in seconds.
PATIENCE = 75
# One question. wget's own limit is per address, and Steam has several.
QUESTION = 40
# A download that goes on, for a mod without any known Version. The others start on the number they have.
DOWNLOAD = 300
SAY_AFTER = 5


class About(NamedTuple):
    """What Steam's details say of one mod."""
    updated: str
    title: str = ""


class Config(NamedTuple):
    """What a mod's Config.ini says, or `problem` and the last lines of the download's own log."""
    version: str = ""
    built_for: str = ""
    problem: str = ""
    log: tuple = ()


class Steam:
    """Steam as one start or one check sees it. Once it has not answered, the rest goes on without it.

    `called_off` is an Event. When it is set, the question that is under way ends with programs.CalledOff.
    """

    def __init__(self, settings, environment, called_off):
        self.settings, self.called_off = settings, called_off
        self.environment = without_secrets(environment)
        self.path = environment.get("PATH", os.defpath)
        # WARHOST_STEAM_PATIENCE is a test seam, not a form field.
        self.left = float(environment.get("WARHOST_STEAM_PATIENCE") or PATIENCE)
        self.no_downloads = False

    def can_download(self):
        return shutil.which("DepotDownloader", path=self.path) is not None

    def _run(self, command, silence, total, what, waits, **options):
        """programs.run, with the time of a failure taken from what is left. The status is None when time ran out."""
        def tell():
            say(f"Waiting for Steam to answer about {what}. A Steam that does not answer holds up this start for at most "
                f"{self.left - SAY_AFTER:.0f} more seconds.")
        begin = time.monotonic()
        status, output = None, b""
        try:
            status, output = programs.run(command, self.called_off, silence, total,
                                          when_slow=(SAY_AFTER, tell) if waits and silence > SAY_AFTER else None, **options)
        except (programs.TimedOut, OSError):
            pass
        if status != 0:
            self.left -= time.monotonic() - begin
        return status, output.replace(b"\0", b"").decode("utf-8", "surrogateescape")

    def updated(self, mods, waits=False):
        """{id: About} for all the mods Steam tells something of, or None when it did not answer. `waits`: a start waits for this, so say in the log what takes so long."""
        wget = shutil.which("wget", path=self.path)
        if not wget or not mods:
            return None
        fields = "".join(f"&publishedfileids%5B{number}%5D={mod}" for number, mod in enumerate(mods))
        command = ["wget", "-q", "-T", "15", "-t", "2", "-O", "-", "--post-data", f"itemcount={len(mods)}{fields}", DETAILS]
        limit = min(QUESTION, max(5, self.left))
        status, reply = self._run(command, limit, limit, item(mods[0]), waits, executable=wget, errors=subprocess.DEVNULL, env=self.environment)
        return read_details(reply) if status == 0 else None

    def config(self, mod, waits=False):
        """Downloads only Config.ini of one mod."""
        program = shutil.which("DepotDownloader", path=self.path)
        if not program:
            return Config(problem="DepotDownloader is not installed in this image.")
        try:
            stage = folder.make_stage(self.settings)
        except OSError:
            return Config(problem=f"Could not create a private download directory under {self.settings}.")
        try:
            return self._download(mod, stage, program, waits)
        except OSError as problem:
            return Config(problem=f"The download could not be written: {problem.strerror}.")
        finally:
            folder.remove_stage(stage)

    def _download(self, mod, stage, program, waits):
        folder.write_new(f"{stage}/filelist.txt", "Config.ini\n")
        # An environment of its own, so that it writes nothing outside its folder.
        environment = {"PATH": self.path, "HOME": stage, "TMPDIR": stage, "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "DOTNET_EnableDiagnostics": "0"}
        silence, begin = max(1, self.left), time.monotonic()
        status, text = self._run(["DepotDownloader", "-app", APP, "-pubfile", mod, "-filelist", f"{stage}/filelist.txt", "-dir", f"{stage}/item"],
                                 silence, max(DOWNLOAD, silence) if waits else silence, item(mod), waits,
                                 executable=program, env=environment, cwd=stage, umask=0o077, folder=stage)
        # One refused item also ends with an error. Only Steam being away counts.
        if status is None or "InitializeSteam failed" in text:
            self.no_downloads = True
        config = folder.read_text(f"{stage}/item/Config.ini")
        if status == 0 and config is not None:
            version, built_for = number_in(config, "Version"), number_in(config, "ModGenVersion")
            if version:
                return Config(version, built_for)
        if status is None:
            why = f"DepotDownloader did not finish within {time.monotonic() - begin:.0f} seconds."
        elif status:
            why = f"DepotDownloader exited with status {status}."
        elif not os.path.isfile(f"{stage}/item/Config.ini"):
            why = "Steam sent no Config.ini for it."
        else:
            why = "Its Config.ini has no Version line."
        return Config(problem=why, log=tuple(last_lines(text)))


def item(mod):
    return f"Workshop item {mod}"


def read_details(reply):
    """Steam's answer as {id: About}, or None when it is none. A mod it does not show has no time and is left out."""
    found = {}
    try:
        for about in json.loads(reply)["response"]["publishedfiledetails"]:
            mod, updated, title = str(about["publishedfileid"]), str(about.get("time_updated", "")), about.get("title")
            if is_number(updated):
                found[mod] = About(updated, one_line(title) if isinstance(title, str) else "")
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return found or None
    return found


def one_line(text):
    """A name from the internet, fit for the log."""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())[:80]


def number_in(config, key):
    found = re.search(rf"^\s*{key}\s*=\s*([0-9]+)", config, re.ASCII | re.MULTILINE)
    return found[1] if found else ""


def last_lines(text, count=5):
    found = text.removesuffix("\n").split("\n")[-count:]
    while found and not found[-1]:
        found.pop()
    return found
