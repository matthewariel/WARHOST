"""What every part of the lab shares: failures, waiting, one HTTP request."""
import os
import time
import urllib.error
import urllib.request

# A server gets as much time as a busy machine may need. LAB_PATIENCE stretches it.
PATIENCE = float(os.environ.get("LAB_PATIENCE", "1"))


class Failed(AssertionError):
    """WARHOST did not do what the check expects."""


class TooLong(Failed):
    """The whole check ran out of time."""


class Infra(Exception):
    """The lab itself could not work: Docker, an image, the browser."""


def expect(condition, message):
    if not condition:
        raise Failed(message)


def wait_for(probe, seconds, what, every=0.2):
    """Polls until probe() is true and returns that value. A probe may raise Failed to give up early."""
    end = time.monotonic() + seconds * PATIENCE
    while True:
        value = probe()
        if value:
            return value
        if time.monotonic() >= end:
            raise Failed(f"{what} did not happen within {seconds * PATIENCE:.0f} s")
        time.sleep(every)


def http(url, data=None, headers=None, timeout=15):
    """One request. Returns status, body and headers, or (0, reason, {}) when there was no answer."""
    request = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout * PATIENCE) as reply:
            return reply.status, reply.read().decode(errors="replace"), reply.headers
    except urllib.error.HTTPError as reply:
        with reply:
            return reply.code, reply.read().decode(errors="replace"), reply.headers
    except (OSError, ValueError) as problem:
        return 0, str(problem), {}
