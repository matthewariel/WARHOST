"""The page as a network service: bad connections and secrets."""
import concurrent.futures
import contextlib
import json
import socket
import struct
import time

from checks import BOTH, check
from checks.mods import OSLO
from common import PATIENCE, expect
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
    address = server.page.address("save")
    headers = server.page.headers
    half = f"Host: {rig.ip}:{server.web_port}\r\n" + "".join(f"{key}: {value}\r\n" for key, value in headers.items())
    texts = ("", "GET", "GET / HTTP/1.1\r\n", "GET / HTTP/1.1\r\n\r\n", "GET /scenarios.json HTTP/1.1\r\n\r\n",
                 f"POST {address} HTTP/1.1\r\n{half}Content-Length: 5000\r\n\r\n{{\"lobby\"", "\r\n\r\n", "\x00\x01\x02 nonsense\r\n\r\n")
    with concurrent.futures.ThreadPoolExecutor(32) as pool:
        list(pool.map(drop, texts * 40))
    silent = []
    try:
        for text in ("", f"POST {address} HTTP/1.1\r\n{half}Content-Length: 50\r\n\r\n") * 15:
            silent.append(socket.create_connection((rig.ip, server.web_port), 15))
            silent[-1].sendall(text.encode())
        expect(server.page.answers(), "the page does not answer any more")
        reply = server.page.save_and_restart(name="After the storm")
        expect(reply.restarted, f"the page answers but cannot save and restart: {reply.status} {reply.text[:300]}")
        server.ready()
        expect(server.loaded().get("ServerName") == "After the storm", "the restart did not load the save")
        for body in (b"not json", b"[]", b"{}", b"x" * 200000, b"x" * 2000000, b'{"lobby": 5, "revision": 5}'):
            reply = server.page.post(address, body)
            expect(reply.status == 0 or 400 <= reply.status < 500 and reply.error, f"a senseless save was answered with {reply.status} {reply.text[:200]}")
        expect(server.page.lobby()["name"] == "After the storm", "a senseless save changed the settings")
    finally:
        for sock in silent:
            sock.close()


@check("secrets", "The login, the key and the WebUI password are in no answer of the page, nothing its user can read, and no log beyond the key's last 4 characters", BOTH)
def secrets(rig):
    password = "Correct-Horse-7"
    server = rig.server(env={"WEB_PASSWORD": password}).start().ready()
    hidden = {"the login": LOGIN, "the key": KEY, "more than the key's last 4 characters": KEY[-5:], "the WebUI password": password}
    replies = [("the answer to a wrong password", server.page.sign_in("wrong").text), ("the answer to the right one", server.page.sign_in(password).text)]

    def clean(text, where):
        for what, value in hidden.items():
            expect(value not in text, f"{what} is in {where}")
    replies += [("the answer to a save", server.page.save(name="No secrets here").text),
                ("the answer to a refused save", server.page.save(map="login.ini").text),
                ("the answer to a restart", server.page.save_and_restart().text)]
    server.ready()
    for address in server.page.every_address():
        replies.append((f"the answer to {address}", server.page.get(address).text))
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
for top in ("/server/settings", "/run/warhost"):
    for folder, _, names in os.walk(top):
        for name in names:
            path = os.path.join(folder, name)
            try:
                seen[path] = open(path, errors="replace").read() if os.path.isfile(path) else ""
            except OSError:
                pass
