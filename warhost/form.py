"""The Unraid form: the container's environment, checked, and in the words the rest of the code uses.

One form is for all servers of the container. Every server works with a copy that has its own `port` and `settings`, see server.py.
"""
import ipaddress
import os
import re
from typing import NamedTuple

from warhost.log import Refused, say

# These lobby fields left the form in October 2026. A container saved before that still passes them.
OLD_LOBBY_FIELDS = ("SERVER_NAME", "MAP", "NB_MAX_PLAYER", "NB_MIN_PLAYER", "MAX_TEAM_SIZE", "COMBAT_RULE", "MOD_LIST", "MOD_TAG_LIST")
LAST_PORT = 65535
# Eugen's server ends at once on a higher one: "failed validation of new value '32768' for flag 'listenport'".
LAST_GAME_PORT = 32767
# Addresses nobody can reach from outside the house. Python's own is_private also has the ones for examples.
PRIVATE = [ipaddress.ip_network(text) for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
                                                  "::1/128", "fc00::/7", "fe80::/10")]
SECRETS = ("EUGEN_LOGIN", "EUGEN_DEDICATED_KEY", "WEB_PASSWORD")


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
    unraid: bool = False
    password: str = ""
    container: str = ""
    # What the owner has typed. Usually it is empty, and then public_ip.py finds it out.
    address: str = ""
    # Whether the Settings Folder has a folder for each server, see places.py.
    many: bool = False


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
    if not port:
        raise Refused("Set the game port.")
    one_line("Public WAN IP", address)
    one_line("Game port", port)
    if re.search(r"\s", address, re.ASCII):
        raise Refused("Public WAN IP cannot contain spaces.")
    if not is_number(port):
        raise Refused("Game port must be a whole number.")
    if not 1 <= int(port) <= LAST_GAME_PORT:
        raise Refused(f"Game port must be from 1 to {LAST_GAME_PORT}. Eugen's server does not take a higher one.")
    if address.startswith("YOUR_"):
        # A server on v1.22 ran with it, and an update must not stop it.
        say("Public WAN IP still has the example text, so it counts as empty.")
        address = ""
    if address:
        address = check_address(address)

    form = Form(upstream=upstream, server_root=server_root, settings=f"{server_root.rstrip('/')}/settings", port=int(port),
                web_port=field("WEB_PORT"), port_table=field("WARHOST_PORT_TABLE", "/proc/net"),
                write_config=yes_or_no("Write Config From Form", field("WRITE_CONFIG", "true")),
                web_ui=yes_or_no("WebUI", field("WEB_UI", "false")),
                login=field("EUGEN_LOGIN"), key=field("EUGEN_DEDICATED_KEY"),
                # Unraid gives every container these two variables. Nothing else tells a container its own name.
                unraid=field("HOST_OS") == "Unraid", container=field("HOST_CONTAINERNAME")[:100], password=field("WEB_PASSWORD"),
                address=address)
    if any(field(name) for name in OLD_LOBBY_FIELDS):
        say("Lobby settings on the Docker template are ignored. Change the server in the WebUI.")
    if form.write_config:
        check_login(form)
    return form


def check_address(text):
    """The game server tells Eugen's matchmaking this address, and players connect to it. Returns it in its usual spelling."""
    if re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9}){3}", text):
        # Some programs read 010 as 8, so the server gets the number its owner means.
        text = ".".join(str(int(part)) for part in text.split("."))
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        address = None
    if address is None or address.is_unspecified or address.is_multicast or address == ipaddress.ip_address("255.255.255.255"):
        # Not refused: Eugen's server says "Invalid IP given, default IP will be used" and opens its lobby. v1.22 ran like that.
        say(f"warning: Public WAN IP {text} is not the address of an internet connection. Eugen's server does not use it, so players may not get in. "
            "Empty or remove the field, then WARHOST looks the address up itself. Or put in only the address, such as 203.0.113.10, without a name, a port, or http.")
        return text
    if any(address in network for network in PRIVATE if network.version == address.version):
        say(f"warning: Public WAN IP {text} is an address inside a home network, so nobody can join from the internet. "
            "Empty or remove the field, then WARHOST looks up the public address itself.")
    elif address.version == 6:
        say("warning: Public WAN IP is an IPv6 address. Eugen's server is only known to work with IPv4.")
    return text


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
    for name, value in (("Eugen login", form.login), ("Eugen dedicated key", form.key)):
        if value.startswith("YOUR_"):
            say(f"warning: {name} still has the example text. The server starts, but Eugen refuses it and nobody can find it. Put in your own.")


def without_secrets(environment):
    """For every program but Eugen's own server."""
    return {name: value for name, value in environment.items() if name not in SECRETS}


def key_tail(form):
    """The last 4 bytes, the only part of the key that may be in the log."""
    return os.fsdecode(os.fsencode(form.key)[-4:])
