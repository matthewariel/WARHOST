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
        # A server that was there before 1.30. The class Several has the others.
        self.lobby()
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

    def test_the_public_address_is_looked_up_when_the_field_is_empty(self):
        self.script("bin/wget", "#!/bin/sh\necho 203.0.113.77\n")
        self.script("server/entrypoint2.sh", STAYS.replace("echo Entering", 'echo "It got $EXPOSEDIP" > "$PIDS.address"\necho Entering'))
        self.start(EXPOSEDIP="")
        self.runs()
        self.assertEqual((self.work / "pids.address").read_text(), "It got 203.0.113.77\n")
        self.assertIn("Public WAN IP is empty, so WARHOST has looked up the public address", self.log())
        self.assertNotIn("203.0.113.77", self.log(), "people post their logs")

    def test_without_a_page_and_an_address_the_container_ends_with_a_sentence(self):
        self.start(EXPOSEDIP="")
        self.assertEqual(self.ends(), 1)
        self.assertIn("could not look up the public IP address of your internet connection", self.log())
        self.assertFalse(self.pids.exists())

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
        self.assertIn("Game port 10400 is already in use by another container or program.", self.ask("state")["problem"])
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
        for line in (b"\n", b"x\n", b"[]\n", b"{}\n", b'{"command": 5}\n', b'{"command": "__init__"}\n', b'{"command": "picture"}\n', b'{"command": "stop", "when": "now"}\n',
                     *(b'{"server": 10400, "command": ' + rest + b"}\n" for rest in (
                         b'"stop"', b'"stop", "when": "never"', b'"state", "path": "/etc/passwd"', b'"save", "lobby": {}',
                         b'"save", "lobby": [], "revision": ""', b'"mod", "id": "../5", "mode": "pin", "version": 5',
                         b'"mod", "id": "5", "mode": "pin", "version": "5\\n6"', b'"about"', b'"servers"')),
                     b'{"command": "state", "server": "../10400"}\n', b"[" * 100000 + b"\n", b"\xff\xfe\n"):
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
            sock.sendall(b'{"command": "state", "server": 10400}\n' * 2)
            answers = sock.makefile("rb")
            self.assertEqual([json.loads(answers.readline())["state"] for _ in range(2)], ["lobby", "lobby"])
        self.assertEqual((self.settings / "variables.ini").read_bytes(), before)

    def test_what_the_log_says_about_the_page(self):
        button = "If the Docker button opens the page of another container, set Advanced View WebUI to http://[IP]:[PORT:"
        for env, address, unraid in (({"HOST_OS": "Unraid"}, "http://10.0.1.50:{}/", True), ({}, "http://10.0.1.50:{}/", False),
                                     ({"WARHOST_WEB_IP": "not-an-ip"}, "port {}", False)):
            with self.subTest(env):
                self.with_page(**env)
                self.assertIn(f"WebUI listening on {address.format(self.port)}.\n", self.log())
                self.assertEqual(button in self.log(), unraid)
                self.assertNotRegex(self.log(), "Unraid|/mnt/user|Next container")
                self.clean_up()

    def test_what_is_still_an_example_is_named_and_not_repeated(self):
        self.start().runs()
        for field in ("Eugen login", "Eugen dedicated key"):
            self.assertIn(f"warning: {field} still has the example text.", self.log())
        self.assertNotIn(LOGIN, self.log())
        self.assertEqual(self.log().splitlines()[0], "This is WARHOST development build.")

    def test_a_server_without_auto_start_stays_off_and_says_where_its_page_is(self):
        self.with_page()
        self.runs()
        self.ask("about", auto_start=False)
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(), 143)
        self.with_page()
        self.assertIn(f"Auto start is off, so it stays off until you press Start on its page: http://10.0.1.50:{self.port}/.", self.log())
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
            (self.settings / "warhost.json").unlink(missing_ok=True)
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


