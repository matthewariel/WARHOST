#!/usr/bin/env python3
"""Stands in for docker: a registry in one JSON file, and the three buildx commands the pipeline uses."""
import hashlib
import json
import os
import pathlib
import sys

FILE = pathlib.Path(os.environ["FAKE_WORLD"])
world = json.loads(FILE.read_text())
args = sys.argv[1:]


def value(name):
    return args[args.index(name) + 1]


def fail(text):
    sys.exit("ERROR: " + text)


def find(ref):
    digest = ref.partition("@")[2] or world["tags"].get(ref)
    if digest not in world["images"]:
        fail(f"{ref}: not found")
    return digest


def allowed(what):
    """The registry can go away for good, or from a certain name on."""
    if world["away"] and world["away"] in what:
        fail(f'failed to do request: Head "https://{what}": dial tcp: connection refused')


if args[:3] == ["buildx", "imagetools", "inspect"]:
    allowed(args[3])
    digest = find(args[3])
    print(json.dumps({"manifest": {"digest": digest}, "image": {"config": {"Labels": world["images"][digest]}}}))
elif args[:3] == ["buildx", "imagetools", "create"]:
    tag = value("--tag")
    allowed(tag)
    world["tags"][tag] = find(args[-1])
    world["log"].append("image " + tag.rpartition(":")[2])
elif args[:2] == ["buildx", "build"]:
    allowed(value("--output"))
    folder = pathlib.Path(args[-1])
    if "breaks the build" in (folder / "Dockerfile").read_text():
        fail("process did not complete successfully: exit code: 1")
    labels = dict(args[at + 1].split("=", 1) for at, name in enumerate(args) if name == "--label")
    labels["warno.upstream.digest"] = value("--build-context").partition("@")[2]
    digest = "sha256:" + hashlib.sha256(json.dumps([labels, (folder / "warhost/engine.py").read_text()]).encode()).hexdigest()
    world["images"][digest] = labels
    world["log"].append("build " + labels["org.opencontainers.image.version"] + (" without the layers of before" if "--no-cache" in args else ""))
    pathlib.Path(value("--metadata-file")).write_text(json.dumps({"containerimage.digest": digest}))
else:
    fail(f"the stand-in does not know docker {' '.join(args)}")
FILE.write_text(json.dumps(world))
