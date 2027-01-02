"""The settings folder of one start: login.ini, variables.ini, params_for_ai.json and the mods' Versions.

    prepare()  reads and looks up, changes nothing, and may take minutes. It runs beside the main thread.
    publish()  writes what prepare() found. A save that came in between makes it raise Changed.
"""
import os
from typing import NamedTuple

from warhost import advice, folder, ini, lobby, mods
from warhost.form import key_tail
from warhost.log import Refused, say

DECKS = "params_for_ai.json"
NO_DECKS = '{\n  "0": [],\n  "1": []\n}\n'


class Changed(Exception):
    """Somebody saved while the mods were being looked up. The newer file is the one to work on."""


class Prepared(NamedTuple):
    """What one start makes of the settings. `text` is None when the owner's file stays untouched."""
    read: str | None = None
    text: str | None = None
    name: str = lobby.DEFAULT_NAME
    map: str = lobby.DEFAULT_MAP
    mods: str = ""
    typed_mods: str = ""
    tags: str = ""
    quoted: bool = False
    lines: tuple = ()
    found: dict = {}


def path_of(form, name="variables.ini"):
    return f"{form.settings}/{name}"


def mode_for_owner(form):
    """With the page on, variables.ini and the decks could always be read by others too, such as the owner over a network share."""
    return 0o644 if form.web_ui else 0o600


def need_own_files(form):
    """With Write Config From Form off, all three files are the owner's to bring."""
    if not all(os.path.isfile(path_of(form, name)) for name in ("login.ini", "variables.ini", DECKS)):
        raise Refused(f"Write Config From Form is false, and login.ini, variables.ini, or params_for_ai.json is missing from {form.settings}. "
                      "Set Write Config From Form to true, or put the missing file in that folder.")


def prepare(form, lookup):
    """`lookup` is a mods.Lookup, and it is asked only when WARHOST may write the numbers down."""
    if not form.write_config:
        need_own_files(form)
        return Prepared()
    path = path_of(form)
    folder.is_kept(path_of(form, DECKS))
    if not folder.is_kept(path):
        return Prepared(text=lobby.SEED)
    text = folder.read_text(path)
    if text is None:
        raise Refused(f"Could not read {path}. Check that file, then start the container again.")
    return update(text, lookup)


def update(text, lookup):
    """What this start makes of the owner's variables.ini: mods get their numbers, and a name that would stop the server gets quotes."""
    values, repeated = ini.read(text)
    name, wanted = ini.spelled(text, "ServerName"), values.get("ModList", "")
    if "ModList" in repeated:
        raise Refused("variables.ini has ModList more than once. Leave one ModList line and start the container again.")
    if mods.odd_parts(wanted):
        raise Refused("Workshop mod list must be empty or Workshop ids such as 3811913066. Add /version only to pin a number, "
                      "such as 3811913066/27. Join mods with a hyphen, such as 3811913066-3474588989.")
    resolved, typed = lookup.resolve(wanted)
    quote = ini.needs_quotes(name)
    result = ini.replace(text, "ModList", resolved) if resolved != wanted else text
    result = ini.with_quoted_name(result) if quote else result
    changed = quote or resolved != wanted
    shown = ini.read(result)[0].get("ServerName", "")
    return Prepared(text, result if changed else None, shown, values.get("Map", ""), resolved, typed, values.get("ModTagList", ""), quote,
                    tuple(lookup.lines), lookup.found)


def publish(form, new):
    """Everything is staged first and then renamed into place, so a start that fails leaves the old files whole."""
    if not form.write_config:
        leave_alone(form)
        return
    variables, saved = path_of(form), path_of(form, mods.SAVED_FILE)
    if (folder.read_text(variables) if folder.is_kept(variables) else None) != new.read:
        raise Changed
    files = [("login.ini", f'login="{form.login}"\ndedicated_key="{form.key}"\n', 0o600)]
    if new.text is not None:
        files.append(("variables.ini", new.text, mode_for_owner(form)))
    if not folder.is_kept(path_of(form, DECKS)):
        files.append((DECKS, NO_DECKS, mode_for_owner(form)))
    if new.lines and os.path.isdir(saved) and not os.path.islink(saved):
        say(f"warning: {saved} is a directory, so Workshop Versions were not saved. The next start reads each Config.ini again.")
    elif new.lines:
        files.append((mods.SAVED_FILE, "".join(f"{line}\n" for line in new.lines), 0o600))
    if new.quoted:
        say("Put quotes around the server name in variables.ini. Eugen's server stops on [ ] or = in a name without them.")
    # A start that changes nothing writes nothing, so it also works on a disk that is full.
    replace(form, [(name, text, mode) for name, text, mode in files if not folder.is_exactly(path_of(form, name), text, mode)])
    if form.web_ui:
        folder.make_readable(variables)
        folder.make_readable(path_of(form, DECKS))

    what = "Kept variables.ini for" if new.read is not None else "Wrote WARNO settings for"
    with_mods = f" ModList {new.mods}." if new.mods else ""
    say(f"{what} {new.name} on port {form.port}. Map {new.map}.{with_mods} Key last 4 {key_tail(form)}.")
    if new.map or new.mods or new.tags:
        advice.about_mods(new.typed_mods, new.map, new.tags, form.web_ui)


def replace(form, files):
    """Puts (name, text, mode) files in place, all of them staged before the first one is replaced."""
    if not files:
        return
    try:
        stage = folder.make_stage(form.settings)
    except OSError as problem:
        raise not_written(form, problem) if problem.errno in folder.FULL else Refused(folder.NO_STAGE.format(form.settings)) from None
    try:
        for name, text, mode in files:
            folder.write_new(f"{stage}/{name}", text, mode)
        for name, _, _ in files:
            folder.publish(f"{stage}/{name}", path_of(form, name))
        folder.keep_names(form.settings)
    except OSError as problem:
        raise not_written(form, problem) from None
    finally:
        folder.remove_stage(stage)


def not_written(form, problem):
    return Refused(f"Could not write the settings in {form.settings}: {problem.strerror}. Check that the settings folder is writable and has "
                   "free space, then try again.", over=(lambda: folder.has_room(form.settings)) if problem.errno in folder.FULL else None)


def leave_alone(form):
    path = path_of(form, "login.ini")
    if os.path.islink(path):
        say("warning: login.ini in the settings folder is a link, so its permissions were left as they are.")
    else:
        try:
            os.chmod(path, 0o600)
        except OSError:
            raise Refused(f"Could not restrict permissions on {path}. Check that the settings folder is writable, "
                          "then start the container again.") from None
    say("Left existing WARNO settings in place.")
