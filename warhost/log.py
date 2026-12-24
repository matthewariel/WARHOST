"""The container log, which is all an owner sees of a start."""
import contextlib
import sys


class Refused(Exception):
    """The server cannot start. The message is the last line the owner reads."""


def prepare():
    for stream in (sys.stdout, sys.stderr):
        # A server name can hold any bytes, and they reach the log unchanged.
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")


def say(line, stream=None):
    # A log nobody reads any more must not end a running match.
    with contextlib.suppress(OSError):
        print(line, file=stream or sys.stdout, flush=True)


def complain(line):
    say(line, sys.stderr)
