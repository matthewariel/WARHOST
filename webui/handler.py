"""One visitor's connection: reads requests, with limits on time and size, and sends the answers."""
import io
import json
import socket
import socketserver
import sys
import time
from http.server import BaseHTTPRequestHandler
from typing import NamedTuple

from webui import log
from webui.answers import Answer, as_bytes, refusal
from webui.control import IF_IT_STAYS
from webui.wire import Reader

BODY_LIMIT = 256 * 1024
# How long an open connection may wait for its next request, how long that request's head may take after it, and how long its body.
IDLE, BODY, SENDING = 20, 15, 20
MOST_OPEN, MOST_OPEN_PER_ADDRESS = 128, 64


class Request(NamedTuple):
    method: str
    path: str
    headers: object
    body: bytes
    address: str

    def header(self, name):
        return self.headers.get(name, "")


class Unreadable(Exception):
    def __init__(self, answer):
        self.answer = answer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def setup(self):
        super().setup()
        self.reader = Reader(self.connection)
        self.rfile = io.BufferedReader(self.reader)
        self.left_over = False

    def handle_one_request(self):
        self.reader.end = time.monotonic() + IDLE
        super().handle_one_request()

    def do_GET(self):
        if self.request_version == "HTTP/0.9":
            # A first line without a version, usually one that was cut off. There are no headers then.
            self.send_error(400)
            return
        try:
            answer = self.server.site.answer(self.read_request())
        except Unreadable as problem:
            answer = problem.answer
        except (TimeoutError, ConnectionError):
            raise
        except Exception as problem:
            log_error(problem)
            answer = refusal(500, "page_error", f"Something went wrong in this page. Reload it. {IF_IT_STAYS}")
        self.send(answer)

    do_POST = do_HEAD = do_GET

    def read_request(self):
        path = self.path.partition("?")[0]
        return Request(self.command, path, self.headers, self.read_body(), self.client_address[0])

    def read_body(self):
        lengths = self.headers.get_all("Content-Length", [])
        length = lengths[0].strip() if len(lengths) == 1 else "" if lengths else "0"
        if "Transfer-Encoding" in self.headers or not (length.isascii() and length.isdigit()) or len(length) > 12:
            raise self.cannot_read(400, "The page sent something this server cannot read.")
        if int(length) > BODY_LIMIT:
            raise self.cannot_read(413, "The page sent too much at once.")
        self.reader.end = time.monotonic() + BODY
        try:
            body = self.rfile.read(int(length))
        except TimeoutError:
            raise self.cannot_read(408, "The page took too long to send this.") from None
        if len(body) < int(length):
            raise ConnectionError("the visitor left in the middle of a request")
        return body

    def cannot_read(self, status, sentence):
        """The rest of the request is still on its way, and must not be taken for the next one."""
        self.close_connection = self.left_over = True
        return Unreadable(refusal(status, "unreadable", sentence))

    def send(self, answer):
        self.connection.settimeout(SENDING)
        self.connection.sendall(as_bytes(answer, self.close_connection, body=self.command != "HEAD"))

    def send_error(self, code, message=None, explain=None):
        """For a request that is no HTTP, or has a method nobody serves here."""
        self.close_connection = self.left_over = True
        self.send(Answer(501 if code == 501 else 400, b"This is not a request the page can read.\n", {"Content-Type": "text/plain"}))

    def finish(self):
        try:
            if self.left_over:
                self.throw_away()
        finally:
            super().finish()

    def throw_away(self):
        """Closing on unread bytes would cut off the answer before the visitor has it."""
        self.connection.shutdown(socket.SHUT_WR)
        self.reader.end = time.monotonic() + 2
        size = 0
        while size < 8 * BODY_LIMIT:
            piece = self.rfile.read1(65536)
            if not piece:
                return
            size += len(piece)

    def log_message(self, *_args):
        """There is no log of requests."""


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, port):
        """Takes the port. Visitors get through once server_activate() is called."""
        super().__init__(("0.0.0.0", port), Handler, bind_and_activate=False)
        try:
            self.server_bind()
        except OSError:
            self.server_close()
            raise
        self.site = None
        self.open = {}  # connection -> address

    def verify_request(self, request, client_address):
        """Whether there is room for one more connection. Only the main thread adds to `open`."""
        address = client_address[0]
        busy = list(self.open.values())
        if len(busy) >= MOST_OPEN or busy.count(address) >= MOST_OPEN_PER_ADDRESS:
            log.now_and_then("full", "too many open connections, so some were closed.")
            return False
        self.open[request] = address
        return True

    def shutdown_request(self, request):
        """The one way every connection ends."""
        self.open.pop(request, None)
        super().shutdown_request(request)

    def handle_error(self, _request, _client_address):
        problem = sys.exception()
        # A visitor who goes away is no fault of the page.
        if not isinstance(problem, OSError):
            log_error(problem)


def log_error(problem):
    place = problem.__traceback__
    while place and place.tb_next:
        place = place.tb_next
    where = f"{place.tb_frame.f_code.co_filename.rpartition('/')[2]} line {place.tb_lineno}" if place else "unknown place"
    log.now_and_then("error", f"unexpected error, {type(problem).__name__} in {where}. Please report it.")


def read_json(body):
    """The object in a request's body. A ValueError when it holds anything else."""
    def refuse(word):
        raise ValueError(word)

    try:
        found = json.loads(body.decode(), parse_constant=refuse)
    except RecursionError:
        raise ValueError("too deep") from None
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found
