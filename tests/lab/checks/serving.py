"""The page as a network service: bad connections and secrets."""
import concurrent.futures
import contextlib
import json
import socket
import struct

import page
from checks import BOTH, check
from common import expect, http
from rig import KEY, LOGIN


@check("dropped-connections", "The page still answers, saves and restarts after hundreds of dropped, half-sent and silent connections", BOTH)
def dropped_connections(rig):
    server = rig.server().start().ready()

    def drop(text):
        # The page may lose some of a burst. What counts is that it answers afterwards.
        with contextlib.suppress(OSError), socket.create_connection((rig.ip, server.web_port), 5) as sock:
            sock.sendall(text.encode())
            # Closing with a reset, as a phone that loses its network does.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    address = page.Page.SAVE_ADDRESS
    half = "".join(f"{key}: {value}\r\n" for key, value in page.HEADERS.items())
    texts = ("", "GET", "GET / HTTP/1.1\r\n", "GET / HTTP/1.1\r\n\r\n", "GET /scenarios.json HTTP/1.1\r\n\r\n",
                 f"POST {address} HTTP/1.1\r\n{half}Content-Length: 5000\r\n\r\n{{\"action\"", "\r\n\r\n", "\x00\x01\x02 nonsense\r\n\r\n")
    with concurrent.futures.ThreadPoolExecutor(32) as pool:
        list(pool.map(drop, texts * 40))
    silent = []
    try:
        for text in ("", f"POST {address} HTTP/1.1\r\n{half}Content-Length: 50\r\n\r\n") * 15:
            silent.append(socket.create_connection((rig.ip, server.web_port), 15))
            silent[-1].sendall(text.encode())
        expect(server.page.answers(), "the page does not answer any more")
        reply = server.page.save_and_restart(name="After the storm")
        expect(reply.ok and reply.data.get("restarted"), f"the page answers but cannot save and restart: {reply.status} {reply.text[:300]}")
        server.ready()
        expect(server.loaded().get("ServerName") == "After the storm", "the restart did not load the save")
        for body, headers in ((b"not json", page.HEADERS), (b"[]", page.HEADERS), (b"{}", page.HEADERS), (b"x" * 200000, page.HEADERS), (b"{}", {})):
            status, _ = http(server.page.base + address, body, headers)
            expect(status == 0 or 400 <= status < 500, f"a senseless save was answered with {status}")
        expect(server.page.lobby()["name"] == "After the storm", "a senseless save changed the settings")
    finally:
        for sock in silent:
            sock.close()


@check("secrets", "The login and the key are in no answer of the page, nothing its user can read, and no log beyond the key's last 4 characters", BOTH)
def secrets(rig):
    server = rig.server().start().ready()
    hidden = {"the login": LOGIN, "the key": KEY, "more than the key's last 4 characters": KEY[-5:]}

    def clean(text, where):
        for what, value in hidden.items():
            expect(value not in text, f"{what} is in {where}")
    replies = [("the answer to a save", server.page.save(name="No secrets here").text),
               ("the question before a restart", server.page.save_and_restart(confirm=False).text),
               ("the answer to a refused save", server.page.save(map="login.ini").text),
               ("the answer to a restart", server.page.save_and_restart().text)]
    server.ready()
    for address in page.Page.ADDRESSES:
        replies.append((f"the answer to {address}", server.page.get(address)[1]))
    for where, text in replies:
        clean(text, where)
    process = server.page_process()
    # docker exec gives this look around the container's own variables, so it leaves itself out.
    seen = json.loads(server.python("""
import json, os
seen = {}
for pid in os.listdir("/proc"):
    if pid.isdigit() and int(pid) != os.getpid():
        for name in ("cmdline", "environ"):
            try:
                seen[f"/proc/{pid}/{name}"] = open(f"/proc/{pid}/{name}").read().replace("\\0", " ")
            except OSError:
                pass
for folder, _, names in os.walk("/server/settings"):
    for name in names:
        try:
            seen[os.path.join(folder, name)] = open(os.path.join(folder, name), errors="replace").read()
        except OSError:
            pass
print(json.dumps(seen))
""", user=f"{process['uid']}:{process['gid']}"))
    expect("/proc/1/cmdline" in seen and any(name.endswith("variables.ini") for name in seen), f"the look around as the page's user saw too little to show anything: {list(seen)}")
    for where, text in seen.items():
        clean(text, f"{where}, which the page's user can read")
    server.stop()
    clean(server.logs(), "the container log")
    for name in server.files():
        if name != "login.ini":
            clean(server.read(name) or "", f"{name} in the settings folder")
