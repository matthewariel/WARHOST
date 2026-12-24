#!/usr/bin/env python3
"""What today's start code promises beyond v1.22. tests/differential.py compares all the rest.

Runs entrypoint-unraid.sh with a small stand-in for Eugen's server. No Docker and no network.
"""
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from differential import KEY, LOGIN, OSLO, REPO, free_port, lobby

LISTED = re.findall(r'"modList": "([0-9]+)/', (REPO / "webui/scenarios.json").read_text())
HANGS = "#!/bin/sh\nsleep 1000 &\necho $$ $! >> \"$(dirname \"$0\")/pids\"\nwait\n"
STAYS = "#!/bin/sh\necho $$ >> \"$PIDS\"\nexec sleep 1000\n"


def alive(pid):
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rpartition(") ")[2][0] != "Z"
    except OSError:
        return False


class StartCode(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="warhost-start-")
        self.addCleanup(work.cleanup)
        self.work = pathlib.Path(work.name)
        self.settings, self.bin = self.work / "server/settings", self.work / "bin"
        self.settings.mkdir(parents=True)
        self.bin.mkdir()
        (self.work / "ports").mkdir()
        self.pids, self.out = self.work / "pids", self.work / "out"
        self.env = {"UPSTREAM_ENTRYPOINT": str(self.work / "server/entrypoint2.sh"), "EUGEN_LOGIN": LOGIN, "EUGEN_DEDICATED_KEY": KEY,
                    "EXPOSEDIP": "203.0.113.10", "EXPOSEDPORT": "10400", "WEB_UI": "false", "WARHOST_PORT_TABLE": str(self.work / "ports"),
                    "PATH": f"{self.bin}:{os.environ['PATH']}", "PIDS": str(self.pids)}
        self.script("server/entrypoint2.sh", STAYS)
        # Nothing here may reach the real Steam.
        self.script("bin/wget", "#!/bin/sh\nexit 4\n")
        self.script("bin/DepotDownloader", "#!/bin/sh\necho 'Error: InitializeSteam failed'\nexit 1\n")

    def script(self, name, text):
        path = self.work / name
        path.write_text(text)
        path.chmod(0o755)

    def lobby(self, *args, **more):
        (self.settings / "variables.ini").write_text(lobby(*args, **more))

    def start(self, **env):
        with open(self.out, "wb") as out:
            self.process = subprocess.Popen(["sh", str(REPO / "entrypoint-unraid.sh")], env={**self.env, **env}, stdin=subprocess.DEVNULL,
                                            stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.clean_up)
        return self

    def clean_up(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        for path in (self.pids, self.bin / "pids", self.settings / ".warhost-webui.pid"):
            for pid in path.read_text().split() if path.exists() else ():
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def log(self):
        return self.out.read_text()

    def until(self, look, seconds=30):
        end = time.monotonic() + seconds
        while not look():
            self.assertLess(time.monotonic(), end, f"nothing happened. The log:\n{self.log()}")
            time.sleep(0.02)

    def runs(self, count=1):
        self.until(lambda: self.log().count("has not reported yet") >= count)
        return int(self.pids.read_text().split()[-1])

    def ends(self, seconds=30):
        self.process.wait(seconds)
        return self.process.returncode

    def nothing_left(self):
        self.assertEqual([path.name for path in self.settings.iterdir() if ".warhost-stage" in path.name], [])

    def test_a_stop_ends_the_wait_for_steam_at_once(self):
        for name in ("wget", "DepotDownloader"):
            with self.subTest(name):
                self.lobby(OSLO)
                before = (self.settings / "variables.ini").read_bytes()
                (self.bin / "pids").unlink(missing_ok=True)
                self.script("bin/wget", "#!/bin/sh\nexit 0\n")
                self.script(f"bin/{name}", HANGS)
                self.start()
                self.until((self.bin / "pids").exists)
                self.until(lambda: len((self.bin / "pids").read_text().split()) == 2)
                begin = time.monotonic()
                self.process.send_signal(signal.SIGTERM)
                self.assertEqual(self.ends(), 143)
                self.assertLess(time.monotonic() - begin, 2)
                self.assertEqual([pid for pid in (self.bin / "pids").read_text().split() if alive(pid)], [])
                self.assertEqual((self.settings / "variables.ini").read_bytes(), before)
                self.assertFalse((self.settings / "login.ini").exists())
                self.nothing_left()

    def test_all_new_mods_together_wait_only_once_for_a_steam_that_hangs(self):
        self.lobby("-".join(LISTED))
        self.script("bin/wget", HANGS)
        self.script("bin/DepotDownloader", HANGS)
        begin = time.monotonic()
        self.start(WARHOST_STEAM_PATIENCE="14")
        self.until(lambda: "Kept variables.ini" in self.log(), 60)
        self.assertLess(time.monotonic() - begin, 18)
        self.assertIn(f"Waiting for Steam to answer about Workshop item {LISTED[0]}. A Steam that does not answer holds up this start for at most 9 more seconds.",
                      self.log())
        self.runs()
        wanted = "-".join(f"{mod}/[0-9]+" for mod in LISTED)
        self.assertRegex((self.settings / "variables.ini").read_text(), f"(?m)^ModList = {wanted}$")

    def test_a_dead_server_is_named_in_the_log(self):
        self.start()
        os.kill(self.runs(), signal.SIGKILL)
        self.assertEqual(self.ends(), 137)
        self.assertEqual(self.log().splitlines()[-1], "The dedicated server ended by itself on signal 9 (SIGKILL), so this container stops too.")
        self.assertFalse((self.settings / ".warhost-supervisor.pid").exists())

    def test_a_wanted_stop_is_not_called_a_dead_server(self):
        self.start().runs()
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(), 143)
        self.assertNotIn("ended by itself", self.log())

    def test_a_server_that_ignores_the_stop_is_killed(self):
        self.script("server/entrypoint2.sh", "#!/bin/sh\ntrap '' TERM\necho $$ >> \"$PIDS\"\nwhile :; do sleep 0.1; done\n")
        self.start()
        pid = self.runs()
        begin = time.monotonic()
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(), 143)
        self.assertLess(time.monotonic() - begin, 6)
        self.assertFalse(alive(pid))

    def test_a_restart_leaves_nothing_of_the_old_server(self):
        self.script("server/entrypoint2.sh", "#!/bin/sh\n(trap '' TERM; exec sleep 1000) &\necho $! >> \"$PIDS\"\nexec sleep 1000\n")
        self.start()
        helper = self.runs()
        self.process.send_signal(signal.SIGUSR1)
        self.runs(2)
        self.assertFalse(alive(helper))
        self.assertIsNone(self.process.poll())

    def test_a_restart_that_comes_during_a_start_is_done_after_it(self):
        self.lobby(OSLO)
        self.script("bin/DepotDownloader", "#!/bin/sh\necho x >> \"$(dirname \"$0\")/calls\"\nsleep 0.5\nexit 1\n")
        self.start()
        self.until((self.bin / "calls").exists)
        self.process.send_signal(signal.SIGUSR1)
        self.runs()
        self.assertEqual(self.log().count("Restarting the dedicated server to load variables.ini."), 1)
        self.assertEqual(len(self.pids.read_text().split()), 1)

    def test_a_port_that_stays_taken_ends_the_restart_and_a_stop_ends_the_wait(self):
        row = "head\n 0: 00000000:28A0 00000000:0000 0A x\n"
        for stop in (False, True):
            with self.subTest(stop=stop):
                (self.work / "ports/tcp").unlink(missing_ok=True)
                self.start().runs()
                (self.work / "ports/tcp").write_text(row)
                self.process.send_signal(signal.SIGUSR1)
                if stop:
                    self.until(lambda: not alive(self.pids.read_text().split()[-1]))
                    self.process.send_signal(signal.SIGTERM)
                    self.assertEqual(self.ends(3), 143)
                else:
                    self.assertEqual(self.ends(), 1)
                    self.assertIn("Game port 10400 was still in use after Save and restart", self.log())

    def test_links_in_the_folder_are_never_followed(self):
        outside = self.work / "outside"
        outside.write_text("untouched\n")
        outside.chmod(0o644)
        for name in ("login.ini", "warhost.lock", ".warhost-supervisor.pid", ".warhost-status", ".warhost-status.log"):
            (self.settings / name).symlink_to(outside)
        self.lobby()
        (self.settings / "params_for_ai.json").write_text("{}")
        self.start(WRITE_CONFIG="false").runs()
        self.process.send_signal(signal.SIGTERM)
        self.ends()
        self.assertEqual((outside.read_text(), outside.stat().st_mode & 0o777), ("untouched\n", 0o644))
        self.assertIn("warning: login.ini in the settings folder is a link", self.log())
        self.assertFalse((self.settings / "warhost.lock").is_symlink())

    def test_neither_the_page_nor_the_programs_for_steam_get_the_login_or_the_key(self):
        port = free_port()
        self.lobby(OSLO)
        for name in ("wget", "DepotDownloader"):
            self.script(f"bin/{name}", f"#!/bin/sh\nenv > '{self.work}/{name}.env'\nexit 1\n")
        self.start(WEB_UI="true", WEB_PORT=str(port), WARHOST_WEB_IP="10.0.1.50").runs()
        page = (self.settings / ".warhost-webui.pid").read_text().strip()
        given = pathlib.Path(f"/proc/{page}/environ").read_bytes().split(b"\0")
        self.assertIn(b"EXPOSEDPORT=10400", given)
        self.assertEqual([entry for entry in given if LOGIN.encode() in entry or KEY.encode() in entry], [])
        self.assertNotIn(KEY[-5:], self.log())
        for name in ("wget", "DepotDownloader"):
            seen = (self.work / f"{name}.env").read_text()
            self.assertIn("PATH=", seen)
            self.assertFalse(LOGIN in seen or KEY in seen, f"{name} got the login or the key")

    def test_a_full_or_closed_folder_is_a_sentence(self):
        if os.geteuid() == 0:
            self.skipTest("root may write anywhere")
        self.settings.chmod(0o500)
        self.addCleanup(self.settings.chmod, 0o700)
        self.start()
        self.assertEqual(self.ends(), 1)
        self.assertIn("Could not use the settings folder", self.log())
        self.assertNotIn("Traceback", self.log())

    def test_a_quiet_supervisor_sleeps(self):
        self.start().runs()
        time.sleep(0.5)

        def used():
            fields = pathlib.Path(f"/proc/{self.process.pid}/stat").read_text().rpartition(") ")[2].split()
            switches = re.findall(r"ctxt_switches:\s+(\d+)", pathlib.Path(f"/proc/{self.process.pid}/status").read_text())
            return int(fields[11]) + int(fields[12]), sum(map(int, switches))
        before = used()
        time.sleep(3)
        after = used()
        self.assertLessEqual(after[0] - before[0], 1)
        self.assertLessEqual(after[1] - before[1], 5)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], *sys.argv[1:]])
