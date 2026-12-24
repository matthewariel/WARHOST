"""Writes the settings folder for one start: login.ini, variables.ini, params_for_ai.json and the mods' Versions."""
import os
from typing import NamedTuple

from warhost import advice, folder, lobby_file, mods
from warhost.form import key_tail
from warhost.log import Refused, say

NO_DECKS = '{\n  "0": [],\n  "1": []\n}\n'


class Lobby(NamedTuple):
    """variables.ini as this start leaves it. `text` is None when the owner's file stays untouched."""
    text: str | None
    name: str = lobby_file.DEFAULT_NAME
    map: str = lobby_file.DEFAULT_MAP
    mods: str = ""
    typed_mods: str = ""
    tags: str = ""
    quoted: bool = False


def need_own_files(form):
    """With Write Config From Form off, all three files are the owner's to bring."""
    if not all(os.path.isfile(f"{form.settings}/{name}") for name in ("login.ini", "variables.ini", "params_for_ai.json")):
        raise Refused(f"Write Config From Form is false, and login.ini, variables.ini, or params_for_ai.json is missing from {form.settings}. "
                      "Set Write Config From Form to true, or put the missing file in that folder.")


def leave_alone(form):
    path = f"{form.settings}/login.ini"
    if os.path.islink(path):
        say("warning: login.ini in the settings folder is a link, so its permissions were left as they are.")
    else:
        try:
            os.chmod(path, 0o600)
        except OSError:
            raise Refused(f"Could not restrict permissions on {path}. Check that the settings folder is writable, "
                          "then start the container again.") from None
    say("Left existing WARNO settings in place.")


def update(text, lookup):
    """What this start makes of the owner's variables.ini: mods get their numbers, and a name that would stop the server gets quotes."""
    values, repeated = lobby_file.read(text)
    name, wanted = values.get("ServerName", ""), values.get("ModList", "")
    if "ModList" in repeated:
        raise Refused("variables.ini has ModList more than once. Leave one ModList line and start the container again.")
    if not mods.is_valid(wanted):
        raise Refused("Workshop mod list must be empty or Workshop ids such as 3811913066. Add /version only to pin a number, "
                      "such as 3811913066/27. Join mods with a hyphen, such as 3811913066-3474588989.")
    resolved, typed = lookup.resolve(wanted)
    quote = lobby_file.needs_quotes(name)
    result = lobby_file.with_mods(text, resolved) if resolved != wanted else text
    result = lobby_file.with_quoted_name(result) if quote else result
    changed = quote or resolved != wanted
    return Lobby(result if changed else None, lobby_file.shown_name(name), values.get("Map", ""), resolved, typed, values.get("ModTagList", ""), quote)


def read_and_update(path, lookup):
    """The lookups can take a minute, and the page can save meanwhile. Then the newer file is the one to work on."""
    while True:
        text = folder.read_text(path)
        if text is None:
            raise Refused(f"Could not read {path}. Check that file, then start the container again.")
        lobby = update(text, lookup)
        if folder.read_text(path) == text:
            return lobby


def write(form, lookup, pause, hold=None):
    """Everything is staged first and then renamed into place, so a start that fails leaves the old files whole."""
    variables, decks, saved = (f"{form.settings}/{name}" for name in ("variables.ini", "params_for_ai.json", mods.SAVED_FILE))
    kept, decks_kept = folder.is_kept(variables), folder.is_kept(decks)
    lobby = read_and_update(variables, lookup) if kept else Lobby(lobby_file.SEED)
    for_page = 0o644 if form.web_ui else 0o600
    try:
        stage = folder.make_stage(form.settings)
    except OSError:
        raise Refused(f"Could not prepare a private folder under {form.settings}. Check that the Settings Folder exists and is writable, "
                      "then start the container again.") from None
    try:
        new = [(f"{form.settings}/login.ini", f'login="{form.login}"\ndedicated_key="{form.key}"\n', 0o600)]
        if lobby.text is not None:
            new.append((variables, lobby.text, for_page))
        if not decks_kept:
            new.append((decks, NO_DECKS, for_page))
        if lookup.lines:
            new.append((saved, "".join(f"{line}\n" for line in lookup.lines), 0o600))
        for path, text, mode in new:
            folder.write_new(f"{stage}/{os.path.basename(path)}", text, mode)
        if lobby.quoted:
            say("Put quotes around the server name in variables.ini. Eugen's server stops on [ ] or = in a name without them.")
        # WARHOST_STAGING_HOLD is a test seam, not a form field: wait here while that file exists.
        while hold and os.path.exists(hold):
            pause(0.05)
        for path, _, _ in new:
            if path == saved and os.path.isdir(saved) and not os.path.islink(saved):
                say(f"warning: {saved} is a directory, so Workshop Versions were not saved. The next start reads each Config.ini again.")
            else:
                folder.publish(f"{stage}/{os.path.basename(path)}", path)
        if form.web_ui:
            folder.make_readable(variables)
            folder.make_readable(decks)
    except OSError as problem:
        raise Refused(f"Could not write the settings in {form.settings}: {problem.strerror}. Check that the settings folder is writable and has "
                      "free space, then start the container again.") from None
    finally:
        folder.remove_stage(stage)

    what = "Kept variables.ini for" if kept else "Wrote WARNO settings for"
    with_mods = f" ModList {lobby.mods}." if lobby.mods else ""
    say(f"{what} {lobby.name} on port {form.port}. Map {lobby.map}.{with_mods} Key last 4 {key_tail(form)}.")
    if lobby.map or lobby.mods or lobby.tags:
        advice.about_mods(lobby.typed_mods, lobby.map, lobby.tags)
