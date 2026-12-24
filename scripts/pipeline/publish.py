"""Gives a tested image its names. The only place that moves :dev and :latest.

  IMAGE=ghcr.io/OWNER/warhost CHANNEL=dev|latest DIGEST=sha256:... COMMIT=... VERSION=1.30 [RELEASE=true] python3 scripts/pipeline/publish.py

For a release the order is: a draft on GitHub, the image as 1.30-20261224 and 1.30, the public release, :latest. Whatever
stops in between, :latest is the good version from before, and running the job again finishes the rest.
"""
import os

import github
from registry import look, point
from shell import Problem, main, older, output, summary


def too_late(mine, now):
    """Why this image must not replace the one that is out, or "". It happens when an old run is started again."""
    if now is None or now.digest == mine.digest:
        return ""
    if older(mine.commit, now.commit):
        return f"the image that is out was built from the newer commit {now.commit[:7]}"
    # A newer commit goes out even when the daily run has built the old one again since. Otherwise a release that
    # stopped halfway could not be finished. The next daily run puts it on Eugen's newest image.
    if now.created > mine.created and not older(now.commit, mine.commit):
        return f"the image that is out was built later, on {now.created}"
    return ""


def fixed_tag(name, version, mine):
    """The name that never moves: 1.30-20261224, and 1.30-20261224-2 for a second image on the same day."""
    day = f"{version}-{mine.created[:10].replace('-', '')}"
    for tag in [day, *(f"{day}-{count}" for count in range(2, 100))]:
        there = look(f"{name}:{tag}")
        if there is None:
            point(name, tag, mine.digest)
            return tag
        if there.digest == mine.digest:
            return tag
    raise Problem(f"there are 99 images called {day} already")


def publish(name, channel, digest, commit, version, release):
    mine = look(f"{name}@{digest}")
    if mine is None or (mine.commit, mine.version) != (commit, version):
        raise Problem(f"the registry has {mine} under {digest}, not {version} from {commit}")
    late = too_late(mine, look(f"{name}:{channel}"))
    if late:
        summary(f"**Not published**: {late}. `:{channel}` stays as it is.")
        return False
    if channel == "dev":
        point(name, "dev", digest)
        summary(f"**`:dev` is {version}**, built from {commit[:7]}.")
        return True
    tag = f"v{version}"
    if release:
        who = github.prepare(tag, commit)
    elif github.release(tag) != "public":
        raise Problem(f"there is no release {tag}, so no image gets its number")
    fixed = fixed_tag(name, version, mine)
    point(name, version, digest)
    try:
        if release:
            github.publish(tag, commit, who)
        point(name, "latest", digest)
    except Problem as problem:
        raise Problem(f"The image has the number {version}, but the rest did not work. Press \"Re-run failed jobs\" to finish it. {problem}") from None
    summary(f"**`:latest` is {version}**, built from {commit[:7]}. This image keeps the name `{name}:{fixed}`.")
    return True


def from_environment():
    get = os.environ.__getitem__
    output(published=publish(get("IMAGE"), get("CHANNEL"), get("DIGEST"), get("COMMIT"), get("VERSION"), os.environ.get("RELEASE") == "true"))


if __name__ == "__main__":
    main(from_environment)
