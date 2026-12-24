"""The Unraid form: the container's environment, checked, and in the words the rest of the code uses."""
import os
import re
from typing import NamedTuple

from warhost.log import Refused, say

# These lobby fields left the form in October 2026. A container saved before that still passes them.
OLD_LOBBY_FIELDS = ("SERVER_NAME", "MAP", "NB_MAX_PLAYER", "NB_MIN_PLAYER", "MAX_TEAM_SIZE", "COMBAT_RULE", "MOD_LIST", "MOD_TAG_LIST")
LAST_PORT = 65535


class Form(NamedTuple):
    upstream: str
    server_root: str
    settings: str
    port: int
    web_port: str
    port_table: str
    write_config: bool
    web_ui: bool
    login: str
    key: str

    @property
    def next_port(self):
        return self.port + 1 if self.port < LAST_PORT else None


def is_number(text):
    # Python does not convert numbers of more than 4300 digits.
    return text.isascii() and text.isdigit() and len(text) < 4000


def one_line(name, value):
    if "\r" in value or "\n" in value:
        raise Refused(f"{name} cannot contain a line break.")


def yes_or_no(name, text):
    word = text.rstrip("\n").lower()
    if word in ("true", "yes", "1"):
        return True
    if word in ("false", "no", "0"):
        return False
    raise Refused(f"{name} must be true or false.")


def read(environment):
    def field(name, default=""):
        return environment.get(name) or default

    upstream = field("UPSTREAM_ENTRYPOINT", "/server/entrypoint2.sh")
    if not upstream.startswith("/"):
        raise Refused("UPSTREAM_ENTRYPOINT must be an absolute path.")
    if not os.path.isfile(upstream):
        raise Refused(f"Eugen's start script was not found at {upstream}. Update the container. If it still stops, open a GitHub issue.")
    server_root = os.path.normpath(os.path.dirname(upstream))

    address, port = field("EXPOSEDIP"), field("EXPOSEDPORT")
    if not address:
        raise Refused("Set Public WAN IP.")
    if not port:
        raise Refused("Set the game port.")
    one_line("Public WAN IP", address)
    one_line("Game port", port)
    if re.search(r"\s", address, re.ASCII):
        raise Refused("Public WAN IP cannot contain spaces.")
    if not is_number(port):
        raise Refused("Game port must be a whole number.")
    if not 1 <= int(port) <= LAST_PORT:
        raise Refused(f"Game port must be from 1 to {LAST_PORT}.")

    form = Form(upstream=upstream, server_root=server_root, settings=f"{server_root.rstrip('/')}/settings", port=int(port),
                web_port=field("WEB_PORT"), port_table=field("WARHOST_PORT_TABLE", "/proc/net"),
                write_config=yes_or_no("Write Config From Form", field("WRITE_CONFIG", "true")),
                web_ui=yes_or_no("WebUI", field("WEB_UI", "false")),
                login=field("EUGEN_LOGIN"), key=field("EUGEN_DEDICATED_KEY"))
    if any(field(name) for name in OLD_LOBBY_FIELDS):
        say("Lobby settings on the Docker template are ignored. Change the server in the WebUI.")
    if form.write_config:
        check_login(form)
    return form


def check_login(form):
    if not form.login:
        raise Refused("Set your Eugen login.")
    if not form.key:
        raise Refused("Set your Eugen dedicated key.")
    one_line("Eugen login", form.login)
    one_line("Eugen dedicated key", form.key)
    for name, value in (("Eugen login", form.login), ("Eugen dedicated key", form.key)):
        if re.search(r'[\s\\"]', value, re.ASCII):
            raise Refused(f"{name} cannot contain spaces, quotes, or backslashes.")
    if len(os.fsencode(form.key)) < 4:
        raise Refused("Eugen dedicated key must be at least 4 characters.")


def without_secrets(environment):
    """For every program but Eugen's own server."""
    return {name: value for name, value in environment.items() if name not in ("EUGEN_LOGIN", "EUGEN_DEDICATED_KEY")}


def key_tail(form):
    """The last 4 bytes, the only part of the key that may be in the log."""
    return os.fsdecode(os.fsencode(form.key)[-4:])