class Several(StartCode):
    """One container with a folder for each server. The mount is `settings` as before, and every server says who it is."""

    # None of the tests about the only server.
    for _name in [name for name in vars(StartCode) if name.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        super().setUp()
        (self.settings / "variables.ini").unlink()
        self.script("server/warno-server", "#!/bin/sh\n")
        self.script("server/entrypoint2.sh", "#!/bin/sh\necho \"$EXPOSEDPORT $$\" >> \"$PIDS\"\ncd settings || exit 9\n"
                    "echo \"runs in $(pwd -P) from $PWD with $(readlink -f ../warno-server) and $*\"\n"
                    "grep -h ServerName variables.ini\necho Entering in matchmaking state\nexec sleep 1000\n")

    def put(self, port, name="", folder="{}/settings", **remembered):
        place = self.settings / folder.format(port)
        place.mkdir(parents=True)
        (place / "variables.ini").write_text(lobby(name=name or f"Server {port}"))
        if remembered:
            (place / "warhost.json").write_text(json.dumps(remembered))
        return place

    def game(self, port):
        """The process of the latest start of this server, or None when it never started."""
        lines = [line.split() for line in self.pids.read_text().splitlines()] if self.pids.exists() else []
        return next((int(pid) for given, pid in reversed(lines) if given == str(port)), None)

    def clean_up(self):
        if self.pids.exists():
            self.pids.write_text("".join(f"{line.split()[-1]}\n" for line in self.pids.read_text().splitlines()))
        super().clean_up()

    def states(self):
        return {tile["port"]: tile["state"] for tile in self.ask("servers")["servers"]}

    def lines_of(self, port):
        return [line.partition("] ")[2] for line in self.log().splitlines() if line.startswith(f"[{port}] ")]

    def end(self, code=143):
        self.process.send_signal(signal.SIGTERM)
        self.assertEqual(self.ends(), code, self.log())

    def test_a_new_install_shows_an_example_that_never_starts_by_itself(self):
        for turn in range(3):
            self.with_page()
            answer = self.ask("servers")
            self.assertEqual({tile["port"]: tile["state"] for tile in answer["servers"]}, {10400: "stopped", 10401: "empty", 10402: "empty", 10403: "empty", 10404: "empty"})
            self.assertEqual([(tile["example"], tile["auto_start"], tile["lobby"].get("serverName")) for tile in answer["servers"][:2]],
                             [(True, False, "WARHOST - Default Server Name"), (False, False, None)])
            self.assertEqual((answer["layout"], answer["folder"], answer["left_out"], answer["strays"], answer["page"]), ("many", "", [], [], self.port))
            self.assertEqual(sorted(str(path.relative_to(self.settings)) for path in self.settings.rglob("*") if path.is_file()),
                             ["10400/settings/params_for_ai.json", "10400/settings/variables.ini", "10400/settings/warhost.json", "10400/settings/warhost.lock", "warhost-servers.txt"])
            self.assertIn("[10400] This is the example server, so it stays off until you press Start on its page", self.log())
            self.end()
            self.assertFalse(self.pids.exists(), "a game server was started")
        self.with_page()
        self.assertEqual(self.ask("start")["state"], "starting")
        self.until(lambda: self.states()[10400] == "lobby")
        self.assertFalse(self.ask("state")["example"])

    def test_a_slot_is_set_up_on_request_and_only_then(self):
        self.with_page()
        for command, fields in (("start", {}), ("stop", {"when": "now"}), ("restart", {}), ("about", {"nickname": "x"}), ("check_mods", {}),
                                ("save", {"lobby": {}, "revision": ""}), ("mod", {"id": "5", "mode": "follow"})):
            self.assertEqual(self.ask(command, server=10402, **fields)["error_code"], "not_set_up", command)
            self.assertEqual(self.ask(command, server=10405, **fields)["error_code"], "unknown_server", command)
        empty = self.ask("state", server=10402)
        self.assertEqual((empty["state"], empty["problem"], empty["saved"], empty["mods"], empty["ports"]["game"]), ("empty", "", None, [], 10402))
        self.assertEqual(set(empty), set(self.ask("state")), "the page gets the same fields for every slot")
        self.assertFalse((self.settings / "10402").exists())
        made = self.ask("create", server=10402)
        self.assertEqual((made["state"], made["example"], made["auto_start"], made["ports"]["game"]), ("stopped", True, False, 10402))
        self.ask("save", server=10402, lobby={"serverName": "Mine"}, revision=made["revision"])
        again = self.ask("create", server=10402)
        self.assertEqual((again["saved"]["serverName"], again["example"]), ("Mine", False), "a second tap must not write over it")
        self.assertIn("ServerName = Mine", (self.settings / "10402/settings/variables.ini").read_text())
        self.assertNotIn("Mine", (self.settings / "10400/settings/variables.ini").read_text())
        self.assertFalse(self.pids.exists())
        self.assertEqual(self.states(), {10400: "stopped", 10401: "empty", 10402: "stopped", 10403: "empty", 10404: "empty"})

    def test_a_slot_whose_port_is_taken_cannot_be_set_up(self):
        (self.work / "ports/udp").write_text("head\n 0: 00000000:28A1 00000000:0000 07 x\n")
        self.with_page()
        state = self.ask("state", server=10401)
        self.assertEqual((state["state"], state["problem_code"]), ("empty", "port"))
        self.assertIn("Game port 10401 is already in use by another container or program.", state["problem"])
        self.assertEqual(self.ask("create", server=10401)["error_code"], "port")
        self.assertFalse((self.settings / "10401").exists())

    def test_a_folder_that_came_later_is_not_written_over(self):
        self.with_page()
        self.put(10403, "Restored")
        state = self.ask("create", server=10403)
        self.assertEqual((state["state"], state["saved"]["serverName"], state["example"], state["auto_start"]), ("stopped", "Restored", False, False))

    def test_five_servers_run_side_by_side_and_each_has_everything_of_its_own(self):
        ports = range(10400, 10405)
        for port in ports:
            self.put(port, folder="{}" if port == 10403 else "{}/settings", auto_start=True)
        (self.settings / "10401/settings/admins.ini").write_text("x")
        (self.settings / "10401/settings/variables.ini.bak").write_text("x")
        self.with_page(SETTINGS_DIR="/server/settings")
        self.until(lambda: set(self.states().values()) == {"lobby"})
        for port in ports:
            place, own = self.run_dir / str(port), self.settings / (str(port) if port == 10403 else f"{port}/settings")
            lines = self.lines_of(port)
            self.assertIn(f"runs in {place}/settings from {place}/settings with {self.work}/server/warno-server and -statusfile={place}/status", lines)
            self.assertIn(f"ServerName = Server {port}", lines)
            self.assertIn(f"Kept variables.ini for Server {port} on port {port}.", " ".join(lines))
            self.assertEqual({path.name: os.readlink(path) for path in (place / "settings").iterdir()},
                             {name: f"{own}/{name}" for name in ("variables.ini", "login.ini", "params_for_ai.json", "banned_clients.ini", *(["admins.ini"] if port == 10401 else []))})
            given = pathlib.Path(f"/proc/{self.game(port)}/environ").read_bytes().split(b"\0")
            for name, value in (("EXPOSEDPORT", port), ("PWD", f"{place}/settings"), ("SETTINGS_DIR", own)):
                self.assertIn(f"{name}={value}".encode(), given)
        self.assertEqual([line for line in self.log().splitlines() if not line.startswith("[") and "WebUI" not in line and "This is WARHOST" not in line
                          and "still has the example text" not in line], [])
        others = [self.game(port) for port in ports if port not in (10401, 10402)]
        os.kill(self.game(10401), signal.SIGKILL)
        self.ask("stop", server=10402, when="now")
        self.until(lambda: self.states() == {10400: "lobby", 10401: "failed", 10402: "stopped", 10403: "lobby", 10404: "lobby"})
        self.assertIn("on signal 9 (SIGKILL). WARHOST starts it again in 5 seconds.", self.ask("state", server=10401)["problem"])
        self.assertTrue(all(alive(pid) for pid in others))
        begin = time.monotonic()
        self.end()
        self.assertLess(time.monotonic() - begin, 4)
        self.assertFalse(any(alive(pid) for pid in others))

    def test_a_server_that_ignores_the_stop_does_not_hold_up_the_others(self):
        for port in (10400, 10401, 10402):
            self.put(port, auto_start=True)
        self.script("server/entrypoint2.sh", "#!/bin/sh\ntrap '' TERM\necho \"$EXPOSEDPORT $$\" >> \"$PIDS\"\necho Entering in matchmaking state\nwhile :; do sleep 0.1; done\n")
        self.with_page()
        self.until(lambda: list(self.states().values())[:3] == ["lobby"] * 3)
        begin = time.monotonic()
        self.end()
        self.assertLess(time.monotonic() - begin, 6, "docker stop gives 10 seconds for all of them together")

    def test_half_lines_of_two_servers_never_run_into_each_other(self):
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        self.script("server/entrypoint2.sh", "#!/bin/sh\necho \"$EXPOSEDPORT $$\" >> \"$PIDS\"\nfor i in 1 2 3 4 5 6 7 8 9; do printf \"$EXPOSEDPORT-\"; sleep 0.05; printf 'line\\n'; done\n"
                    "head -c 200000 /dev/zero | tr '\\0' x\necho\nprintf 'last words'\nexit 3\n")
        self.with_page()
        self.until(lambda: all("last words" in self.lines_of(port) for port in (10400, 10401)))
        for port in (10400, 10401):
            lines = self.lines_of(port)
            self.assertGreaterEqual(lines.count(f"{port}-line"), 9)
            self.assertGreaterEqual("".join(lines).count("x"), 200000)

    def test_an_own_status_file_counts_for_the_first_server_only(self):
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        self.with_page(arguments=["-statusfile", "own", "-more=1"])
        self.until(lambda: list(self.states().values())[:2] == ["lobby"] * 2)
        self.assertTrue(next(line for line in self.lines_of(10400) if line.startswith("runs in")).endswith(" and -statusfile own -more=1"))
        self.assertTrue(next(line for line in self.lines_of(10401) if line.startswith("runs in")).endswith(f" and -more=1 -statusfile={self.run_dir}/10401/status"))
        self.assertIn("The container's arguments go to every server", self.log())
        (self.run_dir / "10400/settings/own").write_text(f"GameState=0\nNbPlayersAndIA=3\nTimestamp={int(time.time())}\n")
        self.until(lambda: self.ask("state")["players"] == 3)

    def test_files_from_a_visit_to_v1_22_are_no_server(self):
        self.put(10400, auto_start=True)
        (self.settings / "warhost-servers.txt").write_text("")
        (self.settings / "variables.ini").write_text(lobby(name="WARHOST - Default Server Name"))
        self.with_page()
        self.until(lambda: self.states()[10400] == "lobby")
        self.assertEqual(self.ask("state")["saved"]["serverName"], "Server 10400")
        self.assertIn("note: There are settings of a server right in the Settings Folder", self.log())

    def test_what_an_owner_should_know_about_his_folder(self):
        self.put(10400)
        self.put(10401)
        (self.settings / "10401/variables.ini").write_text(lobby())
        self.put(0, folder="warno-pve")
        self.with_page()
        answer = self.ask("servers")
        self.assertEqual({tile["port"]: (tile["state"], tile["problem_code"]) for tile in answer["servers"]},
                         {10400: ("stopped", ""), 10401: ("closed", "double"), 10402: ("empty", ""), 10403: ("empty", ""), 10404: ("empty", "")})
        self.assertEqual(answer["strays"], [{"folder": "warno-pve", "why": "name"}])
        self.assertIn("Two folders say that they are the server on game port 10401: 10401/settings and 10401.", self.ask("state", server=10401)["problem"])
        self.assertEqual(self.ask("create", server=10401)["error_code"], "not_set_up")
        self.assertIn("There is a server in warno-pve that is not used", self.log())

    def test_the_form_s_files_are_the_owner_s_to_bring(self):
        self.with_page(WRITE_CONFIG="false")
        self.assertEqual({(tile["state"], tile["problem_code"]) for tile in self.ask("servers")["servers"]}, {("empty", "settings")})
        self.assertEqual([path.name for path in self.settings.iterdir()], ["warhost-servers.txt"])
        self.end()
        self.start(WRITE_CONFIG="false")
        self.assertEqual(self.ends(), 1)
        self.assertIn(f"Put login.ini, variables.ini and params_for_ai.json into {self.settings}/10400/settings, then restart the container.", self.log())

    def test_without_a_page_the_first_one_and_those_with_auto_start_run(self):
        self.put(10400)
        self.put(10401)
        self.put(10402, auto_start=True)
        self.start()
        self.until(lambda: self.game(10400) and self.game(10402))
        self.until(lambda: "[10401] Auto start is off, so this server was not started." in self.log())
        self.assertIsNone(self.game(10401))
        os.kill(self.game(10400), signal.SIGKILL)
        self.until(lambda: "[10400] The dedicated server ended by itself on signal 9 (SIGKILL)" in self.log())
        time.sleep(0.5)
        self.assertIsNone(self.process.poll(), "one server still runs")
        os.kill(self.game(10402), signal.SIGTERM)
        self.assertEqual(self.ends(), 137)

    def test_without_a_page_the_example_is_not_started_either(self):
        self.start()
        self.until(lambda: "This is a new server with example settings, so it was not started." in self.log())
        time.sleep(0.5)
        self.assertEqual((self.process.poll(), self.game(10400)), (None, None))
        self.end()
        file = self.settings / "10400/settings/variables.ini"
        seed = file.read_text()
        # What a power cut can leave, and what a later WARHOST may have as its example.
        for other in ("", seed + "ScoreLimit = 1\n"):
            file.write_text(other)
            self.start()
            self.until(lambda: "This is a new server with example settings, so it was not started." in self.log())
            time.sleep(0.5)
            self.assertIsNone(self.game(10400))
            self.end()
        file.write_text(seed.replace("Default Server Name", "Mine"))
        self.start()
        self.until(lambda: self.game(10400))

    def test_a_container_that_can_write_nowhere_says_so(self):
        self.run_dir.write_text("")
        self.put(10400)
        for web_ui in ("true", "false"):
            self.start(WEB_UI=web_ui)
            self.assertEqual(self.ends(), 1)
            self.assertIn("WARHOST cannot write to /run/warhost in the container. Remove --user from Extra Parameters", self.log())

    def test_a_folder_nobody_can_write_to_leaves_the_page_and_the_other_servers(self):
        if os.geteuid() == 0:
            self.skipTest("root may write anywhere")
        self.put(10400, auto_start=True)
        place = self.put(10401, auto_start=True)
        place.chmod(0o500)
        self.addCleanup(place.chmod, 0o700)
        self.with_page()
        self.until(lambda: self.states()[10400] == "lobby")
        state = self.ask("state", server=10401)
        self.assertEqual((state["state"], state["problem_code"]), ("closed", "folder"))
        self.assertNotIn("start the container again", state["problem"])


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
