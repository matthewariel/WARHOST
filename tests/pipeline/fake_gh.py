#!/usr/bin/env python3
"""Stands in for gh: releases and issues in one JSON file."""
import json
import os
import pathlib
import subprocess
import sys

FILE = pathlib.Path(os.environ["FAKE_WORLD"])
world = json.loads(FILE.read_text())
args = sys.argv[1:]
command = " ".join(args[:2])


def value(name, default=""):
    return args[args.index(name) + 1] if name in args else default


if world["github_fails"] and world["github_fails"] in " ".join(args):
    sys.exit("HTTP 503: No server is currently available")
if command == "api user":
    print(world["token_of"], 35941341)
elif command == "release view":
    if args[2] not in world["releases"]:
        sys.exit("release not found")
    print(json.dumps({"isDraft": world["releases"][args[2]]["draft"]}))
elif command in ("release create", "release edit"):
    entry = world["releases"].setdefault(args[2], {"draft": False})
    if "--draft=false" in args:
        there = subprocess.run(["git", "ls-remote", "origin", "refs/tags/" + args[2]], capture_output=True, text=True).stdout
        if not there:
            sys.exit("the stand-in publishes no release without its tag")
        entry["draft"] = False
        world["log"].append("release " + args[2])
    else:
        if "--target" in args:
            sys.exit("HTTP 404: Not Found")  # what the workflow's token gets when main's workflow files have changed since
        entry.update(draft=True, notes=pathlib.Path(value("--notes-file")).read_text())
        world["log"].append("draft " + args[2])
elif command == "issue list":
    print(json.dumps([{"number": at + 1, "title": issue["title"]} for at, issue in enumerate(world["issues"]) if issue["open"]]))
elif command == "issue create":
    world["issues"].append({"title": value("--title"), "body": value("--body"), "open": True, "edits": 0})
elif command == "issue edit":
    issue = world["issues"][int(args[2]) - 1]
    issue.update(body=value("--body"), edits=issue["edits"] + 1)
elif command == "issue close":
    world["issues"][int(args[2]) - 1]["open"] = False
elif command != "label create":
    sys.exit(f"the stand-in does not know gh {' '.join(args)}")
FILE.write_text(json.dumps(world))
