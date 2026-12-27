"""One long job beside the main thread, such as asking Steam. The result comes back as a message to the main thread."""
import contextvars
import threading

from warhost import programs
from warhost.log import as_refused


# The threads that still run. One that was called off needs a moment to end its program.
running = set()


def let_end(seconds):
    """For the end of the container: gives called off jobs the time to take their programs with them."""
    for thread in list(running):
        thread.join(seconds)


class Job:
    """`function(called_off)` runs in a thread. `done(job)` is called there when it has ended, unless it was called off."""

    def __init__(self, function, done):
        self.called_off = threading.Event()
        self.result = self.problem = None
        # What it says in the log belongs to the same server.
        thread = threading.Thread(target=contextvars.copy_context().run, args=(self._run, function, done), daemon=True)
        running.add(thread)
        thread.start()

    def _run(self, function, done):
        try:
            self._work(function)
            if not self.called_off.is_set():
                done(self)
        finally:
            running.discard(threading.current_thread())

    def _work(self, function):
        try:
            self.result = function(self.called_off)
        except programs.CalledOff:
            pass
        except Exception as problem:
            # Whatever it is, the server that runs must not end because of it.
            self.problem = as_refused(problem)

    def call_off(self):
        self.called_off.set()
