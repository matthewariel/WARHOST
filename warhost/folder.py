"""The settings folder: one server per folder, private staging, and files that appear whole or not at all.

This code is root and the folder is on a share, so it never follows a link found there.
"""
import contextlib
import errno
import fcntl
import os
import shutil
import stat

from warhost.log import Refused

STAGE = ".warhost-stage."
# What a disk or a share without free space answers.
FULL = (errno.ENOSPC, errno.EDQUOT)
NO_STAGE = ("Could not prepare a private folder under {}. Check that the Settings Folder exists and is writable, "
            "then start the container again.")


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
                      "writable, then start the container again.", "folder") from None
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(handle)
        raise Refused(f"Another container runs the server on game port {form.port} with this same settings folder. Stop that container." if form.many else
                      "This settings folder is already used by a running container. Stop that container, or give this one a Settings Folder of its own.",
                      "held") from None
    return handle


def check_writable(settings):
    """Refuses a folder nobody can write to. A full disk can get better by itself, and shows up later."""
    try:
        remove_stage(make_stage(settings))
    except OSError as problem:
        if problem.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise Refused(NO_STAGE.format(settings), "folder") from None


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
    """A file that was not there before. Its text is on the disk when this returns, or a power cut could leave an empty file."""
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(handle, "wb") as file:
        file.write(os.fsencode(text))
        file.flush()
        os.fsync(file.fileno())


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


def keep_names(settings):
    """Waits until the renames in this folder are on the disk. Linux does that by itself only after some seconds, and a power cut in between
    brings the old files back, although the page has said "saved". A share that cannot do it is left alone: the files are whole either way.
    Only a disk that is broken or full is an error, or the page would say "saved" on it."""
    try:
        handle = os.open(settings, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except OSError as problem:
        if problem.errno == errno.EIO or problem.errno in FULL:
            raise


def write_whole(settings, name, text, mode=0o600):
    """One file, staged and renamed, so that a power cut leaves the old one or the new one, and the new one once this has returned."""
    stage = make_stage(settings)
    try:
        write_new(f"{stage}/{name}", text, mode)
        publish(f"{stage}/{name}", f"{settings}/{name}")
        keep_names(settings)
    finally:
        remove_stage(stage)


def has_room(settings):
    """Whether files can be written there again. Tried with more than all of WARHOST's files need."""
    stage = None
    try:
        stage = make_stage(settings)
        write_new(f"{stage}/room", "x" * 65536)
    except OSError:
        return False
    finally:
        if stage:
            remove_stage(stage)
    return True


def is_exactly(path, text, mode):
    """Whether this file is there already as WARHOST would write it. Then a full disk does not matter."""
    file = open_regular(path)
    if file is None:
        return False
    with file:
        about = os.fstat(file.fileno())
        return (about.st_mode & 0o7777, about.st_uid) == (mode, os.geteuid()) and file.read() == os.fsencode(text)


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
    """The text of a regular file, or None when there is none or the disk does not give it. Bytes that are not UTF-8 survive a round trip, zero bytes are dropped."""
    file = open_regular(path)
    if file is None:
        return None
    with file:
        try:
            return os.fsdecode(file.read().replace(b"\0", b""))
        except OSError:
            return None


def make_readable(path):
    """Lets everybody read a file, for the owner on a network share. No server needs that, so where it cannot be done it stays."""
    file = open_regular(path)
    if file:
        with file, contextlib.suppress(OSError):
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


def clear(settings, names):
    """Removes files of older releases. Returns whether there were any."""
    there = [path for name in names if os.path.isfile(path := f"{settings}/{name}") or os.path.islink(path)]
    for path in there:
        remove_file(path)
    # One that cannot be removed says nothing about today.
    return any(not os.path.lexists(path) for path in there)


def remove_file(path):
    """Removes a file or a link, and leaves a folder alone."""
    with contextlib.suppress(OSError):
        os.unlink(path)
