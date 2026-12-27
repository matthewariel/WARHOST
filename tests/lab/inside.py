"""Runs inside a lab container and prints what is running there, as JSON."""
import json
import os

LISTEN = {}
for name, listen_only in (("tcp", True), ("tcp6", True), ("udp", False), ("udp6", False)):
    try:
        lines = open(f"/proc/net/{name}").read().splitlines()[1:]
    except OSError:
        continue
    for line in lines:
        parts = line.split()
        if not listen_only or parts[3] == "0A":
            LISTEN[parts[9]] = [name[:3], int(parts[1].rsplit(":", 1)[1], 16)]

found = []
for pid in sorted(int(item) for item in os.listdir("/proc") if item.isdigit()):
    if pid == os.getpid():
        continue
    try:
        status = dict(line.split(":\t", 1) for line in open(f"/proc/{pid}/status").read().splitlines() if ":\t" in line)
        ports = []
        try:
            handles = os.listdir(f"/proc/{pid}/fd")
        except PermissionError:
            # A process that gave up its rights, such as the page. Rig finds that one another way.
            handles = []
        for fd in handles:
            try:
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if target.startswith("socket:[") and target[8:-1] in LISTEN:
                ports.append(LISTEN[target[8:-1]])
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            cwd = ""
        found.append({
            "pid": pid, "parent": int(status["PPid"]), "name": status["Name"].strip(), "state": status["State"][0],
            "uid": int(status["Uid"].split()[0]), "gid": int(status["Gid"].split()[0]),
            "args": [part for part in open(f"/proc/{pid}/cmdline").read().split("\0") if part], "ports": ports, "cwd": cwd})
    except (OSError, KeyError):
        continue
print(json.dumps(found))
