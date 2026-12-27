"""Who may do what: the password, the cookie, the names this page answers to, and where a change may come from."""
import hashlib
import hmac
import ipaddress
import re
import threading
import time

from warhost import sign_in

COOKIE = "warhost"
DAY = 86400
LASTS = 30 * DAY
SLOWEST = 5
FORGET_TRIES_AFTER = 900
# Names that only a home network, Tailscale or this machine can hand out.
OWN_ENDINGS = (".local", ".lan", ".home", ".home.arpa", ".internal", ".ts.net")


def host_name(host):
    """The name in a Host header without its port, or "" when it is not one."""
    found = re.fullmatch(r"(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9_.-]+))(?::[0-9]{1,5})?", host)
    return (found[1] or found[2]).lower().removesuffix(".") if found else ""


def is_own_name(host):
    """Whether this can only be a name of the owner's own network.

    A web page somewhere can give its own name the address of this server and then talk to it as if it were its
    own (DNS rebinding). Without a password such a name must get nothing.
    """
    name = host_name(host)
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return ":" not in name and ("." not in name or name.endswith(OWN_ENDINGS))


def is_from_this_page(host, origin, marker):
    """Whether a change was sent by the page itself. Another website can set neither the header nor its Origin."""
    return marker == "1" and bool(host) and origin.lower() in (f"http://{host.lower()}", f"https://{host.lower()}")


class Tries:
    """Wrong passwords per address. Every one makes the next answer slower, and none ever locks anybody out."""

    MOST = 1000

    def __init__(self, clock=time.monotonic):
        self.clock, self.lock, self.wrong = clock, threading.Lock(), {}

    def wait_for(self, address):
        with self.lock:
            count, last = self.wrong.get(address, (0, 0))
            if not count or self.clock() - last > FORGET_TRIES_AFTER:
                self.wrong.pop(address, None)
                return 0
            return min(SLOWEST, 0.25 * 2 ** min(count - 1, 10))

    def note(self, address, right):
        with self.lock:
            count, _ = self.wrong.pop(address, (0, 0))
            if not right:
                # Put back at the end, so that the first one is always the oldest.
                self.wrong[address] = (count + 1, self.clock())
                if len(self.wrong) > self.MOST:
                    del self.wrong[next(iter(self.wrong))]


class Auth:
    def __init__(self, handed_over=None, clock=time.time, sleep=time.sleep):
        """`handed_over` are the bytes from PID 1, or None when there is no password."""
        self.salt, self.check, self.key = sign_in.read(handed_over) if handed_over is not None else (None, None, None)
        self.has_password = handed_over is not None
        self.clock, self.sleep, self.tries, self.one_check = clock, sleep, Tries(), threading.Lock()

    def try_password(self, password, address):
        """Waits first, whether the password is right or not. Otherwise a quick answer would give the right one away."""
        self.sleep(self.tries.wait_for(address))
        right = isinstance(password, str) and len(password) <= 1024 and self._is_right(password)
        self.tries.note(address, right)
        return right

    def _is_right(self, password):
        try:
            # One at a time, because each needs 16 MB.
            with self.one_check:
                return hmac.compare_digest(sign_in.check_value(password, self.salt), self.check)
        except UnicodeEncodeError:
            return False

    def _signature(self, expiry):
        return hmac.new(self.key, expiry.encode(), hashlib.sha256).hexdigest()

    def new_cookie(self):
        """The value alone. It is good for every WARHOST container with the same password and Eugen key."""
        expiry = str(int(self.clock()) + LASTS)
        return f"{expiry}.{self._signature(expiry)}"

    def expiry_of(self, cookie):
        """When this cookie ends, or 0 when it is not good any more or never was."""
        expiry, _, signature = cookie.partition(".")
        if not re.fullmatch(r"[0-9]{1,12}", expiry, re.ASCII) or not re.fullmatch(r"[0-9a-f]{64}", signature):
            return 0
        if not hmac.compare_digest(signature, self._signature(expiry)) or int(expiry) <= self.clock():
            return 0
        return int(expiry)

    def signed_in(self, cookies):
        """(may this visitor go on, is it time for a new cookie)"""
        if not self.has_password:
            return True, False
        best = max((self.expiry_of(value) for value in cookies), default=0)
        return best > 0, 0 < best < self.clock() + LASTS - DAY


def cookies_in(header):
    """Our own cookies in a Cookie header. There can be more, because a browser sends every program on this machine the same ones."""
    pairs = (part.strip().partition("=") for part in header.split(";"))
    return [value for name, _, value in pairs if name == COOKIE][:5]


def set_cookie(value):
    return f"{COOKIE}={value}; Max-Age={LASTS if value else 0}; Path=/; HttpOnly; SameSite=Strict"
