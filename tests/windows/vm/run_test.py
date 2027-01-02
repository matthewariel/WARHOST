#!/usr/bin/env python3
"""Tests the Windows test itself, without a VM: python3 -B tests/windows/vm/run_test.py. scripts/check_repo.sh starts it.

run.py takes half an hour in a real Windows, so its own mistakes have to show here. It runs unchanged against a made-up PC: a small ssh and scp on
PATH hand everything to the class PC below, which answers from a made-up state, and the ports are real ones on an address of this machine
that nobody else uses. Each test breaks one thing in that PC and wants to see the run fail for that reason, and the VM switched off.

What the PC says is a guess where nobody has seen the real thing. So this shows what run.py does with an answer, and not that Windows gives
it. PowerShell is not run here at all.
"""
import base64
import contextlib
import copy
import fcntl
import http.server
import io
import json
import os
import pathlib
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "lab"), str(HERE.parents[2])]
import ports  # noqa: E402
import run  # noqa: E402
import windows  # noqa: E402
from warhost.lobby import RULES  # noqa: E402

# Hands its own name and words to the test, and prints what comes back. It is ssh and scp.
SSH = """#!/usr/bin/python3 -SE
import socket, sys
talk = socket.socket(socket.AF_UNIX)
talk.connect(%r)
talk.sendall("\\0".join([sys.argv[0].rsplit("/", 1)[1], *sys.argv[1:]]).encode() + b"\\n\\0end")
said = b""
while part := talk.recv(65536):
    said += part
code, _, said = said.partition(b"\\n")
sys.stdout.buffer.write(said)
sys.exit(int(code))
"""
IMAGE = "ghcr.io/example/warhost:test"
REAL_WAIT = run.wait_for
REAL_BAD_PORTS = run.Run.bad_ports


