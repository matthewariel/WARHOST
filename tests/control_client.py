#!/usr/bin/env python3
"""Talks to PID 1 the way the page does. For the tests, and by hand inside a container:

    python3 - state < tests/control_client.py
    python3 - stop when=now server=10401 < tests/control_client.py
"""
import json
import os
import socket
import sys


def ask(command, path=None, timeout=340, **fields):
    """The answer to one command. It is for the server on game port 10400 when `fields` name no other `server`."""
    if command != "servers":
        fields = {"server": 10400, **fields}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(path or os.environ.get("WARHOST_CONTROL", "/run/warhost/control.sock"))
        sock.sendall(json.dumps({"command": command, **fields}).encode() + b"\n")
        with sock.makefile("rb") as answers:
            return json.loads(answers.readline() or b"null")


if __name__ == "__main__":
    if sys.argv[1] == "--json":
        print(json.dumps(ask(**json.loads(sys.argv[2]))))
    else:
        given = dict(argument.split("=", 1) for argument in sys.argv[2:])
        if "server" in given:
            given["server"] = int(given["server"])
        print(json.dumps(ask(sys.argv[1], **given), indent=2, ensure_ascii=False))
