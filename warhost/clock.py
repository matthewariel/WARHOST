"""Time and chance in one place, so that a test can move the one and choose the other."""
import random
import time


class Clock:
    def now(self):
        """The time of day in seconds, for what is saved and shown."""
        return time.time()

    def steady(self):
        """Seconds that only go forward, for waiting."""
        return time.monotonic()

    def spread(self, middle, reach):
        """A random number within `reach` of `middle`, so that not every server asks Steam in the same second."""
        return random.uniform(middle - reach, middle + reach)
