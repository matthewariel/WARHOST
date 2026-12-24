"""Signals, and waiting that a signal or another thread ends at once.

The handlers only set a flag. Python also writes a byte to a pipe for every signal that has a
handler, and sleep() watches that pipe, so no signal is lost between looking at a flag and sleeping.
"""
import contextlib
import os
import select
import signal


class Signals:
    def __init__(self):
        self.stop = False
        self.pipe, self.write_end = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        signal.set_wakeup_fd(self.write_end, warn_on_full_buffer=False)
        signal.signal(signal.SIGTERM, self._on_stop)
        signal.signal(signal.SIGINT, self._on_stop)
        # These two only have to end a sleep, or to be survived.
        signal.signal(signal.SIGCHLD, lambda *_: None)
        signal.signal(signal.SIGHUP, lambda *_: None)

    def _on_stop(self, *_):
        self.stop = True

    def wake(self):
        """Ends the sleep from another thread. A full pipe has woken it already."""
        with contextlib.suppress(BlockingIOError):
            os.write(self.write_end, b"\0")

    def sleep(self, seconds):
        """Returns when the time is up or any signal came, the end of a child included."""
        # The system does not take a time limit of many years, and nothing here has to wait that long.
        select.select([self.pipe], [], [], min(max(0, seconds), 3600))
        with contextlib.suppress(BlockingIOError):
            while os.read(self.pipe, 512):
                pass
