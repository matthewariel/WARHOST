"""Whether a port is in use on this host. With host networking /proc/net shows the sockets of the whole host."""
import contextlib
import os
import socket

LISTENING = "0A"


def all_taken(table="/proc/net"):
    """For game ports. A TCP port counts when something listens on it. UDP has no such state, so any UDP socket counts."""
    found = set()
    for name in ("tcp", "tcp6", "udp", "udp6"):
        path = os.path.join(table, name)
        try:
            with open(path, encoding="latin-1") as file:
                rows = file.read().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            parts = row.split()
            if len(parts) < 4 or ":" not in parts[1]:
                continue
            if name.startswith("udp") or parts[3].upper() == LISTENING:
                with contextlib.suppress(ValueError):
                    found.add(int(parts[1].rpartition(":")[2], 16))
    return found


def taken(port, table="/proc/net"):
    return port in all_taken(table)


def free_for_page(port):
    """The page needs TCP only. This tries what the page will do."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def answers(port):
    """Whether something on this host takes connections there."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) == 0
