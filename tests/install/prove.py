#!/usr/bin/env python3
"""Shows that the install tests notice a mistake: plants one in a copy of the files or of the image, and expects red.

    python3 tests/install/prove.py --image REF [--jobs 3]
    python3 tests/install/prove.py --fits        only looks whether every fault still fits the files. No Docker

Exit 0 when every fault was caught, 1 when one got through, 2 when an entry no longer fits the files or a test could not work.
"""
import argparse
import json
import os
import concurrent.futures
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
UNRAID = list(json.loads((REPO / "tests/install/unraid/versions.json").read_text()))[-1]
PLACES, ENGINE = "/server/warhost/places.py", "/server/warhost/engine.py"

# What an owner would suffer, the check that has to notice, the file (in the image when it begins with /), old text, new text
FAULTS = [
    ("the login on the form does not reach WARHOST", "unraid-install", "templates/warhost.xml", 'Target="EUGEN_LOGIN"', 'Target="EUGEN_USER"'),
    ("WebUI in the menu leads to a port where nothing is", "unraid-install", "templates/warhost.xml", "[PORT:11400]", "[PORT:11401]"),
    ("the form keeps the settings inside the container", "unraid-install", "templates/warhost.xml", 'Target="/server/settings"', 'Target="/server/setting"'),
    ("the form asks for an address that nobody needs to know", "unraid-install", "templates/warhost.xml", ' number, such as 203.0.113.10." Type="Variable" Display="advanced" Required="false" Mask="false"></Config>', ' number, such as 203.0.113.10." Type="Variable" Display="advanced" Required="true" Mask="false"></Config>'),
    ("Unraid does not take the form", "unraid-install", "templates/warhost.xml", "<ExtraParams/>", "<ExtraParams>--no-such-option</ExtraParams>"),
    ("the update in the README updates nothing", "compose", "README.md", "To update: `docker compose pull && docker compose up -d`", "To update: `docker compose up -d`"),
    ("Community Apps refuses the form", "form", "templates/warhost.xml", "<Category>GameServers:</Category>", "<Category/>"),
    ("the compose file loses the settings with every update", "compose", "docker-compose.yml", "- ./warhost:/server/settings", "- ./warhost:/server/setting"),
    ("the compose file is not where the README says", "compose", "README.md", "WARHOST/main/docker-compose.yml", "WARHOST/main/compose.yml"),
    ("a new install starts a server by itself", "unraid-install", ENGINE, "        if not memory.example and (memory.auto_start or", "        if memory.example or (memory.auto_start or"),
    ("after the update from 1.22 the owner's server is gone", "unraid-update", PLACES,
     "    if not many and has_run_one(mount) and not only_looked_in(mount, first_port):", "    if False:"),
]


def text_of(image, file):
    return subprocess.run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", image, file], capture_output=True, text=True, check=True).stdout


def attempt(image, number, fault):
    what, check, file, old, new = fault
    with tempfile.TemporaryDirectory(prefix="warhost-install-prove-", dir="/var/tmp") as folder:
        copy, tag = pathlib.Path(folder), f"warhost-install:broken-{os.getpid()}-{number}"
        for part in ("tests/install", "tests/lab", "templates"):
            shutil.copytree(REPO / part, copy / part, ignore=shutil.ignore_patterns("__pycache__"))
        for part in ("README.md", "docker-compose.yml"):
            shutil.copy(REPO / part, copy / part)
        inside = file.startswith("/")
        text = text_of(image, file) if inside else (copy / file).read_text()
        if text.count(old) != 1:
            return what, "STALE", f"{file} has {old!r} {text.count(old)} times"
        if inside:
            (copy / "broken").mkdir()
            (copy / "broken/file").write_text(text.replace(old, new))
            (copy / "broken/Dockerfile").write_text(f"FROM {image}\nCOPY file {file}\nLABEL scope=warhost-install\n")
            subprocess.run(["docker", "build", "-q", "-t", tag, copy / "broken"], capture_output=True, check=True)
        else:
            (copy / file).write_text(text.replace(old, new))
        try:
            done = subprocess.run([sys.executable, copy / "tests/install/run.py", "--image", tag if inside else image, "--only", check, "--unraid", UNRAID], capture_output=True, text=True)
        finally:
            if inside:
                subprocess.run(["docker", "rmi", tag], capture_output=True)
        # Only a check that failed has noticed something. A box that did not start has not.
        said = done.stdout.partition(f"FAIL  {check}")[2].split("\n", 2)
        if done.returncode == 1 and len(said) > 1:
            return what, "caught", said[1].strip()[:200]
        return (what, "MISSED", "") if done.returncode == 0 else (what, "BROKEN", (done.stdout + done.stderr)[-400:])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image")
    parser.add_argument("--fits", action="store_true")
    parser.add_argument("--jobs", type=int, default=3)
    options = parser.parse_args()
    if options.fits:
        stale = [what for what, _, file, old, _ in FAULTS if (REPO / file.removeprefix("/server/")).read_text().count(old) != 1]
        print("\n".join(f"STALE  {what}" for what in stale) or f"all {len(FAULTS)} faults fit")
        return 2 if stale else 0
    if not options.image:
        parser.error("--image is missing")
    results = []
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        for done in concurrent.futures.as_completed([pool.submit(attempt, options.image, *item) for item in enumerate(FAULTS)]):
            what, result, said = done.result()
            results.append(result)
            print(f"{result}  {what}\n        {said}", flush=True)
    print(f"\n{results.count('caught')} of {len(FAULTS)} faults were caught")
    return 1 if "MISSED" in results else 0 if set(results) == {"caught"} else 2


if __name__ == "__main__":
    sys.exit(main())
