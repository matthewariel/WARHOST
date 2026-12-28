"""What the page may ask for, and the picture of the server it gets back. Section by section the contract is docs/CONTROL.md."""
import hashlib
import json

from warhost import folder, ini, lobby, mods, settings
from warhost.engine import OFFLINE, RUNNING, STARTING, STOPPING
from warhost.form import is_number
from warhost.log import Refused, for_the_page, say
from warhost.memory import LONGEST_NICKNAME, clean_nickname

CHANGED = "Somebody else has changed these settings since this page was loaded. Look at them, then save again."
# Far more than anybody uses. The page must not be able to fill the disk.
MOST_MODS = 200
OWN_ERROR = {"ok": False, "error": "WARHOST ran into an error of its own. The container log has more.", "error_code": "own"}
NOT_SAVED = ("WARHOST cannot write into the settings folder, so Auto start and the nickname may be forgotten when the container restarts. "
             "Check that the disk has free space. WARHOST goes on trying.")


def whole(text):
    """A number from one of the files, or None when it is none."""
    return int(text) if text and is_number(text) else None


def about_all(form, page, version, catalog):
    """What the page wants to know and is the same for every server of this container."""
    return {"address": page.where if page else "", "host": "unraid" if form.unraid else "docker", "container": form.container,
            "versions": {"warhost": version, "game": whole(catalog.game), "game_name": catalog.game_name}}


def without_server(port, state, problem, code, since, page, about):
    """The state of a slot that is `empty` or `closed`: every field is there, and nothing in it."""
    return {"ok": True, "state": state, "nickname": "", "auto_start": False, "example": False, "since": since, "step": "", "restarting": False,
            "problem": problem, "problem_code": code, "problem_mod": "", "starts_again_at": None, "stops_when_empty": False,
            "restarts_when_empty": False, "restart_asked": False, "address_changed": False, "players": 0, "players_known": False, "counts_ai": False,
            "matchmaking": "unknown", "running": None, "saved": None, "revision": "", "unsaved_note": "", "mods": [], "last_mod_check": None,
            "ports": {"game": port, "page": page.port if page else None}, **about}


