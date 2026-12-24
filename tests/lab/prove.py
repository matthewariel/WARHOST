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
     "/server/entrypoint-unraid.sh", "on_usr1() {\n  restart_requested=1\n  kill_upstream\n}", "on_usr1() {\n  :\n}",
     ("save-and-restart", "ui-restart")),
    ("page-is-root", "The page keeps its root rights and writes the settings itself instead of asking its helper",
     "/server/webui/server.py", "    run_http(drop=True)", "    sock_path.unlink()\n    run_http(drop=False)",
     ("page-has-no-rights",)),
    ("helper-is-skipped", "The page, without rights, tries to write the settings itself",
     "/server/webui/server.py", "    if not sock_path.exists():\n        try:", "    if True:\n        try:",
     ("save-keeps-match", "ui-save")),
    ("key-in-log", "The start line shows the whole dedicated key",
     "/server/entrypoint-unraid.sh", "key_tail=$(printf '%s' \"$EUGEN_DEDICATED_KEY\" | tail -c 4)", "key_tail=$EUGEN_DEDICATED_KEY",
     ("secrets",)),
    ("stop-is-ignored", "The start script does not pass a stop on to the game server",
     "/server/entrypoint-unraid.sh", "on_stop() {\n  stop_requested=1\n  restart_requested=0\n  kill_upstream\n}", "on_stop() {\n  :\n}",
     ("stop",)),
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
