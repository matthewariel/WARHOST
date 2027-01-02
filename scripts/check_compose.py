#!/usr/bin/env python3
"""Holds the files for Windows against the ones they have to agree with.

  python3 scripts/check_compose.py [FOLDER]

Without FOLDER it looks at this repository. scripts/check_repo.sh runs it. It needs neither Docker nor Windows. It checks that
docker-compose.windows.yml has the same settings as docker-compose.yml except for the differences named below, that the firewall rules in
windows/install.ps1 open exactly the ports that file publishes, and that the script has nothing but ASCII in it. The compose files are
read line by line, because Python brings nothing that reads YAML. So a setting has to stay on one line, as they all do now.
"""
import pathlib
import re
import sys

# The settings that are meant to differ on Windows, with the value they have there. Everything else has to be the same in both files.
ONLY_WINDOWS = {
    "EUGEN_LOGIN": "${EUGEN_LOGIN:?is missing in the file .env}",
    "EUGEN_DEDICATED_KEY": "${EUGEN_DEDICATED_KEY:?is missing in the file .env}",
    "WEB_PASSWORD": "${WEB_PASSWORD:-}",
    "EXPOSEDIP": "${EXPOSEDIP:-}",
    "WARHOST_WEB_IP": "127.0.0.1",
}
# What stands directly below the service, without the lists. The network is the host's own on Linux, and a list of ports on Windows.
IMAGE = "ghcr.io/matthewariel/warhost:latest"
SERVICE = {
    "docker-compose.yml": {"image": IMAGE, "container_name": "warhost", "network_mode": "host", "restart": "unless-stopped"},
    "docker-compose.windows.yml": {"image": f"${{WARHOST_IMAGE:-{IMAGE}}}", "container_name": "warhost", "restart": "unless-stopped"},
}


def settings(text, indent):
    """The lines NAME: value with this many spaces in front, as a dictionary. A comment behind the value is left out."""
    found = re.findall(rf'(?m)^ {{{indent}}}(\w+): *(?:"([^"]*)"|([^\s"#]+)) *(?:#.*)?$', text)
    return {name: quoted or plain for name, quoted, plain in found}


def published(text):
    """The published ports as {(protocol, first, last)}. A port that changes its number on the way is a mistake here, so it counts as none."""
    found = re.findall(r'(?m)^ {6}- "([\d-]+):([\d-]+)/(tcp|udp)"', text)
    return {(protocol.upper(), outside) for outside, inside, protocol in found if outside == inside}


def opened(script):
    """The ports that the firewall rules in the script open, as {(protocol, ports)}, and who may use each."""
    found = re.findall(r"Name = '(WARHOST-[\w-]+)';.*Protocol = '(\w+)'; Ports = '([\d-]+)'; From = '(\w+)'", script)
    return {(protocol, ports): source for _, protocol, ports, source in found}


def faults(root):
    """Everything that does not fit together, one sentence each."""
    linux, windows = ((root / name).read_text() for name in SERVICE)
    script = (root / "windows/install.ps1").read_bytes()
    wrong = []
    for name, text in zip(SERVICE, (linux, windows)):
        if settings(text, 4) != SERVICE[name]:
            wrong.append(f"{name}: the service has {settings(text, 4)} and not {SERVICE[name]}")
    here, there = settings(linux, 6), settings(windows, 6)
    if not here:
        wrong.append("docker-compose.yml: no settings were found, so this check does not read it right any more")
    expected = {**here, **ONLY_WINDOWS}
    for name in sorted(expected.keys() | there.keys()):
        if expected.get(name) != there.get(name):
            wrong.append(f"docker-compose.windows.yml: {name} is {there.get(name)!r} and has to be {expected.get(name)!r}")
    if "- settings:/server/settings" not in windows or not re.search(r"(?m)^volumes:\n  settings:$", windows):
        wrong.append("docker-compose.windows.yml: the settings have to be in the volume settings, not in a Windows folder")

    first = int(here.get("EXPOSEDPORT", 0))
    games, page = f"{first}-{first + 4}", here.get("WEB_PORT")
    ports = {("TCP", games), ("UDP", games), ("TCP", page)}
    if published(windows) != ports:
        wrong.append(f"docker-compose.windows.yml publishes {sorted(published(windows))} and has to publish {sorted(ports)}")
    rules = opened(script.decode("ascii", "replace"))
    if set(rules) != ports:
        wrong.append(f"windows/install.ps1 opens {sorted(rules)} in the firewall, and docker-compose.windows.yml needs {sorted(ports)}")
    elif rules != {("TCP", games): "Any", ("UDP", games): "Any", ("TCP", page): "LocalSubnet"}:
        wrong.append("windows/install.ps1: the game ports have to be open for everybody, and the page only for LocalSubnet")

    for number, line in enumerate(script.split(b"\n"), 1):
        if not line.isascii():
            wrong.append(f"windows/install.ps1:{number}: has a character that is not ASCII. Windows PowerShell 5.1 reads it wrong")
    return wrong


if __name__ == "__main__":
    found = faults(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent)
    for line in found:
        print(line, file=sys.stderr)
    if found:
        sys.exit(1)
    print("compose files and firewall rules fit together")
