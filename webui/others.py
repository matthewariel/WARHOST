"""Looks for other WARHOST containers on this machine, so that the page can say how to bring them into this one.

With host networking their pages are on 127.0.0.1. All that is ever asked is /api/hello, without a cookie. A visitor
never waits for it: found() is what the last look has seen.
"""
import contextlib
import http.client
import io
import json
import re
import socket
import time

from webui.wire import left, read_all

USUAL_PORTS = range(11400, 11410)
EVERY = 60
# For one port. Nobody waits, and most ports refuse at once.
SECONDS = 2
LIMIT = 64 * 1024


class _Received:
    """Bytes in the shape http.client reads from."""

    def __init__(self, raw):
        self.raw = raw

    def makefile(self, _mode):
        return io.BytesIO(self.raw)


def hello(port):
    """(status, server name, body) of the page on this port. An OSError, HTTPException or ValueError when there is none."""
    end = time.monotonic() + SECONDS
    with socket.create_connection(("127.0.0.1", port), timeout=SECONDS) as sock:
        sock.sendall(f"GET /api/hello HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
        sock.settimeout(left(end))
        raw = read_all(sock, end, LIMIT)
    response = http.client.HTTPResponse(_Received(raw), method="GET")
    response.begin()
    return response.status, response.headers.get("Server", ""), response.read()


def look_at(port):
    """What the page says of the WARHOST on this port, or None when there is none."""
    with contextlib.suppress(OSError, http.client.HTTPException, ValueError, RecursionError):
        status, server, body = hello(port)
        if status != 200:
            # Up to v1.22 the page signs its answers but knows no hello.
            return {"page_port": port, "older": True} if server.startswith("WARHOST") else None
        said = json.loads(body)
        if isinstance(said, dict) and isinstance(said.get("warhost"), str) and said.get("port") == port and isinstance(said.get("password"), bool):
            return {"page_port": port, "older": False}
    return None


class Others:
    def __init__(self, own_port, ports=USUAL_PORTS):
        self.ports, self.seen = [port for port in ports if port != own_port], []

    def found(self):
        return self.seen

    def look(self):
        self.seen = [one for one in map(look_at, self.ports) if one]

    def look_for_ever(self):
        while True:
            self.look()
            time.sleep(EVERY)


def ports_from(text):
    """A range such as 11400-11409, for tests that must not touch a real server on the same machine."""
    found = re.fullmatch(r"([0-9]{1,5})-([0-9]{1,5})", text)
    return range(int(found[1]), int(found[2]) + 1) if found else USUAL_PORTS
