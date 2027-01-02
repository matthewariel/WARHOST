"""The ports of the Windows test, from both sides. run.py imports it here, and copies it into containers, where it runs as a program:

    python3 ports.py echo 12400 5     answers on five ports over TCP and UDP. It stands in for a game that can answer words
    python3 ports.py out ADDRESS      tries to get out of the container. ADDRESS is a DNS server in the home network

Eugen's server cannot answer words. For its ports only the TCP connection is tried, and UDP is counted by Linux (see udp_in).
It uses nothing but Python's own library and nothing from this repository, because in the container it is alone.
"""
import concurrent.futures
import json
import os
import socket
import sys
import threading
import time
import urllib.request

ECHO, GAMES, PAGE = range(12400, 12405), range(10400, 10405), 11400
PATIENCE = 1.0   # seconds for one UDP answer
HANG_UP = 0.7    # seconds in which Docker hangs up when nobody is behind a port
UDP_LIMIT = 60
APART = 0.02     # between packets, because all at once could fill a buffer on the way, and that is not the question here
QUESTION = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"  # asks a DNS server for example.com


def tcp(host, port, words=True):
    """Connects, and with `words` sends some and wants the same ones back."""
    try:
        with socket.create_connection((host, port), timeout=3) as talk:
            if words:
                word = os.urandom(8).hex().encode()
                talk.sendall(word)
                return "ok" if talk.recv(2000) == word else "wrong answer"
            # Docker's own door can accept although nobody is behind it. Then it hangs up at once.
            talk.settimeout(HANG_UP)
            try:
                return "ok" if talk.recv(1) else "hung up"
            except socket.timeout:
                return "ok"
    except OSError as problem:
        return str(problem) or type(problem).__name__


def udp(host, port):
    """Sends 1200 bytes, about what a game sends, and wants them back. One lost packet is normal, a port silent three times is not."""
    for _ in range(3):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as talk:
            talk.settimeout(PATIENCE)
            word = os.urandom(600).hex().encode()
            try:
                talk.sendto(word, (host, port))
                if talk.recv(2000) == word:
                    return "ok"
            except OSError:
                pass
    return "silent"


def page(host, port):
    """Asks WARHOST's page for its hello."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/hello", timeout=5) as reply:
            return "ok" if reply.status == 200 else str(reply.status)
    except OSError as problem:
        return str(problem)


def bad_ports(host):
    """Asks all 16 ports at the same time, and gives back those that do not work, with the reason."""
    with concurrent.futures.ThreadPoolExecutor(16) as pool:
        jobs = {f"page {PAGE}": pool.submit(page, host, PAGE)}
        for port in ECHO:
            jobs[f"tcp {port}"], jobs[f"udp {port}"] = pool.submit(tcp, host, port), pool.submit(udp, host, port)
        for port in GAMES:
            jobs[f"game tcp {port}"] = pool.submit(tcp, host, port, False)
        return {name: job.result() for name, job in jobs.items() if job.result() != "ok"}


def udp_in(host, counters, each=20):
    """Sends 100 packets to the five real games and counts in Linux how many were read. `counters` gives the text of /proc/net/snmp.

    Linux counts a packet when the program reads it. For 10 to 20 seconds after its start Eugen's server waits for matchmaking, which is
    blocked here, and reads nothing. The packets wait in Linux meanwhile. So this looks again for up to a minute."""
    def read():
        rows = [line.split()[1:] for line in counters().splitlines() if line.startswith("Udp:")]
        return dict(zip(rows[0], map(int, rows[1])))
    before, sent = read(), each * len(GAMES)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as talk:
        for _ in range(each):
            for port in GAMES:
                talk.sendto(b"warhost test", (host, port))
            time.sleep(APART)
    began = time.monotonic()
    while True:
        after = read()
        got = {name: after[name] - before[name] for name in ("InDatagrams", "NoPorts", "InErrors")}
        if got["InDatagrams"] >= sent or time.monotonic() - began > UDP_LIMIT:
            break
        time.sleep(min(1, UDP_LIMIT))
    # A few may get lost on the way. NoPorts are packets for which no program listened.
    return {"fine": got["InDatagrams"] >= 0.95 * sent and not got["NoPorts"], "sent": sent, "read_after": round(time.monotonic() - began), **got}


def way_out(dns):
    """Tries the internet over TCP and UDP. The two in `control` have to work, or a silence would only prove that this test is broken."""
    def connects(where, family=socket.AF_INET):
        with socket.socket(family, socket.SOCK_STREAM) as talk:
            talk.settimeout(4)
            try:
                talk.connect((where, 443))
                return True
            except OSError:
                return False

    def answers(where):
        for _ in range(3):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as talk:
                talk.settimeout(2)
                try:
                    talk.sendto(QUESTION, (where, 53))
                    talk.recv(2000)
                    return True
                except OSError:
                    pass
        return False
    return {"control": {"tcp": connects("ghcr.io"), "udp": answers(dns)},
            "out": {"tcp 1.1.1.1": connects("1.1.1.1"), "tcp 8.8.8.8": connects("8.8.8.8"), "udp 1.1.1.1": answers("1.1.1.1"),
                    "udp 8.8.8.8": answers("8.8.8.8"), "tcp IPv6": connects("2606:4700:4700::1111", socket.AF_INET6)}}


def echo(first, count):
    """Sends everything back on these ports, until the container ends."""
    def over_tcp(port):
        door = socket.create_server(("0.0.0.0", port), backlog=50)
        while True:
            talk, _ = door.accept()
            with talk:
                try:
                    talk.settimeout(5)
                    talk.sendall(talk.recv(2000))
                except OSError:
                    pass

    def over_udp(port):
        door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        door.bind(("0.0.0.0", port))
        while True:
            said, who = door.recvfrom(2000)
            door.sendto(said, who)
    for port in range(first, first + count):
        threading.Thread(target=over_tcp, args=(port,), daemon=True).start()
        threading.Thread(target=over_udp, args=(port,), daemon=True).start()
    threading.Event().wait()


if __name__ == "__main__":
    if sys.argv[1] == "echo":
        echo(int(sys.argv[2]), int(sys.argv[3]))
    else:
        print(json.dumps(way_out(sys.argv[2])))
