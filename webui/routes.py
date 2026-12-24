"""Which address does what. Every check on a visitor happens in `answer`, before anything is done."""
import re

from webui import auth, control
from webui.answers import of_file, of_json, refusal, short_page
from webui.handler import read_json
from webui.neighbours import Trouble as NeighbourTrouble
from webui.neighbours import short

SET_A_PASSWORD = "Set a WebUI password to use this address."
UNREADABLE = "The page sent something this server cannot read. Reload the page, then try again."


# The other servers' tiles wait for this one's own state, and the browser takes a page that says nothing for 6 seconds for gone.
TILE_SECONDS = 2.5


class Site:
    def __init__(self, port, version, files, sign_in, engine, neighbours):
        self.port, self.version, self.files = port, version, files
        self.auth, self.engine, self.neighbours = sign_in, engine, neighbours
        self.last_tile = {}

    def answer(self, request):
        is_api = request.path.startswith("/api/")
        if not self.auth.has_password and not auth.is_own_name(request.header("Host")):
            return refusal(403, "needs_password", SET_A_PASSWORD) if is_api else short_page(403, SET_A_PASSWORD)
        if not is_api:
            return self.file(request)

        server = re.fullmatch(r"/api/s/([1-9][0-9]{0,4})/([a-z_]{1,20})", request.path)
        change = self.changes.get(request.path) if not server else Site.command if server[2] in control.COMMANDS else None
        look = self.looks.get(request.path) if not server else Site.state if server[2] == "state" else None
        if not change and not look:
            return refusal(404, "not_found", "Not found.")
        if (request.method == "POST") != bool(change):
            return refusal(405, "wrong_method", "This address does not work that way.")
        where = (int(server[1]), server[2]) if server else ()

        if change:
            if not auth.is_from_this_page(request.header("Host"), request.header("Origin"), request.header("X-WARHOST-Request")):
                return refusal(403, "not_from_page", "This did not come from the WARHOST page. Open the page and try again there.")
            if request.header("Content-Type").partition(";")[0].strip().lower() != "application/json":
                return refusal(415, "unreadable", UNREADABLE)
            try:
                body = read_json(request.body)
            except ValueError:
                return refusal(400, "unreadable", UNREADABLE)

        cookies = auth.cookies_in(request.header("Cookie"))
        welcome, renew = self.auth.signed_in(cookies)
        if not welcome and request.path not in ("/api/hello", "/api/sign-in"):
            return refusal(401, "sign_in", "Sign in first.")
        try:
            done = change(self, request, body, cookies, *where) if change else look(self, request, cookies, *where)
        except (NeighbourTrouble, control.Trouble) as trouble:
            done = refusal(trouble.status, trouble.kind if isinstance(trouble, NeighbourTrouble) else trouble.code, str(trouble))
        if renew and "Set-Cookie" not in done.headers:
            done.headers["Set-Cookie"] = auth.set_cookie(self.auth.new_cookie())
        return done

    def file(self, request):
        file = self.files.get(request.path)
        if file is None:
            return refusal(404, "not_found", "Not found.")
        if request.method == "POST":
            return refusal(405, "wrong_method", "This address does not work that way.")
        return of_file(file, request.header("Accept-Encoding"), request.header("If-None-Match"))

    # Addresses that only look.

    def hello(self, _request, _cookies):
        return of_json(200, {"warhost": self.version, "port": self.port, "password": self.auth.has_password})

    def servers(self, _request, cookies):
        try:
            state = self.engine.ask("state", seconds=TILE_SECONDS)
            if not state["ok"]:
                raise control.Trouble(state["error"], "no_engine", 503)
            self.last_tile = short(state)
            own = self.last_tile
        except control.Trouble:
            own = {**self.last_tile, "state": "no_answer"}
        tiles = [{**own, "port": self.port, "self": True}, *self.neighbours.tiles(cookies)]
        return of_json(200, {"ok": True, "servers": sorted(tiles, key=lambda tile: tile["port"])})

    def state(self, request, cookies, port, _command):
        if port == self.port:
            return self.from_engine("state")
        return self.from_neighbour(request, port, "state", b"", cookies)

    # Addresses that change something.

    def sign_in(self, request, body, _cookies):
        if not self.auth.has_password:
            return of_json(200, {"ok": True})
        if not self.auth.try_password(body.get("password"), request.address):
            return refusal(401, "wrong_password", "That is not the password.")
        return of_json(200, {"ok": True}, **{"Set-Cookie": auth.set_cookie(self.auth.new_cookie())})

    def sign_out(self, _request, _body, _cookies):
        return of_json(200, {"ok": True}, **{"Set-Cookie": auth.set_cookie("")})

    def forget(self, _request, body, _cookies):
        port = body.get("port")
        if type(port) is not int:
            return refusal(400, "unreadable", UNREADABLE)
        self.neighbours.forget(port)
        return of_json(200, {"ok": True})

    def command(self, request, body, cookies, port, name):
        fields = {field: body[field] for field in control.COMMANDS[name] if field in body}
        if port == self.port:
            return self.from_engine(name, fields)
        try:
            passed_on = control.one_line(fields)
        except (ValueError, RecursionError):
            return refusal(400, "unreadable", UNREADABLE)
        return self.from_neighbour(request, port, name, passed_on, cookies)

    # Who answers.

    def from_engine(self, command, fields=None):
        answer = self.engine.ask(command, fields)
        if answer["ok"]:
            return of_json(200, answer)
        return of_json({"changed_elsewhere": 409, "silent": 504}.get(answer.get("error_code"), 422), answer)

    def from_neighbour(self, request, port, command, body, cookies):
        if request.header("X-WARHOST-Passed-On"):
            # Only ever one step, so that two servers cannot send a request round and round.
            raise NeighbourTrouble("unknown")
        status, answer = self.neighbours.pass_on(port, command, body, cookies)
        return of_json(status, answer)

    looks = {"/api/hello": hello, "/api/servers": servers}
    changes = {"/api/sign-in": sign_in, "/api/sign-out": sign_out, "/api/forget": forget}
