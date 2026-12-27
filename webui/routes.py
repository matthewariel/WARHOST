"""Which address does what. Every check on a visitor happens in `answer`, before anything is done."""
import re

from webui import auth, control
from webui.answers import of_file, of_json, refusal, short_page
from webui.handler import read_json

SET_A_PASSWORD = "Set a WebUI password to use this address."
UNREADABLE = "The page sent something this server cannot read. Reload the page, then try again."
# What PID 1 says no to with a status of its own. Everything else is a 422.
STATUS = {"changed_elsewhere": 409, "silent": 504, "unknown_server": 404}


class Site:
    def __init__(self, port, version, files, sign_in, engine, others):
        self.port, self.version, self.files = port, version, files
        self.auth, self.engine, self.others = sign_in, engine, others
        self.last_servers = None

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
        except control.Trouble as trouble:
            done = refusal(trouble.status, trouble.code, str(trouble))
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

    def servers(self, _request, _cookies):
        try:
            found = self.last_servers = self.engine.servers()
        except control.Trouble as trouble:
            if self.last_servers is None:
                raise control.Trouble(str(trouble), trouble.code, 503) from None
            found = {**self.last_servers, "servers": [silent(tile) for tile in self.last_servers["servers"]]}
        return of_json(200, {**found, "others": self.others.found()})

    def state(self, _request, _cookies, port, _command):
        return self.from_engine("state", port)

    # Addresses that change something.

    def sign_in(self, request, body, _cookies):
        if not self.auth.has_password:
            return of_json(200, {"ok": True})
        if not self.auth.try_password(body.get("password"), request.address):
            return refusal(401, "wrong_password", "That is not the password.")
        return of_json(200, {"ok": True}, **{"Set-Cookie": auth.set_cookie(self.auth.new_cookie())})

    def sign_out(self, _request, _body, _cookies):
        return of_json(200, {"ok": True}, **{"Set-Cookie": auth.set_cookie("")})

    def command(self, _request, body, _cookies, port, name):
        return self.from_engine(name, port, {field: body[field] for field in control.COMMANDS[name] if field in body})

    def from_engine(self, command, port, fields=None):
        answer = self.engine.ask(command, port, fields)
        return of_json(200 if answer["ok"] else STATUS.get(answer.get("error_code"), 422), answer)

    looks = {"/api/hello": hello, "/api/servers": servers}
    changes = {"/api/sign-in": sign_in, "/api/sign-out": sign_out}


def silent(tile):
    """The last that is known of a server while PID 1 does not answer. A slot without a server has nothing that could be out of date."""
    return tile if tile["state"] in ("empty", "closed") else {**tile, "state": "no_answer"}
