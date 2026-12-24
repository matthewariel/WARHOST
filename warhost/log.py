"""The container log, which is all an owner sees of a start without the page."""
import contextlib
import sys


class Refused(Exception):
    """Something cannot be done. The message is a sentence for the owner, `code` one word for the page.

    `fatal` marks what no page can repair, so the container ends.
    """

    def __init__(self, message, code="settings", fatal=False):
        super().__init__(message)
        self.code, self.fatal = code, fatal


def prepare():
    for stream in (sys.stdout, sys.stderr):
        # A server name can hold any bytes, and they reach the log unchanged.
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")


def say(line, stream=None):
    # A log nobody reads any more must not end a running match.
    with contextlib.suppress(OSError):
        # In one piece, so that another thread's line cannot come between it and its end.
        (stream or sys.stdout).write(line + "\n")
        (stream or sys.stdout).flush()


def complain(line):
    say(line, sys.stderr)