class PC:
    """The made-up PC: its power, its Docker, WARHOST's page, and a Terminal that talks like windows/install.ps1.

    `faults` are words for what goes wrong. `did` is everything that was done to it, in order."""

    def __init__(self, folder, *faults, ready=False):
        self.faults, self.did, self.folder = set(faults), [], folder
        self.on, self.boot, self.copied = False, 1000, {}
        self.dead, self.dead_later, self.read = set(), set(), 0
        self.hook = lambda what: None
        self.clean()
        if ready:  # as after the parts install, closed and servers
            self.installed = self.rule = True
            self.env = {"EUGEN_LOGIN": run.LOGIN, "EUGEN_DEDICATED_KEY": run.KEY}
            self.boxes = {"warhost": self.stamp(), "warhost-echo": self.stamp()}
            self.servers = {port: {"saved": {"serverName": f"Server {port}", "map": "", "scoreLimit": 2000}, "nickname": "", "auto_start": True, "on": True} for port in ports.GAMES}
        self.host = f"127.{random.randint(1, 250)}.{random.randint(0, 250)}.{random.randint(2, 250)}"
        self.open_doors()

    def clean(self):
        """Windows as it is in the saved state."""
        self.installed = self.rule = self.mark = self.asking = False
        self.screen, self.env, self.boxes, self.servers, self.volume = "", {}, {}, {}, True

    clock = 0

    def stamp(self):
        """A start time no container had before."""
        PC.clock += 1
        return f"2027-01-02T00:00:{PC.clock:09}Z"

    # The doors: ssh, the page, the games and the stand-in

    def open_doors(self):
        self.doors = [socket.socket(socket.AF_UNIX)]
        self.doors[0].bind(f"{self.folder}/pc")
        self.doors[0].listen(50)
        self.serve(self.ssh_door, self.doors[0])
        for port in (*ports.ECHO, *ports.GAMES):
            tcp, udp = socket.create_server((self.host, port), backlog=50), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.bind((self.host, port))
            self.doors += [tcp, udp]
            self.serve(self.tcp_door, tcp, port)
            self.serve(self.udp_door, udp, port)
        pc = self

        class Web(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.answer({})

            def do_POST(self):
                self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def answer(self, body):
                status, data = pc.web(self.path, body) if pc.runs("warhost") else (503, {})
                text = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)
        self.site = http.server.ThreadingHTTPServer((self.host, ports.PAGE), Web)
        threading.Thread(target=self.site.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        for door in self.doors:
            with contextlib.suppress(OSError):
                door.shutdown(socket.SHUT_RDWR)
            door.close()
        self.site.shutdown()
        self.site.server_close()

    def serve(self, door, *given):
        def work():
            with contextlib.suppress(OSError):
                while True:
                    door(*given)
        threading.Thread(target=work, daemon=True).start()

    def runs(self, box):
        return self.on and box in self.boxes

    def works(self, kind, port):
        game = port in ports.GAMES
        if not self.runs("warhost" if game else "warhost-echo") or game and not self.servers.get(port, {}).get("on"):
            return False
        return f"{kind} {port}" not in self.dead

    def tcp_door(self, door, port):
        talk, _ = door.accept()
        with talk:
            if self.works("tcp", port):
                talk.settimeout(1)
                with contextlib.suppress(OSError):
                    talk.sendall(talk.recv(2000)) if port in ports.ECHO else talk.recv(1)

    def udp_door(self, door, port):
        said, who = door.recvfrom(2000)
        if not who:
            raise OSError("closed")
        if self.works("udp", port):
            if port in ports.ECHO:
                door.sendto(said, who)
            else:
                self.read += 1

    def web(self, path, body):
        """WARHOST's page, as far as run.py uses it."""
        if path == "/api/hello":
            return 200, {"warhost": "1"}
        if path == "/api/servers":
            return 200, {"servers": [{"port": port, "state": "lobby" if one["on"] else "stopped"} for port, one in self.servers.items()]}
        _, _, _, port, command = path.split("/")
        port = int(port)
        if command == "create":
            self.servers.setdefault(port, {"saved": {"serverName": "", "map": "", "scoreLimit": 2000}, "nickname": "", "auto_start": False, "on": False})
        one = self.servers[port]
        if command == "save":
            wrong = [name for name, (_, _, offered) in RULES.items() if body["lobby"].get(name, offered[0]) not in offered]
            if wrong:
                return 422, {"ok": False, "error": f"{wrong[0]} cannot be {body['lobby'][wrong[0]]}."}
            one["saved"] = body["lobby"]
        if command == "about":
            one.update(body)
        if command == "start":
            self.did.append("server start")
            one["on"] = True
        return 200, {**{name: one[name] for name in ("saved", "nickname", "auto_start")}, "revision": 1}

    # What ssh and scp bring

    def ssh_door(self, door):
        talk, _ = door.accept()
        with talk:
            said = b""
            while not said.endswith(b"\n\0end"):
                part = talk.recv(65536)
                if not part:
                    return
                said += part
            program, *words = said[:-5].decode().split("\0")
            words = [word for number, word in enumerate(words) if word not in ("-q", "-o") and (not number or words[number - 1] != "-o")]
            try:
                code, out = self.scp(*words) if program == "scp" else self.switch(words[1]) if words[0] == "the-switch" else self.shell(words[1])
            except Exception as problem:  # a hole in this made-up PC has to show in the test, and not as a silence
                code, out = 99, f"the made-up PC broke: {problem!r}"
            # Windows' programs answer in several encodings, and some with NUL between the letters.
            odd = b"" if words[0] == "the-switch" or not out else b"W\0S\0L\0 \xff\xfe\r\n"
            with contextlib.suppress(OSError):
                talk.sendall(f"{code}\n".encode() + odd + out.encode())

    def switch(self, word):
        if word != "status":
            self.did.append(f"switch {word}")
            self.hook(word)
        if word == "status":
            return 0, f"The VM is {'running' if self.on else 'shut off'}. Saved states:\n  clean  2027-01-01\n"
        if word == "start":
            self.power_up()
        elif word == "stop" and "will not stop" in self.faults:
            return 77, "it is still on after three minutes"
        elif word in ("stop", "off"):
            self.on = False
        elif word == "back clean":
            self.clean()
        return 0, "done"

    def power_up(self):
        """Windows starts, and Docker with everything in it that was on."""
        self.on, self.mark, self.boot = True, False, self.boot + 100
        self.restart_boxes()
        if "power" in self.faults and "switch off" in self.did:
            self.servers[run.THIRD_PORT]["saved"]["serverName"] = "the name before"

    def restart_boxes(self):
        self.boxes = {name: self.stamp() for name in self.boxes}
        self.dead |= self.dead_later

    def scp(self, here, there):
        if ":" in there:
            self.copied[there.split("/")[-1]] = pathlib.Path(here).read_text()
        else:
            pathlib.Path(there).write_bytes(b"picture")
        return 0, ""

    def shell(self, command):
        """Recognizes a script by the command in it that matters."""
        if not self.on:
            return 255, "no route to host"
        script = base64.b64decode(command.split()[-1]).decode("utf-16-le").removeprefix(windows.START)
        self.hook(script)
        if "LastBootUpTime" in script:
            return 0, json.dumps({"boot": self.boot, "desktop": "PC\\me", "me": "pc\\me"})
        if "RegisterTaskDefinition" in script:
            return self.desk(self.copied["desk.ps1"])
        if "ConsentPrompt" in script:
            return 0, ""
        if "WARHOST-restart" in script:
            return 0, json.dumps({"mark": self.mark})
        if script == run.UNTOUCHED:
            return 0, json.dumps({"folder": bool(self.env), "docker": self.installed})
        if script == run.INSTALLED:
            return 0, json.dumps({"rules": [*run.RULES, *(["0|Docker Desktop Backend|*"] if "blocked" in self.faults else [])], "autostart": True})
        if "-Direction Outbound" in script:
            self.did.append("rule")
            self.rule = "-Action Block" in script and "Get-NetFirewallRule -Name warhost_test_closed" in script
            return 0, json.dumps({"dns": "192.168.0.1"})
        if "shutdown.exe" in script:
            self.did.append("windows restarts")
            if "windows stays" not in self.faults:
                self.power_up()
            return 255, "connection closed"
        if "EXPOSEDIP" in script:
            self.env.update(re.findall(r"'(EXPOSEDIP|WARHOST_IMAGE)=([^']+)'", script))
            self.boxes["warhost"] = self.stamp()
            return 0, ""
        if script == run.COPIED:
            return 0, json.dumps({f"{port}/settings/variables.ini": f"ServerName = {one['saved']['serverName']}" for port, one in self.servers.items()} if self.desktop else {})
        if script == run.FORGET_COPY:
            self.desktop = False
            return 0, ""
        if script == run.MEMORY:
            return 0, json.dumps({"linux_mb": 1})
        found = re.search(r"docker (?!rm)(\S.*?)(?: 2>&1\")?$", script, re.M)
        return self.docker(found[1]) if found else (0, "")

    def docker(self, words):
        self.did.append(f"docker {words}")
        verb, *rest = words.split()
        if verb == "restart" and "nothing restarts" not in self.faults:
            self.restart_boxes()
        if verb == "create":
            self.boxes["warhost-echo"] = self.stamp()
        if verb == "stop":
            self.boxes.pop(rest[0], None)
        if verb == "inspect":
            return 0, json.dumps({"State": {"StartedAt": self.boxes[rest[-1]]}, "Config": {"Image": IMAGE, "Env": [f"{name}={value}" for name, value in self.env.items()]}})
        if verb == "logs":
            return 0, "The page is at http://127.0.0.1:11400/"
        if verb == "ps":
            return 0, "\n".join(self.boxes)
        if verb == "volume":
            return 0, "warhost_settings" if self.volume else ""
        if words.endswith("/proc/net/snmp"):
            return 0, f"Udp: InDatagrams NoPorts InErrors\nUdp: {self.read} 0 0"
        if "ports.py out" in words:
            tcp, udp = not self.rule or "tcp open" in self.faults, not self.rule or "udp open" in self.faults
            return 0, json.dumps({"control": {"tcp": "no control" not in self.faults, "udp": True}, "out": {"tcp 1.1.1.1": tcp, "udp 1.1.1.1": udp}})
        return 0, "done"

    # What happens at its desktop

    desktop = False

    def desk(self, script):
        """Runs what windows.py has sent to the desktop: one step in Terminal, or the restart of Docker."""
        if "docker desktop restart" in script:
            self.did.append("docker desktop restart")
            self.restart_boxes()
            return 0, "done"
        call = script.splitlines()[-1]
        given = {name: value.replace("''", "'") for name, value in re.findall(r"-(\w+) '((?:[^']|'')*)'", call)}
        do = re.search(r"-Do (\w+)", call)[1]
        if do == "open":
            self.screen, self.asking = "PSC:\\Users\\me>", None
        elif do == "paste":
            self.screen += run.squeeze(given["Shown"])
            self.enter(given["Text"])
        elif do == "keys":
            self.enter(given["Text"].removesuffix("{ENTER}"))
        done = not given["Until"] or bool(re.search(given["Until"], self.screen))
        return 0, json.dumps({"done": done, "screen": self.screen, "closed": ["Docker Desktop"] if do == "welcome" else []})

    def say(self, *texts, asking=None):
        """Terminal shows this, and then either waits for an answer or for the next command."""
        self.asking = asking
        self.screen += run.squeeze("".join(texts)) + (":" if asking else "PSC:\\Users\\me>")

    def enter(self, text):
        """The person has pressed Enter. This goes on like windows/install.ps1."""
        asking, self.asking = self.asking, None
        if asking == "go":
            if text == "n":
                return self.say(run.STOPPED)
            if self.env:
                return self.bring_up()
            return self.say(run.ASK_LOGIN, asking="login")
        if asking in ("login", "key"):
            question = run.ASK_LOGIN if asking == "login" else run.ASK_KEY
            if re.search(r'[\s"]', text):
                return self.say(run.FAULT, question, asking=asking)
            self.env["EUGEN_LOGIN" if asking == "login" else "EUGEN_DEDICATED_KEY"] = text.replace("$1", "") if "key eaten" in self.faults else text
            if asking == "login":
                return self.say(run.ASK_KEY, asking="key")
            self.installed = self.mark = True
            return self.say(self.line, run.ASK_RESTART, asking="restart")
        if asking == "restart":
            if text == "y":
                self.did.append("windows restarts")
                self.power_up()
            return self.say()
        if "install.ps1" in text:
            self.line = text
            if self.mark and "no second question" not in self.faults:
                return self.say(run.ASK_RESTART, asking="restart")
            return self.say(run.PLAN, run.GO_ON, asking="go")
        self.did.append(f"typed {text}")
        if text.startswith("docker cp warhost:"):
            self.desktop = copy.deepcopy(self.servers)
        if text.startswith("docker cp") and text.endswith(" warhost:/server/settings") and "copy loses" not in self.faults:
            self.servers = copy.deepcopy(self.desktop)
        if text in ("docker compose down", "docker compose down --volumes", "docker stop warhost"):
            self.boxes.pop("warhost")
        if text.endswith("--volumes"):
            self.volume, self.servers = "volume stays" in self.faults, {port: {**one, "nickname": "new"} for port, one in self.servers.items()}
        if text == "docker start warhost":
            self.boxes["warhost"] = self.stamp()
        self.say("done")

    def bring_up(self):
        """Docker starts the container, and the servers with Auto start."""
        first, self.volume = not self.env.get("EXPOSEDIP"), True
        self.boxes["warhost"] = self.stamp()
        if "down loses" in self.faults:
            self.servers[ports.GAMES[3]]["nickname"] = "gone"
        self.say(run.FIRST_END if first else run.LATER_END)


class WindowsTest(unittest.TestCase):
    def setUp(self):
        """A folder with the pretend ssh, short waits, and the signals as they were afterwards."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        for name in ("ssh", "scp"):
            (self.folder / name).write_text(SSH % f"{self.folder}/pc")
            (self.folder / name).chmod(0o755)
        # Where all goes well nobody waits, so the limit may be long for a busy machine. A test that wants to see it pass makes it short.
        self.limit = 10

        def wait(probe, seconds, what):
            return REAL_WAIT(probe, min(seconds, self.limit), what)
        fast = {run: {"LATER": 0.05, "MINUTE": 0.03, "ROOT": self.folder, "wait_for": wait}, windows: {"PAUSE": 0.02, "wait_for": wait},
                ports: {"PATIENCE": 0.2, "HANG_UP": 0.02, "UDP_LIMIT": 0.2, "APART": 0},
                run.Run: {"bad_ports": lambda a_run, seconds: REAL_BAD_PORTS(a_run, min(seconds, self.limit))}}
        for where, values in fast.items():
            for name, value in values.items():
                self.addCleanup(setattr, where, name, getattr(where, name))
                setattr(where, name, value)
        (self.folder / "docs").mkdir()
        (self.folder / "docs/INSTALL-WINDOWS.md").write_text((HERE.parents[2] / "docs/INSTALL-WINDOWS.md").read_text())
        path = os.environ["PATH"]
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        os.environ["PATH"] = f"{self.folder}:{path}"
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, number, signal.getsignal(number))

    def pc(self, *faults, **more):
        pc = PC(self.folder, *faults, **more)
        self.addCleanup(pc.close)
        return pc

    def go(self, pc, *more):
        """One run against this PC. Gives back its code, and keeps its report and its text. The report of the run before goes away."""
        shutil.rmtree(self.folder / "build", ignore_errors=True)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as problems:
            code = run.main(["--pc", pc.host, "--ssh", "the-pc", "--switch", "the-switch", "--branch", "try-me", "--image", IMAGE, *more])
        self.problems = problems.getvalue()
        reports = list(self.folder.glob("build/lab/*/report.json"))
        self.report = json.loads(reports[0].read_text()) if reports else {}
        self.text = (reports[0].parent / "report.txt").read_text() if reports else ""
        self.where = reports[0].parent if reports else None
        self.states = {check["name"]: check["status"] for check in self.report.get("checks", ())}
        return code

    def fails(self, pc, part, words, *more):
        """The run has to fail in this part, for this reason, and the VM has to be off afterwards."""
        self.assertEqual(self.go(pc, *more), 1, self.text)
        message = next(check["message"] for check in self.report["checks"] if check["name"] == part)
        self.assertEqual(self.states[part], "fail")
        self.assertRegex(message, words)
        self.assertFalse(pc.on, "the VM is still on")

    def test_everything_from_a_clean_windows(self):
        pc = self.pc()
        self.assertEqual(self.go(pc, "--hours", "0.00002"), 0, self.text)
        self.assertEqual(self.states, dict.fromkeys(run.PARTS, "pass"))
        did = pc.did
        self.assertEqual(did[:2], ["switch back clean", "switch start"])
        self.assertEqual(did[-1], "switch stop")
        out = next(number for number, what in enumerate(did) if "ports.py out" in what)
        self.assertLess(did.index("rule"), out)
        self.assertLess(out, did.index("server start"), "a server was started before the way out was tried")
        self.assertEqual([line["kind"] for line in self.report["restarts"]], ["container", "docker", "windows", "power"])
        self.assertEqual(pc.env, {"EUGEN_LOGIN": run.LOGIN, "EUGEN_DEDICATED_KEY": run.KEY, "EXPOSEDIP": run.NOBODY, "WARHOST_IMAGE": IMAGE})
        self.assertIn("typed docker compose down", did)
        # Deleting the settings comes once, and only when the copy and the gentle way are through.
        typed = [what for what in did if what.startswith("typed docker")]
        self.assertEqual([what.split()[2] for what in typed], ["cp", "compose", "compose", "stop", "cp", "start"])
        self.assertEqual([what for what in typed if "--volumes" in what], [typed[2]])
        self.assertIn("/try-me/windows/install.ps1", pc.line)
        self.assertIn("neither Yes nor No was clicked", self.text)
        self.assertIn("containers cannot reach the internet", self.text)
        self.assertGreater(len(list(self.where.glob("*.png"))), 15)
        self.assertTrue((self.where / "long.jsonl").read_text())

    def test_the_way_out_is_open(self):
        for fault, words in (("tcp open", "reach the internet: tcp"), ("udp open", "reach the internet: udp"), ("no control", "does not work over tcp")):
            with self.subTest(fault):
                pc = self.pc(fault, ready=True)
                self.fails(pc, "closed", words, "--only", "servers,restarts,guide")
                self.assertNotIn("server start", pc.did)
                self.assertIn("docker stop warhost", pc.did)
                self.assertEqual([self.states[part] for part in ("servers", "restarts", "guide")], ["skipped"] * 3)
                pc.close()
                (self.folder / "pc").unlink()

    def test_what_install_finds(self):
        for fault, words in (("key eaten", "the key in the container"), ("blocked", "no firewall rule blocks"), ("no second question", "did not ask for it again")):
            with self.subTest(fault):
                pc = self.pc(fault)
                self.fails(pc, "install", words)
                self.assertEqual(self.states["closed"], "skipped")
                pc.close()
                (self.folder / "pc").unlink()

    def test_a_setting_is_lost_when_the_plug_is_pulled(self):
        self.fails(self.pc("power", ready=True), "restarts", r"4\. power: settings were lost on \[10402\]", "--only", "restarts")

    def test_a_port_stays_silent_after_a_restart(self):
        pc = self.pc(ready=True)
        pc.dead_later, self.limit = {"udp 12403"}, 0.1
        self.fails(pc, "restarts", "not back within.*udp 12403.*silent", "--only", "restarts", "--restarts", "1")

    def test_a_port_dies_a_moment_later(self):
        pc = self.pc(ready=True)

        def then_dead(a_run, seconds):
            bad = REAL_BAD_PORTS(a_run, seconds)
            pc.dead.add("tcp 12401")
            return bad
        run.Run.bad_ports = then_dead
        self.fails(pc, "restarts", "^1. container: dead .* later: .*tcp 12401", "--only", "restarts", "--restarts", "1")

    def test_udp_does_not_reach_a_game(self):
        pc = self.pc(ready=True)
        pc.dead = {"udp 10404"}
        self.fails(pc, "restarts", "UDP does not reach the games", "--only", "restarts", "--restarts", "1")

    def test_a_restart_that_did_not_happen(self):
        self.fails(self.pc("nothing restarts", ready=True), "restarts", "did not restart at all: warhost, warhost-echo", "--only", "restarts", "--restarts", "1")
        self.assertIn("0 of 1 restarts passed", self.text)

    def test_windows_did_not_restart(self):
        self.limit = 0.3
        self.fails(self.pc("windows stays", ready=True), "restarts", "3. windows: Windows with a signed-in user: not within", "--only", "restarts")

    def test_the_guide_loses_settings(self):
        for fault, words in (("down loses", r"other settings: \[10403\]"), ("copy loses", r"other settings: \[10400, 10401"), ("volume stays", "has left them there")):
            with self.subTest(fault):
                pc = self.pc(fault, ready=True)
                self.fails(pc, "guide", words, "--only", "guide")
                pc.close()
                (self.folder / "pc").unlink()

    def test_the_vm_goes_off(self):
        """A Windows that does not shut down loses its power, a Ctrl+C changes nothing about that, and --keep-on does."""
        pc = self.pc("will not stop", "nothing restarts", ready=True)
        self.fails(pc, "restarts", "did not restart", "--only", "restarts", "--restarts", "1")
        self.assertEqual(pc.did[-2:], ["switch stop", "switch off"])
        pc.faults.clear()
        for number in (signal.SIGINT, signal.SIGTERM):
            pc.hook = lambda what, number=number: os.kill(os.getpid(), number) if what.startswith("docker restart") else None
            self.assertEqual(self.go(pc, "--only", "restarts"), 2)
            self.assertFalse(pc.on)
            self.assertIn(f"stopped: {number.name}", self.text)
        pc.hook = lambda what: None
        self.assertEqual(self.go(pc, "--only", "closed", "--keep-on"), 0, self.text)
        self.assertTrue(pc.on)

    def test_the_report_says_that_the_way_out_is_open(self):
        self.assertEqual(self.go(self.pc(), "--only", "install"), 0, self.text)
        self.assertIn("containers can still reach the internet", self.text)

    def test_it_leaves_alone_what_others_use(self):
        pc = self.pc()
        pc.on = True
        self.assertEqual(self.go(pc), 2)
        self.assertIn("the VM is on", self.problems)
        with open(self.folder / "lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.go(pc, "--only", "closed", "--lock", str(self.folder / "lock")), 2)
            self.assertIn("is locked", self.problems)
        self.assertEqual((pc.did, pc.on), ([], True))

    def test_the_words_of_the_install_script(self):
        script = (HERE.parents[2] / "windows/install.ps1").read_text()
        for words in (run.GO_ON, run.STOPPED, run.ASK_LOGIN, run.ASK_KEY, run.FAULT, run.ASK_RESTART, run.PLAN, run.FIRST_END, run.LATER_END, "SOFTWARE\\WARHOST-restart"):
            self.assertIn(words, script)
        for rule in run.RULES:
            for part in rule.split("|")[1:]:
                self.assertIn(f"'{part}'", script)

    def test_the_commands_of_the_guide(self):
        text = (HERE.parents[2] / "docs/INSTALL-WINDOWS.md").read_text()
        found = run.guide_commands(text)
        self.assertEqual(found["remove"][-1], "docker compose down")
        self.assertEqual(found["delete"], ["docker compose down --volumes"])
        self.assertEqual(found["put back"][-1], "docker start warhost")
        self.assertTrue(found["line"].endswith("/main/windows/install.ps1 | iex"))
        for other in (text.replace("docker compose down\n", "docker compose down --volumes\n"), text.replace("## Remove it", "## Uninstall")):
            self.assertRaises(run.Failed, run.guide_commands, other)

    def test_the_rule_closes_everything_but_home_and_the_image(self):
        import ipaddress
        nets = [tuple(ipaddress.ip_address(end) for end in net.split("-")) for net in run.CLOSED_NETS if "-" in net]
        def is_closed(text):
            return any(first <= ipaddress.ip_address(text) <= last for first, last in nets)
        for text in ("1.1.1.1", "8.8.8.8", "9.255.255.255", "11.0.0.0", "140.82.111.255", "140.82.128.0", "155.133.248.1", "162.254.192.1", "172.15.0.1", "172.32.0.0", "185.199.107.255",
                     "185.199.112.0", "192.167.1.1", "192.169.0.0", "203.0.113.10"):
            self.assertTrue(is_closed(text), text)
        for text in ("10.0.0.1", "172.16.0.1", "172.31.255.255", "192.168.1.1", "127.0.0.1", "140.82.114.34", "185.199.108.154"):
            self.assertFalse(is_closed(text), text)
        # The install script removes every rule whose name begins with WARHOST-, and Windows does not look at capitals there.
        for name in re.findall(r'-Name "?(\S+)', run.CLOSE):
            self.assertFalse(name.lower().startswith("warhost-"), name)

    def test_the_stand_in_answers(self):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        ports.PATIENCE = 1
        echo = subprocess.Popen([sys.executable, HERE / "ports.py", "echo", str(port), "1"])
        self.addCleanup(echo.wait)
        self.addCleanup(echo.kill)
        self.assertTrue(REAL_WAIT(lambda: ports.tcp("127.0.0.1", port) == "ok" and ports.udp("127.0.0.1", port) == "ok", 10, "the stand-in"))


if __name__ == "__main__":
    unittest.main()
