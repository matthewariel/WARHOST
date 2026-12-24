"""Runs one long test and writes down how it ended, for the issue about it.

  python3 scripts/outside/trial.py SUBJECT RESULTS [--tries 2] -- sh scripts/check_page.sh flows

A test counts as failed only when every try fails (exit code 1), and only the checks count that failed in all of them. It
then ends with 0 all the same: the news goes into an issue, and a red run means that the weekly look itself is broken.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "pipeline"))
from shell import summary  # noqa: E402

FAILED = re.compile(r"^\s*(?:FAIL|not ok)\s+(.+)$")
LAB = re.compile(r"^([\w-]+)\s+[\d.]+s\b")
WALK = re.compile(r"^walk \d+")


def failed_checks(log):
    """The names of the checks that failed, without the numbers they measured: an issue is written again when a name is new."""
    found, lines = [], [*log.splitlines(), ""]
    for line, after in zip(lines, lines[1:]):
        failed = FAILED.match(line)
        if not failed:
            continue
        name = failed[1]
        if LAB.match(name):
            name = LAB.match(name)[1]
        elif WALK.match(name) and after.strip():
            name = after  # every walk has another number, so what it met is its name
        found.append(re.sub(r"\d+(\.\d+)?", "N", name).strip()[:200])
    return list(dict.fromkeys(found))


def about_them(log):
    """What the test said about its failures. In a long log they are far from its end, and a walk's number is among them."""
    return "\n".join(found[:3000].rstrip() for found in re.findall(r"^ *(?:FAIL|not ok)\s.*\n?(?:^ {4,}.*\n?)*", log, re.M))


def once(command):
    """(exit code, log). The log is shown while the test runs."""
    lines = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as running:
        for line in running.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append(line)
    return running.returncode, re.sub(r"\x1b\[[0-9;]*m", "", "".join(lines))


def try_out(subject, command, tries):
    begin, always = time.monotonic(), None
    for number in range(1, tries + 1):
        status, log = once(command)
        # A test that failed once and could not work the second time says nothing.
        names = failed_checks(log) if status == 1 else []
        always = names if always is None else [name for name in always if name in names]
        result = {"subject": subject, "exit": status, "tries": number, "failed": always, "said": about_them(log), "tail": log[-1000:]}
        if status == 0:
            break
        print(f"\nTry {number} of {tries} ended with exit code {status}.\n", flush=True)
    return {**result, "seconds": round(time.monotonic() - begin)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("subject")
    parser.add_argument("results", type=pathlib.Path)
    parser.add_argument("--tries", type=int, default=1)
    parser.add_argument("command", nargs="+")
    options = parser.parse_args()
    result = try_out(options.subject, options.command, options.tries)
    options.results.mkdir(parents=True, exist_ok=True)
    (options.results / f"{options.subject}.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    verdict = {0: "passed", 1: "FAILED"}.get(result["exit"], "could not work")
    summary(f"**{options.subject}** {verdict} after {result['seconds'] // 60} minutes, {result['tries']} tr{'y' if result['tries'] == 1 else 'ies'}.")
    if result["exit"]:
        print(f"::warning title={options.subject} {verdict}::" + "%0A".join(result["failed"][:10]).replace("::", ": :"))


if __name__ == "__main__":
    main()
