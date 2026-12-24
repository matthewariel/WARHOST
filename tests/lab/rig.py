"""Containers, files and time for the test lab. Standard library only.

One holder container owns a network namespace on an internal Docker network, which
has no way out. Every server joins that namespace, so they see each other's ports the
way host networking on Unraid does. Settings folders live in one Docker volume.
Everything carries the labels scope=warhost-lab and warhost-lab.run=<id>.
"""
import contextlib
import datetime
import json
import os
import pathlib
import re
import shlex
import socket
import subprocess
import time

import page
from common import PATIENCE, Failed, Infra, TooLong, expect, wait_for

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
SCOPE = "scope=warhost-lab"
LOGIN = "YOUR_EUGEN_LOGIN_HERE"
KEY = "YOUR_EUGEN_DEDICATED_KEY_HERE"
PUBLIC_IP = "203.0.113.10"
SETTINGS = "/server/settings"
GAME = "warno-server"
# Printed by Eugen's server once it has read its settings and opened the lobby.
LOBBY_OPEN = "Entering in matchmaking state"
START = 60


def docker(*args, stdin=None, timeout=120, check=True):
    """Runs docker and returns its combined output. A failure is the lab's problem, not WARHOST's."""
    try:
        done = subprocess.run(["docker", *map(str, args)], input=stdin, timeout=timeout * PATIENCE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except FileNotFoundError:
        raise Infra("docker is not installed") from None
    except subprocess.TimeoutExpired:
        raise Infra(f"docker {args[0]} did not answer within {timeout * PATIENCE:.0f} s") from None
    text = done.stdout.decode(errors="replace")
    if check and done.returncode:
        raise Infra(f"docker {' '.join(map(str, args[:3]))} failed: {text.strip()[-400:]}")
    return text


def ids(text):
    return text.split()


def moment(text):
    """One of Docker's times as a number. It has more digits than Python reads."""
    return datetime.datetime.fromisoformat(text[:19] + "+00:00").timestamp() + float("0" + text[19:-1])


class Rig:
    def __init__(self, image, upgrade_from, run, out):
        self.image, self.upgrade_from, self.run, self.out = image, upgrade_from, run, pathlib.Path(out)
        self.name = f"warhost-lab-{run}"
        self.labels = ["--label", SCOPE, "--label", f"warhost-lab.run={run}", "--label", f"warhost-lab.pid={os.getpid()}"]
        self.servers, self.numbers, self.notes, self.pictures = [], {}, [], []
        self.check, self.turn, self.removals = "setup", 0, []
        # 10400 to 10409 are for the checks about several servers. Only pages at 11400 to 11409 look out for each other.
        self.next_port = 10409

    # Life of the lab

    def open(self):
        docker("network", "create", "--internal", *self.labels, self.name)
        docker("volume", "create", *self.labels, self.name)
        # 192.0.2.53 answers nobody, so no name outside the lab is ever looked up.
        docker("run", "-d", "--pull", "never", "--name", self.name, *self.labels, "--network", self.name, "--dns", "192.0.2.53",
               "--cpus", "0.5", "--memory", "128m", "--pids-limit", "128", "-v", f"{self.name}:/lab",
               "--entrypoint", "sleep", self.image, "infinity")
        self.ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", self.name).strip()
        way_out = self.python("""
import socket
routes = [line.split() for line in open("/proc/net/route").read().splitlines()[1:]]
out = [line[2] for line in routes if line[1] == "00000000" or line[2] != "00000000"]
try:
    out.append(str(socket.getaddrinfo("api.steampowered.com", 443)))
except OSError:
    pass
print(" ".join(out))
""").strip()
        if way_out or not self.ip:
            raise Infra(f"the lab network is not closed: {way_out or 'no address'}")

    def close(self):
        """Removes this run's containers, volume and network, and nothing else."""
        for removal in self.removals:
            with contextlib.suppress(subprocess.TimeoutExpired):
                removal.wait(60 * PATIENCE)
        mine = ["--filter", f"label={SCOPE}", "--filter", f"label=warhost-lab.run={self.run}"]
        left = ids(docker("ps", "-aq", *mine, check=False))
        if left:
            docker("rm", "-f", *left, check=False)
        for kind in ("volume", "network"):
            for item in ids(docker(kind, "ls", "-q", *mine, check=False)):
                docker(kind, "rm", item, check=False)
        return ids(docker("ps", "-aq", *mine, check=False))

    @staticmethod
    def sweep():
        """Removes what a lab run left behind when it was killed before it could clean up."""
        gone = []
        for kind, listing in (("container", ("ps", "-a")), ("volume", ("volume", "ls")), ("network", ("network", "ls"))):
            lines = docker(*listing, "--filter", f"label={SCOPE}", "--filter", "label=warhost-lab.pid", "--format",
                           '{{.%s}} {{.Label "warhost-lab.pid"}}' % ("Names" if kind == "container" else "Name"))
            for line in lines.splitlines():
                name, pid = line.split()
                if not os.path.exists(f"/proc/{pid}"):
                    docker(kind, "rm", "-f", name, check=False)
                    gone.append(name)
        return gone

    # Files in the volume, reached through the holder as root

    def sh(self, script, stdin=None):
        return docker("exec", "-i", self.name, "sh", "-c", script, stdin=stdin)

    def python(self, code):
        return docker("exec", "-i", self.name, "python3", "-I", "-", stdin=code.encode())

    # Results beside pass and fail

    def number(self, name, value, unit):
        self.numbers[name] = {"value": round(value, 2), "unit": unit}

    def note(self, text):
        self.notes.append(text)

    @contextlib.contextmanager
    def known_broken(self, reason):
        """Around the part that fails today. It turns the check red when that part starts to work."""
        try:
            yield
        except TooLong:
            raise
        except Failed as problem:
            self.known = f"{reason} ({problem})"
            return
        raise Failed(f"this works now, so take known_broken out of the check. It was: {reason}")

    # Servers

    def ports(self):
        self.next_port += 1
        return self.next_port

    def neighbourhood(self, count, **options):
        """Servers on the ports an owner would use, so that their pages find each other without help. Not started yet."""
        # The ones of the check before may still be going, and they would be remembered as switched off.
        for removal in self.removals:
            removal.wait(60 * PATIENCE)
        return [self.server(f"s{number + 1}", game_port=10400 + number, **options) for number in range(count)]

    def server(self, name="a", **options):
        server = Server(self, name, **options)
        self.servers.append(server)
        return server

    def end_check(self, failed):
        """Saves every log of the check that ends, then removes its containers and files."""
        folder = self.out / "logs" / self.check
        for server in self.servers:
            folder.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(Infra, OSError):
                (folder / f"{server.name}.log").write_text(server.old_logs + server.logs())
                if failed:
                    files = self.sh(f"cd /lab/{server.key}/settings 2>/dev/null && ls -la && for f in variables.ini params_for_ai.json"
                                    " warhost.json .warhost-status.log; do echo; echo \"== $f\"; tail -n 200 \"$f\"; done; true")
                    (folder / f"{server.name}-settings.txt").write_text(files)
        # Docker takes seconds to remove a container, so that goes on beside the next check. Names, folders and
        # most ports are never used twice. neighbourhood() and close() wait for it.
        names = [server.container for server in self.servers]
        if names:
            self.removals.append(subprocess.Popen(["docker", "rm", "-f", *names], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        self.servers = []
        self.turn += 1


class Server:
    """One WARHOST container with its own settings folder. A new container can take over the same folder."""

    def __init__(self, rig, name, image=None, stub=False, env=None, folder=None, game_port=None, web_port=None, settings=None, user=None):
        """`settings` are docker's words for another settings folder than the one in the lab's volume. read() and write() do not know that one."""
        self.settings_mount, self.user = settings, ["--user", user] if user else []
        self.rig, self.name, self.stub, self.extra = rig, name, stub, env or {}
        self.image = image or rig.image
        self.key = f"{rig.turn}-{folder or name}"
        self.game_port = game_port or rig.ports()
        self.web_port = web_port or self.game_port + 1000
        self.container = f"{rig.name}-{rig.turn}-{name}"
        self.old_logs, self.page = "", None
        self.steam = Steam(self)
        rig.sh(f"mkdir -p /lab/{self.key}/settings /lab/{self.key}/steam /lab/{self.key}/stub && chmod 777 /lab/{self.key}/steam")

    def start(self):
        env = {"EXPOSEDIP": PUBLIC_IP, "EXPOSEDPORT": self.game_port, "WEB_PORT": self.web_port, "WEB_UI": "true",
               "WRITE_CONFIG": "true", "EUGEN_LOGIN": LOGIN, "EUGEN_DEDICATED_KEY": KEY, **self.extra}
        fakes = HERE / "fakes"
        mounts = ["--mount", self.settings_mount or f"type=volume,src={self.rig.name},dst={SETTINGS},volume-subpath={self.key}/settings,volume-nocopy",
                  "--mount", f"type=volume,src={self.rig.name},dst=/lab-steam,volume-subpath={self.key}/steam,volume-nocopy"]
        for tool in ("wget", "DepotDownloader"):
            mounts += ["-v", f"{fakes / tool}:/usr/local/bin/{tool}:ro"]
        if self.stub:
            mounts += ["--mount", f"type=volume,src={self.rig.name},dst=/lab-stub-state,volume-subpath={self.key}/stub,volume-nocopy",
                       "-v", f"{fakes}:/lab-stub:ro", "-v", f"{fakes / 'entrypoint2.sh'}:/server/entrypoint2.sh:ro"]
        docker("run", "-d", "--pull", "never", "--name", self.container, *self.rig.labels, "--label", f"warhost-lab.server={self.name}",
               "--network", f"container:{self.rig.name}", "--cpus", "1", "--cpu-shares", "256", "--memory", "512m",
               "--memory-swap", "512m", "--pids-limit", "512", "--log-opt", "max-size=20m", *self.user, *mounts,
               *[part for key, value in env.items() for part in ("-e", f"{key}={value}")], self.image)
        self.lobbies = 0
        client = page.Page if self.image == self.rig.image else page.OldPage
        self.page = client(f"http://{self.rig.ip}:{self.web_port}", self.web_port, self.page.cookie if self.page else "")
        return self

    def replace(self, image=None):
        """What an Unraid update does: a new container on the same settings folder."""
        self.stop()
        self.old_logs += self.logs() + "\n===== new container =====\n"
        docker("rm", "-f", self.container)
        self.image = image or self.image
        return self.start()

    def again(self):
        """What the Unraid Restart button does."""
        docker("restart", "-t", "10", self.container)
        return self

    def start_again(self):
        """What the Unraid Start button does with a stopped container."""
        docker("start", self.container)
        return self

    def stop(self, seconds=10):
        """docker stop with Unraid's time limit. Returns the exit code and how long the container lived on.

        The time comes from Docker's record of the exit. The command itself may return seconds later
        on a busy machine, and that is Docker clearing up."""
        begin = time.time()
        docker("stop", "-t", seconds, self.container)
        state = self.state()
        return state["ExitCode"], max(0.0, moment(state["FinishedAt"]) - begin)

    def stopped_cleanly(self):
        """Stops the server and fails unless it ended by itself in time."""
        code, seconds = self.stop()
        expect(code != 137 and seconds < 10, f"{self.name} had to be killed: exit code {code} after {seconds:.1f} s")
        return seconds

    def state(self):
        return json.loads(docker("inspect", "-f", "{{json .State}}", self.container))

    def logs(self):
        return docker("logs", self.container, check=False)

    # Waiting

    def still_up(self):
        state = self.state()
        if state["Running"]:
            return True
        raise Failed(f"the container ended with exit code {state['ExitCode']}. Its last lines: {self.last_words()}")

    def last_words(self):
        return " / ".join(line for line in self.logs().strip().splitlines()[-3:])[-500:]

    def ready(self, seconds=START):
        """Waits until the game server has opened one more lobby than last time and the page answers."""
        self.lobby(seconds)
        if str(self.extra.get("WEB_UI", "true")) == "true":
            wait_for(lambda: self.page.answers() or not self.still_up(), seconds, "an answer from the page")
        return self

    def lobby(self, seconds=START):
        def opened():
            count = self.logs().count(LOBBY_OPEN)
            return count if count > self.lobbies else not self.still_up()
        self.lobbies = wait_for(opened, seconds, "the game server opening its lobby")
        return self

    def ended(self, seconds=START):
        """Waits for a container that should refuse to run. Returns its exit code."""
        wait_for(lambda: not self.state()["Running"], seconds, "the container ending")
        return self.state()["ExitCode"]

    # Looking inside

    def exec(self, *command, stdin=None, user="0:0"):
        """Runs a command in the container. A container that has ended is WARHOST's failure, not the lab's."""
        try:
            return docker("exec", "-i", "-u", user, self.container, *command, stdin=stdin)
        except Infra:
            self.still_up()
            raise

    def python(self, code, user="0:0"):
        return self.exec("python3", "-I", "-", stdin=code.encode(), user=user)

    def given(self, pid):
        """The command line and the variables a process was started with. The kernel shows those of the page to nobody without extra rights."""
        return docker("exec", "--privileged", self.container, "sh", "-c", f"tr '\\0' '\\n' < /proc/{pid}/cmdline; tr '\\0' '\\n' < /proc/{pid}/environ")

    def processes(self):
        return json.loads(self.python((HERE / "inside.py").read_text()))

    def game(self):
        """The game process. More than one is a failure, none gives None."""
        found = [item for item in self.processes() if item["name"] == GAME and item["state"] != "Z"]
        expect(len(found) < 2, f"{len(found)} game processes are running at once")
        return found[0] if found else None

    def page_process(self):
        """The process that answers the network. The kernel notes the user that accepted a connection."""
        with socket.create_connection((self.rig.ip, self.web_port), 10) as caller:
            caller.sendall(b"GET / HTTP/1.1\r\n")
            mine = f"{caller.getsockname()[1]:04X}"

            def accepted():
                for line in self.rig.sh("cat /proc/net/tcp /proc/net/tcp6").splitlines():
                    parts = line.split()
                    # The inode is 0 until the page has taken the connection.
                    if len(parts) > 9 and parts[2].endswith(":" + mine) and parts[9] != "0":
                        return parts
                return None
            uid = int(wait_for(accepted, 10, "the page taking a connection")[7])
        found = [item for item in self.processes() if item["uid"] == uid and item["name"] != GAME and (uid or item["pid"] != 1)]
        expect(found, f"no process of this container runs as user {uid}, which answers the page's port")
        return found[0]

    def cpu_seconds(self):
        return int(re.search(r"usage_usec (\d+)", self.exec("cat", "/sys/fs/cgroup/cpu.stat"))[1]) / 1e6

    def memory_mib(self):
        return int(self.exec("cat", "/sys/fs/cgroup/memory.current")) / 2**20

    def loaded(self):
        """What Eugen's server says it read from variables.ini in its latest start."""
        latest = self.logs().rsplit("Overriding Server Properties", 1)[-1]
        return dict(re.findall(r'^Variable (\w+) set to "(.*)"\r?$', latest, re.M))

    # The settings folder

    def path(self, name):
        return shlex.quote(f"/lab/{self.key}/settings/{name}")

    def read(self, name="variables.ini"):
        if self.rig.sh(f"test -f {self.path(name)} && echo yes || true").strip() != "yes":
            return None
        return self.rig.sh(f"cat {self.path(name)}")

    def write(self, name, text):
        self.rig.sh(f"cat > {self.path(name)}", stdin=text.encode())

    def files(self):
        return self.rig.sh(f"ls -A /lab/{self.key}/settings").split("\n")[:-1]

    def mode(self, name):
        return self.rig.sh(f"stat -c '%a %u' {self.path(name)}").split()

    def settings(self):
        """variables.ini as a dictionary."""
        return dict(line.split(" = ", 1) for line in (self.read() or "").splitlines() if " = " in line)

    def status(self):
        """The status file the game server keeps, or {} before its first write."""
        return dict(line.split("=", 1) for line in self.status_text().splitlines() if "=" in line)

    def status_text(self):
        """Since 1.30 the status file is in the container, so that the owner's disks can sleep."""
        if self.image != self.rig.image:
            return self.read(".warhost-status") or ""
        return self.exec("sh", "-c", "cat /run/warhost/status 2>/dev/null; true")

    # PID 1's control socket

    def ask(self, command, **fields):
        """One question to PID 1, asked as the page's user and in the page's way."""
        text = self.exec("python3", "-I", "-", "--json", json.dumps({"command": command, **fields}), user="warhost-web",
                         stdin=(REPO / "tests/control_client.py").read_bytes())
        try:
            return json.loads(text)
        except ValueError:
            raise Failed(f"{command} got no answer: {text.strip()[-300:]}") from None

    def told(self, command, **fields):
        """ask() for something that has to work."""
        answer = self.ask(command, **fields)
        expect(answer["ok"], f"{command} was refused: {answer.get('error')}")
        return answer

    def becomes(self, state, seconds=START):
        """Waits for a state in the page's words, and returns the whole answer."""
        def there():
            try:
                answer = self.ask("state")
            except Infra:
                # A container that has just started has no socket yet.
                self.still_up()
                return None
            return answer if answer["state"] == state else not self.still_up()
        return wait_for(there, seconds, f"the state {state}", every=0.5)

    def save(self, **changes):
        """Saves these fields of the lobby over the socket."""
        now = self.told("state")
        return self.told("save", lobby={**now["saved"], **changes}, revision=now["revision"])

    def play(self, players, state=0, frozen=False):
        """Tells the stub game server what to report."""
        text = json.dumps({"players": players, "GameState": state, "frozen": frozen})
        self.rig.sh(f"cat > /lab/{self.key}/stub/next && mv /lab/{self.key}/stub/next /lab/{self.key}/stub/state.json", stdin=text.encode())


class Steam:
    """The fake Steam of one server: what the fakes/ scripts answer inside it.

    If WARHOST asks Steam in another way than wget and DepotDownloader, teach it here.
    """

    def __init__(self, server):
        self.server = server

    def _do(self, script, stdin=None):
        return self.server.rig.sh(f"cd /lab/{self.server.key}/steam && {script}", stdin=stdin)

    def publish(self, mod, version, updated):
        """The author's current Version, and when Steam says it was updated."""
        details = {"publishedfileid": str(mod), "result": 1, "consumer_app_id": 1611600, "title": f"Fixture {mod}",
                   "description": 'Patch notes "time_updated":5', "time_created": 1790955484, "time_updated": updated, "visibility": 0}
        config = (f"[Properties]\nName = Fixture\nID = {mod} ; Mod Steam ID, do not modify\nVersion = {version} ; Value to increment\n"
                  "DeckFormatVersion = 0 ; At least 1 for Gameplay mods\nModGenVersion = 201602 ; ModGen revision, do not modify\n")
        self._do(f"cat > {mod}.json", json.dumps(details, separators=(",", ":")).encode())
        self._do(f"cat > {mod}.ini", config.encode())

    def away(self, on=True):
        self._do("touch away" if on else "rm -f away")

    def hang(self, on=True):
        self._do("touch hang" if on else "rm -f hang")

    def refuse(self, mod, on=True):
        self._do(f"touch refuse-{mod}" if on else f"rm -f refuse-{mod}")

    def calls(self):
        return self._do("cat calls 2>/dev/null; true").splitlines()

    def forget_calls(self):
        self._do("rm -f calls")
