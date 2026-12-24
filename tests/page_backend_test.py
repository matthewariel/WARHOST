#!/usr/bin/env python3
"""The page's backend against a stand-in for PID 1. Runs offline on this machine, without a container.

    python3 tests/page_backend_test.py             all tests, about a minute
    python3 tests/page_backend_test.py --measure   five servers with an open page each: speed, memory, start-up time
"""
import contextlib
import gzip
import http.client
import http.server
import json
import os
import pathlib
import pwd
import random
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock


from fake_engine import KEY, REPO, Engine, start_page

from warhost import control as pid_1_control
from warhost import memory, sign_in
from webui import answers, auth, control, files, handler, log, neighbours, server

SAFE = {"X-WARHOST-Request": "1", "Content-Type": "application/json"}
PASSWORD = "Größe 12"


def free_block(size=10):
    """The first of `size` ports in a row that nobody uses."""
    while True:
        first = random.randrange(20000, 32000)
        with contextlib.suppress(OSError):
            for port in range(first, first + size):
                with socket.socket() as probe:
                    probe.bind(("0.0.0.0", port))
            return first


def wait_until(true, seconds=10):
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            raise AssertionError("it did not happen in time")
        time.sleep(0.05)


class Reply:
    def __init__(self, response, raw):
        self.status, self.headers, self.raw = response.status, response.headers, raw
        with contextlib.suppress(ValueError):
            self.data = json.loads(raw)

    @property
    def cookie(self):
        """What a browser would send back."""
        return self.headers.get("Set-Cookie", "").partition(";")[0]


def call(port, path, body=None, cookie="", method=None, source=None, **headers):
    """One request as a browser sends it. `body` makes it a change. A header given as None is left out."""
    host = f"127.0.0.1:{port}"
    given = {"Host": host, "Cookie": cookie or None}
    if body is not None:
        given.update(SAFE, Origin=f"http://{host}")
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
    given.update({name.replace("_", "-"): value for name, value in headers.items()})
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20, source_address=(source, 0) if source else None)
    with contextlib.closing(connection):
        connection.putrequest(method or ("GET" if body is None else "POST"), path, skip_host=True, skip_accept_encoding=True)
        for name, value in given.items():
            if value is not None:
                connection.putheader(name, value)
        if body is not None:
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        response = connection.getresponse()
        return Reply(response, response.read())


