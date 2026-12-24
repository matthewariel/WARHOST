#!/usr/bin/env python3
"""PID 1 as a real process: signals, children, the page, the control socket, and a Steam that misbehaves.

Runs entrypoint-unraid.sh with a small stand-in for Eugen's server. No Docker and no network.
tests/engine_test.py has the rules behind it, tests/differential.py what stayed as in v1.22.
"""
import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from control_client import ask
from differential import KEY, LOGIN, OSLO, REPO, free_port, lobby

sys.path.append(str(REPO))
from warhost import programs, sign_in  # noqa: E402

LISTED = re.findall(r'"modList": "([0-9]+)/', (REPO / "webui/scenarios.json").read_text())
HANGS = "#!/bin/sh\nsleep 1000 &\necho $$ $! >> \"$(dirname \"$0\")/pids\"\nwait\n"
STAYS = "#!/bin/sh\necho $$ >> \"$PIDS\"\necho Entering in matchmaking state\nexec sleep 1000\n"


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
        self.run_dir, self.starter = self.work / "run", REPO / "entrypoint-unraid.sh"
        self.settings, self.bin = self.work / "server/settings", self.work / "bin"
        self.settings.mkdir(parents=True)
        self.bin.mkdir()
        (self.work / "ports").mkdir()
        self.pids, self.out = self.work / "pids", self.work / "out"
        self.env = {"UPSTREAM_ENTRYPOINT": str(self.work / "server/entrypoint2.sh"), "EUGEN_LOGIN": LOGIN, "EUGEN_DEDICATED_KEY": KEY,
                    "EXPOSEDIP": "203.0.113.10", "EXPOSEDPORT": "10400", "WEB_UI": "false", "WARHOST_PORT_TABLE": str(self.work / "ports"),
                    "WARHOST_RUN_DIR": str(self.run_dir), "WARHOST_WEB_IP": "10.0.1.50",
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

    def start(self, arguments=(), **env):
        with open(self.out, "wb") as out:
            self.process = subprocess.Popen(["sh", str(self.starter), *arguments], env={**self.env, **env}, stdin=subprocess.DEVNULL,
                                            stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.clean_up)
        return self

    def clean_up(self):
        if self.process.poll() is None:
            # This also ends the page and the server.
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        for path in (self.pids, self.bin / "pids"):
            for pid in path.read_text().split() if path.exists() else ():
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def with_page(self, **env):
        """Starts it with the page on, and waits until the page answers."""
        self.port = free_port()
        self.start(WEB_UI="true", WEB_PORT=str(self.port), **env)
        self.until(lambda: "WebUI listening on" in self.log())
        return self

    def ask(self, command, **fields):
        return ask(command, str(self.run_dir / "control.sock"), 60, **fields)

    def children(self):
        """{pid: command line} of what PID 1 has started itself."""
        found = {}
        for path in pathlib.Path("/proc").glob("[0-9]*/stat"):
            try:
                if path.read_text().rpartition(") ")[2].split()[1] == str(self.process.pid):
                    found[int(path.parent.name)] = (path.parent / "cmdline").read_text().replace("\0", " ")
            except OSError:
                pass
        return found

    def page(self):
        return next(pid for pid, command in self.children().items() if "webui/server.py" in command)

    def log(self):
        return self.out.read_text(errors="replace")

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
        self.with_page()
        helper = self.runs()
        self.assertEqual(self.ask("restart")["state"], "stopping")
        self.runs(2)
        self.assertFalse(alive(helper))
        self.assertIsNone(self.process.poll())

    def test_start_and_stop_twenty_times(self):
        self.with_page()
        self.runs()
        handles = len(os.listdir(f"/proc/{self.process.pid}/fd"))
        for turn in range(20):
            self.assertTrue(self.ask("stop", when="now")["ok"])
            self.until(lambda: self.ask("state")["state"] == "stopped")
            self.assertFalse(alive(self.pids.read_text().split()[-1]))
            self.ask("start")
            self.until(lambda: self.ask("state")["state"] == "lobby")
            self.assertEqual(len(self.pids.read_text().split()), turn + 2)
        self.assertLessEqual(len(os.listdir(f"/proc/{self.process.pid}/fd")), handles + 1)
        self.assertEqual(len(self.children()), 2, self.children())

    def test_a_port_that_stays_taken_after_a_restart_keeps_the_page(self):
        self.with_page()
        self.runs()
        (self.work / "ports/tcp").write_text("head\n 0: 00000000:28A0 00000000:0000 0A x\n")
        self.ask("restart")
        self.until(lambda: self.ask("state")["state"] == "failed")
        self.assertIn("Game port 10400 is already in use.", self.ask("state")["problem"])
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(3), 143)

    def test_a_crashed_server_comes_back(self):
        self.with_page()
        os.kill(self.runs(), signal.SIGKILL)
        self.until(lambda: self.ask("state")["state"] == "failed")
        self.assertIn("on signal 9 (SIGKILL). WARHOST starts it again in 5 seconds.", self.ask("state")["problem"])
        self.runs(2)
        self.assertEqual(self.ask("state")["state"], "lobby")

    def test_the_last_line_of_a_server_that_dies_at_once_is_not_lost(self):
        self.script("server/entrypoint2.sh", "#!/bin/sh\necho $$ >> \"$PIDS\"\necho 'Fatal error: Line 2: Invalid key name'\nexit 1\n")
        self.with_page()
        self.until(lambda: self.ask("state")["state"] == "failed")
        self.assertIn("ended by itself with exit code 1. It said: Fatal error: Line 2: Invalid key name. WARHOST starts it again in", self.ask("state")["problem"])

    def test_the_page_is_started_again_when_it_ends_and_the_server_is_not_touched(self):
        self.with_page()
        server, page = self.runs(), self.page()
        os.kill(page, signal.SIGKILL)
        self.until(lambda: self.log().count("WebUI listening on") == 2)
        self.assertNotEqual(self.page(), page)
        self.assertTrue(alive(server))
        self.assertIn("warning: WebUI ended by itself (exit code 137). The game server is not touched. WARHOST tries the page again in 1 s.", self.log())

    def test_a_taken_page_port_is_said_once_and_the_page_starts_when_it_is_free(self):
        with socket.socket() as holder:
            holder.bind(("0.0.0.0", 0))
            holder.listen()
            self.start(WEB_UI="true", WEB_PORT=str(holder.getsockname()[1]))
            self.runs()
            self.until(lambda: "is already in use. The game server does not need it." in self.log())
            self.assertTrue(self.ask("state")["ok"])

    def test_every_byte_of_the_server_reaches_the_log_at_once(self):
        self.script("server/entrypoint2.sh", "#!/bin/sh\necho $$ >> \"$PIDS\"\nprintf 'half a li'\nsleep 1\nprintf 'ne \\377\\000\\n'\n"
                    "echo Connecting to match making server\necho Failed to connect to match making server\nhead -c 300000 /dev/zero | tr '\\0' x\necho to errors >&2\nexec sleep 1000\n")
        self.with_page()
        self.until(lambda: b"half a li" in self.out.read_bytes())
        self.assertNotIn(b"ne \xff", self.out.read_bytes())
        self.until(lambda: b"to errors" in self.out.read_bytes())
        self.assertIn(b"ne \xff\x00\n", self.out.read_bytes())
        self.until(lambda: self.out.read_bytes().count(b"x") >= 300000)
        self.assertEqual(self.ask("state")["matchmaking"], "failing")

    def test_the_socket_takes_nonsense_and_goes_on(self):
        self.with_page()
        self.runs()
        path = str(self.run_dir / "control.sock")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o660)
        before = (self.settings / "variables.ini").read_bytes()
        for line in (b"\n", b"x\n", b"[]\n", b"{}\n", b'{"command": 5}\n', b'{"command": "__init__"}\n', b'{"command": "picture"}\n', b'{"command": "stop"}\n',
                     b'{"command": "stop", "when": "never"}\n', b'{"command": "state", "path": "/etc/passwd"}\n', b'{"command": "save", "lobby": {}}\n',
                     b'{"command": "save", "lobby": [], "revision": ""}\n', b'{"command": "mod", "id": "../5", "mode": "pin", "version": 5}\n',
                     b'{"command": "mod", "id": "5", "mode": "pin", "version": "5\\n6"}\n', b"[" * 100000 + b"\n", b"\xff\xfe\n"):
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(20)
                sock.connect(path)
                sock.sendall(line)
                answer = json.loads(sock.makefile("rb").readline())
            self.assertEqual((answer["ok"], bool(answer["error"])), (False, True), line[:60])
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(20)
            sock.connect(path)
            try:
                sock.sendall(b"x" * 600 * 1024)
                self.assertEqual(sock.recv(10), b"")
            except (BrokenPipeError, ConnectionResetError):
                pass
        silent = [socket.socket(socket.AF_UNIX) for _ in range(20)]
        for sock in silent:
            sock.connect(path)
            sock.close()
        self.until(lambda: self.ask("state") is not None)
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(path)
            sock.sendall(b'{"command": "state"}\n{"command": "state"}\n')
            answers = sock.makefile("rb")
            self.assertEqual([json.loads(answers.readline())["state"] for _ in range(2)], ["lobby", "lobby"])
        self.assertEqual((self.settings / "variables.ini").read_bytes(), before)

    def test_what_the_log_says_about_the_page(self):
        button = "If the Docker button opens another server, set Advanced View WebUI to http://[IP]:[PORT:"
        for env, address, unraid in (({"HOST_OS": "Unraid"}, "http://10.0.1.50:{}/", True), ({}, "http://10.0.1.50:{}/", False),
                                     ({"WARHOST_WEB_IP": "not-an-ip"}, "port {}", False)):
            with self.subTest(env):
                self.with_page(**env)
                self.assertIn(f"WebUI listening on {address.format(self.port)}.\n", self.log())
                self.assertEqual(button in self.log(), unraid)
                self.assertEqual("Unraid" in self.log() or "/mnt/user" in self.log(), unraid)
                self.clean_up()

    def test_what_is_still_an_example_is_named_and_not_repeated(self):
        self.start().runs()
        for field in ("Eugen login", "Eugen dedicated key"):
            self.assertIn(f"warning: {field} still has the example text.", self.log())
        self.assertNotIn(LOGIN, self.log())
        self.assertEqual(self.log().splitlines()[0], "This is WARHOST development build.")

    def test_a_stopped_server_stays_stopped_and_says_where_its_page_is(self):
        self.with_page()
        self.runs()
        self.ask("stop", when="now")
        self.until(lambda: self.ask("state")["state"] == "stopped")
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(), 143)
        self.with_page()
        self.assertIn(f"This server is stopped, as you left it. Press Start on its page: http://10.0.1.50:{self.port}/.", self.log())
        self.assertEqual((self.ask("state")["state"], len(self.pids.read_text().split())), ("stopped", 1))

    def test_a_download_that_is_slow_but_goes_on_is_waited_for(self):
        """v1.22 gave a mod without a known number 300 seconds. Only silence may be cut short."""
        self.lobby("3999999998")
        self.script("bin/wget", '#!/bin/sh\necho \'{"response":{"publishedfiledetails":[{"publishedfileid":"3999999998","time_updated":5}]}}\'\n')
        for what in ("echo .", 'echo x >> "$dir/chunk"'):
            self.script("bin/DepotDownloader", "#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = -dir ] && dir=$2; shift; done\nmkdir -p \"$dir\"\n"
                        f"for i in 1 2 3 4 5 6; do {what}; sleep 0.8; done\necho 'Version = 14' > \"$dir/Config.ini\"\n")
            self.lobby("3999999998")
            (self.settings / "warhost-workshop-versions.txt").unlink(missing_ok=True)
            self.start(WARHOST_STEAM_PATIENCE="2").runs()
            self.assertIn("ModList = 3999999998/14", (self.settings / "variables.ini").read_text())
            self.clean_up()
            (self.settings / "warhost.json").unlink()
            self.pids.unlink()

    def test_a_bad_moment_of_the_disk_and_a_senseless_wait_do_not_end_the_server(self):
        # A regular file that opens and then gives an input/output error on every read.
        for extra in ({"arguments": ["-statusfile=/proc/self/mem"], "WARHOST_STATUS_POLL": "1"}, {"WARHOST_STATUS_POLL": "9" * 10}):
            with self.subTest(extra):
                self.start(**extra)
                self.until(lambda: "Entering in" in self.log())
                time.sleep(2)
                self.assertIsNone(self.process.poll(), self.log())
                self.assertNotIn("Error", self.log())
                self.clean_up()

    def test_the_status_line_comes_again_after_the_heartbeat(self):
        self.start(WARHOST_STATUS_POLL="1", WARHOST_STATUS_HEARTBEAT="3")
        self.until(lambda: self.log().count("status: dedicated server has not reported yet") >= 3)
        history = (self.settings / ".warhost-status.log").read_text()
        self.assertEqual(history.count("\n"), 1, "a line that says nothing new must not wake the disk")
        self.assertRegex(history, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+ status: ")

    def test_links_in_the_folder_are_never_followed(self):
        outside = self.work / "outside"
        outside.write_text("untouched\n")
        outside.chmod(0o644)
        for name in ("login.ini", "warhost.lock", "warhost.json", ".warhost-supervisor.pid", ".warhost-status", ".warhost-status.log"):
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
        self.lobby(OSLO)
        for name in ("wget", "DepotDownloader"):
            self.script(f"bin/{name}", f"#!/bin/sh\nenv > '{self.work}/{name}.env'\nexit 1\n")
        password = "a password of the owner"
        # The same code beside a page that writes down what it is given.
        for name in ("warhost", "entrypoint-unraid.sh"):
            (self.work / name).symlink_to(REPO / name)
        (self.work / "webui").mkdir()
        (self.work / "webui/scenarios.json").write_bytes((REPO / "webui/scenarios.json").read_bytes())
        self.script("webui/server.py", "import os, socket\nopen(os.path.dirname(os.environ['WARHOST_CONTROL']) + '/pipe', 'wb').write(open(int(os.environ['WARHOST_SIGN_IN_FD']), 'rb').read())\n"
                    "door = socket.create_server(('', int(os.environ['WARHOST_WEB_PORT'])))\nwhile True: door.accept()\n")
        self.starter = self.work / "entrypoint-unraid.sh"
        self.with_page(WEB_PASSWORD=password).runs()
        given = pathlib.Path(f"/proc/{self.page()}/environ").read_bytes().split(b"\0")
        handed = (self.run_dir / "pipe").read_bytes()
        self.assertEqual([len(value) for value in sign_in.read(handed)], [16, 32, 32])
        self.assertFalse(any(text.encode() in handed for text in (LOGIN, KEY, password)))
        self.assertIn(f"WARHOST_WEB_PORT={self.port}".encode(), given)
        self.assertTrue([entry for entry in given if entry.startswith(b"WARHOST_SIGN_IN_FD=")])
        hidden = [text.encode() for text in (LOGIN, KEY, password)]
        self.assertEqual([entry for entry in given if any(text in entry for text in hidden)], [])
        server = pathlib.Path(f"/proc/{self.pids.read_text().split()[-1]}/environ").read_bytes()
        self.assertNotIn(password.encode(), server)
        self.assertNotIn(KEY[-5:], self.log())
        for name in ("wget", "DepotDownloader"):
            seen = (self.work / f"{name}.env").read_text()
            self.assertIn("PATH=", seen)
            self.assertFalse(any(text in seen for text in (LOGIN, KEY, password)), f"{name} got a secret")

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


class CollectingTheDead(unittest.TestCase):
    def test_programs_that_end_while_the_main_thread_collects_are_nobody_s_problem(self):
        def busy():
            for _ in range(200):
                self.assertEqual(programs.run(["true"], threading.Event(), 5)[0], 0)
        threads = [threading.Thread(target=busy) for _ in range(4)]
        for thread in threads:
            thread.start()
        while any(thread.is_alive() for thread in threads):
            programs.collect_orphans()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], *sys.argv[1:]])
