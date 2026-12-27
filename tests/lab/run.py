"""The lab's runner. Start it through scripts/lab.sh, which describes the options."""
import argparse
import datetime
import fnmatch
import json
import os
import pathlib
import signal
import subprocess
import sys
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import checks  # noqa: E402
import parts  # noqa: E402
from common import PATIENCE, Failed, Infra, TooLong  # noqa: E402
from rig import REPO, Rig, docker  # noqa: E402

# 1.20 is the release whose mods stopped updating. The digest keeps the upgrade checks on that exact image.
UPGRADE_FROM = "ghcr.io/matthewariel/warhost:1.20@sha256:ac820b8bb43fcfbbd47b6b445f8e1dbe5c3cd7948471ffa9c323d58e34cf4a83"
# The last release with one server for each container. Most owners come from it, and it is the way back.
LAST_SINGLE = "ghcr.io/matthewariel/warhost:1.22@sha256:0ac0ef5bc92e7b80abe5526aff372d6733f26fae1d73bd916c9f1a752de97217"
WORDS = {"pass": "PASS ", "fail": "FAIL ", "known": "KNOWN", "infra": "INFRA", "skip": "SKIP "}


class Stopped(BaseException):
    pass


def on_alarm(*_):
    raise TooLong("the check ran past its time limit")


def on_stop(number, _):
    raise Stopped(signal.Signals(number).name)


def git(*args):
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def image_facts(ref):
    """What exactly is being tested. An image that is not on this machine is pulled first."""
    look = ("image", "inspect", "-f", "{{json .}}", ref)
    text = docker(*look, check=False).strip()
    if not text.startswith("{"):
        docker("pull", "-q", ref, timeout=900)
        text = docker(*look)
    facts = json.loads(text)
    labels = facts["Config"].get("Labels") or {}
    return {"ref": ref, "id": facts["Id"], "digests": facts.get("RepoDigests") or [], "created": facts.get("Created", ""),
            "upstream": labels.get("warno.upstream.digest", ""), "revision": labels.get("org.opencontainers.image.revision", "")}


def pick(suite, only, part):
    """The checks to run."""
    if not only:
        chosen = [item for item in checks.ALL if suite in item.suites]
        if part:
            mine = parts.share([item.name for item in chosen], part)
            chosen = [item for item in chosen if item.name in mine]
        return chosen
    # A check named outright runs even when the suite does not have it.
    found = [item for item in checks.ALL if any(fnmatch.fnmatch(item.name, pattern) for pattern in only)]
    for pattern in only:
        if not any(fnmatch.fnmatch(item.name, pattern) for item in found):
            raise Infra(f"no check is called {pattern}. scripts/lab.sh --list names them")
    return found


def run_one(rig, item):
    rig.check, rig.known, rig.numbers, rig.notes, rig.pictures = item.name, "", {}, [], []
    result = {"name": item.name, "what": item.what, "status": "pass", "message": ""}
    begin = time.monotonic()
    signal.setitimer(signal.ITIMER_REAL, item.limit * PATIENCE)
    try:
        item.run(rig)
        if rig.known:
            result.update(status="known", message=rig.known)
    except Failed as problem:
        result.update(status="fail", message=str(problem))
    except Infra as problem:
        result.update(status="infra", message=str(problem))
    except Exception:
        # A surprise in an answer, such as a missing field, is a failure to look at, never a pass.
        result.update(status="fail", message="the check stopped on: " + traceback.format_exc(limit=-2).strip().replace("\n", " / "))
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    result["seconds"] = round(time.monotonic() - begin, 1)
    try:
        signal.setitimer(signal.ITIMER_REAL, 120 * PATIENCE)
        rig.end_check(result["status"] in ("fail", "infra"))
    except (Infra, TooLong) as problem:
        result.update(status="infra", message=f"could not clean up: {problem}")
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    result.update(numbers=rig.numbers, notes=rig.notes, pictures=rig.pictures)
    return result


