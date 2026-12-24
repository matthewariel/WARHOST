"""Runs programs: the small ones of a start (wget, DepotDownloader) to their end, the big ones for as long as they live.

PID 1 also has to collect what others leave behind, and must not collect a program somebody here waits for.
"""
import contextlib
import os
import select
import signal
import subprocess
import threading
import time


class TimedOut(Exception):
    pass


class CalledOff(Exception):
    """Nobody wants the result any more."""


# Children somebody here waits for. The lock closes the moment between their start and their place in the list.
ours = set()
_starting = threading.Lock()


def exit_status(process):
    """What a shell would call the result: 128 + N after signal N."""
    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def signal_group(process, number):
    """Every process here has a group of its own, so whatever it started gets the signal too."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, number)


def start(command, **options):
    with _starting:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True, **options)
        ours.add(process.pid)
    return process


def finished(process):
    ours.discard(process.pid)


def run(command, called_off, silence, total=None, folder=None, when_slow=None, errors=None, **options):
    """Runs a program to its end. Returns its exit status and its output.

    TimedOut comes after `silence` seconds without a sign of life, or after `total` seconds. A sign of life is
    new output, or a change in the size of `folder`. `called_off` is an Event that ends the wait.
    `when_slow` is (seconds, function), called once when the program takes that long.
    """
    total = total or silence
    with open(os.memfd_create("output"), "w+b") as output:
        process = start(command, stdout=output, stderr=errors or subprocess.STDOUT, **options)
        begin = heard = time.monotonic()
        seen = (0, 0)
        end = os.pidfd_open(process.pid)
        try:
            while not select.select([end], [], [], 0.1)[0]:
                now = time.monotonic()
                if called_off.is_set():
                    raise CalledOff
                size = os.fstat(output.fileno()).st_size, size_of(folder)
                if size != seen:
                    seen, heard = size, now
                if now - heard >= silence or now - begin >= total:
                    raise TimedOut
                if when_slow and now - begin >= when_slow[0]:
                    when_slow[1]()
                    when_slow = None
        finally:
            os.close(end)
            if process.poll() is None:
                signal_group(process, signal.SIGKILL)
                process.wait()
            finished(process)
        output.seek(0)
        return exit_status(process), output.read()


def size_of(folder):
    """All bytes below a folder."""
    found = 0
    for place, _, names in os.walk(folder or ""):
        for name in names:
            with contextlib.suppress(OSError):
                found += os.lstat(os.path.join(place, name)).st_size
    return found


def collect_orphans():
    """PID 1 inherits what others leave behind, and only PID 1 can collect it."""
    with _starting:
        while True:
            try:
                ended = os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            except ChildProcessError:
                return
            if ended is None or ended.si_pid in ours:
                return
            # One of ours that its own thread has collected since the look is gone already.
            with contextlib.suppress(ChildProcessError):
                os.waitpid(ended.si_pid, 0)