def raw_call(port, data, finish=False):
    """Sends bytes as they are and returns all that comes back."""
    with socket.create_connection(("127.0.0.1", port), timeout=20) as sock:
        sock.sendall(data)
        if finish:
            sock.shutdown(socket.SHUT_WR)
        got = b""
        with contextlib.suppress(ConnectionResetError):
            while piece := sock.recv(65536):
                got += piece
        return got


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-page-")
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.first = free_block()

    def engine(self, number=0, state="lobby", **more):
        engine = Engine(self.folder / f"{number}.sock", number, state, page_port=self.first + number, **more)
        self.addCleanup(engine.close)
        return engine

    def page(self, number=0, password="", wait=True, **more):
        """The page of one server as its own process, the way PID 1 starts it."""
        page = start_page(self.first + number, self.folder / f"{number}.sock", password,
                          WARHOST_PAGE_PORTS=f"{self.first}-{self.first + 9}", **more)
        self.addCleanup(self.end, page)
        if wait:
            wait_until(lambda: self.is_up(self.first + number))
        return page

    @staticmethod
    def end(page):
        if page.stderr and not page.stderr.closed:
            page.kill()
            page.said = page.stderr.read().decode()
            page.stderr.close()
        page.wait()
        return page.said

    @staticmethod
    def is_up(port):
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", port), 1).close()
            return True

    def inside(self, password="", number=0):
        """The page inside this process, so that its limits and clocks can be changed."""
        port = self.first + number
        environment = {"WARHOST_VERSION": "1.30", "WARHOST_CONTROL": str(self.folder / f"{number}.sock"),
                       "WARHOST_PAGE_PORTS": f"{self.first}-{self.first + 9}"}
        if password:
            (self.folder / "sign-in").write_bytes(sign_in.derive(password, KEY))
            environment["WARHOST_SIGN_IN_FD"] = str(os.open(self.folder / "sign-in", os.O_RDONLY))
        page = handler.Server(port)
        page.site = server.build(environment, port)
        page.server_activate()
        page.site.neighbours.scanned.set()
        threading.Thread(target=page.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(page.server_close)
        self.addCleanup(page.shutdown)
        return page

    def sign_in(self, number=0, password=PASSWORD):
        reply = call(self.first + number, "/api/sign-in", {"password": password})
        self.assertEqual(reply.status, 200, reply.raw)
        return reply.cookie

    def tiles(self, cookie="", number=0):
        reply = call(self.first + number, "/api/servers", cookie=cookie)
        self.assertEqual(reply.status, 200, reply.raw)
        return {tile["port"] - self.first: tile for tile in reply.data["servers"]}

    def wait_for_tile(self, number, state, cookie="", seconds=20):
        wait_until(lambda: self.tiles(cookie).get(number, {}).get("state") == state, seconds)
        return self.tiles(cookie)[number]

    def refused(self, reply, status, code):
        self.assertEqual((reply.status, reply.data["ok"], reply.data["error_code"]), (status, False, code), reply.raw)
        self.assertRegex(reply.data["error"], r"^[A-Z].*\.$")


class SigningIn(Case):
    def test_one_sign_in_is_good_for_two_servers_and_after_a_restart(self):
        self.engine(0), self.engine(1, "stopped")
        first, _ = self.page(0, PASSWORD), self.page(1, PASSWORD)
        self.refused(call(self.first, "/api/servers"), 401, "sign_in")
        cookie = self.sign_in()
        self.assertEqual(call(self.first + 1, f"/api/s/{self.first + 1}/state", cookie=cookie).data["state"], "stopped")
        self.assertEqual(self.wait_for_tile(1, "stopped", cookie)["lobby"]["map"], "RDPort_JungleLaw_2v2_CONQ")
        self.end(first)
        self.page(0, PASSWORD)
        self.assertEqual(self.tiles(cookie)[0]["state"], "lobby")

    def test_a_changed_password_ends_every_sign_in(self):
        _, engine = self.engine(0), self.engine(1)
        self.page(0, PASSWORD)
        second = self.page(1, PASSWORD)
        cookie = self.sign_in()
        self.wait_for_tile(1, "lobby", cookie)
        self.end(second)
        self.page(1, "another one")
        self.refused(call(self.first + 1, f"/api/s/{self.first + 1}/state", cookie=cookie), 401, "sign_in")
        engine.asked.clear()
        self.refused(call(self.first, f"/api/s/{self.first + 1}/stop", {"when": "now"}, cookie), 403, "locked")
        tile = self.wait_for_tile(1, "locked", cookie)
        self.assertEqual(tile["lobby"]["serverName"], "Quick 2v2 | Jungle Law")
        self.assertEqual(engine.asked, [])

    def test_every_address_but_two_needs_the_sign_in(self):
        engine = self.engine()
        self.page(0, PASSWORD)
        self.assertEqual(call(self.first, "/api/hello").data, {"warhost": "1.30", "port": self.first, "password": True})
        own = f"/api/s/{self.first}/"
        for path in ("/api/servers", own + "state"):
            self.refused(call(self.first, path), 401, "sign_in")
        for path in ("/api/sign-out", "/api/forget", *(own + name for name in control.COMMANDS)):
            self.refused(call(self.first, path, {}), 401, "sign_in")
        self.assertEqual(engine.asked, [])

    def test_signing_out_and_the_cookie_itself(self):
        self.engine()
        self.page(0, PASSWORD)
        reply = call(self.first, "/api/sign-in", {"password": PASSWORD})
        self.assertRegex(reply.headers["Set-Cookie"], r"^warhost=\d+\.[0-9a-f]{64}; Max-Age=2592000; Path=/; HttpOnly; SameSite=Strict$")
        reply = call(self.first, "/api/sign-out", {}, reply.cookie)
        self.assertRegex(reply.headers["Set-Cookie"], r"^warhost=; Max-Age=0; Path=/;")

    def test_wrong_tries_get_slower_and_never_lock_out(self):
        slept = []
        door = auth.Auth(sign_in.derive(PASSWORD, KEY), sleep=slept.append)
        with mock.patch.object(sign_in, "COST", {"n": 2, "r": 1, "p": 1, "dklen": 32}):
            door.check = sign_in.check_value(PASSWORD, door.salt)
            for _ in range(200):
                self.assertFalse(door.try_password("wrong", "192.0.2.1"))
            self.assertEqual(slept[:7], [0, 0.25, 0.5, 1, 2, 4, 5])
            self.assertEqual(max(slept), 5)
            self.assertTrue(door.try_password(PASSWORD, "192.0.2.2"))
            self.assertEqual(slept[-1], 0, "another address waits for nothing")
            self.assertTrue(door.try_password(PASSWORD, "192.0.2.1"))
            self.assertEqual(slept[-1], 5, "the right one must take as long, or it gives itself away")
            self.assertEqual(door.tries.wait_for("192.0.2.1"), 0)
            for number in range(3000):
                door.tries.note(f"address {number}", False)
        self.assertLessEqual(len(door.tries.wrong), 1000)

    def test_wrong_tries_are_forgotten_after_a_while(self):
        now = [0]
        tries = auth.Tries(clock=lambda: now[0])
        tries.note("a", False), tries.note("a", False)
        self.assertGreater(tries.wait_for("a"), 0)
        now[0] = 901
        self.assertEqual(tries.wait_for("a"), 0)

    def test_wrong_and_odd_passwords(self):
        self.engine()
        self.page(0, PASSWORD)
        for password in ("", "wrong"):
            self.refused(call(self.first, "/api/sign-in", {"password": password}), 401, "wrong_password")
        door = auth.Auth(sign_in.derive(PASSWORD, KEY), sleep=lambda _: None)
        for password in (None, 5, [], PASSWORD + " ", "x" * 5000, "\ud800"):
            self.assertFalse(door.try_password(password, "a"), password)
        self.assertTrue(door.try_password("Größe 12", "a"), "the same letters, written in another way")

    def test_cookies_that_were_changed_or_are_old(self):
        now = [1_800_000_000]
        door = auth.Auth(sign_in.derive(PASSWORD, KEY), clock=lambda: now[0])
        cookie = door.new_cookie()
        expiry, _, signature = cookie.partition(".")
        self.assertEqual(door.signed_in([cookie]), (True, False))
        later = str(int(expiry) + 1)
        bad = ["", ".", cookie[:-1], cookie + "0", f"{later}.{signature}", f"{expiry}.{'0' * 64}", f"0{expiry}.{signature}", f"{expiry}.{signature.upper()}",
               f"-{expiry}.{signature}", "9" * 5000, f"{expiry}.é", f"٣.{signature}", auth.Auth(sign_in.derive("other", KEY)).new_cookie(),
               auth.Auth(sign_in.derive(PASSWORD, KEY + "x")).new_cookie()]
        for value in bad:
            self.assertEqual(door.signed_in([value]), (False, False), value)
        self.assertEqual(door.signed_in([*bad[:3], cookie]), (True, False))
        now[0] += auth.DAY + 1
        self.assertEqual(door.signed_in([cookie]), (True, True))
        now[0] += 29 * auth.DAY
        self.assertEqual(door.signed_in([cookie]), (False, False))

    def test_a_cookie_older_than_a_day_is_renewed(self):
        self.engine()
        page = self.inside(PASSWORD)
        cookie = self.sign_in()
        self.assertEqual(call(self.first, "/api/servers", cookie=cookie).cookie, "")
        page.site.auth.clock = lambda: time.time() + 2 * auth.DAY
        fresh = call(self.first, "/api/servers", cookie=f"theme=dark; {cookie}; unraid_abc=1").cookie
        self.assertNotEqual(fresh, cookie)
        page.site.auth.clock = lambda: time.time() + 31 * auth.DAY
        self.assertEqual(call(self.first, "/api/servers", cookie=fresh).status, 200)
        self.assertEqual(call(self.first, "/api/servers", cookie=cookie).status, 401)

    def test_without_a_password_it_is_open_as_today(self):
        self.engine()
        self.page()
        self.assertFalse(call(self.first, "/api/hello").data["password"])
        self.assertEqual(self.tiles()[0]["state"], "lobby")
        reply = call(self.first, "/api/sign-in", {"password": "any"})
        self.assertEqual((reply.status, reply.cookie), (200, ""))


class Starting(Case):
    def stays_down(self, reason, code=1, **more):
        page = start_page(self.first, self.folder / "0.sock", **more)
        self.assertEqual(page.wait(10), code)
        said = self.end(page)
        self.assertRegex(said, reason)
        self.assertEqual(said.count("\n"), 1, said)

    def test_a_broken_hand_over_never_opens_the_page(self):
        good = sign_in.derive(PASSWORD, KEY)
        for given in (b"", b"{}", b"[]", b"null", good[:-5], good.replace(b'"salt": "', b'"salt": "00')):
            self.stays_down("sign-in values are not complete", handed_over=given)
        self.stays_down("sign-in values did not arrive", WARHOST_SIGN_IN_FD="77")

    def test_it_does_not_run_with_a_secret_or_as_root_or_without_a_port(self):
        self.stays_down("the login, the key or the password", EUGEN_DEDICATED_KEY=KEY)
        self.stays_down("the login, the key or the password", WEB_PASSWORD="x")
        self.stays_down("not a port", WARHOST_WEB_PORT="70000")
        with socket.socket() as taken:
            taken.bind(("0.0.0.0", self.first))
            taken.listen()
            self.stays_down("already in use", code=3)
        # Root in a namespace of its own cannot become anybody else.
        if shutil.which("unshare") and subprocess.run(["unshare", "-r", "true"], capture_output=True).returncode == 0:
            self.stays_down("could not give up its root rights", starter=("unshare", "-r", sys.executable))

    def test_a_sign_in_needs_the_eugen_key(self):
        for password, key in (("", KEY), (PASSWORD, "")):
            with self.assertRaises(ValueError):
                sign_in.derive(password, key)


class WhoMayAsk(Case):
    OWN = ("192.168.1.5", "192.168.1.5:11400", "[::1]:11400", "[fd00::5]", "localhost:11400", "tower", "Tower:11400", "tower.local", "TOWER.LOCAL.",
           "nas.home.arpa", "x.internal", "tower.tail1234.ts.net", "a.lan", "a.home")
    FOREIGN = ("", "example.com", "example.com:11400", "local.example.com", "192.168.1.5.example.com", "evillocal.co", "x.local.evil.com", "a b", "tower/x",
               "tower:port", "[::1", "::1", "user@tower", "xts.net", "1.2.3.4.5", "tower\t")

    def test_names(self):
        for host in self.OWN:
            self.assertTrue(auth.is_own_name(host), host)
        for host in self.FOREIGN:
            self.assertFalse(auth.is_own_name(host), host)

    def test_a_foreign_name_gets_one_sentence_without_a_password(self):
        engine = self.engine()
        self.inside()
        reply = call(self.first, "/", Host="warno.example.com")
        self.assertEqual(reply.status, 403)
        self.assertIn(b"Set a WebUI password to use this address.", reply.raw)
        self.assertNotIn(b"example.com", reply.raw)
        for path in ("/api/hello", "/api/servers", f"/api/s/{self.first}/state"):
            self.refused(call(self.first, path, Host="warno.example.com"), 403, "needs_password")
        foreign = {"Host": "warno.example.com", "Origin": "http://warno.example.com"}
        self.refused(call(self.first, f"/api/s/{self.first}/stop", {"when": "now"}, **foreign), 403, "needs_password")
        self.assertEqual(call(self.first, "/", Host=None).status, 403)
        self.assertEqual(engine.asked, [])
        self.assertEqual(call(self.first, "/", Host="tower:11400").status, 200)

    def test_with_a_password_every_name_works(self):
        self.engine()
        self.inside(PASSWORD)
        reply = call(self.first, "/api/sign-in", {"password": PASSWORD}, Host="warno.example.com", Origin="https://warno.example.com")
        self.assertEqual(reply.status, 200)
        self.assertEqual(call(self.first, "/api/servers", cookie=reply.cookie, Host="warno.example.com").status, 200)

    def test_a_change_must_come_from_this_page(self):
        engine = self.engine()
        self.inside()
        stop, body = f"/api/s/{self.first}/stop", {"when": "now"}
        own = f"http://127.0.0.1:{self.first}"
        for wrong in ({"X-WARHOST-Request": None}, {"X-WARHOST-Request": "2"}, {"Origin": None}, {"Origin": ""}, {"Origin": "null"},
                      {"Origin": "http://127.0.0.1"}, {"Origin": "http://127.0.0.1:1"}, {"Origin": "http://evil.example"}, {"Origin": own + "/"},
                      {"Origin": "ftp" + own[4:]}):
            self.refused(call(self.first, stop, body, **wrong), 403, "not_from_page")
        for kind in (None, "text/plain", "application/x-www-form-urlencoded"):
            self.refused(call(self.first, stop, body, Content_Type=kind), 415, "unreadable")
        self.assertEqual(engine.asked, [])
        self.assertEqual(call(self.first, stop, body, Content_Type="application/json; charset=utf-8").status, 200)
        self.assertEqual(engine.asked, [{"when": "now", "command": "stop"}])

    def test_wrong_methods_and_addresses(self):
        engine = self.engine()
        self.inside()
        own = f"/api/s/{self.first}"
        self.refused(call(self.first, own + "/stop"), 405, "wrong_method")
        self.refused(call(self.first, own + "/state", {}), 405, "wrong_method")
        self.refused(call(self.first, "/", {}), 405, "wrong_method")
        for path in ("/api", "/api/", "/api/s/", own, own + "/", own + "/state/", own + "/explode", own + "/State", "/api/s/0/state", "/api/s/0" + str(self.first) + "/state",
                     "/api/s/%D9%A3/state", "/api/lobby", "/index.html", "/server.py", "/../server.py", "/fonts/", "/fonts/../server.py",
                     "/%2e%2e/server.py", "http://x/"):
            self.assertEqual(call(self.first, path).status, 404, path)
        self.refused(call(self.first, "/api/s/65000/state"), 404, "unknown")
        self.refused(call(self.first, "/api/s/65000/start", {}), 404, "unknown")
        for method in ("PUT", "DELETE", "OPTIONS", "TRACE", "CONNECT"):
            self.assertEqual(call(self.first, own + "/state", method=method).status, 501, method)
        self.assertEqual(engine.asked, [])


class Bodies(Case):
    def setUp(self):
        super().setUp()
        self.asked = self.engine().asked
        self.inside()
        self.path = f"/api/s/{self.first}/save"
        self.head = (f"POST {self.path} HTTP/1.1\r\nHost: 127.0.0.1:{self.first}\r\nOrigin: http://127.0.0.1:{self.first}\r\n"
                     "X-WARHOST-Request: 1\r\nContent-Type: application/json\r\n")

    def test_not_what_it_should_be(self):
        for body in (b"", b"{", b"[]", b"null", b'"x"', b"\xff\xfe", b'{"lobby": NaN}', b"[" * 200000, b'{"a":' * 40000, b"{}x", b'{"a": ' + b"1" * 5000 + b"}"):
            self.refused(call(self.first, self.path, body), 400, "unreadable")
        self.refused(call(self.first, self.path, b'{"lobby": {"serverName": "\\ud800"}, "revision": "x"}'), 400, "unreadable")
        self.assertEqual(self.asked, [])

    def test_too_large(self):
        self.refused(call(self.first, self.path, b" " * (handler.BODY_LIMIT + 1)), 413, "unreadable")
        self.assertIn(b"413", raw_call(self.first, f"{self.head}Content-Length: 99999999999\r\n\r\n".encode()).split(b"\r\n")[0])
        self.assertEqual(self.asked, [])

    def test_lengths_that_lie(self):
        for lines in ("Content-Length: 2\r\nContent-Length: 3\r\n", "Content-Length: -1\r\n", "Content-Length: +2\r\n", "Content-Length: x\r\n",
                      "Transfer-Encoding: chunked\r\n", "Content-Length: 2\r\nTransfer-Encoding: chunked\r\n", "Content-Length: " + "1" * 5000 + "\r\n"):
            got = raw_call(self.first, f"{self.head}{lines}\r\n{{}}GET /api/hello HTTP/1.1\r\nHost: x\r\n\r\n".encode(), finish=True)
            self.assertTrue(got.startswith(b"HTTP/1.1 400 "), lines)
            self.assertEqual(got.count(b"HTTP/1.1 "), 1, "what follows must not be read as another request")
        self.assertEqual(self.asked, [])

    def test_cut_off(self):
        head = f"{self.head}Content-Length: 500\r\n\r\n".encode()
        self.assertEqual(raw_call(self.first, head + b'{"lobby"', finish=True), b"")
        with mock.patch.object(handler, "BODY", 0.3):
            self.assertIn(b"408", raw_call(self.first, head + b'{"lobby"').split(b"\r\n")[0])
        self.assertEqual(self.asked, [])
        self.assertEqual(call(self.first, "/api/hello").status, 200)

    def test_no_http_at_all(self):
        for data in (b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03\r\n\r\n", b"hello\r\n\r\n", b"GET /api/", b"GET /\r\n", b"GET / HTTP/9.9\r\n\r\n", b"GET /" + b"x" * 70000 + b" HTTP/1.1\r\n\r\n",
                     b"GET / HTTP/1.1\r\n" + b"X: 1\r\n" * 300 + b"\r\n", b"GET / HTTP/1.1\r\nX: " + b"x" * 70000 + b"\r\n\r\n"):
            got = raw_call(self.first, data, finish=True)
            self.assertTrue(got.startswith(b"HTTP/1.1 400 "), (data[:30], got[:100]))
            self.assertIn(b"Content-Security-Policy", got)
        self.assertEqual(raw_call(self.first, b"\r\n", finish=True).count(b"HTTP/"), 0)


class Connections(Case):
    def test_one_connection_serves_many_requests(self):
        self.engine()
        self.inside()
        connection = http.client.HTTPConnection("127.0.0.1", self.first, timeout=10)
        self.addCleanup(connection.close)
        ports = set()
        for path in ("/", "/api/hello", "/api/servers", "/nothing", f"/api/s/{self.first}/state") * 3:
            connection.request("GET", path)
            connection.getresponse().read()
            ports.add(connection.sock.getsockname()[1])
        self.assertEqual(len(ports), 1)
        two = b"GET /api/hello HTTP/1.1\r\nHost: tower\r\n\r\nGET /api/hello HTTP/1.1\r\nHost: tower\r\nConnection: close\r\n\r\n"
        self.assertEqual(raw_call(self.first, two).count(b"HTTP/1.1 200"), 2)

    def test_a_visitor_who_sends_byte_by_byte_is_dropped(self):
        self.engine()
        with mock.patch.object(handler, "IDLE", 1):
            self.inside()
            with socket.create_connection(("127.0.0.1", self.first)) as sock:
                begin = time.monotonic()
                with self.assertRaises(OSError):
                    for byte in b"GET / HTTP/1.1\r\nX-Slow: " + b"y" * 1000:
                        sock.sendall(bytes([byte]))
                        time.sleep(0.05)
                self.assertLess(time.monotonic() - begin, 3)

    def test_half_open_connections_leave_room_for_others(self):
        self.engine()
        page = self.inside()
        crowd = [socket.create_connection(("127.0.0.1", self.first), source_address=("127.0.0.2", 0)) for _ in range(300)]
        for sock in crowd[::2]:
            with contextlib.suppress(OSError):
                sock.sendall(b"GET /api/")
        wait_until(lambda: len(page.open) == handler.MOST_OPEN_PER_ADDRESS)
        reply = call(self.first, "/api/servers", source="127.0.0.3")
        self.assertEqual(reply.status, 200)
        for sock in crowd:
            sock.close()
        wait_until(lambda: not page.open)
        self.assertEqual(call(self.first, "/api/hello", source="127.0.0.2").status, 200)

    def test_many_visitors_at_once(self):
        self.engine()
        self.page()
        failed = []

        def visitor():
            for _ in range(20):
                try:
                    if call(self.first, f"/api/s/{self.first}/state").status != 200:
                        failed.append("status")
                except OSError as problem:
                    failed.append(repr(problem))
        crowd = [threading.Thread(target=visitor) for _ in range(40)]
        for one in crowd:
            one.start()
        for one in crowd:
            one.join()
        self.assertEqual(failed, [])


class Files(Case):
    def test_only_listed_files_and_only_what_changed(self):
        self.engine()
        self.inside()
        plain = (REPO / "webui/scenarios.json").read_bytes()
        reply = call(self.first, "/scenarios.json")
        self.assertEqual((reply.raw, reply.headers["Content-Encoding"]), (plain, None))
        packed = call(self.first, "/scenarios.json", Accept_Encoding="gzip, deflate, br")
        self.assertEqual((gzip.decompress(packed.raw), packed.headers["Vary"]), (plain, "Accept-Encoding"))
        self.assertLess(len(packed.raw), len(plain) / 3)
        self.assertNotEqual(packed.headers["ETag"], reply.headers["ETag"])
        self.assertIsNone(call(self.first, "/scenarios.json", Accept_Encoding="gzip;q=0").headers["Content-Encoding"])
        again = call(self.first, "/scenarios.json", Accept_Encoding="gzip", If_None_Match=f'"old", W/{packed.headers["ETag"]}')
        self.assertEqual((again.status, again.raw), (304, b""))
        self.assertEqual(call(self.first, "/scenarios.json", If_None_Match='"old"').status, 200)
        head = call(self.first, "/", method="HEAD")
        self.assertEqual((head.status, head.raw), (200, b""))
        self.assertGreater(int(head.headers["Content-Length"]), 1000)

    def test_a_folder_with_all_files(self):
        for name in ("index.html", "app.css", "themes.css", "look.js", "other.js", "scenarios.json", "server.py", "secret.woff2"):
            (self.folder / name).write_text(name)
        for name in ("fonts/plain.woff2", "fonts/licence.txt", "js/main.js", "js/notes.md", "maps/index.json", "icons/default.svg", "secrets/key.json"):
            (self.folder / name).parent.mkdir(exist_ok=True)
            (self.folder / name).write_text("something")
        found = files.load(self.folder)
        self.assertEqual(set(found), {"/", "/app.css", "/themes.css", "/look.js", "/scenarios.json", "/fonts/plain.woff2", "/js/main.js", "/maps/index.json",
                                      "/icons/default.svg"})

    def test_every_answer_has_the_safety_headers(self):
        self.engine()
        self.inside()
        for reply in (call(self.first, "/"), call(self.first, "/no"), call(self.first, "/api/hello"), call(self.first, "/", Host="example.com"),
                      call(self.first, "/", method="PUT"), call(self.first, "/api/forget", b"")):
            self.assertEqual(reply.headers["Content-Security-Policy"], answers.POLICY)
            self.assertEqual(reply.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(reply.headers["Referrer-Policy"], "no-referrer")
            self.assertIsNone(reply.headers["Access-Control-Allow-Origin"])


class TheEngine(Case):
    def test_every_command_and_only_its_fields(self):
        engine = self.engine()
        self.inside()
        own = f"/api/s/{self.first}/"
        state = call(self.first, own + "state").data
        self.assertEqual((state["state"], state["players"]), ("lobby", 0))
        lobby = {"serverName": "Neuer Name ü ☃ 😀"}
        saved = call(self.first, own + "save", {"lobby": lobby, "revision": state["revision"], "command": "stop", "path": "/etc"})
        self.assertEqual(saved.data["saved"]["serverName"], lobby["serverName"])
        self.assertEqual(engine.asked[-1], {"lobby": lobby, "revision": state["revision"], "command": "save"})
        self.refused(call(self.first, own + "save", {"lobby": lobby, "revision": state["revision"]}), 409, "changed_elsewhere")
        reply = call(self.first, own + "save", {"lobby": {"serverName": ""}, "revision": saved.data["revision"]})
        self.assertEqual((reply.status, reply.data["error"]), (422, "Server name is empty."))
        engine.players = 2
        self.assertTrue(call(self.first, own + "stop", {"when": "empty"}).data["stops_when_empty"])
        self.assertFalse(call(self.first, own + "keep_running", {}).data["stops_when_empty"])
        self.assertTrue(call(self.first, own + "restart", {"when": "empty"}).data["restart_asked"])
        self.assertFalse(call(self.first, own + "keep_running", {}).data["restart_asked"])
        self.assertEqual({mod["latest"] is None for mod in call(self.first, own + "check_mods", {}).data["mods"]}, {False})
        self.assertEqual(call(self.first, own + "mod", {"id": "3811913066", "mode": "pin", "version": 26}).data["mods"][0]["mode"], "pin")
        self.assertEqual(call(self.first, own + "stop", {"when": "now"}).data["state"], "stopping")
        wait_until(lambda: call(self.first, own + "state").data["state"] == "stopped")
        self.assertEqual(call(self.first, own + "start", {}).data["state"], "starting")
        wait_until(lambda: call(self.first, own + "state").data["state"] == "lobby")
        self.assertEqual(call(self.first, own + "restart", {}).data["state"], "starting")

    def test_slow_broken_and_missing(self):
        engine = self.engine()
        self.inside()
        own = f"/api/s/{self.first}/state"
        engine.mood = "slow"
        self.assertEqual(call(self.first, own).status, 200)
        with mock.patch.dict(control.SECONDS, state=0.5):
            engine.mood = "silent"
            self.refused(call(self.first, own), 504, "silent")
        for mood in ("cut", "nonsense", "other", "huge"):
            engine.mood = mood
            self.refused(call(self.first, own), 502, "nonsense")
        engine.mood = "refuse"
        self.assertEqual(call(self.first, own).data["error"], "The disk is full.")
        self.assertEqual(self.tiles()[0]["state"], "no_answer")
        engine.close()
        self.refused(call(self.first, own), 503, "no_engine")
        self.assertEqual(self.tiles()[0]["state"], "no_answer")
        self.assertEqual(call(self.first, "/").status, 200)
        self.engine(state="stopped")
        self.assertEqual(self.tiles()[0]["state"], "stopped")

    def test_a_silent_engine_does_not_hold_up_the_other_tiles(self):
        """After six seconds without an answer the browser takes the whole page for gone."""
        self.engine().mood = "silent"
        self.engine(1)
        self.page(0)
        self.page(1)
        self.wait_for_tile(1, "lobby")
        begin = time.monotonic()
        self.assertEqual({number: tile["state"] for number, tile in self.tiles().items()}, {0: "no_answer", 1: "lobby"})
        self.assertLess(time.monotonic() - begin, 4)

    def test_the_log_stays_short_and_keeps_secrets(self):
        self.engine().mood = "nonsense"
        page = self.page(0, PASSWORD)
        cookie = self.sign_in()
        for _ in range(30):
            call(self.first, f"/api/s/{self.first}/state", cookie=cookie)
            call(self.first, "/secret-address")
        raw_call(self.first, b"\x00\r\n\r\n", finish=True)
        said = self.end(page)
        self.assertEqual(said.count("\n"), 1, said)
        for secret in (KEY, PASSWORD, cookie, "secret-address"):
            self.assertNotIn(secret, said)

    def test_a_refusal_while_the_container_stops_is_no_line_in_the_log(self):
        """PID 1 refuses everything then, also what the page asks on its own."""
        path, lines = str(self.folder / "leaving.sock"), []
        leaving = pid_1_control.refusal("The container is being stopped.", "called_off")
        pid_1_control.Control(path, None, {os.getuid()}, lambda request: request.answer(leaving))
        with mock.patch.object(log, "say", lines.append), mock.patch.object(log, "_last", {}):
            for servers in (None, []):
                with self.assertRaises(control.Trouble) as refused:
                    control.Control(path).neighbours(servers)
                self.assertEqual((str(refused.exception), refused.exception.code), ("The container is being stopped.", "called_off"))
        self.assertEqual(lines, [])

    def test_one_line_per_kind_and_minute(self):
        now, lines = [0], []
        with mock.patch.object(log, "say", lines.append), mock.patch.object(log, "_last", {}):
            for second in range(0, 121, 10):
                now[0] = second
                log.now_and_then("a", "a", clock=lambda: now[0])
            log.now_and_then("b", "b", clock=lambda: now[0])
        self.assertEqual(len(lines), 4)

    def test_a_fault_of_the_page_is_one_sentence(self):
        self.engine()
        page, lines = self.inside(), []
        with mock.patch.object(page.site, "engine", None), mock.patch.object(log, "say", lines.append), mock.patch.object(log, "_last", {}):
            self.refused(call(self.first, "/api/servers"), 500, "page_error")
        self.assertRegex(lines[0], r"AttributeError in routes\.py line \d+")


@unittest.skipUnless(os.geteuid() == 0 and pathlib.Path("/server/webui").is_dir(), "needs root in the WARHOST image, see docs/TESTING.md")
class InTheImage(Case):
    def test_it_gives_up_every_right_and_still_works_on_port_80(self):
        user = pwd.getpwnam(server.USER)
        self.engine()
        os.chmod(self.folder, 0o755)
        os.chown(self.folder / "0.sock", 0, user.pw_gid)
        os.chmod(self.folder / "0.sock", 0o660)
        page = start_page(80, self.folder / "0.sock", PASSWORD)
        self.addCleanup(self.end, page)
        wait_until(lambda: self.is_up(80))
        cookie = call(80, "/api/sign-in", {"password": PASSWORD}, Host="tower", Origin="http://tower").cookie
        self.assertEqual(call(80, "/api/s/80/state", cookie=cookie).data["state"], "lobby")
        rights = dict(line.split(":\t", 1) for line in pathlib.Path(f"/proc/{page.pid}/status").read_text().splitlines())
        self.assertEqual((set(rights["Uid"].split()), set(rights["Gid"].split()), rights["Groups"].strip()), ({str(user.pw_uid)}, {str(user.pw_gid)}, ""))
        self.assertEqual((int(rights["CapEff"], 16), int(rights["CapPrm"], 16)), (0, 0))

    def test_without_its_user_it_does_not_run(self):
        users = pathlib.Path("/etc/passwd")
        before = users.read_text()
        self.addCleanup(users.write_text, before)
        users.write_text("".join(line for line in before.splitlines(True) if not line.startswith(server.USER)))
        page = start_page(80, self.folder / "0.sock")
        self.assertEqual(page.wait(10), 1)
        self.assertIn("could not give up its root rights", self.end(page))


class Program(http.server.BaseHTTPRequestHandler):
    """Some other program on a port where a neighbour could be."""
    answers = {}

    def do_GET(self):
        self.server.seen.append((self.path, dict(self.headers)))
        status, body = self.server.answers.get(self.path, (404, b'{"error": "Not found."}'))
        if callable(body):
            body = body()
        self.send_response(status)
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *_args):
        pass


class Others(Case):
    def program(self, number, answers=(), name="other"):
        kind = type("Named", (Program,), {"server_version": name})
        program = http.server.ThreadingHTTPServer(("127.0.0.1", self.first + number), kind)
        program.answers, program.seen, program.daemon_threads = dict(answers), [], True
        threading.Thread(target=program.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(program.server_close)
        self.addCleanup(program.shutdown)
        return program

    def says_hello(self, number, password=False):
        return {"/api/hello": (200, json.dumps({"warhost": "1.30", "port": self.first + number, "password": password}).encode())}

    def test_none(self):
        self.engine()
        self.page()
        self.assertEqual(list(self.tiles()), [0])

    def test_five_servers_and_a_sixth(self):
        engines = [self.engine(number, "lobby" if number == 0 else "stopped") for number in range(6)]
        for number in range(6):
            self.page(number, PASSWORD, wait=False)
        for number in range(6):
            wait_until(lambda: self.is_up(self.first + number))
        cookie = self.sign_in(4)
        wait_until(lambda: [tile["state"] for tile in self.tiles(cookie).values()] == ["lobby"] + ["stopped"] * 4, 20)
        tiles = self.tiles(cookie)
        self.assertEqual([number for number, tile in tiles.items() if tile["self"]], [0])
        self.assertEqual(tiles[2]["lobby"]["players"], 20)
        self.assertEqual(tiles[2]["game_port"], self.first + 2 - 1000)
        started = call(self.first, f"/api/s/{self.first + 2}/start", {}, cookie)
        self.assertEqual((started.status, started.data["state"]), (200, "starting"))
        self.assertIn(self.tiles(cookie)[2]["state"], ("starting", "lobby"), "the tile must follow at once")
        self.assertEqual([entry["command"] for entry in engines[1].asked if entry["command"] != "state"], [])
        full = call(self.first, f"/api/s/{self.first + 2}/state", cookie=cookie).data
        self.assertEqual(full["ports"]["page"], self.first + 2)
        self.refused(call(self.first, f"/api/s/{self.first + 2}/save", {"lobby": {}, "revision": "old"}, cookie), 409, "changed_elsewhere")
        # The other one checks for itself, and hands nothing on a second time.
        self.refused(call(self.first + 2, f"/api/s/{self.first + 1}/state", cookie=cookie, X_WARHOST_Passed_On="1"), 404, "unknown")

    def test_one_that_goes_away_is_remembered_and_can_be_forgotten(self):
        engine, _ = self.engine(0), self.engine(1)
        first, second = self.page(0), self.page(1)
        self.wait_for_tile(1, "lobby")
        self.end(second)
        self.assertEqual(self.tiles()[1]["state"], "lobby", "a page that is only started again is not worth a word")
        self.refused(call(self.first, f"/api/s/{self.first + 1}/start", {}), 503, "away")
        tile = self.wait_for_tile(1, "away", seconds=25)
        self.assertEqual((tile["lobby"]["serverName"], tile["game_port"]), ("Quick 2v2 | Jungle Law", self.first + 1 - 1000))
        self.assertNotIn("players", tile)
        self.end(first)
        self.page(0)
        self.assertEqual(self.wait_for_tile(1, "away")["lobby"]["map"], "RDPort_JungleLaw_2v2_CONQ")
        self.refused(call(self.first, "/api/forget", {"port": "x"}), 400, "unreadable")
        self.refused(call(self.first, "/api/forget", {"port": self.first}), 404, "unknown")
        self.assertEqual(call(self.first, "/api/forget", {"port": self.first + 1}).status, 200)
        self.assertEqual(list(self.tiles()), [0])
        self.assertEqual(engine.neighbours, [])
        self.page(1)
        self.wait_for_tile(1, "lobby", seconds=20)

    def test_an_older_warhost(self):
        self.engine()
        self.program(1, name="WARHOST")
        page = self.inside()
        page.site.neighbours.scan([])
        self.assertEqual(self.tiles()[1]["state"], "older")
        self.refused(call(self.first, f"/api/s/{self.first + 1}/state"), 409, "older")

    def test_slow(self):
        self.engine()
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.program(1, {**self.says_hello(1), f"/api/s/{self.first + 1}/state": (200, lambda: gate.wait(20) and b"{}")})
        page = self.inside()
        threading.Thread(target=page.site.neighbours.scan, args=([],), daemon=True).start()
        wait_until(lambda: page.site.neighbours.known)
        begin = time.monotonic()
        self.assertEqual(self.tiles()[1]["state"], "asking")
        self.assertEqual(self.tiles()[0]["state"], "lobby")
        self.assertLess(time.monotonic() - begin, 3, "one slow server must not hold up the page")
        with mock.patch.dict(control.SECONDS, state=-1):
            self.refused(call(self.first, f"/api/s/{self.first + 1}/state"), 504, "no_answer")
        self.wait_for_tile(1, "no_answer")

    def test_nonsense(self):
        self.engine()
        state = f"/api/s/{self.first + 1}/state"
        good = json.dumps(self.engine(1).snapshot()).encode()
        program = self.program(1, {**self.says_hello(1), state: (200, good)})
        for number, hello in enumerate((b"<html>", b"[]", b"[" * 100000, b'{"warhost": "1.30"}', b'{"warhost": 1, "port": %d, "password": true}' % (self.first + 4),
                                        b'{"warhost": "1.30", "port": 1, "password": true}'), 2):
            self.program(number, {"/api/hello": (200, hello)})
        page = self.inside()
        page.site.neighbours.scan([])
        self.assertEqual({number: tile["state"] for number, tile in self.tiles().items()}, {0: "lobby", 1: "lobby"}, "other programs are not servers")
        with mock.patch.object(neighbours, "PATIENCE", -1):
            for status, body in ((200, b"<html>"), (200, b"[]"), (200, b'{"ok": true, "state": 5}'), (500, b""), (200, b"x" * neighbours.LIMIT * 2), (200, b"[" * 100000)):
                program.answers[state] = (status, body)
                self.refused(call(self.first, state), 502, "nonsense")
                page.site.neighbours.refresh([], 0, 5)
                self.assertEqual(self.tiles()[1]["state"], "no_answer")
        odd = {"ok": True, "state": "lobby", "running": [], "saved": {"serverName": {"a": 1}, "map": "x" * 9999, "players": 4, "mods": [1, "2"], "extra": 1}, "ports": 5}
        program.answers[state] = (200, json.dumps(odd).encode())
        page.site.neighbours.refresh([], 0, 5)
        self.assertEqual(self.tiles()[1]["lobby"], {"serverName": None, "map": None, "players": 4, "mods": ["2"]})

    def test_the_cookie_goes_only_where_it_is_needed(self):
        self.engine()
        open_one, closed_one = self.program(1, self.says_hello(1, False)), self.program(2, self.says_hello(2, True))
        page = self.inside(PASSWORD)
        cookie = self.sign_in()
        page.site.neighbours.scan([cookie.partition("=")[2]])
        for number in (1, 2):
            call(self.first, f"/api/s/{self.first + number}/stop", {"when": "now"}, f"unraid_session=private; {cookie}")
        self.assertEqual({headers.get("Cookie") for _, headers in open_one.seen}, {None})
        self.assertEqual({headers.get("Cookie") for _, headers in closed_one.seen}, {None, cookie})
        last = closed_one.seen[-1][1]
        self.assertEqual((last["Origin"], last["X-WARHOST-Request"], last["Content-Type"]), (f"http://127.0.0.1:{self.first + 2}", "1", "application/json"))

    def test_a_late_answer_does_not_bring_back_the_old_state(self):
        others = neighbours.Neighbours(self.first, False, ())
        one, engine = neighbours.Neighbour(self.first + 1), self.engine(1)
        others._note_answer(one, engine.do({"command": "stop", "when": "now"}), 10)
        others._note_answer(one, {**engine.snapshot(), "state": "lobby"}, 9)
        self.assertEqual(one.shown(20)["state"], "stopping")

    def test_an_open_page_does_not_show_what_another_protects(self):
        self.engine(0), self.engine(1)
        self.page(1, PASSWORD)
        cookie = self.sign_in(1)
        page = self.inside()
        page.site.neighbours.scan([cookie.partition("=")[2]])
        self.assertEqual(self.tiles(cookie)[1], {"port": self.first + 1, "self": False, "state": "locked"})
        self.refused(call(self.first, f"/api/s/{self.first + 1}/state", cookie=cookie), 403, "locked")

    def test_what_pid_1_remembers_is_not_lost_while_it_cannot_be_asked(self):
        others = neighbours.Neighbours(self.first, False, (), control.Control(str(self.folder / "0.sock")))
        others.scan([])
        others._note_answer(others.known.setdefault(self.first + 2, neighbours.Neighbour(self.first + 2)), {"state": "stopped", "saved": {}, "ports": {}}, 1)
        engine = self.engine()
        engine.neighbours = [{"port": self.first + 1, "lobby": {"map": "x"}}]
        others._remember()
        self.assertEqual(len(engine.neighbours), 1, "it was written over before it was read")
        others.scan([])
        others._remember()
        self.assertEqual([entry["port"] - self.first for entry in engine.neighbours], [1, 2])
        self.assertTrue(all(memory.is_neighbour(entry) for entry in engine.neighbours), "PID 1 would refuse this")

    def test_no_more_questions_at_once_than_pid_1_takes(self):
        self.assertLess(control.MOST_AT_ONCE, pid_1_control.MOST_VISITORS)
        self.assertGreater(control.SECONDS["restart"], pid_1_control.ANSWER_TIME)
        self.engine().mood = "slow"
        with mock.patch.object(control, "MOST_AT_ONCE", 1):
            asker = control.Control(str(self.folder / "0.sock"))
        begin = time.monotonic()
        two = [threading.Thread(target=asker.ask, args=("state",)) for _ in range(2)]
        [one.start() for one in two], [one.join() for one in two]
        self.assertGreater(time.monotonic() - begin, 2.9)


def measure():
    """Numbers for docs/EVIDENCE.md. The visitor and the stand-ins for PID 1 are other processes than the pages."""
    first = free_block()

    def memory(pid):
        """What this page costs on its own, in MB. Swap counts, because a busy machine moves idle pages there."""
        text = pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text()
        return sum(int(line.split()[1]) for line in text.splitlines() if line.startswith(("Private_Clean:", "Private_Dirty:", "SwapPss:"))) / 1024

    def cpu(pid):
        return sum(map(int, pathlib.Path(f"/proc/{pid}/stat").read_text().rpartition(") ")[2].split()[11:13])) / os.sysconf("SC_CLK_TCK")

    def fetch(connection, path, cookie):
        connection.request("GET", path, headers={"Cookie": cookie, "Accept-Encoding": "gzip"})
        reply = connection.getresponse()
        return reply.status, reply.read()

    with tempfile.TemporaryDirectory(prefix="warhost-page-") as folder:
        starts = []
        for _ in range(10):
            begin = time.monotonic()
            page = start_page(first, pathlib.Path(folder, "none"))
            wait_until(lambda: Case.is_up(first))
            call(first, "/api/hello")
            starts.append(time.monotonic() - begin)
            Case.end(page)
        print(f"start-up to the first answer: middle {statistics.median(starts) * 1000:.0f} ms, worst {max(starts) * 1000:.0f} ms")

        engines = os.fork()
        if not engines:
            for number in range(5):
                Engine(pathlib.Path(folder, f"{number}.sock"), number, "lobby" if number < 2 else "stopped", page_port=first + number)
            signal.pause()
        pages = [start_page(first + number, pathlib.Path(folder, f"{number}.sock"), PASSWORD,
                            WARHOST_PAGE_PORTS=f"{first}-{first + 9}") for number in range(5)]
        try:
            for number in range(5):
                wait_until(lambda: Case.is_up(first + number))
            time.sleep(7)
            print("memory at rest, MB each:", *(f"{memory(page.pid):.1f}" for page in pages))
            cookie = call(first, "/api/sign-in", {"password": PASSWORD}).cookie
            before, begin, took = [cpu(page.pid) for page in pages], time.monotonic(), []
            browsers = [http.client.HTTPConnection("127.0.0.1", first + number) for number in range(5)]
            while time.monotonic() - begin < 30:
                for number, browser in enumerate(browsers):
                    for path in ("/api/servers", f"/api/s/{first + number}/state"):
                        start = time.monotonic()
                        status, _ = fetch(browser, path, cookie)
                        took.append(time.monotonic() - start)
                        assert status == 200
                time.sleep(2)
            spent = [cpu(page.pid) - old for page, old in zip(pages, before)]
            print(f"five servers, one open page each, two requests every 2 s for 30 s: {len(took)} requests, middle {statistics.median(took) * 1000:.1f} ms, "
                  f"worst {max(took) * 1000:.0f} ms, {100 * sum(spent) / 30 / 5:.2f} % of a core each")
            print("memory while polled, MB each:", *(f"{memory(page.pid):.1f}" for page in pages))

            for path in ("/api/hello", "/api/servers", f"/api/s/{first}/state", f"/api/s/{first + 1}/state", "/scenarios.json"):
                counts = []

                def visitor():
                    browser, end, count = http.client.HTTPConnection("127.0.0.1", first), time.monotonic() + 4, 0
                    while time.monotonic() < end:
                        assert fetch(browser, path, cookie)[0] == 200
                        count += 1
                    counts.append(count)
                crowd = [threading.Thread(target=visitor) for _ in range(8)]
                for one in crowd:
                    one.start()
                for one in crowd:
                    one.join()
                print(f"{path.replace(str(first + 1), '<neighbour>').replace(str(first), '<own>')}: {sum(counts) / 4:.0f} requests per second, 8 connections")
            print(f"memory after that: {memory(pages[0].pid):.1f} MB")
        finally:
            for page in pages:
                Case.end(page)
            os.kill(engines, signal.SIGKILL)
            os.waitpid(engines, 0)


if __name__ == "__main__":
    measure() if "--measure" in sys.argv else unittest.main()