def show(result):
    extra = result["message"] or "; ".join(
        [f"{name} {entry['value']} {entry['unit']}" for name, entry in result["numbers"].items()] + result["notes"][:1])
    print(f"{WORDS[result['status']]} {result['name']:<34} {result['seconds']:>6.1f}s  {' '.join(extra.split())[:300]}".rstrip(), flush=True)


def markdown(report):
    image, commit = report["image"], report["git"]
    lines = [f"# WARHOST lab: {report['verdict']}", "",
             f"- Suite `{report['suite']}`{' (only ' + ', '.join(report['only']) + ')' if report['only'] else ''}{', part ' + report['part'] if report['part'] else ''}, "
             f"{report['started']}, {report['seconds']:.0f} s",
             f"- Image `{image['ref']}`, id `{image['id']}`" + (f", {', '.join(image['digests'])}" if image["digests"] else ""),
             f"- Image built from commit `{image['revision'] or 'not recorded'}` on Eugen's image `{image['upstream'] or 'not recorded'}`",
             f"- Lab from commit `{commit['commit']}` on `{commit['branch']}`{', with uncommitted changes' if commit['dirty'] else ''}",
             f"- Upgrades from `{report['upgrade_from']}` and `{report['last_single']}`" + (", every Settings Folder is that of one server" if report["layout"] == "one" else ""),
             f"- {report['counts']}", ""]
    lines += [f"> {text}" for text in report["warnings"]] + ([""] if report["warnings"] else [])
    lines += ["| Result | Check | Time | What it shows |", "| --- | --- | ---: | --- |"]
    for item in report["checks"]:
        text = item["what"] + (f"<br>**{item['message']}**" if item["message"] else "")
        lines.append(f"| {item['status']} | `{item['name']}` | {item['seconds']} s | {text.replace('|', '/').replace(chr(10), ' ')} |")
    numbers = [(item["name"], name, entry) for item in report["checks"] for name, entry in item["numbers"].items()]
    if numbers:
        lines += ["", "## Numbers", "", "| Check | Number | Value |", "| --- | --- | ---: |"]
        lines += [f"| `{check}` | {name} | {entry['value']} {entry['unit']} |" for check, name, entry in numbers]
    notes = [(item["name"], note) for item in report["checks"] for note in item["notes"]]
    if notes:
        lines += ["", "## Notes", ""] + [f"- `{check}`: {note}" for check, note in notes]
    pictures = [picture for item in report["checks"] for picture in item["pictures"]]
    if pictures:
        lines += ["", "## Pictures", ""] + [f"![{picture}]({picture})" for picture in pictures]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(prog="lab.sh", description="Runs the WARHOST test lab against one image.")
    parser.add_argument("--image", help="the image to test, such as warhost-lab:test-lab")
    parser.add_argument("--suite", choices=("quick", "release", "soak"), default="release")
    parser.add_argument("--only", action="append", default=[], metavar="NAME", help="one check, or a pattern such as 'ui-*'. May be repeated")
    parser.add_argument("--part", metavar="N/M", help="share N of M of the suite, for several machines beside each other")
    parser.add_argument("--needs-browser", action="store_true", help="say yes or no for these checks, and stop")
    parser.add_argument("--upgrade-from", default=UPGRADE_FROM, metavar="REF", help="the old release for the upgrade checks")
    parser.add_argument("--last-single", default=LAST_SINGLE, metavar="REF", help="the last release with one server for each container")
    parser.add_argument("--layout", choices=("many", "one"), default="many",
                        help="what Settings Folder is where a check does not care: the folder for five servers, or that of one as before 1.30")
    parser.add_argument("--list", action="store_true", help="name every check and stop")
    options = parser.parse_args()
    if options.list:
        for item in checks.ALL:
            print(f"{item.name:<34} {','.join(item.suites):<14} {item.what}")
        return 0
    if options.needs_browser:
        print("yes" if any(parts.needs_browser(item.name) for item in pick(options.suite, options.only, options.part)) else "no")
        return 0
    if not options.image:
        parser.error("--image is needed")

    started = datetime.datetime.now().astimezone()
    run = started.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    out = REPO / "build" / "lab" / started.strftime("%Y%m%d-%H%M%S")
    # Several parts may run beside each other on one machine.
    while True:
        try:
            out.mkdir(parents=True)
            break
        except FileExistsError:
            out = out.with_name(out.name + "x")
    signal.signal(signal.SIGALRM, on_alarm)
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, on_stop)
    begin = time.monotonic()
    report = {"suite": options.suite, "only": options.only, "part": options.part or "", "started": started.isoformat(timespec="seconds"), "upgrade_from": options.upgrade_from,
              "last_single": options.last_single, "layout": options.layout,
              "image": {"ref": options.image, "id": "", "digests": [], "revision": "", "upstream": ""}, "warnings": [], "checks": [],
              "git": {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"), "dirty": bool(git("status", "--porcelain"))},
              "machine": {"cpus": os.cpu_count(), "load": os.getloadavg()[0]}}
    rig, chosen, broken = None, [], ""
    try:
        chosen = pick(options.suite, options.only, options.part)
        report["image"] = image_facts(options.image)
        old, single = [image_facts(ref)["id"] if any(item.needs_old for item in chosen) else "" for ref in (options.upgrade_from, options.last_single)]
        revision = report["image"]["revision"]
        if revision and revision != report["git"]["commit"]:
            report["warnings"].append(f"The image was built from {revision[:12]}, not from the commit this lab is at.")
        for name in Rig.sweep():
            print(f"removed {name}, left by a lab run that was killed")
        # The ids, because somebody may build the same tag again while the lab runs.
        rig = Rig(report["image"]["id"], old, single, run, out, options.layout)
        print(f"WARHOST lab: {options.suite}, {len(chosen)} checks, {options.image} {report['image']['id'][:19]}, output {out}")
        rig.open()
        for item in chosen:
            report["checks"].append(run_one(rig, item))
            show(report["checks"][-1])
    except Infra as problem:
        broken = str(problem)
    except Stopped as problem:
        broken = f"stopped by {problem}"
    except Exception:
        broken = "the lab has a fault of its own: " + traceback.format_exc(limit=-2).strip()
    finally:
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(number, signal.SIG_IGN)
        signal.setitimer(signal.ITIMER_REAL, 0)
        if rig:
            left = rig.close()
            if left:
                broken = broken or f"containers could not be removed: {' '.join(left)}"
    done = {item["name"] for item in report["checks"]}
    for item in chosen:
        if item.name not in done:
            report["checks"].append({"name": item.name, "what": item.what, "status": "skip", "message": "did not run", "seconds": 0,
                                     "numbers": {}, "notes": [], "pictures": []})
    if broken:
        report["warnings"].append(f"The lab could not finish: {broken}")
        print(f"INFRA {broken}")
    count = {status: sum(item["status"] == status for item in report["checks"]) for status in WORDS}
    code = 1 if count["fail"] else 2 if broken or count["infra"] or count["skip"] or not report["checks"] else 0
    report["counts"] = (f"{count['pass']} passed, {count['fail']} failed, {count['known']} known to be broken, "
                        f"{count['infra']} lab problems, {count['skip']} not run")
    report["verdict"] = {0: "pass", 1: "fail", 2: "infrastructure problem"}[code] + (" (part of the suite only)" if options.only or options.part else "")
    report["exit"], report["seconds"] = code, round(time.monotonic() - begin, 1)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "report.md").write_text(markdown(report))
    print(f"{report['verdict'].upper()}: {report['counts']}, {report['seconds']:.0f} s. {out / 'report.md'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
