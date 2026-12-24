"""When to ask Steam while the server runs, and when an empty server may restart for a new mod.

Pure decisions. The clock is warhost/clock.py's or a test's, and what has to be remembered is in warhost.json.
"""
from warhost.memory import DAY

EVERY, SPREAD = 30 * 60, 5 * 60
# Nobody has been in for this long.
EMPTY_FOR = 120
MOST_A_DAY = 6
# A report older than this says nothing about now. Eugen's server writes one every 10 seconds.
FRESH = 30


class Empty:
    """Whether nobody is in: two different reports in a row, each fresh, with no match and no player."""

    def __init__(self, clock):
        self.clock = clock
        self.forget()

    def forget(self):
        self.stamp, self.count, self.since = 0, 0, None

    def see(self, report):
        """`report` is a status.Report, or None when there was nothing to read this time."""
        if report is None:
            return
        if not report.fresh or report.playing or report.players:
            self.forget()
        elif report.stamp != self.stamp:
            self.stamp, self.count = report.stamp, self.count + 1
            self.since = self.clock.steady() if self.since is None else self.since

    def sure(self):
        return self.count >= 2 and abs(self.clock.now() - self.stamp) < FRESH

    def seconds(self):
        return self.clock.steady() - self.since if self.sure() else 0


class Updates:
    def __init__(self, clock, memory, every=EVERY, empty_for=EMPTY_FOR, follows=True):
        """`follows` is whether WARHOST writes the numbers of the mods. Without that a restart would bring nothing new."""
        self.clock, self.memory, self.every, self.empty_for, self.follows = clock, memory, every, empty_for, follows
        self.next_check, self.not_before = None, 0

    def looked(self):
        """Steam was asked just now, by a check or by a start."""
        if self.follows:
            self.next_check = self.clock.steady() + self.clock.spread(self.every, min(SPREAD, self.every / 6))

    def check_is_due(self):
        return self.next_check is not None and self.clock.steady() >= self.next_check

    def pending(self, running):
        """{id: new Version} of the followed mods whose Version is not the one the server runs. `running` is {id: Version}."""
        found = {}
        for mod, version in running.items() if self.follows else ():
            about = self.memory.mods.get(mod, {})
            if "pin" not in about and about.get("version") and about["version"] != version:
                found[mod] = about["version"]
        return found

    def _lately(self):
        """The restarts of the last 24 hours. A clock that was set back must not make them look like none."""
        now = self.clock.now()
        return [entry for entry in self.memory.restarts if abs(now - entry["time"]) < DAY]

    def allowed(self, running):
        """The part of pending() a restart may be made for: not a second time for the same Version, and not a seventh time in 24 hours."""
        lately = self._lately()
        if len({entry["time"] for entry in lately}) >= MOST_A_DAY:
            return {}
        done = {(entry["mod"], entry["version"]) for entry in lately}
        return {mod: version for mod, version in self.pending(running).items() if (mod, version) not in done}

    def due(self, running, empty):
        """What to restart for right now, or {}."""
        if empty.seconds() < self.empty_for or self.clock.steady() < self.not_before:
            return {}
        return self.allowed(running)

    def put_off(self):
        """The restart could not be prepared, so it is not tried again before the next check."""
        self.not_before = self.clock.steady() + self.every

    def restarted(self, reasons):
        now = self.clock.now()
        self.memory.restarts = self._lately() + [{"time": now, "mod": mod, "version": version} for mod, version in reasons.items()]
        self.memory.save()
