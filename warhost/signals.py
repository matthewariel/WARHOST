"""Signals, and waiting that a signal ends at once.

The handlers only set a flag. Python also writes a byte to a pipe for every signal that has a
handler, and sleep() watches that pipe, so no signal is lost between looking at a flag and sleeping.
"""
import contextlib
import os
import select
import signal


class Stopped(Exception):
    """docker stop came. Whoever waits cleans up and lets go."""


class Signals:
    def __init__(self):
        self.stop = self.restart = False
        self.pipe, write_end = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        signal.set_wakeup_fd(write_end, warn_on_full_buffer=False)
        signal.signal(signal.SIGTERM, self._on_stop)
        signal.signal(signal.SIGINT, self._on_stop)
        # Save and restart on the page sends this one.
        signal.signal(signal.SIGUSR1, self._on_restart)
        # These two only have to end a sleep, or to be survived.
        signal.signal(signal.SIGCHLD, lambda *_: None)
        signal.signal(signal.SIGHUP, lambda *_: None)

    def _on_stop(self, *_):
        self.stop = True

    def _on_restart(self, *_):
        self.restart = True

    def sleep(self, seconds):
        """Returns when the time is up or any signal came, the end of a child included."""
        select.select([self.pipe], [], [], max(0, seconds))
        with contextlib.suppress(BlockingIOError):
            while os.read(self.pipe, 512):
                pass

    def pause(self, seconds):
        """sleep() for the places that a stop has to leave."""
        if not self.stop:
            self.sleep(seconds)
        if self.stop:
            raise Stopped
