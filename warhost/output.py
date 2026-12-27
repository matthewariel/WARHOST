"""What the game server prints: passed on to the container log, and read along for the few lines WARHOST knows.

The only server of a container is passed on byte for byte. Of several, each line gets the server's game port in front.
"""
import contextlib
import os
import threading

from warhost import log

LONGEST_LINE = 4096
# A line without an end must not fill the memory, so it goes out in parts of this size.
LONGEST_PART = 65536
# The start of a line -> what it tells. Players cannot write these, because their names never start a line.
SIGNS = (
    (b"Connection to match making server validated", "connected"),
    (b"Connecting to match making server", "connecting"),
    (b"Failed to connect to match making server", "failing"),
    # Three more from the server's own texts. They were not seen in a real log yet.
    (b"Timeout during connection to match making server", "failing"),
    (b"Disconnected from match making server", "failing"),
    (b"No login or dedicated key specified", "failing"),
    # It has read its settings and people can join.
    (b"Entering in matchmaking state", "open"),
)


def meaning(line):
    """("matchmaking", word), ("open", ""), ("fatal", the line), or None."""
    line = line.strip()
    if line.startswith(b"Fatal error"):
        return "fatal", " ".join(line.decode("utf-8", "replace").split())[:200]
    for start, word in SIGNS:
        if line.startswith(start):
            return ("open", "") if word == "open" else ("matchmaking", word)
    return None


def pass_on(piece, target):
    while piece:
        try:
            piece = piece[os.write(target, piece):]
        except OSError:
            # Nobody reads the log any more. The server must go on all the same.
            return


def write_line(line, target, prefix):
    with log.writing:
        pass_on(prefix + line + b"\n", target)


def follow(source, target, notice, prefix=b""):
    """Until the other end closes. `source` and `target` are file numbers."""
    rest = b""
    while True:
        try:
            piece = os.read(source, 65536)
        except OSError:
            break
        if not piece:
            break
        if not prefix:
            pass_on(piece, target)
        *whole, rest = (rest + piece).split(b"\n")
        for line in whole:
            if prefix:
                write_line(line, target, prefix)
            found = meaning(line[:LONGEST_LINE])
            if found:
                notice(*found)
        if not prefix:
            rest = rest[:LONGEST_LINE]
        elif len(rest) > LONGEST_PART:
            write_line(rest, target, prefix)
            rest = b""
    if prefix and rest:
        write_line(rest, target, prefix)
    with contextlib.suppress(OSError):
        os.close(source)


def start(process, notice):
    """One thread for each of the two streams of a process that was started with pipes. Returns the threads."""
    threads = []
    for stream, target in ((process.stdout, 1), (process.stderr, 2)):
        # A number of its own, so that the thread alone decides when it is closed.
        source = os.dup(stream.fileno())
        stream.close()
        thread = threading.Thread(target=follow, args=(source, target, notice, log.prefix.get().encode()), daemon=True)
        thread.start()
        threads.append(thread)
    return threads
