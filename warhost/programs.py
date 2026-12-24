"""Runs the small programs of a start (wget, DepotDownloader, the page's launcher) without going deaf to signals."""
import contextlib
import os
import signal
import subprocess
import time

# Children somebody here waits for. collect_orphans() leaves them alone.
ours = set()


class TimedOut(Exception):
    pass


def exit_status(process):
    """What a shell would call the result: 128 + N after signal N."""
    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def signal_group(process, number):
    """Every process here has a group of its own, so whatever it started gets the signal too."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, number)


def start(command, **options):
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True, **options)
    ours.add(process.pid)
    return process


def _wait(process, pause, seconds=None, when_slow=None):
    """Waits for the end of a program, or ends it when the time is up or the start is called off."""
    begin = time.monotonic()
    try:
        while process.poll() is None:
            spent = time.monotonic() - begin
            if seconds is not None and spent >= seconds:
                raise TimedOut
            if when_slow and spent >= when_slow[0]:
                when_slow[1]()
                when_slow = None
            pause(min(seconds or 3600, when_slow[0] if when_slow else 3600) - spent)
    finally:
        if process.poll() is None:
            signal_group(process, signal.SIGKILL)
            process.wait()
        ours.discard(process.pid)
    return exit_status(process)


def run(command, pause, seconds=None, when_slow=None, errors=None, **options):
    """Runs a program to its end. Returns its exit status and its output.

    `pause(n)` sleeps up to n seconds and raises when the start is called off. A later worker thread
    can bring its own. `when_slow` is (seconds, function), called once when the program takes that long.
    """
    with open(os.memfd_create("output"), "w+b") as output:
        status = _wait(start(command, stdout=output, stderr=errors or subprocess.STDOUT, **options), pause, seconds, when_slow)
        output.seek(0)
        return status, output.read()


def show(command, pause, **options):
    """Runs a program that writes into the container log itself. Returns its exit status."""
    return _wait(start(command, **options), pause)


def collect_orphans():
    """PID 1 inherits what others leave behind, such as a page that ended, and only PID 1 can collect it."""
    while True:
        try:
            ended = os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError:
            return
        if ended is None or ended.si_pid in ours:
            return
        os.waitpid(ended.si_pid, 0)
