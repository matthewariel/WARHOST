"""Eugen's game server as a child of the supervisor. His entrypoint2.sh owns the arguments for listening, address and matchmaking."""
import contextlib
import os
import signal

from warhost import programs
from warhost.log import Refused


@contextlib.contextmanager
def ignored(*numbers):
    """A child inherits what is ignored while it is started. v1.22 started the server like this, and it stays so."""
    before = [signal.signal(number, signal.SIG_IGN) for number in numbers]
    try:
        yield
    finally:
        for number, handler in zip(numbers, before):
            signal.signal(number, handler)


def start(form, arguments, environment, lock):
    """Starts it in a session of its own, so a signal to its group reaches all it started. It holds the folder's lock too."""
    given = {**environment, "OLDPWD": os.getcwd(), "PWD": form.server_root}
    os.chdir(form.server_root)
    try:
        with ignored(signal.SIGINT, signal.SIGQUIT):
            return programs.start([form.upstream, *arguments], env=given, pass_fds=(lock,))
    except OSError as problem:
        raise Refused(f"Eugen's start script at {form.upstream} could not be started: {problem.strerror}. Update the container. "
                      "If it still stops, open a GitHub issue.") from None


def last_words(process):
    """How it ended, for the log."""
    if process.returncode >= 0:
        return f"with exit code {process.returncode}"
    number = -process.returncode
    try:
        return f"on signal {number} ({signal.Signals(number).name})"
    except ValueError:
        return f"on signal {number}"
