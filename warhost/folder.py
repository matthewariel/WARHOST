"""The settings folder: one server per folder, private staging, and files that appear whole or not at all.

This code is root and the folder is on a share, so it never follows a link found there.
"""
import contextlib
import fcntl
import os
import shutil
import stat

from warhost.log import Refused

STAGE = ".warhost-stage."


def lock(form):
    """Holds the folder for as long as the returned handle is open. The game server inherits it."""
    path = f"{form.settings}/warhost.lock"
    try:
        os.makedirs(form.settings, exist_ok=True)
        if os.path.islink(path):
            os.unlink(path)
        handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    except OSError as problem:
        raise Refused(f"Could not use the settings folder {form.settings}: {problem.strerror}. Check that the Settings Folder exists and is "
                      "writable, then start the container again.") from None
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        mine = f"/mnt/user/appdata/warno/{form.port}/settings"
        if form.next_port:
            advice = (f"This Game Port uses {mine}. If that folder is the one in use, set Game Port to {form.next_port} and Settings Folder to "
                      f"/mnt/user/appdata/warno/{form.next_port}/settings.")
        else:
            advice = f"Give this container its own folder, for example {mine}."
        raise Refused(f"This settings folder is already used by a running container. {advice} Do not copy WARNO or Workshop files into it.") from None
    return handle


def sweep(settings):
    """Removes what a start that was killed left behind. Only for the one who holds the lock."""
    for name in os.listdir(settings):
        path = f"{settings}/{name}"
        if name.startswith(STAGE) and os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)


def make_stage(settings):
    """A new folder that only root can enter. The files are written here and then renamed into place."""
    for number in range(100):
        path = f"{settings}/{STAGE}{os.getpid()}.{number}"
        with contextlib.suppress(FileExistsError):
            os.mkdir(path, 0o700)
            return path
    raise OSError("no free name")


def remove_stage(path):
    shutil.rmtree(path, ignore_errors=True)


def write_new(path, text, mode=0o600):
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(handle, "wb") as file:
        file.write(os.fsencode(text))


def publish(staged, final):
    """Renames a finished file into place. A link at the final name is replaced, never followed."""
    try:
        if os.path.islink(final):
            os.unlink(final)
        if os.path.isdir(final):
            raise Refused(f"{final} is a directory. Move it aside, then start the container again.")
        os.replace(staged, final)
    except OSError:
        raise Refused(f"Could not replace {final}. Check that the settings folder is writable, then start the container again.") from None


def open_regular(path):
    """Opens a regular file for reading. None when the path is anything else, a link included."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        return None
    return os.fdopen(handle, "rb")


def read_text(path):
    """The text of a regular file, or None. Bytes that are not UTF-8 survive a round trip, zero bytes are dropped."""
    file = open_regular(path)
    if file is None:
        return None
    with file:
        return os.fsdecode(file.read().replace(b"\0", b""))


def make_readable(path):
    """Lets the page's user read a file. Anything but a regular file is left alone."""
    file = open_regular(path)
    if file:
        with file:
            os.fchmod(file.fileno(), 0o644)


def is_kept(path):
    """True for an owner's file, False when there is none yet or only a link, which is replaced."""
    if os.path.islink(path) or not os.path.exists(path):
        return False
    if os.path.isdir(path):
        raise Refused(f"{path} is a directory. Move it aside, then start the container again.")
    if not os.path.isfile(path):
        raise Refused(f"{path} is not a regular file. Move it aside, then start the container again.")
    return True


def remove_file(path):
    """Removes a file or a link, and leaves a folder alone."""
    with contextlib.suppress(OSError):
        os.unlink(path)
