"""The page's lines in the container log. There is no log of requests."""
import contextlib
import sys
import threading
import time

PAUSE = 60
_last = {}
_lock = threading.Lock()


def say(line):
    with contextlib.suppress(OSError):
        print(line, file=sys.stderr, flush=True)


def now_and_then(kind, line, clock=time.monotonic):
    """At most one line of a kind per minute, so that no visitor can fill the log. `kind` is a fixed word, never something a visitor sent."""
    with _lock:
        now = clock()
        if now - _last.get(kind, -PAUSE) < PAUSE:
            return
        _last[kind] = now
    say(f"warning: WebUI: {line}")
