#!/usr/bin/env python3
"""The page's backend against a stand-in for PID 1. Runs offline on this machine, without a container.

    python3 tests/page_backend_test.py             all tests, about a minute
    python3 tests/page_backend_test.py --measure   five servers and five open pages: speed, memory, start-up time

Some of them put the page's side against the real warhost/control.py.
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
from warhost import sign_in
from webui import answers, auth, control, files, handler, log, others, server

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
    """`first` is the port of the page, and the ports after it are where other containers could be. `game` is the first game port."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-page-")
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.first = free_block()
        self.game = self.first - 1000

    def at(self, number, name="state"):
        """An address of one of the five servers."""
        return f"/api/s/{self.game + number}/{name}"

    def engine(self, *states, container=0, **more):
        engine = Engine(self.folder / f"{container}.sock", *states, page_port=self.first + container, **more)
        self.addCleanup(engine.close)
        return engine

    def page(self, password="", container=0, wait=True, **more):
        """The page of one container as its own process, the way PID 1 starts it."""
        page = start_page(self.first + container, self.folder / f"{container}.sock", password,
                          WARHOST_PAGE_PORTS=f"{self.first}-{self.first + 9}", **more)
        self.addCleanup(self.end, page)
        if wait:
            wait_until(lambda: self.is_up(self.first + container))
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

    def inside(self, password=""):
        """The page inside this process, so that its limits and clocks can be changed. It looks for other containers only when it is told to."""
        environment = {"WARHOST_VERSION": "1.30", "WARHOST_CONTROL": str(self.folder / "0.sock"), "WARHOST_PAGE_PORTS": f"{self.first}-{self.first + 9}"}
        if password:
            (self.folder / "sign-in").write_bytes(sign_in.derive(password, KEY))
            environment["WARHOST_SIGN_IN_FD"] = str(os.open(self.folder / "sign-in", os.O_RDONLY))
        page = handler.Server(self.first)
        page.site = server.build(environment, self.first)
        page.server_activate()
        threading.Thread(target=page.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(page.server_close)
        self.addCleanup(page.shutdown)
        return page

    def sign_in(self, password=PASSWORD):
        reply = call(self.first, "/api/sign-in", {"password": password})
        self.assertEqual(reply.status, 200, reply.raw)
        return reply.cookie

    def all(self, cookie="", container=0):
        """The answer behind the tiles."""
        reply = call(self.first + container, "/api/servers", cookie=cookie)
        self.assertEqual(reply.status, 200, reply.raw)
        return reply.data

    def states(self, cookie=""):
        return [tile["state"] for tile in self.all(cookie)["servers"]]

    def refused(self, reply, status, code):
        self.assertEqual((reply.status, reply.data["ok"], reply.data["error_code"]), (status, False, code), reply.raw)
        self.assertRegex(reply.data["error"], r"^[A-Z].*\.$")


class SigningIn(Case):
    def test_one_sign_in_is_good_for_all_servers_and_after_a_restart_and_for_a_second_container(self):
        self.engine("lobby", "stopped"), self.engine("match", container=1)
        first, _ = self.page(PASSWORD), self.page(PASSWORD, container=1)
        self.refused(call(self.first, "/api/servers"), 401, "sign_in")
        cookie = self.sign_in()
        self.assertEqual([call(self.first, self.at(number), cookie=cookie).data["state"] for number in range(3)], ["lobby", "stopped", "empty"])
        self.assertEqual(self.all(cookie, container=1)["servers"][0]["state"], "match")
        self.end(first)
        self.page(PASSWORD)
        self.assertEqual(self.states(cookie)[0], "lobby")

    def test_a_changed_password_ends_every_sign_in(self):
        engine = self.engine()
        first = self.page(PASSWORD)
        cookie = self.sign_in()
        self.assertEqual(self.states(cookie)[0], "lobby")
        self.end(first)
        self.page("another one")
        engine.asked.clear()
        self.refused(call(self.first, self.at(0), cookie=cookie), 401, "sign_in")
        self.refused(call(self.first, self.at(0, "stop"), {"when": "now"}, cookie), 401, "sign_in")
        self.assertEqual(engine.asked, [])

    def test_every_address_but_two_needs_the_sign_in(self):
        engine = self.engine()
        self.page(PASSWORD)
        self.assertEqual(call(self.first, "/api/hello").data, {"warhost": "1.30", "port": self.first, "password": True})
        for path in ("/api/servers", self.at(0), self.at(4), "/api/s/65000/state"):
            self.refused(call(self.first, path), 401, "sign_in")
        for path in ("/api/sign-out", *(self.at(0, name) for name in control.COMMANDS)):
            self.refused(call(self.first, path, {}), 401, "sign_in")
        self.assertEqual(engine.asked, [])

    def test_signing_out_and_the_cookie_itself(self):
        self.engine()
        self.page(PASSWORD)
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
        self.page(PASSWORD)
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
        self.assertEqual(self.states()[0], "lobby")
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
        for path in ("/api/hello", "/api/servers", self.at(0)):
            self.refused(call(self.first, path, Host="warno.example.com"), 403, "needs_password")
        foreign = {"Host": "warno.example.com", "Origin": "http://warno.example.com"}
        self.refused(call(self.first, self.at(0, "stop"), {"when": "now"}, **foreign), 403, "needs_password")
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
        stop, body = self.at(0, "stop"), {"when": "now"}
        own = f"http://127.0.0.1:{self.first}"
        for wrong in ({"X-WARHOST-Request": None}, {"X-WARHOST-Request": "2"}, {"Origin": None}, {"Origin": ""}, {"Origin": "null"},
                      {"Origin": "http://127.0.0.1"}, {"Origin": "http://127.0.0.1:1"}, {"Origin": "http://evil.example"}, {"Origin": own + "/"},
                      {"Origin": "ftp" + own[4:]}):
            self.refused(call(self.first, stop, body, **wrong), 403, "not_from_page")
        for kind in (None, "text/plain", "application/x-www-form-urlencoded"):
            self.refused(call(self.first, stop, body, Content_Type=kind), 415, "unreadable")
        self.assertEqual(engine.asked, [])
        self.assertEqual(call(self.first, stop, body, Content_Type="application/json; charset=utf-8").status, 200)
        self.assertEqual(engine.asked, [{"when": "now", "server": self.game, "command": "stop"}])

    def test_wrong_methods_and_addresses(self):
        engine = self.engine()
        self.inside()
        own = f"/api/s/{self.game}"
        self.refused(call(self.first, own + "/stop"), 405, "wrong_method")
        self.refused(call(self.first, own + "/state", {}), 405, "wrong_method")
        self.refused(call(self.first, "/", {}), 405, "wrong_method")
        for path in ("/api", "/api/", "/api/s/", own, own + "/", own + "/state/", own + "/explode", own + "/servers", own + "/State", "/api/s/0/state",
                     f"/api/s/0{self.game}/state", f"/api/s/{self.game}0/state", f"/api/s/-{self.game}/state",
                     "/api/s/%D9%A3/state", "/api/lobby", "/api/forget", "/index.html", "/server.py", "/../server.py", "/fonts/", "/fonts/../server.py",
                     "/%2e%2e/server.py", "http://x/"):
            self.assertEqual(call(self.first, path).status, 404, path)
        self.assertEqual(call(self.first, "/api/forget", {"port": self.first}).status, 404)
        for method in ("PUT", "DELETE", "OPTIONS", "TRACE", "CONNECT"):
            self.assertEqual(call(self.first, own + "/state", method=method).status, 501, method)
        self.assertEqual(engine.asked, [])

    def test_a_port_without_a_server(self):
        """PID 1 knows which ones there are. The page's own port is the one its address had before 1.30."""
        engine = self.engine()
        self.inside()
        ports = {self.game + 5, self.first, 1, 65535, 99999}
        for port in ports:
            for path, body in ((f"/api/s/{port}/state", None), (f"/api/s/{port}/start", {})):
                self.refused(call(self.first, path, body), 404, "unknown_server")
        self.assertEqual({message["server"] for message in engine.asked}, ports)
        engine.layout = "one"
        self.assertEqual([call(self.first, self.at(number)).status for number in range(3)], [200, 404, 404])


class Bodies(Case):
    def setUp(self):
        super().setUp()
        self.asked = self.engine().asked
        self.inside()
        self.path = self.at(0, "save")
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
        for path in ("/", "/api/hello", "/api/servers", "/nothing", self.at(0)) * 3:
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
                    if call(self.first, self.at(0)).status != 200:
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
                      call(self.first, "/", method="PUT"), call(self.first, "/api/sign-out", b"")):
            self.assertEqual(reply.headers["Content-Security-Policy"], answers.POLICY)
            self.assertEqual(reply.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(reply.headers["Referrer-Policy"], "no-referrer")
            self.assertIsNone(reply.headers["Access-Control-Allow-Origin"])


class TheEngine(Case):
    def test_every_command_and_only_its_fields(self):
        engine = self.engine()
        self.inside()
        state = call(self.first, self.at(0)).data
        self.assertEqual((state["state"], state["players"]), ("lobby", 0))
        lobby = {"serverName": "Neuer Name ü ☃ 😀"}
        more = {"command": "stop", "server": self.game + 1, "path": "/etc"}
        saved = call(self.first, self.at(0, "save"), {"lobby": lobby, "revision": state["revision"], **more})
        self.assertEqual(saved.data["saved"]["serverName"], lobby["serverName"])
        self.assertEqual(engine.asked[-1], {"lobby": lobby, "revision": state["revision"], "server": self.game, "command": "save"})
        self.refused(call(self.first, self.at(0, "save"), {"lobby": lobby, "revision": state["revision"]}), 409, "changed_elsewhere")
        reply = call(self.first, self.at(0, "save"), {"lobby": {"serverName": ""}, "revision": saved.data["revision"]})
        self.assertEqual((reply.status, reply.data["error"]), (422, "Server name is empty."))
        engine.servers[0].players = 2
        self.assertTrue(call(self.first, self.at(0, "stop"), {"when": "empty"}).data["stops_when_empty"])
        self.assertFalse(call(self.first, self.at(0, "keep_running"), {}).data["stops_when_empty"])
        self.assertTrue(call(self.first, self.at(0, "restart"), {"when": "empty"}).data["restart_asked"])
        self.assertFalse(call(self.first, self.at(0, "keep_running"), {}).data["restart_asked"])
        self.assertEqual({mod["latest"] is None for mod in call(self.first, self.at(0, "check_mods"), {}).data["mods"]}, {False})
        self.assertEqual(call(self.first, self.at(0, "mod"), {"id": "3811913066", "mode": "pin", "version": 26}).data["mods"][0]["mode"], "pin")
        self.assertEqual(call(self.first, self.at(0, "stop"), {"when": "now"}).data["state"], "stopping")
        wait_until(lambda: call(self.first, self.at(0)).data["state"] == "stopped")
        self.assertEqual(call(self.first, self.at(0, "start"), {}).data["state"], "starting")
        wait_until(lambda: call(self.first, self.at(0)).data["state"] == "lobby")
        self.assertEqual(call(self.first, self.at(0, "restart"), {}).data["state"], "starting")
        self.assertEqual({message["server"] for message in engine.asked}, {self.game})

    def test_nickname_and_auto_start_leave_the_server_alone(self):
        engine = self.engine("match", "lobby")
        self.inside()
        before = call(self.first, self.at(1)).data
        after = call(self.first, self.at(1, "about"), {"nickname": " Größe 😀 ", "auto_start": False, "revision": "x"}).data
        self.assertEqual(engine.asked[-1], {"nickname": " Größe 😀 ", "auto_start": False, "server": self.game + 1, "command": "about"})
        self.assertEqual({name for name in before if before[name] != after[name]}, {"nickname", "auto_start"})
        self.assertEqual((after["nickname"], after["auto_start"]), ("Größe 😀", False))
        self.assertTrue(call(self.first, self.at(1, "about"), {"auto_start": True}).data["auto_start"])
        self.assertEqual([(tile["nickname"], tile["auto_start"]) for tile in self.all()["servers"][:2]], [("", True), ("Größe 😀", True)])
        for bad in ({"nickname": "x" * 41}, {"nickname": "a\u202eb"}, {"nickname": "a\nb"}, {"nickname": 5}, {"auto_start": "yes"}, {"auto_start": 1}, {}):
            self.assertEqual(call(self.first, self.at(1, "about"), bad).status, 422, bad)
        self.assertEqual(call(self.first, self.at(1)).data["nickname"], "Größe 😀")
        self.refused(call(self.first, self.at(1, "about"), {"nickname": "\ud800"}), 400, "unreadable")

    def test_setting_up_an_empty_slot(self):
        engine = self.engine("lobby", "held")
        self.inside()
        empty = call(self.first, self.at(3))
        self.assertEqual((empty.status, empty.data["state"], empty.data["saved"], empty.data["running"], empty.data["mods"]), (200, "empty", None, None, []))
        for command, body in (("start", {}), ("stop", {"when": "now"}), ("about", {"nickname": "x"}), ("save", {"lobby": {}, "revision": ""})):
            self.refused(call(self.first, self.at(3, command), body), 422, "not_set_up")
        self.refused(call(self.first, self.at(1, "create"), {}), 422, "not_set_up")
        made = call(self.first, self.at(3, "create"), {}).data
        self.assertEqual((made["state"], made["example"], made["auto_start"], made["saved"]["map"]), ("stopped", True, False, "_3x3_Airport_3vs3_CONQ"))
        self.assertEqual(self.states(), ["lobby", "closed", "empty", "stopped", "empty"])
        saved = call(self.first, self.at(3, "save"), {"lobby": {"serverName": "Mine"}, "revision": made["revision"]}).data
        self.assertEqual((saved["example"], saved["saved"]["serverName"]), (False, "Mine"))
        self.assertEqual(call(self.first, self.at(3, "create"), {}).data["saved"], saved["saved"], "it must not begin anew")
        engine.servers[2].be("taken")
        self.refused(call(self.first, self.at(2, "create"), {}), 422, "port")
        self.assertEqual(self.all()["servers"][2]["problem_code"], "port")

    def test_slow_broken_and_missing(self):
        engine = self.engine("lobby", "stopped", "empty", "held")
        self.inside()
        engine.mood = "slow"
        self.assertEqual(call(self.first, self.at(0)).status, 200)
        engine.mood = "good"
        good = self.all()
        self.assertEqual([tile["state"] for tile in good["servers"]], ["lobby", "stopped", "empty", "closed", "empty"])
        last = {**good, "servers": [tile if tile["state"] in ("empty", "closed") else {**tile, "state": "no_answer"} for tile in good["servers"]]}
        with mock.patch.dict(control.SECONDS, state=0.5, servers=0.5, about=0.5):
            engine.mood = "silent"
            silent = call(self.first, self.at(0))
            self.refused(silent, 504, "silent")
            self.assertNotIn("change", silent.data["error"])
            changed = call(self.first, self.at(0, "about"), {"auto_start": False})
            self.refused(changed, 504, "silent")
            self.assertIn("the change may still happen", changed.data["error"])
            self.assertEqual(self.all(), last)
        for mood in ("cut", "nonsense", "other", "huge"):
            engine.mood = mood
            self.refused(call(self.first, self.at(0)), 502, "nonsense")
            self.assertEqual(self.all(), last, mood)
        engine.mood = "refuse"
        self.assertEqual(call(self.first, self.at(0)).data["error"], "The disk is full.")
        self.assertEqual(self.all(), last)
        engine.close()
        gone = call(self.first, self.at(0))
        self.refused(gone, 503, "no_engine")
        self.assertIn("stops all its servers", gone.data["error"])
        self.assertEqual(self.all(), last)
        self.assertEqual(call(self.first, "/").status, 200)
        self.engine("stopped")
        self.assertEqual(self.states(), ["stopped", *["empty"] * 4], "news must take the place of what was kept")

    def test_without_a_first_answer_there_is_no_list(self):
        """An empty list would look as if all servers were gone."""
        self.page()
        self.refused(call(self.first, "/api/servers"), 503, "no_engine")
        engine = self.engine()
        for mood in ("silent", "cut", "nonsense", "other", "huge"):
            engine.mood = mood
            reply = call(self.first, "/api/servers")
            self.refused(reply, 503, "silent" if mood == "silent" else "nonsense")
        engine.mood = "refuse"
        self.assertEqual((call(self.first, "/api/servers").status, call(self.first, "/api/servers").data["error"]), (503, "The disk is full."))
        engine.mood = "good"
        self.assertEqual(self.states()[0], "lobby")

    def test_a_silent_engine_does_not_look_like_a_page_that_is_gone(self):
        """After six seconds without an answer the browser takes the whole page for gone."""
        engine = self.engine("lobby", "empty")
        self.page()
        self.all()
        engine.mood = "silent"
        begin = time.monotonic()
        self.assertEqual(self.states(), ["no_answer", *["empty"] * 4])
        self.assertLess(time.monotonic() - begin, 4)

    def test_a_list_of_servers_that_cannot_be_right(self):
        engine = self.engine("lobby", "stopped")
        self.inside()
        good = engine.all()
        one, two = good["servers"][:2]
        for wrong in ({"servers": []}, {"servers": {}}, {"servers": None}, {"servers": [1]}, {"servers": [one] * 2}, {"servers": [*good["servers"], {**one, "port": 1}]},
                      {"servers": [{**one, "port": str(self.game)}, two]}, {"servers": [{**one, "port": True}]}, {"servers": [{**one, "state": "dancing"}]},
                      {"servers": [{**one, "state": ["lobby"]}]}, {"servers": [{**one, "lobby": None}]}, {"layout": "two"}, {"layout": None}, {"left_out": None},
                      {"left_out": [5]}, {"strays": [{"folder": 5}]}, {"strays": "x"}, {"ok": 1}):
            engine.more = wrong
            self.refused(call(self.first, "/api/servers"), 503, "nonsense")
        engine.more = {"left_out": [{"port": 1, "folder": "1/settings"}], "strays": [{"folder": "x", "why": "link"}], "layout": "one", "others": "not PID 1's to say"}
        self.assertEqual(self.all(), {**good, **engine.more, "others": []})

    def test_five_restarts_at_the_same_time_do_not_hold_up_the_tiles(self):
        """Each can take minutes, while new mods are looked up."""
        engine = self.engine(*["lobby"] * 5)
        self.page()
        for one in engine.servers:
            one.mood = "looking"
        answers = [None] * 5

        def restart(number):
            answer = call(self.first, self.at(number, "restart"), {}).data
            answers[number] = answer.get("state") or answer["error_code"]
        crowd = [threading.Thread(target=restart, args=(number,)) for number in range(5)]
        for one in crowd:
            one.start()
        wait_until(lambda: [tile["restarting"] for tile in self.all()["servers"]] == [True] * 5)
        took = []
        for _ in range(20):
            begin = time.monotonic()
            self.assertEqual(self.states(), ["lobby"] * 5)
            self.assertEqual(call(self.first, self.at(2)).data["restarting"], True)
            took.append(time.monotonic() - begin)
        self.assertLess(statistics.median(took), 0.5)
        self.assertEqual(call(self.first, self.at(4, "stop"), {"when": "now"}).data["state"], "stopping", "another server's restart must not hold up a stop")
        self.assertEqual(answers, [None] * 5)
        for one in engine.servers:
            one.mood = "good"
        for one in crowd:
            one.join()
        self.assertEqual(answers, [*["starting"] * 4, "called_off"])

    def test_the_log_stays_short_and_keeps_secrets(self):
        self.engine().mood = "nonsense"
        page = self.page(PASSWORD)
        cookie = self.sign_in()
        for _ in range(30):
            call(self.first, self.at(0), cookie=cookie)
            call(self.first, "/api/servers", cookie=cookie)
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
            with self.assertRaises(control.Trouble) as refused:
                control.Control(path).servers()
            self.assertEqual((str(refused.exception), refused.exception.code), ("The container is being stopped.", "called_off"))
            self.assertEqual(control.Control(path).ask("state", self.game), leaving)
        self.assertEqual(lines, [])

    def test_pid_1_knows_every_command_with_its_fields(self):
        """The two lists are kept by hand, on both sides of the socket."""
        self.assertEqual({name: set(fields) for name, fields in control.COMMANDS.items()},
                         {name: set(fields) - {"server"} for name, fields in pid_1_control.COMMANDS.items() if name not in ("servers", "state")})

    def test_no_more_questions_at_once_than_pid_1_takes(self):
        self.assertLess(control.MOST_AT_ONCE, pid_1_control.MOST_VISITORS)
        self.assertGreater(control.SECONDS["restart"], pid_1_control.ANSWER_TIME)

    def test_a_question_waits_for_its_turn(self):
        self.engine().mood = "slow"
        with mock.patch.object(control, "MOST_AT_ONCE", 1):
            asker = control.Control(str(self.folder / "0.sock"))
        begin = time.monotonic()
        two = [threading.Thread(target=asker.ask, args=("state", self.game)) for _ in range(2)]
        [one.start() for one in two], [one.join() for one in two]
        self.assertGreater(time.monotonic() - begin, 2.9)

    def test_a_crowd_of_questions_that_hang_leaves_the_tiles_an_answer(self):
        """More at once than the page may ask. The tiles find no turn, say so in time, and come back."""
        engine = self.engine(*["lobby"] * 5)
        self.inside()
        self.all()
        for one in engine.servers:
            one.mood = "looking"
        crowd = [threading.Thread(target=call, args=(self.first, self.at(number % 5, "restart"), {})) for number in range(control.MOST_AT_ONCE + 5)]
        for one in crowd:
            one.start()

        def restarts():
            return sum(message["command"] == "restart" for message in list(engine.asked))
        wait_until(lambda: restarts() == control.MOST_AT_ONCE)
        begin = time.monotonic()
        self.assertEqual(self.states(), ["no_answer"] * 5)
        self.assertLess(time.monotonic() - begin, 4)
        self.assertEqual(restarts(), control.MOST_AT_ONCE)
        for one in engine.servers:
            one.mood = "good"
        for one in crowd:
            one.join()
        self.assertNotIn("no_answer", self.states())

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
        self.assertEqual(call(80, self.at(0), cookie=cookie).data["state"], "lobby")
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
    """Some program on a port where another container's page could be."""

    def do_GET(self):
        self.server.seen.append((self.command, self.path, dict(self.headers)))
        status, body = self.server.answer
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
    def program(self, number, status=404, body=b"Not found.", name="other"):
        kind = type("Named", (Program,), {"server_version": name})
        program = http.server.ThreadingHTTPServer(("127.0.0.1", self.first + number), kind)
        program.answer, program.seen, program.daemon_threads = (status, body), [], True
        threading.Thread(target=program.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(program.server_close)
        self.addCleanup(program.shutdown)
        return program

    def says_hello(self, number, version="1.30"):
        return json.dumps({"warhost": version, "port": self.first + number, "password": True}).encode()

    def look(self, page):
        page.site.others.look()
        return self.all()["others"]

    def test_none(self):
        self.engine()
        self.assertEqual(self.look(self.inside()), [])

    def test_two_containers_see_each_other_and_no_more_than_that(self):
        ours, theirs = self.engine("lobby"), self.engine("match", container=1)
        self.page(PASSWORD, container=1)
        self.page()
        wait_until(lambda: self.all()["others"])
        found = self.all()
        self.assertEqual(found["others"], [{"page_port": self.first + 1, "older": False}])
        self.assertEqual([tile["port"] for tile in found["servers"]], [self.game + number for number in range(5)])
        self.assertEqual(theirs.asked, [])
        # The game ports of the other one begin one higher here, and its fifth is none of ours.
        self.refused(call(self.first, self.at(5, "stop"), {"when": "now"}), 404, "unknown_server")
        self.assertEqual((theirs.asked, ours.asked[-1]["server"]), ([], self.game + 5))

    def test_an_older_one(self):
        self.engine()
        self.program(3, name="WARHOST"), self.program(4, 401, name="WARHOST"), self.program(5, name="nginx")
        self.assertEqual(self.look(self.inside()), [{"page_port": self.first + number, "older": True} for number in (3, 4)])

    def test_one_that_goes_away(self):
        self.engine()
        program, page = self.program(1, 200, self.says_hello(1)), self.inside()
        self.assertEqual(len(self.look(page)), 1)
        program.answer = (200, b"something else")
        self.assertEqual(self.look(page), [])

    def test_nobody_waits_for_a_slow_one(self):
        self.engine()
        gate = threading.Event()
        self.addCleanup(gate.set)
        slow = self.program(1, 200, lambda: gate.wait(20) and b"{}")
        self.program(2, 200, self.says_hello(2))
        page = self.inside()
        looking = threading.Thread(target=page.site.others.look)
        looking.start()
        wait_until(lambda: slow.seen)
        for _ in range(5):
            begin = time.monotonic()
            self.assertEqual(self.all()["others"], [])
            self.assertLess(time.monotonic() - begin, 1)
        looking.join(6)
        self.assertEqual(self.all()["others"], [{"page_port": self.first + 2, "older": False}], "one slow program must not hide the next")

    def test_a_program_that_sends_byte_by_byte(self):
        self.engine()
        page = self.inside()
        with socket.socket() as slow:
            slow.bind(("127.0.0.1", self.first + 1))
            slow.listen()

            def drip():
                with contextlib.suppress(OSError):
                    visitor, _ = slow.accept()
                    with visitor:
                        for byte in b"HTTP/1.1 200 OK\r\nX-Slow: " + b"y" * 400:
                            visitor.sendall(bytes([byte]))
                            time.sleep(0.05)
            threading.Thread(target=drip, daemon=True).start()
            begin = time.monotonic()
            self.assertEqual(self.look(page), [])
            self.assertLess(time.monotonic() - begin, others.SECONDS + 1.5)

    def test_nonsense(self):
        self.engine()
        good = self.says_hello(1)
        program, page = self.program(1, 200, good), self.inside()
        self.assertEqual(len(self.look(page)), 1)
        for body in (b"", b"<html>", b"[]", b"[" * 60000, b"[" * 200000, b"\xff", b"5", b'{"warhost": "1.30"}', good.replace(b'"1.30"', b"1"), good.replace(b"true", b"1"),
                     self.says_hello(2), good + b" " * others.LIMIT):
            program.answer = (200, body)
            self.assertEqual(self.look(page), [], body[:40])
        for status in (201, 302, 404, 500):
            program.answer = (status, good)
            self.assertEqual(self.look(page), [], status)
        with socket.socket() as no_http:
            no_http.bind(("127.0.0.1", self.first + 6))
            no_http.listen()

            def answer():
                with contextlib.suppress(OSError):
                    visitor, _ = no_http.accept()
                    visitor.sendall(b"220 mail.example.com\r\n")
                    visitor.close()
            threading.Thread(target=answer, daemon=True).start()
            self.assertEqual(self.look(page), [])

    def test_it_only_asks_for_hello_and_never_sends_a_cookie(self):
        self.engine()
        programs, page = [self.program(number, 200, self.says_hello(number)) for number in (1, 2)], self.inside(PASSWORD)
        cookie = self.sign_in()
        page.site.others.look()
        for path, body in (("/api/servers", None), (f"/api/s/{self.first + 1}/state", None), (f"/api/s/{self.first + 1}/stop", {"when": "now"})):
            call(self.first, path, body, f"unraid_session=private; {cookie}")
        self.assertEqual(len(self.all(cookie)["others"]), 2)
        for program in programs:
            self.assertEqual([(method, path) for method, path, _ in program.seen], [("GET", "/api/hello")])
            self.assertEqual(set(program.seen[0][2]), {"Host", "Connection"})

    def test_it_does_not_look_at_itself_and_only_where_it_should(self):
        self.assertEqual(others.Others(11403).ports, [port for port in range(11400, 11410) if port != 11403])
        for text in ("", "x", "1-", "11400-11409 ", "-5-6"):
            self.assertEqual(others.ports_from(text), others.USUAL_PORTS)
        self.assertEqual(list(others.ports_from("5-7")), [5, 6, 7])

    def test_it_goes_on_looking(self):
        self.engine()
        page = self.inside()
        with mock.patch.object(others, "EVERY", 0.1):
            threading.Thread(target=page.site.others.look_for_ever, daemon=True).start()
            self.program(1, 200, self.says_hello(1))
            wait_until(lambda: self.all()["others"])


class ByHand(Case):
    """The stand-in as a program of its own, as tests/ui/ and a person use it."""

    def start(self, *arguments):
        self.process = subprocess.Popen([sys.executable, "-B", str(REPO / "tests/fake_engine.py"), "--port", str(self.first), "--step", "0.05", *arguments],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.process.communicate)
        self.addCleanup(self.process.terminate)

    def tell(self, **wish):
        self.process.stdin.write(json.dumps(wish) + "\n")
        self.process.stdin.flush()
        return self.process.stdout.readline().strip()

    def test_everything_it_can_be_told(self):
        self.start("--servers", "4", "--states", "lobby,example,match", "--players", "3")
        self.assertEqual([self.process.stdout.readline().partition(":")[0] for _ in range(4)], ["lobby", "example", "match", "stopped"])
        wait_until(lambda: self.is_up(self.first))
        self.assertEqual((self.states(), self.all()["servers"][0]["players"]), (["lobby", "stopped", "match", "stopped", "empty"], 3))
        for number, state, code in ((3, "taken", "port"), (2, "held", "held"), (1, "double", "double"), (4, "bring", "settings"), (1, "crashed", "ended"), (0, "eugen", "eugen")):
            self.assertEqual(self.tell(server=number, state=state), "done")
            self.assertEqual(self.all()["servers"][number]["problem_code"], code, state)
        self.assertEqual(self.tell(server=0, do={"command": "about", "nickname": "Friday", "auto_start": False}), "done")
        self.assertEqual((self.all()["servers"][0]["nickname"], json.loads(self.tell(server=0, show=True))["had"][-1]["auto_start"]), ("Friday", False))
        self.tell(server=0, more={"players": 77}), self.tell(more={"left_out": [{"port": 1, "folder": "1"}]})
        self.assertEqual((self.all()["servers"][0]["players"], self.all()["left_out"]), (77, [{"port": 1, "folder": "1"}]))
        self.assertEqual(self.tell(others=["newer", "older"]), "done")
        wait_until(lambda: self.is_up(self.first) and self.all()["others"])
        self.assertEqual(self.all()["others"], [{"page_port": self.first + 1, "older": False}, {"page_port": self.first + 2, "older": True}])
        self.tell(layout="one"), self.tell(server=0, mood="refuse")
        self.assertEqual((len(self.all()["servers"]), json.loads(self.tell(show=True))["layout"]), (1, "one"))
        self.assertEqual(call(self.first, self.at(0)).status, 422)
        self.tell(page="off")
        self.assertFalse(self.is_up(self.first))
        self.tell(fresh=True), self.tell(server=0, fresh=True, state="lobby")
        wait_until(lambda: self.is_up(self.first) and not self.all()["others"])
        first = self.all()["servers"][0]
        self.assertEqual((len(self.states()), first["nickname"], first["players"], call(self.first, self.at(0)).status), (5, "", 0, 200))
        for wrong in ({"server": 7, "state": "lobby"}, {"server": 0, "state": "away"}, {"server": 0, "page": "older"}, {"players": 5}, {"mood": "sad"}, {"layout": "two"},
                      {"server": 0, "do": {"command": "dance"}}, {"server": 4, "do": {"command": "start"}}, {"server": 0, "save": {"serverName": ""}}):
            self.assertRegex(self.tell(**wrong), "^not done: ", wrong)


def measure():
    """Numbers for docs/EVIDENCE.md. The visitors and the stand-in for PID 1 are other processes than the page."""
    first = free_block()
    game = first - 1000

    def memory(pid):
        """What the page costs on its own, in MB. Swap counts, because a busy machine moves idle pages there."""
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

        engine = os.fork()
        if not engine:
            Engine(pathlib.Path(folder, "0.sock"), "lobby", "match", "stopped", "stopped", "stopped", page_port=first)
            signal.pause()
        page = start_page(first, pathlib.Path(folder, "0.sock"), PASSWORD, WARHOST_PAGE_PORTS=f"{first}-{first + 9}")
        try:
            wait_until(lambda: Case.is_up(first))
            time.sleep(3)
            print(f"memory at rest: {memory(page.pid):.1f} MB")
            cookie = call(first, "/api/sign-in", {"password": PASSWORD}).cookie
            before, begin, took = cpu(page.pid), time.monotonic(), []
            browsers = [http.client.HTTPConnection("127.0.0.1", first) for _ in range(5)]
            while time.monotonic() - begin < 30:
                for number, browser in enumerate(browsers):
                    for path in ("/api/servers", f"/api/s/{game + number}/state"):
                        start = time.monotonic()
                        status, _ = fetch(browser, path, cookie)
                        took.append(time.monotonic() - start)
                        assert status == 200
                time.sleep(2)
            print(f"five servers, five open pages, two requests each every 2 s for 30 s: {len(took)} requests, middle {statistics.median(took) * 1000:.1f} ms, "
                  f"worst {max(took) * 1000:.0f} ms, {100 * (cpu(page.pid) - before) / 30:.2f} % of a core")
            print(f"memory while polled: {memory(page.pid):.1f} MB")

            for name, path in (("hello", "/api/hello"), ("servers", "/api/servers"), ("state", f"/api/s/{game}/state"), ("scenarios.json", "/scenarios.json")):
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
                print(f"{name}: {sum(counts) / 4:.0f} requests per second, 8 connections")
            print(f"memory after that: {memory(page.pid):.1f} MB")
        finally:
            Case.end(page)
            os.kill(engine, signal.SIGKILL)
            os.waitpid(engine, 0)


if __name__ == "__main__":
    measure() if "--measure" in sys.argv else unittest.main()
