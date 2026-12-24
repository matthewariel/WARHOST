"""The sign-in values that PID 1 works out and the page uses.

The page never sees the password or the Eugen key. PID 1 calls `derive`, writes the result into a pipe
and starts the page with the reading end of it open and its number in WARHOST_SIGN_IN_FD. Without a
password there is no such pipe and the page is open to everybody.
"""
import hashlib
import hmac
import json
import os
import unicodedata

# About 40 ms and 16 MB for one try.
COST = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}


def as_bytes(password):
    """The same password typed on two systems can arrive as two different sequences of characters. NFC makes them one."""
    return unicodedata.normalize("NFC", password).encode("utf-8", "surrogateescape")


def check_value(password, salt):
    return hashlib.scrypt(as_bytes(password), salt=salt, **COST)


def derive(password, eugen_key):
    """What the page gets, as bytes. Every server with this password and this Eugen key has the same cookie key."""
    if not password or not eugen_key:
        # Without the key, everybody who guesses the password could write a cookie for himself.
        raise ValueError("a sign-in needs a password and the Eugen key")
    salt = os.urandom(16)
    cookie_key = hmac.new(os.fsencode(eugen_key), b"warhost cookie 1" + as_bytes(password), hashlib.sha256)
    return json.dumps({"salt": salt.hex(), "check": check_value(password, salt).hex(), "cookie_key": cookie_key.hexdigest()}).encode()


def read(raw):
    """(salt, check value, cookie key) from the bytes `derive` made. A ValueError when they are anything else."""
    try:
        given = json.loads(raw)
        values = tuple(bytes.fromhex(given[name]) for name in ("salt", "check", "cookie_key"))
    except (TypeError, KeyError, ValueError) as problem:
        raise ValueError("the sign-in values are not complete") from problem
    if [len(value) for value in values] != [16, 32, 32]:
        raise ValueError("the sign-in values are not complete")
    return values
