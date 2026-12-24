"""Whether a port is in use on this host. With host networking /proc/net shows the sockets of the whole host."""
import os

LISTENING = "0A"


def taken(port, table="/proc/net"):
    """A TCP port counts when something listens on it. UDP has no such state, so any UDP socket counts."""
    wanted = f"{port:04X}"
    for name in ("tcp", "tcp6", "udp", "udp6"):
        path = os.path.join(table, name)
        try:
            with open(path, encoding="latin-1") as file:
                rows = file.read().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            parts = row.split()
            if len(parts) < 4 or ":" not in parts[1] or parts[1].rpartition(":")[2].upper() != wanted:
                continue
            if name.startswith("udp") or parts[3].upper() == LISTENING:
                return True
    return False
