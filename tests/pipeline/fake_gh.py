#!/usr/bin/env python3
"""Stands in for gh: releases, issues, pull requests and started workflows in one JSON file."""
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
    print(json.dumps([{"number": at + 1, "title": issue["title"], "body": issue["body"], "state": "OPEN" if issue["open"] else "CLOSED"}
                      for at, issue in reversed(list(enumerate(world["issues"])))
                      if issue["label"] == value("--label") and (issue["open"] or value("--state") == "all")]))
elif command == "issue create":
    world["issues"].append({"title": value("--title"), "body": value("--body"), "label": value("--label"), "assignee": value("--assignee"), "open": True, "edits": 0, "comments": []})
elif command == "issue edit":
    issue = world["issues"][int(args[2]) - 1]
    issue.update(body=value("--body"), title=value("--title", issue["title"]), edits=issue["edits"] + 1)
elif command == "issue comment":
    world["issues"][int(args[2]) - 1]["comments"].append(value("--body"))
elif command == "issue close":
    world["issues"][int(args[2]) - 1]["open"] = False
    world["issues"][int(args[2]) - 1]["comments"].append(value("--comment"))
elif command == "pr list":
    print(json.dumps(world["pulls"][::-1]))
elif command == "pr create":
    head = subprocess.run(["git", "ls-remote", "origin", "refs/heads/" + value("--head")], capture_output=True, text=True).stdout.split()[0]
    number = len(world["pulls"]) + 1
    world["pulls"].append({"number": number, "state": "OPEN", "url": f"https://example.org/pull/{number}", "headRefOid": head, "base": value("--base"), "body": value("--body"),
                           "assignee": value("--assignee"), "draft": "--draft" in args})
    print(world["pulls"][-1]["url"])
elif command == "pr edit":
    world["pulls"][int(args[2]) - 1]["body"] = value("--body")
elif command == "pr close":
    world["pulls"][int(args[2]) - 1]["state"] = "CLOSED"
elif command == "run list":
    for one in [one for one in world["runs"] if value("--status") in ("", one["status"], one["conclusion"])][:int(value("--limit", 20))]:
        print(one["number"])
elif command == "run download":
    found = next(one["artifacts"].get(value("--name")) for one in world["runs"] if str(one["number"]) == args[2])
    if found is None:
        sys.exit("no valid artifacts found to download")
    pathlib.Path(value("--dir")).mkdir()
    pathlib.Path(value("--dir"), value("--name") + ".json").write_text(json.dumps(found))
elif command == "workflow run":
    world["log"].append(f"run {args[2]} on {value('--ref')}")
elif args[0] == "api" and args[1] in world.get("answers", {}):
    print(json.dumps(world["answers"][args[1]]))
elif command != "label create":
    sys.exit(f"the stand-in does not know gh {' '.join(args)}")
FILE.write_text(json.dumps(world))
