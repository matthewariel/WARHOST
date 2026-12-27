"""The container log, which is all an owner sees of a start without the page."""
import contextlib
import contextvars
import os
import sys
import threading

# "[10401] " while the code works for that server, when the container has several. work.Job and output.start take it along into their threads.
prefix = contextvars.ContextVar("prefix", default="")
# A line and its end go out in one piece, whoever writes it.
writing = threading.Lock()


class Refused(Exception):
    """Something cannot be done. The message is a sentence for the owner, `code` one word for the page, `mod` the id of the mod at fault.

    `fatal` marks what no page can repair, so the container ends. `over` is for what can pass by itself: a function that
    tells whether it has, so that WARHOST can go on without anybody.
    """

    def __init__(self, message, code="settings", fatal=False, over=None, mod=""):
        super().__init__(message)
        self.code, self.fatal, self.over, self.mod = code, fatal, over, mod


def place_of(problem):
    """Where in this code an exception came from."""
    where = problem.__traceback__
    while where.tb_next:
        where = where.tb_next
    return f"{os.path.basename(where.tb_frame.f_code.co_filename)}, line {where.tb_lineno}"


def as_refused(problem):
    """Any exception as a sentence. What nobody thought of must not leave a server half way through a start."""
    if isinstance(problem, Refused):
        return problem
    return Refused(f"WARHOST ran into an error of its own ({type(problem).__name__}: {problem}, {place_of(problem)}). "
                   "Try again. If it stays, open a GitHub issue.")


def for_the_page(problem, instead):
    """The sentence of a Refused for somebody who has the page, and does not need the container for another try."""
    return str(problem).replace("start the container again", instead)


@contextlib.contextmanager
def about(server):
    """Around everything that is done for one server. `server` is its game port, or None for the only one."""
    before = prefix.set(f"[{server}] " if server else "")
    try:
        yield
    finally:
        prefix.reset(before)


def prepare():
    for stream in (sys.stdout, sys.stderr):
        # A server name can hold any bytes, and they reach the log unchanged.
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")


def say(line, stream=None):
    # A log nobody reads any more must not end a running match.
    with contextlib.suppress(OSError), writing:
        (stream or sys.stdout).write(f"{prefix.get()}{line}\n")
        (stream or sys.stdout).flush()


def complain(line):
    say(line, sys.stderr)