class Desk:
    def __init__(self, form, engine, memory, clock, catalog, page, about, sample, still_there=lambda: None):
        """`about` is what about_all() gives. `still_there` raises a Refused when the folder has become something else."""
        self.form, self.engine, self.memory, self.clock, self.catalog, self.page = form, engine, memory, clock, catalog, page
        self.about_all, self.sample, self.still_there = about, sample, still_there

    def handle(self, request):
        """Answers a control.Request, now or when a restart has been prepared."""
        try:
            if getattr(self, request.command)(request, **request.fields) is not ANSWERED:
                request.answer(self.picture())
        except Refused as problem:
            request.answer({"ok": False, "error": for_the_page(problem, "try again"), "error_code": problem.code})
        except Exception:
            request.answer(OWN_ERROR)
            raise

    # The commands. Their fields have the right types already.

    def state(self, _):
        pass

    def create(self, _):
        """The slot has a server by now, from another window or a second tap. It stays as it is."""

    def about(self, _, nickname=None, auto_start=None):
        """What is only about the server and not in Eugen's files. It counts at once, and touches nothing that runs."""
        self.still_there()
        if nickname is not None:
            kept = clean_nickname(nickname)
            if kept is None:
                raise Refused(f"A nickname has at most {LONGEST_NICKNAME} characters, and no line breaks or marks that cannot be seen.", "settings")
            self.memory.nickname = kept
        if auto_start is not None and auto_start is not self.memory.auto_start:
            self.memory.auto_start = auto_start
            say(f"Auto start is {'on' if auto_start else 'off'} now, as asked on the page.")
        self.memory.save()

    def start(self, _):
        self.engine.start()

    def stop(self, _, when):
        self.engine.stop() if when == "now" else self.engine.stop_when_empty()

    def keep_running(self, _):
        self.engine.keep_running()

    def check_mods(self, _):
        self.engine.check_mods()

    def save(self, _, lobby, revision):
        self._save(lobby, revision)
        self.engine.settings_changed()

    def restart(self, request, lobby=None, revision=None, when="now"):
        self.engine.need_no_restart()
        kept = "Your settings are saved. " if lobby is not None and self._save(lobby, revision) else ""
        if when == "empty":
            try:
                self.engine.restart_when_empty()
            except Refused as problem:
                raise Refused(f"{kept}{problem}", problem.code) from None
            return None

        def answer(problem):
            if problem is None:
                try:
                    request.answer(self.picture())
                except Exception:
                    request.answer(OWN_ERROR)
                    raise
            else:
                goes_on = "" if problem.code == "called_off" else "The restart was not made, and the server goes on as it is. "
                request.answer({"ok": False, "error": f"{kept}{goes_on}{for_the_page(problem, 'try again')}", "error_code": problem.code})
        self.engine.restart(answer)
        return ANSWERED

    def mod(self, _, id, mode, version=None):
        self.still_there()
        text, _ = self._files()
        on = dict(mods.split(ini.read(text or "")[0].get("ModList", "")))
        if id not in self.memory.mods and len(self.memory.mods) >= MOST_MODS:
            raise Refused("WARHOST remembers too many mods already.")
        if id in on and mode == "follow" and not self.form.write_config:
            raise Refused("Write Config From Form is off, so WARHOST never changes the Version of a mod. Change it in variables.ini, or pin it here.")
        files = []
        if id in on:
            # A bare id is looked up at the next start. A number WARHOST wrote itself follows already.
            saved = mods.read_saved(self.form.settings).get(id, mods.Saved())
            number = version if mode == "pin" else on[id] if not mods.is_pin(on[id], saved) else ""
            if number != on[id]:
                files.append(("variables.ini", lobby.with_mod(text, id, number), settings.mode_for_owner(self.form)))
        if mode == "pin" and (marked := mods.marked_as_pin(self.form.settings, id, version)):
            files.append((mods.SAVED_FILE, marked, 0o600))
        settings.replace(self.form, files)
        about = self.memory.about(id)
        if mode == "pin":
            about["pin"] = version
        else:
            about.pop("pin", None)
        self.memory.save()

    # The files

    def _files(self):
        """The text of variables.ini and of params_for_ai.json as the next start would find them. None for a file that is not there."""
        return tuple(folder.read_text(settings.path_of(self.form, name)) for name in ("variables.ini", settings.DECKS))

    def _known_version(self, mod):
        saved = mods.read_saved(self.form.settings).get(mod, mods.Saved())
        return mods.newer(saved, self.memory.mods.get(mod, {}))[1] or self.catalog.version(mod)

    def _save(self, new, revision):
        """Returns whether anything was written."""
        self.still_there()
        for name in ("variables.ini", settings.DECKS):
            folder.is_kept(settings.path_of(self.form, name))
        text, decks = self._files()
        if revision != self.revision(text, decks):
            raise Refused(CHANGED, "changed_elsewhere")
        new_text, new_decks, other = lobby.save(new, text, decks, self.catalog, self.sample, self.memory.other_setup, self.memory.pins(),
                                                self._known_version, self.form.write_config)
        changed = new_text != text or new_decks is not None
        if changed:
            self._write(new_text if new_text != text else None, new_decks, text, decks)
            say("The page saved new lobby settings. They are used at the next start.")
        self.memory.other_setup, self.memory.example = other, False
        self.memory.save()
        return changed

    def _write(self, text, decks, old_text=None, old_decks=None):
        """Writes the ones that are not None, with a copy of what was there."""
        files = []
        for name, new, old in (("variables.ini", text, old_text), (settings.DECKS, decks, old_decks)):
            if new is not None:
                files += [(f"{name}.bak", old, 0o600)] if old is not None else []
                files.append((name, new, settings.mode_for_owner(self.form)))
        settings.replace(self.form, files)

    def revision(self, text, decks):
        """Changes with everything the owner can change, and not when a start only fills in the Version of a followed mod."""
        shown = lobby.read(text, decks, self.memory.other_setup)
        rest = [line for line in ini.lines(text or "") if ini.parse(line).key not in lobby.SHOWN]
        there = json.dumps([shown, rest, lobby.parse_decks(decks or settings.NO_DECKS) or decks, sorted(self.memory.pins().items())], sort_keys=True)
        return hashlib.sha256(there.encode()).hexdigest()[:32]

    # The picture

    def picture(self):
        engine = self.engine
        text, decks = self._files()
        running = engine.running if engine.state in (RUNNING, STARTING, STOPPING) else None
        report = engine.report if engine.state == RUNNING else None
        problem, code, mod = engine.problem, engine.problem_code, engine.problem_mod
        # A running server's own problem is only a restart that was not made. What is wrong right now comes before that.
        if engine.is_offline():
            problem, code, mod = OFFLINE, "eugen", ""
        elif self.memory.unsaved and (not problem or engine.state == RUNNING):
            problem, code, mod = NOT_SAVED, "settings", ""
        checked = [about["checked"] for about in self.memory.mods.values() if about.get("checked")]
        return {
            "ok": True, "state": engine.phase(), "nickname": self.memory.nickname, "auto_start": self.memory.auto_start,
            "example": self.memory.example, "since": engine.since, "step": engine.step, "restarting": engine.is_restarting(),
            "problem": problem, "problem_code": code, "problem_mod": mod, "starts_again_at": engine.starts_again_at,
            "stops_when_empty": engine.stopping_when_empty, "restarts_when_empty": engine.restarts_when_empty(),
            "restart_asked": engine.restart_asked, "address_changed": engine.has_moved(),
            "players": report.players if report else 0, "players_known": bool(report and report.fresh and not running.counts_ai),
            "counts_ai": bool(running and running.counts_ai), "matchmaking": engine.matchmaking,
            "running": running.lobby if running else None, "saved": lobby.read(text, decks, self.memory.other_setup),
            "revision": self.revision(text, decks), "unsaved_note": lobby.kept_unseen(text, decks),
            "mods": self._mods(text, running), "last_mod_check": int(max(checked)) if checked else None,
            "ports": {"game": self.form.port, "page": self.page.port if self.page else None}, **self.about_all,
        }

    def _mods(self, text, running):
        """Every mod of this image's lists and every other one that is on."""
        on = dict(mods.split(ini.read(text or "")[0].get("ModList", "")))
        saved, runs = mods.read_saved(self.form.settings), running.versions if running else {}
        found = []
        for mod in dict.fromkeys([*self.catalog.mods, *on, *runs]):
            about, listed = self.memory.mods.get(mod, {}), self.catalog.mods.get(mod)
            pinned = mods.is_pin(on[mod], saved.get(mod, mods.Saved())) if on.get(mod) else "pin" in about and mod not in on
            latest = mods.newer(saved.get(mod, mods.Saved()), about)[1]
            found.append({
                "id": mod, "name": listed.name if listed else about.get("title", ""), "author": listed.author if listed else "",
                "kind": listed.kind if listed else "mod", "on": mod in on, "mode": "pin" if pinned else "follow",
                "pinned": whole(on.get(mod) or about.get("pin")) if pinned else None, "running": whole(runs.get(mod)), "latest": whole(latest),
                "built_for": whole(about.get("built_for")), "pending": bool(self.form.write_config and mod in runs and not pinned and latest and latest != runs[mod]),
                "checked": int(about["checked"]) if about.get("checked") else None, "note": about.get("note", "")})
        return found


# From a command that answers by itself, now or later.
ANSWERED = object()
