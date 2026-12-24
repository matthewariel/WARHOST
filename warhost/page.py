"""The WebUI as a child of PID 1: its port, the lines about it, and starting it again when it ends.

webui/server.py says what it takes from its environment. It never gets the login, the key or the password.
"""
import os
import pwd
import signal
import socket
import sys

from warhost import ports, programs
from warhost.form import LAST_PORT, is_number
from warhost.log import say

DEFAULT_PORT = 11400
USER = "warhost-web"
# Seconds before the next try, one after the other. The last one stays.
PAUSES = (1, 2, 5, 10, 20, 30)
# A page that has lived this long has proven itself.
STEADY = 60
# Only these go on to the page. The WARHOST_ ones are for tests.
PASSED_ON = ("PATH", "TZ", "LANG", "LC_ALL", "WARHOST_PAGE_PORTS")


def port_of(form):
    """The port the page listens on, and a warning in its place when there is none."""
    if not form.web_port:
        if form.port + 1000 > LAST_PORT:
            return None, "warning: WebUI did not start. Game port plus 1000 is not a port."
        return form.port + 1000, ""
    if not is_number(form.web_port):
        return None, "warning: WebUI did not start. WebUI Port is not a whole number."
    port = int(form.web_port)
    if not 1 <= port <= LAST_PORT:
        return None, f"warning: WebUI did not start. WebUI Port must be from 1 to {LAST_PORT}."
    if port == form.port:
        return None, "warning: WebUI did not start. WebUI Port is the same as Game Port."
    return port, ""


def warn_about_default(form, port):
    """Two servers on one host cannot share the default, and the Docker button would open the other one."""
    if port != DEFAULT_PORT or form.port == 10400:
        return
    better = form.port + 1000
    button = f" In Advanced View, set WebUI to http://[IP]:[PORT:{better}]/ so the Docker button opens this page." if form.unraid else ""
    say(f"warning: WebUI Port is still {port} while Game Port is {form.port}. Set WebUI Port to {better}.{button}")


def user():
    """The account the page runs under, or None outside the image."""
    try:
        return pwd.getpwnam(USER) if os.geteuid() == 0 else None
    except KeyError:
        return None


def address(environment):
    """This host's address in the home network, or "". WARHOST_WEB_IP is a test seam, not a form field."""
    if "WARHOST_WEB_IP" in environment:
        given = environment["WARHOST_WEB_IP"].strip()
        return given if given.replace(".", "").isdigit() else ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # Nothing is sent. The system only picks the way it would take.
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
    except OSError:
        return ""


class Page:
    def __init__(self, form, port, clock, environment, program, control, version, sign_in=None, folder=None):
        """`sign_in` is what warhost/sign_in.py makes of the password, or None for a page that is open to everybody."""
        self.form, self.port, self.clock, self.program, self.sign_in = form, port, clock, program, sign_in
        self.environment = {name: environment[name] for name in PASSED_ON if name in environment}
        self.environment.update(WARHOST_WEB_PORT=str(port), WARHOST_VERSION=version, WARHOST_CONTROL=control, PYTHONUNBUFFERED="1")
        if folder:
            self.environment["WARHOST_PAGE_FOLDER"] = folder
        self.where = address(environment)
        self.process, self.tries, self.next_try, self.up, self.port_taken = None, 0, clock.steady(), False, False

    def url(self):
        return f"http://{self.where}:{self.port}/" if self.where else f"port {self.port}"

    def tick(self):
        now = self.clock.steady()
        if self.process is None:
            if now >= self.next_try:
                self._start(now)
        elif self.process.poll() is not None:
            self._ended(now)
        elif not self.up and ports.answers(self.port):
            self.up = True
            self._say_where()

    def wait(self):
        """Seconds until tick() has something to do."""
        if self.process is None:
            return max(0, self.next_try - self.clock.steady())
        if self.up:
            return 3600
        # It takes a moment to come up. After that, looking for it may cost less.
        return 0.05 if self.clock.steady() - self.started < 15 else 5

    def _start(self, now):
        if not ports.free_for_page(self.port):
            if not self.port_taken:
                say(f"warning: WebUI port {self.port} is already in use. The game server does not need it. The page starts once the port is free.")
            self.port_taken, self.next_try = True, now + PAUSES[-1]
            return
        self.port_taken = False
        self.started, self.up = now, False
        environment, ends = dict(self.environment), ()
        try:
            if self.sign_in is not None:
                ends = os.pipe()
                os.write(ends[1], self.sign_in)
                os.close(ends[1])
                environment["WARHOST_SIGN_IN_FD"] = str(ends[0])
            self.process = programs.start([sys.executable, "-I", "-B", "-X", "utf8", self.program], env=environment, cwd="/", pass_fds=ends[:1])
        except OSError as problem:
            self._again(now, f"warning: WebUI did not start: {problem.strerror}.")
        finally:
            if ends:
                os.close(ends[0])

    def _ended(self, now):
        # Its own children go with it.
        programs.signal_group(self.process, signal.SIGKILL)
        programs.finished(self.process)
        status, self.process = programs.exit_status(self.process), None
        if self.up and now - self.started >= STEADY:
            self.tries = 0
        what = "ended by itself" if self.up else "did not start"
        self._again(now, f"warning: WebUI {what} (exit code {status}).")

    def _again(self, now, line):
        pause = PAUSES[min(self.tries, len(PAUSES) - 1)]
        self.tries += 1
        self.next_try = now + pause
        # After a while the pauses are the longest ones, and one line more for each would fill the log.
        if self.tries < len(PAUSES):
            say(f"{line} The game server is not touched. WARHOST tries the page again in {pause} s.")
        elif self.tries == len(PAUSES):
            say(f"{line} WARHOST goes on trying every {PAUSES[-1]} s.")

    def _say_where(self):
        say(f"WebUI listening on {self.url()}.")
        if self.port != DEFAULT_PORT and self.form.unraid:
            say(f"If the Docker button opens another server, set Advanced View WebUI to http://[IP]:[PORT:{self.port}]/.")

    def end(self):
        if self.process is not None and self.process.poll() is None:
            programs.signal_group(self.process, signal.SIGTERM)
