"""Reading from a socket with one limit for the whole time and one for the size.

A plain socket timeout starts again with every byte, so somebody who sends one byte now and then could hold a
connection for ever.
"""
import io
import time


def left(end):
    """Seconds until `end` on the steady clock. A TimeoutError when there are none left."""
    seconds = end - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def read_all(sock, end, limit, until=None):
    """Everything up to the end of the connection, or up to and with the first `until`. A ValueError when it is more than `limit`."""
    data = bytearray()
    while until is None or until not in data[-65536:]:
        sock.settimeout(left(end))
        piece = sock.recv(65536)
        if not piece:
            break
        data += piece
        if len(data) > limit:
            raise ValueError("the answer is too large")
    return bytes(data)


class Reader(io.RawIOBase):
    """The reading side of a visitor's connection. `end` is set anew for every request."""

    def __init__(self, sock):
        self.sock, self.end = sock, 0

    def readable(self):
        return True

    def readinto(self, buffer):
        self.sock.settimeout(left(self.end))
        return self.sock.recv_into(buffer)
