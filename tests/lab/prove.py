"""Shows that the lab catches real bugs: it breaks a copy of WARHOST and expects red.

    python3 tests/lab/prove.py --image REF [--only NAME] [--part N/M] [--fits]

Each entry changes one place in a scratch image made from REF and runs the checks that
should notice. Exit 0 when every bug was caught, 1 when one got through, 2 when an entry
no longer fits the code. After a rewrite, write the same bugs for the new code. --fits
only looks for entries that need that, which takes seconds.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from checks import ALL  # noqa: E402

# name, what an owner would suffer, file in the image, old text, new text, checks that have to turn red.
# One without an old text waits for its code: then the new text says what to break.
BUGS = [
    ("new-server-starts-itself", "A new install shows up in WARNO's list before its owner has looked at it, and so does every server from Set up",
     "/server/warhost/engine.py", "        if not memory.example and (memory.auto_start or", "        if memory.example or (memory.auto_start or",
     ("new-install-stays-off", "set-up-a-free-place")),
    ("auto-start-is-ignored", "A server without Auto start is running again after an update",
     "/server/warhost/engine.py", "        if not memory.example and (memory.auto_start or", "        if not memory.example and (True or",
     ("auto-start-decides",)),
    ("update-switches-off", "The first update from v1.22 leaves every server off, because nobody has written down that it starts with its container",
     "/server/warhost/server.py", "ran_before=not form.many", "ran_before=False",
     ("auto-start-after-update", "several-become-one", "upgrade-stuck-mod")),
    ("stop-reaches-the-first", "Stop ends the match on the first server, whichever was meant",
     "/server/warhost/supervisor.py", "        elif port in self.servers:\n            self.hand_over(port, request)",
     "        elif port in self.servers:\n            self.hand_over(min(self.servers) if command == \"stop\" else port, request)",
     ("save-goes-to-the-right-folder", "five-at-once")),
    ("save-lands-next-door", "The settings of one server are saved over those of the first",
     "/server/warhost/desk.py", "                files.append((name, new, settings.mode_for_owner(self.form)))\n        settings.replace(self.form, files)",
     "                files.append((name, new, settings.mode_for_owner(self.form)))\n"
     "        settings.replace(self.form._replace(settings=self.form.settings.replace(str(self.form.port), str(self.form.port // 10 * 10))), files)",
     ("save-goes-to-the-right-folder",)),
    ("link-leads-next-door", "A server reads the settings of the one before it",
     "/server/warhost/game.py", "os.symlink(f\"{settings}/{name}\", ", "os.symlink(f\"{settings}/{name}\".replace(\"1/settings\", \"0/settings\"), ",
     ("five-at-once", "run-folder-holds-links")),
    ("bans-are-lost", "The list of banned players is in the container and gone with the next update",
     "/server/warhost/game.py", "MADE_BY_THE_SERVER = (\"banned_clients.ini\",)", "MADE_BY_THE_SERVER = ()",
     ("run-folder-holds-links",)),
    ("program-link-is-wrong", "The link to Eugen's server leads nowhere, so none of the five starts",
     "/server/warhost/game.py", "os.symlink(f\"{server_root}/{name}\", ", "os.symlink(f\"{server_root}/gone/{name}\", ",
     ("players-in-log", "five-at-once")),
    ("one-crash-ends-all", "Without a page one server that dies takes the container and all the others along",
     "/server/warhost/supervisor.py", "or any(engine.exit_code is None and engine.is_busy() for engine in engines)", "or False",
     ("no-page-many",)),
    ("held-folder-ends-all", "One server that still runs in its old container keeps the others from starting",
     "/server/warhost/supervisor.py", "            if new or not self.page and len(others) == 1:", "            if True:",
     ("old-one-still-runs",)),
    ("closed-for-ever", "A server whose old container has ended stays closed until somebody restarts them all",
     "/server/warhost/supervisor.py", "        if self.waits_for_folders() and self.clock.steady() >= self.look_at:", "        if False:",
     ("old-one-still-runs", "two-folders-one-port")),
    ("old-mount-is-not-seen", "With the Settings Folder of v1.22 the owner's server is gone and an example is there instead",
     "/server/warhost/places.py", "    if not many and has_run_one(mount) and not only_looked_in(mount, first_port):", "    if False:",
     ("old-mount-as-before", "rollback")),
    ("visit-takes-over", "After one start of v1.22 on the folder for five, only its stray server is there and the five are gone",
     "/server/warhost/places.py", "    many = os.path.lexists(f\"{mount}/{MARKER}\")", "    many = False",
     ("there-and-back",)),
    ("copy-is-a-free-place", "The page offers to set up a place whose folder holds a copy of another server",
     "/server/warhost/places.py", "        if port not in used and not is_another_s(mount, port):", "        if port not in used:",
     ("two-folders-one-port", "several-become-one")),
    ("stray-one-hides-the-owner-s", "Whoever changes the Settings Folder before the update gets a server with the default name, and none of his own",
     "/server/warhost/places.py", " and not only_looked_in(mount, first_port):", ":",
     ("folder-changed-first",)),
    ("copy-stops-the-server", "A backup of a server's folder beside it keeps the server from starting",
     "/server/warhost/places.py", "        if len(found) > 1 and len(named) == 1:", "        if False:",
     ("two-folders-one-port",)),
    ("lines-of-the-wrong-server", "The log puts the lines of every server under the first one's game port",
     "/server/warhost/server.py", "        return log.about(self.name)", "        return log.about(self.name and self.name // 10 * 10)",
     ("five-at-once",)),
    ("nickname-in-the-log", "The owner's own name for a server is in the log, which people post when they ask for help",
     "/server/warhost/desk.py", "            self.memory.nickname = kept\n", "            self.memory.nickname = kept\n            say(f\"The nickname is {kept} now.\")\n",
     ("nickname",)),
    ("older-ones-are-not-named", "The page does not tell of a container with v1.22 that could be brought into this one",
     "/server/webui/others.py", "if server.startswith(\"WARHOST\") else None", "if False else None",
     ("other-containers",)),
    ("restart-does-nothing", "Save and restart says restarted, and the old game process goes on with the old settings",
     "/server/warhost/engine.py", "                self._stop_server(LAUNCH)\n            answer(problem)", "                pass\n            answer(problem)",
     ("save-and-restart", "ui-restart")),
    ("restart-stops-first", "Save and restart ends the match before it knows whether the new settings can start",
     "/server/warhost/engine.py", "                self._prepare(RESTART, answer)", "                self._stop_server(BEGIN)\n                answer(None)",
     ("restart-checks-first",)),
    ("crashes-for-ever", "A server that cannot run is started again and again without an end",
     "/server/warhost/engine.py", "ENDS, WITHIN = 3, 600", "ENDS, WITHIN = 3, 1",
     ("game-dies",)),
    ("throws-players-out", "Players in the lobby do not count, so a server with people in it stops and restarts by itself",
     "/server/warhost/updates.py", "if not report.fresh or report.playing or report.players:", "if not report.fresh or report.playing:",
     ("mod-update-while-running",)),
    ("page-stays-dead", "A page that died is not started again",
     "/server/warhost/page.py", "        self.next_try = now + pause", "        self.next_try = now + 10 ** 6",
     ("page-comes-back",)),
    ("disk-never-sleeps", "Eugen's server writes its status into the settings folder every 10 seconds",
     "/server/warhost/status.py", "    if place:\n", "    if False:\n",
     ("disks-can-sleep",)),
    ("computer-on-the-wrong-side", "People and the computer change sides in a lobby against AI, as in v1.22",
     "/server/warhost/lobby.py", "\"The side people play\") == 2 else 2", "\"The side people play\") == 1 else 2",
     ("players-vs-ai",)),
    ("page-is-root", "The page keeps its root rights",
     "/server/webui/server.py", "    give_up_root()\n    server.site", "    server.site",
     ("page-has-no-rights",)),
    ("password-in-environment", "The page gets the WebUI password itself, where everything it runs can read it",
     "/server/warhost/page.py", "        self.environment.update(", "        self.environment.update(WARHOST_NOTE=form.password)\n        self.environment.update(",
     ("secrets",)),
    ("cookie-of-one-container", "A sign-in is good for one container only, because each works out a cookie key of its own",
     "/server/warhost/sign_in.py", 'b"warhost cookie 1" + ', 'b"warhost cookie 1" + os.urandom(8) + ',
     ("sign-in",)),
    ("open-to-every-name", "Without a password the page also answers to a name on the internet, so a foreign website could drive it",
     "/server/webui/routes.py", "not auth.is_own_name(request.header(\"Host\"))", "False",
     ("host-rule",)),
    ("key-in-log", "The start line shows the whole dedicated key",
     "/server/warhost/form.py", "os.fsencode(form.key)[-4:]", "os.fsencode(form.key)",
     ("secrets",)),
    ("stop-is-ignored", "docker stop is not passed on to the game server",
     "/server/warhost/signals.py", "    def _on_stop(self, *_):\n        self.stop = True", "    def _on_stop(self, *_):\n        pass",
     ("stop",)),
    ("mods-stay-behind", "Every number in ModList counts as typed by the owner, so no mod is ever followed, as in v1.20",
     "/server/warhost/mods.py", "    return bool(number) and (", "    return bool(number) or bool(number) and (",
     ("mods-follow-steam",)),
    ("waits-twice", "The time spent waiting for a Steam that hangs is not counted, so one start waits for it twice",
     "/server/warhost/steam.py", "        if status != 0:\n            self.left -= time.monotonic() - begin", "        if False:\n            pass",
     ("new-mods-steam-hangs",)),
    ("dead-server-is-silent", "The log says nothing about a game process that died",
     "/server/warhost/engine.py", "            say(f\"The dedicated server ended by itself {words}, so", "            str(f\"The dedicated server ended by itself {words}, so",
     ("game-dies-no-page",)),
    ("save-slips-through", "A mod saved while the old server goes down for a restart runs without its number, and nobody can join",
     "/server/warhost/engine.py", "        if not self.parts.is_current():", "        if False:",
     ("save-during-restart",)),
    ("gives-up-on-a-port", "A port that is taken for some seconds leaves the server off until somebody presses Start",
     "/server/warhost/engine.py", "        elif problem.over:", "        elif False:",
     ("port-comes-free",)),
    ("auto-start-forgotten-on-a-full-disk", "Auto start that was switched on a full disk is never saved, so a reboot brings the old choice back",
     "/server/warhost/memory.py", "            self.unsaved = True", "            self.unsaved = False",
     ("full-disk",)),
    ("page-does-not-scroll", "The lower maps and rules cannot be reached",
     "/server/webui/app.css", "html { scroll-padding-top: calc(var(--strip-now) + 20px);", "html { overflow: hidden;",
     ("ui-lists",)),
    ("save-forgets-the-map", "The page saves the match rules and forgets the map that was picked",
     "/server/webui/js/settings.js", "const FIELDS = [\"serverName\", \"map\", ", "const FIELDS = [\"serverName\", ",
     ("ui-save",)),
    ("old-numbers-stay", "When WARHOST does not answer, the page goes on showing the players of a minute ago and offers Stop",
     "/server/webui/js/servers.js", "  if (page.lost) return \"no_contact\";\n", "",
     ("ui-gone-and-back",)),
    ("changes-lost-by-reload", "What was typed and not saved is gone after a reload",
     "/server/webui/js/drafts.js", "    if (text) sessionStorage.setItem(STORE, text);\n    else ", "    ",
     ("ui-gone-and-back",)),
    ("last-one-wins", "The page saves over what somebody else has saved in the meantime, and says nothing",
     "/server/webui/js/servers.js", "    server.conflict = { theirs, revision };", "    server.revision = revision;",
     ("ui-two-owners",)),
    ("waiting-throws-out", "Stop when everyone has left stops at once, with people in the lobby",
     "/server/webui/js/question.js", "isStop ? stopWhenEmpty(server) :", "isStop ? stop(server) :",
     ("ui-stop-with-people",)),
    ("no-reason-given", "A server that cannot start says so and not why",
     "/server/webui/js/notices.js", "[h(\"p\", {}, text || problem), list(", "[list(",
     ("ui-failed-start",)),
    ("restart-does-not-wait", "Restart when everyone has left restarts at once, with a match going on",
     "/server/warhost/desk.py", "        if when == \"empty\":", "        if False:",
     ("restart-when-empty", "ui-next-map")),
    ("address-is-lost", "Eugen's server never hears the public address that was looked up, so nobody from outside can join",
     "/server/warhost/game.py", "\"EXPOSEDIP\": address", "\"EXPOSEDIP\": \"\"",
     ("public-address",)),
    ("new-address-unnoticed", "After the provider has changed the address nobody can join until the owner restarts the server",
     "/server/warhost/supervisor.py", "            self.public.tick()", "            pass",
     ("public-address-changes",)),
    ("mods-stay-unknown", "The page never hears what Steam says of a mod that is not on",
     "/server/warhost/desk.py", "        self.engine.check_mods()", "        pass",
     ("mods-looked-up-for-the-page",)),
    ("ai-on-the-wrong-side", "The decks for the computer are saved for the side people play",
     "/server/webui/js/settings.js", "settings.humanSide === 1 ? \"1\" : \"0\"", "settings.humanSide === 1 ? \"0\" : \"1\"",
     ("ui-against-ai",)),
    ("deaf-to-fingers", "On a phone the page cannot be scrolled with a finger, while the wheel and the keyboard still work",
     "/server/webui/app.css", "html { scroll-padding-top: calc(var(--strip-now) + 20px);", "html { touch-action: none;",
     ("ui-lists",)),
    ("one-look-too-faint", "In one of the ten looks the smaller words can hardly be read",
     "/server/webui/themes.css", "--ink: #13232a; --ink-2: #37494f;", "--ink: #13232a; --ink-2: #9fb0a8;",
     ("ui-looks",)),
]


def run(*command, **options):
    return subprocess.run(command, capture_output=True, text=True, **options)


def files_of(image, paths):
    """What is in these files of the image, None for one that is not there."""
    look = "import json, os, sys; print(json.dumps({path: open(path).read() if os.path.isfile(path) else None for path in sys.argv[1:]}))"
    done = run("docker", "run", "--rm", "--network", "none", "--label", "scope=warhost-lab", "--entrypoint", "python3", image, "-c", look, *sorted(paths))
    if done.returncode:
        print(f"INFRA  could not look into {image}: {done.stderr.strip()[-300:]}")
        sys.exit(2)
    return json.loads(done.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", required=True)
    parser.add_argument("--only", action="append", default=[], metavar="NAME", help="one bug. May be repeated")
    parser.add_argument("--fits", action="store_true", help="only say which entries no longer fit the code")
    parser.add_argument("--part", metavar="N/M", default="1/1", help="share N of M of the bugs, to run several beside each other")
    options = parser.parse_args()
    part, parts = map(int, options.part.split("/"))
    chosen = [bug for bug in BUGS if not options.only or bug[0] in options.only][part - 1::parts]
    missed = stale = 0
    known, files = {check.name for check in ALL}, files_of(options.image, {bug[2] for bug in BUGS})
    for name, harm, path, old, new, checks in chosen:
        text = files[path]
        wrong = f"{path} no longer has the text this bug replaces" if text is None or old and text.count(old) != 1 else ""
        if old is None:
            wrong = f"waits for its text in {path}: {new}"
        if gone := set(checks) - known:
            wrong = f"no check is called {' or '.join(sorted(gone))}"
        if wrong:
            print(f"STALE  {name}: {wrong}", flush=True)
            stale += 1
        if wrong or options.fits:
            continue
        tag = f"warhost-lab:broken-{name}"
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "file").write_text(text.replace(old, new))
            pathlib.Path(folder, "file").chmod(0o755)
            # The file first: two shares beside each other would share a layer with only the label, and the one that cleans up takes it from the other.
            pathlib.Path(folder, "Dockerfile").write_text(f"FROM {options.image}\nCOPY file {path}\nLABEL scope=warhost-lab\n")
            built = run("docker", "build", "-q", "-t", tag, folder)
        if built.returncode:
            print(f"INFRA  {name}: {built.stderr.strip()[-300:]}")
            return 2
        try:
            lab = run("sh", str(REPO / "scripts/lab.sh"), "--image", tag, *[part for check in checks for part in ("--only", check)])
            report = pathlib.Path(lab.stdout.strip().rsplit(" ", 1)[-1]).with_name("report.json")
            results = {item["name"]: item for item in json.loads(report.read_text())["checks"]}
        finally:
            run("docker", "image", "rm", tag)
        print(f"{name}: {harm}")
        for check in checks:
            caught = results[check]["status"] == "fail"
            missed += not caught
            print(f"  {'caught' if caught else 'MISSED'} by {check}: {results[check]['message'][:220]}", flush=True)
    return 2 if stale else 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
