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

# name, what an owner would suffer, file in the image, old text, new text, checks that have to turn red
BUGS = [
    ("restart-does-nothing", "Save and restart says restarted, and the old game process goes on with the old settings",
     "/server/warhost/signals.py", "    def _on_restart(self, *_):\n        self.restart = True", "    def _on_restart(self, *_):\n        pass",
     ("save-and-restart", "ui-restart")),
    ("page-is-root", "The page keeps its root rights and writes the settings itself instead of asking its helper",
     "/server/webui/server.py", "    run_http(drop=True)", "    sock_path.unlink()\n    run_http(drop=False)",
     ("page-has-no-rights",)),
    ("helper-is-skipped", "The page, without rights, tries to write the settings itself",
     "/server/webui/server.py", "    if not sock_path.exists():\n        try:", "    if True:\n        try:",
     ("save-keeps-match", "ui-save")),
    ("key-in-log", "The start line shows the whole dedicated key",
     "/server/warhost/form.py", "os.fsencode(form.key)[-4:]", "os.fsencode(form.key)",
     ("secrets",)),
    ("stop-is-ignored", "The start code does not pass a stop on to the game server",
     "/server/warhost/signals.py", "    def _on_stop(self, *_):\n        self.stop = True", "    def _on_stop(self, *_):\n        pass",
     ("stop",)),
    ("steam-is-deaf", "A start that waits for Steam does not notice a stop",
     "/server/warhost/signals.py", "        if self.stop:\n            raise Stopped", "        if False:\n            raise Stopped",
     ("stop-while-steam-hangs",)),
    ("mods-stay-behind", "Every number in ModList counts as typed by the owner, so no mod is ever followed, as in v1.20",
     "/server/warhost/mods.py", "if number and (number != saved.version or saved.mark == \"pin\"):", "if number:",
     ("mods-follow-steam",)),
    ("waits-twice", "The time spent waiting for a Steam that hangs is not counted, so one start waits for it twice",
     "/server/warhost/steam.py", "        if status != 0:\n            self.left -= time.monotonic() - begin", "        if False:\n            pass",
     ("new-mods-steam-hangs",)),
    ("dead-server-is-silent", "The log says nothing about a game process that died",
     "/server/warhost/supervisor.py", "        say(f\"The dedicated server ended by itself", "        str(f\"The dedicated server ended by itself",
     ("game-dies",)),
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
