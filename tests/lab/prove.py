"""Shows that the lab catches real bugs: it breaks a copy of WARHOST and expects red.

    python3 tests/lab/prove.py --image REF [--only NAME]

Each entry changes one place in a scratch image made from REF and runs the checks that
should notice. Exit 0 when every bug was caught, 1 when one got through, 2 when an entry
no longer fits the code. After a rewrite, write the same bugs for the new code.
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

from checks import BROWSER  # noqa: E402

# name, what an owner would suffer, file in the image, old text, new text, checks that have to turn red
BUGS = [
    ("restart-does-nothing", "Save and restart says restarted, and the old game process goes on with the old settings",
     "/server/warhost/engine.py", "                self._stop_server(LAUNCH)\n            answer(problem)", "                pass\n            answer(problem)",
     ("save-and-restart", "ui-restart")),
    ("restart-stops-first", "Save and restart ends the match before it knows whether the new settings can start",
     "/server/warhost/engine.py", "                self._prepare(RESTART, answer)", "                self._stop_server(BEGIN)\n                answer(None)",
     ("restart-checks-first",)),
    ("stopped-is-forgotten", "A server the owner stopped is running again after an update",
     "/server/warhost/memory.py", "self.wanted = \"stopped\" if found.get(\"wanted\") == \"stopped\" else \"running\"", "self.wanted = \"running\"",
     ("stopped-stays-stopped",)),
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
    ("cookie-of-one-server", "A sign-in is good for one server only, because each works out a cookie key of its own",
     "/server/warhost/sign_in.py", 'b"warhost cookie 1" + ', 'b"warhost cookie 1" + os.urandom(8) + ',
     ("one-sign-in", "sign-in")),
    ("open-to-every-name", "Without a password the page also answers to a name on the internet, so a foreign website could drive it",
     "/server/webui/routes.py", "not auth.is_own_name(request.header(\"Host\"))", "False",
     ("host-rule",)),
    ("neighbours-forgotten", "After an update the page has forgotten the servers whose container is off",
     "/server/warhost/desk.py", "            self.memory.neighbours = servers\n            self.memory.save()", "            self.memory.neighbours = servers",
     ("neighbour-off",)),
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
    ("stop-forgotten-on-a-full-disk", "A stop on a full disk is never saved, so the server is running again after a reboot",
     "/server/warhost/memory.py", "            self.unsaved = True", "            self.unsaved = False",
     ("full-disk",)),
    ("list-does-not-scroll", "The lower rows of the map lists cannot be reached",
     "/server/webui/index.html", ".list { flex: 1 1 0; min-height: 8rem; overflow: auto;", ".list { flex: 1 1 0; min-height: 8rem; overflow: hidden;",
     ("ui-lists",)),
]


def run(*command, **options):
    return subprocess.run(command, capture_output=True, text=True, **options)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", required=True)
    parser.add_argument("--only", action="append", default=[])
    options = parser.parse_args()
    missed = stale = 0
    for name, harm, path, old, new, checks in BUGS:
        if options.only and name not in options.only:
            continue
        checks = [check for check in checks if BROWSER or not check.startswith("ui-")]
        if not checks:
            print(f"LEFT OUT  {name}: only the browser could see it, see BROWSER in tests/lab/checks/__init__.py")
            continue
        done = run("docker", "run", "--rm", "--network", "none", "--label", "scope=warhost-lab", "--entrypoint", "cat", options.image, path)
        if done.returncode or done.stdout.count(old) != 1:
            print(f"STALE  {name}: {path} no longer has the text this bug replaces")
            stale += 1
            continue
        tag = f"warhost-lab:broken-{name}"
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "file").write_text(done.stdout.replace(old, new))
            pathlib.Path(folder, "file").chmod(0o755)
            pathlib.Path(folder, "Dockerfile").write_text(f"FROM {options.image}\nLABEL scope=warhost-lab\nCOPY file {path}\n")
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
