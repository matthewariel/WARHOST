"""Stands in for warno-server when a check needs players.

The real server never has a player while it is offline. This one writes the same
status file, with the numbers it finds in /lab-stub-state/<game port>.json. The check
stub-matches-real compares its keys, layout and timing with the real server's.
"""
import json
import os
import signal
import socket
import sys
import time

EVERY = 10
options = dict(arg.lstrip("-").split("=", 1) for arg in sys.argv[1:] if "=" in arg)
port = int(options["listenport"])
# The lab finds the game process by this name, for the stub and the real one.
open("/proc/self/comm", "w").write("warno-server")

sockets = []
for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
    sock = socket.socket(socket.AF_INET, kind)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    sockets.append(sock)
sockets[0].listen(8)


def leave(*_):
    print("Server will exit as soon as possible.", flush=True)
    raise SystemExit(0)


signal.signal(signal.SIGTERM, leave)
print("Entering in matchmaking state", flush=True)
wrote = 0
while True:
    try:
        state = json.load(open(f"/lab-stub-state/{port}.json"))
    except (OSError, ValueError):
        state = {}
    now = int(time.time())
    if "statusfile" in options and now - wrote >= EVERY and not state.get("frozen"):
        fresh = options["statusfile"] + ".new"
        with open(fresh, "w") as handle:
            handle.write(f"GameState={state.get('GameState', 0)}\nNbPlayersAndIA={state.get('players', 0)}\nTimestamp={now}\n")
        os.replace(fresh, options["statusfile"])
        wrote = now
    time.sleep(0.2)