print(json.dumps(seen))
""", user=f"{process['uid']}:{process['gid']}"))
    expect("/proc/1/cmdline" in seen and any(name.endswith("variables.ini") for name in seen), f"the look around as the page's user saw too little to show anything: {list(seen)}")
    for where, text in seen.items():
        clean(text, f"{where}, which the page's user can read")
    given = server.given(process["pid"])
    expect("webui/server.py" in given and f"WARHOST_WEB_PORT={server.web_port}" in given, f"the page was started with {given}")
    clean(given, "what the page was started with")
    server.stop()
    clean(server.log(), "the container log")
    # Whatever the place, only login.ini may have them.
    own = f"{server.home()}/login.ini"
    holders = rig.sh(f"cd {server.host} && grep -rlF -e {LOGIN} -e {KEY[-5:]} -e {password} . || true").split("\n")[:-1]
    expect(holders == [f"./{own}"], f"these files in the settings folder have a secret in them: {holders}, and only {own} should")


@check("page-commands", "Everything the page can ask for works from the page: save, stop, start, stop when empty and calling that off, following and pinning a mod, "
       "a nickname and Auto start", BOTH)
def page_commands(rig):
    server = rig.server(stub=True, env={"HOST_CONTAINERNAME": "WARHOST-7"})
    server.play(1)
    server.start().ready()
    look = server.page
    state = look.state()
    expect((state["container"], state["ports"]) == ("WARHOST-7", {"game": server.game_port, "page": server.web_port}), f"the state says {state['container']}, {state['ports']}")
    expect(look.save(name="Saved on the page").data["saved"]["serverName"] == "Saved on the page", "the save did not work")
    old = look.do("save", lobby={**state["saved"], "serverName": "From an old tab"}, revision=state["revision"])
    expect((old.status, old.code) == (409, "changed_elsewhere") and look.lobby()["name"] == "Saved on the page", f"an old tab got {old.status} {old.text[:200]}")
    refused = look.save(map="No_Such_Map")
    expect(refused.status == 422 and refused.error.endswith("."), f"a map that does not exist got {refused.status} {refused.text[:200]}")

    def mod(reply):
        entry = next(item for item in reply.data["mods"] if item["id"] == OSLO)
        return entry["mode"], entry["pinned"]
    expect(mod(look.do("mod", id=OSLO, mode="pin", version=14)) == ("pin", 14), "the mod was not pinned")
    expect(mod(look.do("mod", id=OSLO, mode="follow")) == ("follow", None), "the mod is not followed again")
    expect(look.do("stop", when="empty").data.get("stops_when_empty") is True, "stop when everyone has left was not taken")
    expect(look.do("keep_running").data.get("stops_when_empty") is False, "it could not be called off")
    expect(look.do("stop", when="now").data.get("state") == "stopping", "Stop did not stop")
    server.becomes("stopped")
    expect(look.do("start").data.get("state") == "starting", "Start did not start")
    server.ready()
    about = look.do("about", nickname="Friday", auto_start=False).data
    expect((about.get("nickname"), about.get("auto_start"), about.get("state")) == ("Friday", False, "lobby"), f"the nickname and Auto start got {about}")
    for command in ("dance", "servers", "neighbours"):
        expect(look.do(command).status == 404, f"the command {command} was not refused")
    reply = look.do("stop", server.web_port, when="now")
    expect((reply.status, reply.code) == (404, "unknown_server") and server.game(), f"Stop for a port that is no server got {reply.status} {reply.text[:200]}")


@check("sign-in", "With a password nothing is shown before the sign-in, wrong tries get slower and lock nobody out, and a sign-in lasts through a new container "
       "until the password changes", BOTH)
def sign_in(rig):
    server = rig.server(env={"WEB_PASSWORD": "Größe 12"}).start().ready()
    visitor = server.page
    expect(visitor.get("/api/hello").data == {"warhost": visitor.get("/api/hello").data.get("warhost"), "port": server.web_port, "password": True}, "the greeting says more than it should")
    for reply in (visitor.get("/api/servers"), visitor.get(visitor.address("state")), visitor.do("stop", when="now")):
        expect((reply.status, reply.code) == (401, "sign_in"), f"without a sign-in the page answered {reply.status} {reply.text[:200]}")
    took = []
    for _ in range(5):
        begin = time.monotonic()
        reply = visitor.sign_in("wrong")
        took.append(time.monotonic() - begin)
        expect((reply.status, reply.code) == (401, "wrong_password") and not visitor.cookie, f"a wrong password got {reply.status} {reply.text[:200]}")
    expect(took[-1] > 1.5 and took[-1] > took[0], f"wrong tries do not get slower: {took}")
    begin = time.monotonic()
    expect(visitor.sign_in("Größe 12").ok, "the right password was refused after five wrong ones")
    expect(time.monotonic() - begin < 7 * PATIENCE, "the right password took too long")
    expect("HttpOnly" in (cookie := visitor.sign_in("Größe 12").headers["Set-Cookie"]) and "SameSite=Strict" in cookie and "Max-Age=2592000" in cookie, f"the cookie is {cookie}")
    expect(visitor.save_and_restart(name="Signed in").restarted, "a signed-in visitor cannot restart")
    server.ready()
    server.replace().ready()
    expect(server.page.lobby()["name"] == "Signed in", "the sign-in did not last through a new container")
    server.extra["WEB_PASSWORD"] = "another one"
    server.replace().ready()
    expect(server.page.get("/api/servers").status == 401, "the old sign-in is still good after the password changed")
    expect(server.page.sign_in("another one").ok and server.page.get("/api/servers").ok, "the new password does not work")
    server.page.sign_out()
    expect(server.page.get("/api/servers").status == 401, "signing out did nothing")


@check("host-rule", "Without a password a name from the internet gets one sentence and nothing else, and no other website can change anything", BOTH)
def host_rule(rig):
    server, closed = rig.server("open").start(), rig.server("closed", env={"WEB_PASSWORD": "x y z"}).start()
    server.ready(), closed.ready()
    for address in ("/", "/api/servers", "/api/hello"):
        reply = server.page.get(address, Host="warhost.example.com")
        expect(reply.status == 403 and "Set a WebUI password to use this address." in reply.text and "WARHOST - Default" not in reply.text,
               f"{address} under a foreign name got {reply.status} {reply.text[:200]}")
        expect(closed.page.get(address, Host="warhost.example.com").status == (401 if address == "/api/servers" else 200), f"with a password {address} is refused under that name")
    for name in ("tower", "tower.local:11400", "tower.tail1234.ts.net", "localhost"):
        expect(server.page.get("/api/servers", Host=name).ok, f"{name} is refused")
    policy = server.page.get("/").headers.get("Content-Security-Policy", "")
    expect("default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy, f"the content policy is {policy!r}")
    stop, good = {"when": "now"}, server.page.headers
    for headers in ({**good, "Origin": "http://evil.example"}, {name: value for name, value in good.items() if name != "Origin"},
                    {name: value for name, value in good.items() if name != "X-WARHOST-Request"}, {**good, "Content-Type": "text/plain"}):
        reply = server.page.post(server.page.address("stop"), stop, headers)
        expect(reply.status in (403, 415), f"a change with {headers} got {reply.status}")
    expect(server.told("state")["state"] == "lobby", "one of them stopped the server")
