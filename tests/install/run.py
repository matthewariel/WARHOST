#!/usr/bin/env python3
"""Installs WARHOST the way people do, and looks whether it works: on a pretend Unraid, and with the steps of the README for plain Docker.

    python3 tests/install/run.py --image REF [--unraid 7.3.6] [--only NAME] [--jobs 3] [--approve]
    python3 tests/install/run.py --image REF --newest       with the newest Unraid there is, known here or not
    python3 tests/install/run.py --only form                what needs neither Docker nor an image
    python3 tests/install/run.py --list

Each check has a box of its own (unraid/box.py), without a way to the internet. The first run fetches Unraid's code for the box.
--approve takes the command that Unraid runs now as the right one, after you have looked at the difference.
build/lab/install-.../report.json has the results in the form of the lab's reports, for the issue about a new image that does not pass.
Exit 0 pass, 1 a check failed, 2 the tests themselves could not work.
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import pathlib
import signal
import sys
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "unraid")]

import box as unraid  # noqa: E402
import checks  # noqa: E402
from common import Failed  # noqa: E402

SCOPE = "warhost-install"
OLD = "ghcr.io/matthewariel/warhost:1.22@sha256:0ac0ef5bc92e7b80abe5526aff372d6733f26fae1d73bd916c9f1a752de97217"


class Rig:
    def __init__(self, options, version):
        self.another = options.another
        self.image, self.old, self.version, self.approve = options.image, OLD, version, options.approve

    def box(self, images, **more):
        return unraid.Box(self.version, images, SCOPE, **more)


def attempt(name, version, options):
    began = time.monotonic()
    try:
        checks.ALL[name][0](Rig(options, version))
        result, said = "pass", ""
    except (Failed, unraid.Refused) as problem:
        result, said = "FAIL", "\n".join([str(problem), *getattr(problem, "__notes__", [])])
    except Exception as problem:  # the box, Docker, or a mistake in the check: never a pass
        result, said = "BROKEN", "\n".join([f"{type(problem).__name__}: {problem}", *getattr(problem, "__notes__", [])])
    where = f" on Unraid {version}" if checks.ALL[name][2] else ""
    print(f"{result}  {name}{where}, {time.monotonic() - began:.0f} s" + "".join(f"\n        {line}" for line in said[:4000].splitlines()), flush=True)
    return {"name": f"{name} {version}" if checks.ALL[name][2] else name, "what": checks.ALL[name][1] + where, "status": {"pass": "pass", "FAIL": "fail", "BROKEN": "infra"}[result], "message": said[:4000]}


def stopped(number, _):
    """Ctrl+C, or the machine wants the run to end: the boxes go too. Without this they would run on, with all their rights."""
    unraid.close_all()
    os._exit(128 + number)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", help="the WARHOST image to test")
    parser.add_argument("--unraid", action="append", choices=list(unraid.VERSIONS), help="only this version. May be repeated")
    parser.add_argument("--newest", action="store_true", help="the newest version of Unraid instead of the known ones")
    parser.add_argument("--only", action="append", choices=list(checks.ALL), help="only this check. May be repeated")
    parser.add_argument("--jobs", type=int, default=3, help="how many boxes at a time, each takes up to 3 GB")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--list", action="store_true")
    options = parser.parse_args()
    if options.list:
        for name, (_, promise, _) in checks.ALL.items():
            print(f"{name}: {promise}")
        return 0
    options.another, needs_box = None, options.only != ["form"]
    if needs_box and not options.image:
        parser.error("--image is missing")
    versions = [unraid.newest()] if options.newest else options.unraid or list(unraid.VERSIONS)
    todo = [(name, version) for name in options.only or checks.ALL for version in (versions if checks.ALL[name][2] else versions[-1:])]
    try:
        for image in (options.image, OLD) if needs_box else ():
            if not unraid.run("docker", "images", "-q", image).strip():
                unraid.run("docker", "pull", "-q", image, timeout=900)
        if needs_box:
            for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(number, stopped)
            unraid.sweep(SCOPE)
            for tag in unraid.run("docker", "images", f"{SCOPE}:another-*", "--format", "{{.Tag}}").split():
                if not pathlib.Path("/proc", tag.rpartition("-")[2]).exists():
                    unraid.run("docker", "rmi", f"{SCOPE}:{tag}", check=False)
            for version in versions:
                unraid.build(version, SCOPE)
            # The same image once more with another label. To Docker it is a newer one.
            options.another = f"{SCOPE}:another-{os.getpid()}"
            unraid.run("docker", "build", "-q", "-t", options.another, "-", stdin=f"FROM {options.image}\nLABEL scope={SCOPE} build=another\n".encode())
    except unraid.BoxError as problem:
        print(f"BROKEN  {problem}", file=sys.stderr)
        return 2
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        results = list(pool.map(lambda item: attempt(*item, options), todo))
    if options.another:
        unraid.run("docker", "rmi", options.another, check=False)
    states = [result["status"] for result in results]
    code = 1 if "fail" in states else 2 if "infra" in states else 0
    if needs_box:
        out = HERE.parents[1] / f"build/lab/install-{datetime.datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
        out.mkdir(parents=True)
        (out / "report.json").write_text(json.dumps({"suite": "install", "exit": code, "checks": results}, indent=2) + "\n", encoding="utf-8")
    print(f"\n{states.count('pass')} of {len(states)} passed")
    return code


if __name__ == "__main__":
    sys.exit(main())
