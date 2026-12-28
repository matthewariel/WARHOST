"""The public IP address of this internet connection. Eugen's server tells it to players, and they connect to it.

Normally the field Public WAN IP is empty. Then WARHOST asks a service on the internet from which address it is seen: before a
server starts, and now and then while one runs, because many providers hand out new addresses. A field that is filled in counts as
it is, and nobody is asked.

All servers of the container share one PublicIP. The questions run beside the main thread. An address that was looked up never gets
into the log, because people post their logs in the forum.
"""
import ipaddress
import os
import shutil
import subprocess
import threading

from warhost import programs, work
from warhost.form import PRIVATE, without_secrets
from warhost.log import say

# Amazon's and Cloudflare's. Both answer with the address and nothing else.
SERVICES = ("https://checkip.amazonaws.com", "https://ipv4.icanhazip.com")
# Seconds for one of them. A start waits for the answer.
QUESTION = 8
# Five servers that start together ask once.
FRESH = 20
# So long at most until WARHOST notices that the provider has changed the address. New players get in once the server has restarted.
EVERY = 10 * 60
UNKNOWN = ("WARHOST could not look up the public IP address of your internet connection, because neither checkip.amazonaws.com nor icanhazip.com "
           "answered. Check that this machine has internet. If it has, fill in Public WAN IP in the container's settings.")


class PublicIP:
    def __init__(self, typed, environment, clock, wake, every=EVERY):
        """`typed` is the owner's own address, or "". `wake` is called from another thread when a look at the address has ended."""
        self.typed, self.environment, self.clock, self.wake, self.every = typed, without_secrets(environment), clock, wake, every
        # What the services have said last, "" as long as they have said nothing.
        self.found = ""
        self.asking, self.asked_at = threading.Lock(), None
        self.job, self.is_looking = None, False

    def find(self, called_off, fresh=FRESH):
        """For a start. Returns the address, or "" when nobody knows it. An answer that is not older than `fresh` seconds will do."""
        if self.typed:
            return self.typed
        while not self.asking.acquire(timeout=0.2):
            if called_off.is_set():
                raise programs.CalledOff
        try:
            if self.asked_at is None or self.clock.steady() - self.asked_at >= fresh:
                self._ask(called_off)
        finally:
            self.asking.release()
        return self.found

    def _ask(self, called_off):
        """With two internet connections every question may leave by another one. So a new address counts only when the second service
        does not see the old one. When both questions happen to leave by the other connection, an empty server restarts for nothing.
        That is why the guide tells owners with two connections to fill in the field."""
        answers = set()
        for service in SERVICES:
            answer = self._answer_of(service, called_off)
            if answer:
                answers.add(answer)
                if answer == self.found or not self.found:
                    break
        self.asked_at = self.clock.steady()
        if len(answers) == 1:
            if not self.found:
                say("Public WAN IP is empty, so WARHOST has looked up the public address of this internet connection.")
            self.found = answers.pop()

    def _answer_of(self, service, called_off):
        """wget and not Python, because a wget that hangs can be ended."""
        wget = shutil.which("wget", path=self.environment.get("PATH", os.defpath))
        if not wget:
            return ""
        try:
            status, reply = programs.run(["wget", "-q", "-4", "-T", "5", "-t", "1", "--max-redirect=0", "-O", "-", service], called_off, QUESTION,
                                         executable=wget, errors=subprocess.DEVNULL, env=self.environment)
        except (programs.TimedOut, OSError):
            return ""
        return read(reply) if status == 0 else ""

    # On the main thread, while the servers run.

    def look(self):
        """Asks beside the main thread, unless that is under way."""
        if not self.is_looking:
            # Set before the job is there, because it can be done at once.
            self.is_looking = True
            self.job = work.Job(lambda called_off: self.find(called_off, 0), self._looked)

    def _looked(self, _):
        self.is_looking = False
        self.wake()

    def turned_up(self):
        """For a server that could not start without the address. It asks this now and then, and the answer comes with one of the next times."""
        if not self.found:
            self.look()
        return bool(self.found)

    def wait(self):
        """Seconds until the next look is due, while a server runs."""
        if self.typed or self.is_looking or self.asked_at is None:
            return 3600
        return max(0, self.asked_at + self.every - self.clock.steady())

    def tick(self):
        if not self.wait():
            self.look()

    def call_off(self):
        if self.job:
            self.job.call_off()


def read(reply):
    """The address in an answer, or "" when it is none that players could connect to. A hotel's sign-in page is no answer either."""
    try:
        address = ipaddress.IPv4Address(reply.decode("ascii").strip())
    except ValueError:
        return ""
    return "" if address.is_unspecified or address.is_multicast or address.is_reserved or any(address in network for network in PRIVATE) else str(address)
