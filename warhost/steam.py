"""The two questions to Steam: when was a mod updated, and which Version does its Config.ini name.

The game server waits for these answers, so a Steam that does not answer may only cost so much time.
"""
import os
import re
import shutil
import subprocess
import time

from warhost import folder, programs
from warhost.form import without_secrets
from warhost.log import say

APP = "1611600"
DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
# All waiting that brought no answer, in one start, in seconds.
PATIENCE = 80
# One question. wget's own limit is per address, and Steam has several.
QUESTION = 40
SAY_AFTER = 5


class Steam:
    """Steam as one start sees it. Once it has not answered, the rest of the start goes on without it."""

    def __init__(self, form, environment, pause):
        self.settings, self.pause = form.settings, pause
        self.environment = without_secrets(environment)
        self.path = environment.get("PATH", os.defpath)
        # WARHOST_STEAM_PATIENCE is a test seam, not a form field.
        self.left = float(environment.get("WARHOST_STEAM_PATIENCE") or PATIENCE)
        self.silent = self.no_downloads = False

    def can_download(self):
        return shutil.which("DepotDownloader", path=self.path) is not None

    def _run(self, command, seconds, mod, waits, **options):
        """programs.run, with the time of a failure taken from what is left. The status is None when time ran out."""
        def tell():
            say(f"Waiting for Steam to answer about Workshop item {mod}. A Steam that does not answer holds up this start for at most "
                f"{self.left - SAY_AFTER:.0f} more seconds.")
        begin = time.monotonic()
        status, output = None, b""
        try:
            status, output = programs.run(command, self.pause, seconds, (SAY_AFTER, tell) if waits and seconds > SAY_AFTER else None, **options)
        except programs.TimedOut:
            pass
        if status != 0:
            self.left -= time.monotonic() - begin
        return status, output.replace(b"\0", b"").decode("utf-8", "surrogateescape")

    def updated(self, mod, waits=False):
        """Steam's time_updated as text, or "" when there is no answer. `waits`: nothing is known yet, so say in the log what takes so long."""
        wget = shutil.which("wget", path=self.path)
        if self.silent or not wget:
            return ""
        command = ["wget", "-q", "-T", "15", "-t", "2", "-O", "-", "--post-data", f"itemcount=1&publishedfileids%5B0%5D={mod}", DETAILS]
        status, reply = self._run(command, min(QUESTION, max(5, self.left)), mod, waits, executable=wget, errors=subprocess.DEVNULL,
                                  env=self.environment)
        if status != 0:
            self.silent = True
            return ""
        # A quote inside a JSON string is escaped, so only the item's own field matches.
        for line in reply.split("\n"):
            found = re.match(r'.*"time_updated":\s*([0-9]+)', line, re.ASCII)
            if found:
                return found[1]
        return ""

    def version(self, mod, waits=False):
        """Downloads only Config.ini of one mod. Returns (Version, "", []) or ("", why not, the last lines of the download's log)."""
        program = shutil.which("DepotDownloader", path=self.path)
        if not program:
            return "", "DepotDownloader is not installed in this image.", []
        try:
            stage = folder.make_stage(self.settings)
        except OSError:
            return "", f"Could not create a private download directory under {self.settings}.", []
        try:
            return self._download(mod, stage, program, waits)
        finally:
            folder.remove_stage(stage)

    def _download(self, mod, stage, program, waits):
        folder.write_new(f"{stage}/filelist.txt", "Config.ini\n")
        # An environment of its own, so that it writes nothing outside its folder.
        environment = {"PATH": self.path, "HOME": stage, "TMPDIR": stage, "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "DOTNET_EnableDiagnostics": "0"}
        seconds = max(1, self.left)
        status, text = self._run(["DepotDownloader", "-app", APP, "-pubfile", mod, "-filelist", f"{stage}/filelist.txt", "-dir", f"{stage}/item"],
                                 seconds, mod, waits, executable=program, env=environment, cwd=stage, umask=0o077)
        # One refused item also ends with an error. Only Steam being away counts.
        if status is None or "InitializeSteam failed" in text:
            self.no_downloads = True
        config = folder.read_text(f"{stage}/item/Config.ini")
        if status == 0 and config is not None:
            for line in config.split("\n"):
                found = re.match(r"\s*Version\s*=\s*([0-9]+)", line, re.ASCII)
                if found:
                    return found[1], "", []
        if status is None:
            why = f"DepotDownloader did not finish within {seconds:.0f} seconds."
        elif status:
            why = f"DepotDownloader exited with status {status}."
        elif not os.path.isfile(f"{stage}/item/Config.ini"):
            why = "Steam sent no Config.ini for it."
        else:
            why = "Its Config.ini has no Version line."
        return "", why, last_lines(text)


def last_lines(text, count=5):
    found = text.removesuffix("\n").split("\n")[-count:]
    while found and not found[-1]:
        found.pop()
    return found
