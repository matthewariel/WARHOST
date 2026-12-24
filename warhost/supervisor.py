"""PID 1 of the container: starts the game server, watches it, and starts it again after Save and restart.

    starting --> running --> stopping --> stopped --> starting       Save and restart
        |           |                        |
        '-----------'--> failed              '--> the container ends     docker stop

Each state is one method that returns the next state. `failed` is a start that was refused or a server
that ended by itself. Today the container ends there and in `stopped` after docker stop. A server that
waits to be started again would stay in one of the two.
"""
import os
import signal
import time

from warhost import advice, folder, form as unraid, game, mods, page, ports, programs, settings, status
from warhost.log import Refused, complain, say
from warhost.signals import Signals, Stopped

STARTING, RUNNING, STOPPING, STOPPED, FAILED = "starting", "running", "stopping", "stopped", "failed"
AFTER_DOCKER_STOP = 143
# How long the game server gets after SIGTERM, and then after SIGKILL.
GRACE = 2.5
RESTARTING = "Restarting the dedicated server to load variables.ini."


def given_environment():
    """The container's variables as they came in. Python has changed LC_CTYPE in its own copy, and Eugen's server must not see that."""
    with open("/proc/self/environ", "rb") as file:
        entries = [os.fsdecode(entry).partition("=") for entry in file.read().split(b"\0") if entry]
    return {name: value for name, sign, value in entries if sign}


def seconds(text, default):
    """A test seam that makes no sense must not stop the server."""
    return int(text) if unraid.is_number(text) and int(text) >= 1 else default


