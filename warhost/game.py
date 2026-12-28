"""Eugen's game server as a child that can be started and stopped any number of times.

His entrypoint2.sh owns the arguments for listening, address and matchmaking. It goes into settings/ and starts ../warno-server
there, and the server reads its files from where it stands. So with several servers each one runs in a folder of its own:

    /run/warhost/<port>/warno-server    a link to the program, and so for everything beside it
    /run/warhost/<port>/settings/       links to the files in the owner's folder
"""
import contextlib
import os
import shutil
import signal
import subprocess
import time

from warhost import output, programs
from warhost.log import Refused

# How long the server gets after SIGTERM before SIGKILL.
GRACE = 2.5
# In the owner's folder, and nothing the game server knows.
OURS = ("warhost", ".warhost")
COPIES = (".bak", ".broken")
# The game server makes this one itself when it is not there. Through the link it lands in the owner's folder all the same.
MADE_BY_THE_SERVER = ("banned_clients.ini",)


def link_files(place, settings, server_root):
    """Makes the folder a server runs in, new for every start, because the owner may have added a file."""
    shutil.rmtree(f"{place}/settings", ignore_errors=True)
    os.makedirs(f"{place}/settings", mode=0o755)
    for name in os.listdir(server_root):
        if name != "settings" and not os.path.lexists(f"{place}/{name}"):
            os.symlink(f"{server_root}/{name}", f"{place}/{name}")
    for name in {*os.listdir(settings), *MADE_BY_THE_SERVER}:
        if not name.startswith(OURS) and not name.endswith(COPIES):
            os.symlink(f"{settings}/{name}", f"{place}/settings/{name}")


@contextlib.contextmanager
def ignored(*numbers):
    """A child inherits what is ignored while it is started. v1.22 started the server like this, and it stays so."""
    before = [signal.signal(number, signal.SIG_IGN) for number in numbers]
    try:
        yield
    finally:
        for number, handler in zip(numbers, before):
            signal.signal(number, handler)


class Game:
    def __init__(self, form, environment, lock, notice, place=None):
        """`notice(run, kind, text)` is called from another thread for the lines of warhost/output.py. `run` counts the starts.

        `place` is the folder it runs in. None is for the only server, which runs where Eugen's image has it."""
        self.form, self.environment, self.lock, self.notice, self.place = form, environment, lock, notice, place
        self.process, self.readers, self.runs, self.fatal = None, [], 0, ""

    def start(self, arguments, address):
        """Starts it in a session of its own, so a signal to its group reaches all it started. It holds the folder's lock too.
        `address` is where players find it."""
        form = self.form
        where = self.place or form.server_root
        given = {**self.environment, "EXPOSEDIP": address, "OLDPWD": os.getcwd(), "PWD": where}
        if self.place:
            try:
                link_files(self.place, form.settings, form.server_root)
            except OSError as problem:
                raise Refused(f"Could not prepare {self.place} in the container: {problem.strerror}. Restart the container, which stops all its "
                              "servers. If it stays, open a GitHub issue.") from None
        self.runs, self.fatal = self.runs + 1, ""
        run = self.runs

        def notice(kind, text):
            if kind == "fatal":
                # Kept here, because alive() waits for the last line before it says that the server is gone.
                self.fatal = text
            else:
                self.notice(run, kind, text)
        try:
            with ignored(signal.SIGINT, signal.SIGQUIT):
                self.process = programs.start([form.upstream, *arguments], env=given, cwd=where, pass_fds=(self.lock,),
                                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as problem:
            raise Refused(f"Eugen's start script at {form.upstream} could not be started: {problem.strerror}. Update the container. "
                          "If it still stops, open a GitHub issue.") from None
        self.readers = output.start(self.process, notice)

    def alive(self):
        """Whether there is a server. Once it has ended, everything it started is ended too."""
        if self.process is None:
            return False
        if self.process.poll() is None:
            return True
        # Whatever the server has started must not hold the port or the folder.
        programs.signal_group(self.process, signal.SIGKILL)
        programs.finished(self.process)
        # One second for both together. With five servers more would be longer than Docker waits.
        until = time.monotonic() + 1
        for reader in self.readers:
            reader.join(max(0, until - time.monotonic()))
        self.readers = []
        return False

    def end(self, seconds):
        """Asks it to end, `seconds` after the first time it was asked."""
        programs.signal_group(self.process, signal.SIGTERM if seconds < GRACE else signal.SIGKILL)

    def exit_status(self):
        return programs.exit_status(self.process)

    def last_words(self):
        """How it ended, for the log."""
        number = -self.process.returncode
        if number <= 0:
            return f"with exit code {self.process.returncode}"
        try:
            return f"on signal {number} ({signal.Signals(number).name})"
        except ValueError:
            return f"on signal {number}"
