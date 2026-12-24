"""Eugen's game server as a child that can be started and stopped any number of times.

His entrypoint2.sh owns the arguments for listening, address and matchmaking.
"""
import contextlib
import os
import signal
import subprocess

from warhost import output, programs
from warhost.log import Refused

# How long the server gets after SIGTERM before SIGKILL.
GRACE = 2.5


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
    def __init__(self, form, environment, lock, notice):
        """`notice(run, kind, text)` is called from another thread for the lines of warhost/output.py. `run` counts the starts."""
        self.form, self.environment, self.lock, self.notice = form, environment, lock, notice
        self.process, self.readers, self.runs, self.fatal = None, [], 0, ""

    def start(self, arguments):
        """Starts it in a session of its own, so a signal to its group reaches all it started. It holds the folder's lock too."""
        form = self.form
        given = {**self.environment, "OLDPWD": os.getcwd(), "PWD": form.server_root}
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
                self.process = programs.start([form.upstream, *arguments], env=given, cwd=form.server_root, pass_fds=(self.lock,),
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
        for reader in self.readers:
            reader.join(1)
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
