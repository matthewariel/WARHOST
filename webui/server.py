#!/usr/bin/env python3
"""The WebUI of one server. PID 1 starts it with

    python3 -I -B -X utf8 /server/webui/server.py

and starts it again when it ends. It takes everything from its environment:

    WARHOST_WEB_PORT      the port to listen on
    WARHOST_VERSION       such as 1.30
    WARHOST_CONTROL       PID 1's socket, /run/warhost/control.sock when unset
    WARHOST_SIGN_IN_FD    the number of an open pipe with the values of warhost/sign_in.py. Unset means no password
    WARHOST_PAGE_FOLDER   a folder this user may write, to remember the other servers. Unset means they are not remembered
    WARHOST_PAGE_PORTS    for tests: where to look for other servers instead of 11400-11409

Started as root it takes the port, so that one below 1024 works, and then becomes warhost-web for good.
Exit code 3 means that the port is in use.
"""
import errno
import os
import pathlib
import sys
import threading

# At the end, so that nothing beside this package can take the place of a standard module.
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from webui import auth, control, files, handler, log, neighbours, routes  # noqa: E402

USER = "warhost-web"
SECRETS = ("EUGEN_LOGIN", "EUGEN_DEDICATED_KEY", "WEB_PASSWORD")
PORT_IN_USE = 3


class CannotStart(Exception):
    pass


def port_from(text):
    if not (text.isascii() and text.isdigit() and len(text) < 6 and 1 <= int(text) <= 65535):
        raise CannotStart("WARHOST_WEB_PORT is missing or not a port")
    return int(text)


def give_up_root():
    """Raises when any right is left."""
    if os.geteuid() != 0 and os.getuid() != 0:
        return
    import pwd
    try:
        user = pwd.getpwnam(USER)
        os.setgroups([])
        os.setresgid(user.pw_gid, user.pw_gid, user.pw_gid)
        os.setresuid(user.pw_uid, user.pw_uid, user.pw_uid)
    except (KeyError, OSError) as problem:
        raise CannotStart(f"it could not give up its root rights ({problem})") from None
    if 0 in (*os.getresuid(), *os.getresgid(), *os.getgroups()):
        raise CannotStart("it could not give up its root rights")


def handed_over(number):
    """The bytes PID 1 left in the pipe, or None without a password. Anything in between must not end in an open page."""
    if number is None:
        return None
    try:
        with open(int(number), "rb") as pipe:
            return pipe.read(65536)
    except (OSError, ValueError):
        raise CannotStart("the sign-in values did not arrive") from None


def build(environment, port):
    folder = environment.get("WARHOST_PAGE_FOLDER")
    try:
        sign_in = auth.Auth(handed_over(environment.get("WARHOST_SIGN_IN_FD")))
    except ValueError as problem:
        raise CannotStart(str(problem)) from None
    others = neighbours.Neighbours(port, sign_in.has_password, neighbours.ports_from(environment.get("WARHOST_PAGE_PORTS", "")),
                                   pathlib.Path(folder, "neighbours.json") if folder else None)
    return routes.Site(port, environment.get("WARHOST_VERSION") or "unknown", files.load(pathlib.Path(__file__).resolve().parent), sign_in,
                       control.Control(environment.get("WARHOST_CONTROL") or "/run/warhost/control.sock"), others)


def own_cookies(sign_in):
    return [sign_in.new_cookie()] if sign_in.has_password else []


def run(environment):
    if any(environment.get(name) for name in SECRETS):
        raise CannotStart("it was given the login, the key or the password")
    port = port_from(environment.get("WARHOST_WEB_PORT", ""))
    try:
        server = handler.Server(port)
    except OSError as problem:
        log.say(f"warning: WebUI port {port} is already in use." if problem.errno == errno.EADDRINUSE
                else f"warning: WebUI cannot use port {port} ({problem.strerror}).")
        return PORT_IN_USE
    give_up_root()
    server.site = build(environment, port)
    threading.Thread(target=server.site.neighbours.scan_for_ever, args=(lambda: own_cookies(server.site.auth),), daemon=True).start()
    # The number is how often it looks whether it should stop, and it never should.
    server.serve_forever(poll_interval=3600)
    return 0


def main():
    try:
        if sys.argv[1:]:
            raise CannotStart("it takes no arguments")
        return run(os.environ)
    except CannotStart as problem:
        log.say(f"warning: WebUI did not start: {problem}.")
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