class Supervisor:
    def __init__(self, form, arguments, environment, signals, home):
        self.form, self.arguments, self.signals = form, arguments, signals
        self.launcher, self.catalog = f"{home}/webui/launch.sh", f"{home}/webui/scenarios.json"
        self.environment = environment
        # What only this code reads stays here. The old lobby fields would reach nobody who wants them.
        self.for_game = {name: value for name, value in environment.items() if name not in (*unraid.OLD_LOBBY_FIELDS, "WARHOST_WEBUI_KEEP")}
        if "SETTINGS_DIR" in environment:
            self.for_game["SETTINGS_DIR"] = form.settings
        self.look_every = seconds(environment.get("WARHOST_STATUS_POLL", ""), 15)
        self.heartbeat = seconds(environment.get("WARHOST_STATUS_HEARTBEAT", ""), 300)
        self.pid_file = f"{form.settings}/.warhost-supervisor.pid"
        self.lock = self.server = self.reporter = self.exit_code = None
        self.state, self.again = STARTING, False

    def run(self):
        """Goes from state to state until the container has to end. Returns its exit code."""
        states = {STARTING: self.starting, RUNNING: self.running, STOPPING: self.stopping, STOPPED: self.stopped, FAILED: self.failed}
        try:
            while self.exit_code is None:
                try:
                    self.state = states[self.state]()
                except Stopped:
                    self.state, self.exit_code = STOPPED, AFTER_DOCKER_STOP
                except Refused as problem:
                    complain(str(problem))
                    self.state, self.exit_code = FAILED, 1
                except OSError as problem:
                    complain(f"The container stops because of an unexpected error: {problem}. Check the settings folder, then start it again.")
                    self.state, self.exit_code = FAILED, 1
        finally:
            if self.lock is not None:
                folder.remove_file(self.pid_file)
        return self.exit_code

    def starting(self):
        self.signals.restart = False
        form, pause = self.form, self.signals.pause
        if not form.write_config:
            settings.need_own_files(form)
        if self.lock is None:
            self.lock = folder.lock(form)
        folder.sweep(form.settings)
        if ports.taken(form.port, form.port_table):
            raise Refused(self.port_in_use())
        if form.write_config:
            settings.write(form, mods.Lookup(form, self.environment, pause, self.catalog), pause, self.environment.get("WARHOST_STAGING_HOLD"))
        else:
            settings.leave_alone(form)
        advice.next_container(form, page.port_of(form)[0])
        if page.start(form, self.launcher, self.environment, pause, self.again):
            # v1.22 passed it on to the game server as well.
            self.for_game["SETTINGS_DIR"] = form.settings
        self.again = True
        self.write_pid()
        pause(0)
        if self.signals.restart:
            say(RESTARTING)
            return STARTING
        watched, extra = status.arrange(form, self.arguments)
        self.reporter = status.Reporter(form, watched, self.heartbeat) if watched else None
        # v1.22 left this file behind when it was killed.
        folder.remove_file(f"{form.settings}/.warhost-upstream.pid")
        self.server = game.start(form, [*self.arguments, *extra], self.for_game, self.lock)
        return RUNNING

    def running(self):
        """Sleeps until a signal comes or the status file is due, and leaves when the server has to end or has ended."""
        # The first look waits a moment, so that the server's own first lines come before it.
        due = time.monotonic() + 0.1
        while True:
            if self.signals.stop or self.signals.restart:
                return STOPPING
            if self.server.poll() is not None:
                return FAILED
            programs.collect_orphans()
            now = time.monotonic()
            if self.reporter and now >= due:
                self.reporter.look(now)
                due = now + self.look_every
            self.signals.sleep(due - now if self.reporter else 3600)

    def stopping(self):
        begin = time.monotonic()
        while self.server.poll() is None:
            spent = time.monotonic() - begin
            if spent > 2 * GRACE:
                raise Refused("The dedicated server did not exit after Save and restart. Restart the container in Unraid.")
            programs.signal_group(self.server, signal.SIGTERM if spent < GRACE else signal.SIGKILL)
            self.signals.sleep(0.25)
        # Whatever the server has started must not hold the port or the folder.
        programs.signal_group(self.server, signal.SIGKILL)
        programs.ours.discard(self.server.pid)
        return STOPPED

    def stopped(self):
        if self.signals.stop:
            self.exit_code = AFTER_DOCKER_STOP
            return STOPPED
        end = time.monotonic() + 5
        while ports.taken(self.form.port, self.form.port_table):
            if time.monotonic() > end:
                raise Refused(f"Game port {self.form.port} was still in use after Save and restart, so the dedicated server did not start again. "
                              "Restart the container in Unraid.")
            self.signals.pause(0.1)
        say(RESTARTING)
        return STARTING

    def failed(self):
        """The game server ended without being told to."""
        say(f"The dedicated server ended by itself {game.last_words(self.server)}, so this container stops too.")
        self.exit_code = programs.exit_status(self.server)
        return FAILED

    def port_in_use(self):
        port, following = self.form.port, self.form.next_port
        if following:
            advice = (f"Set this container's Game Port to {following}, forward {following} as TCP and UDP, and set Settings Folder to "
                      f"/mnt/user/appdata/warno/{following}/settings. Give it a different Server Name in the WebUI.")
        else:
            advice = "Pick a free Game Port, forward it as TCP and UDP, and give this container its own settings folder and a Server Name in the WebUI."
        return f"Game port {port} is already in use. {advice} Players join by Server Name."

    def write_pid(self):
        """The page's helper sends its restart signal to the process named here."""
        path = self.pid_file
        if os.path.islink(path):
            folder.remove_file(path)
        if os.path.islink(path) or os.path.isdir(path):
            say(f"warning: {path} is in the way, so Save and restart cannot work. Remove that path and start the container again.")
            return
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
            with os.fdopen(handle, "w") as file:
                file.write(f"{os.getpid()}\n")
        except OSError:
            say("warning: could not record the server process, so Save and restart cannot work. Check that the settings folder is writable.")


def main(starter, arguments):
    # First of all, so that no signal is lost on PID 1 while a start takes its time.
    signals = Signals()
    os.umask(0o022)
    environment = given_environment()
    try:
        form = unraid.read(environment)
    except Refused as problem:
        complain(str(problem))
        return 1
    return Supervisor(form, arguments, environment, signals, os.path.dirname(os.path.abspath(starter))).run()
