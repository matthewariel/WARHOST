"""Decides what one run of rebuild-image.yml has to do. docs/RELEASING.md has the table of all cases.

  IMAGE=ghcr.io/OWNER/warhost BRANCH=dev|main EVENT=push|daily|manual [FORCE=true] [BEFORE=commit] python3 scripts/pipeline/plan.py

push    something new on the branch: dev gives :dev, main gives a release
daily   the code that is out now, on a new image of Eugen, or with fresh Debian packages once a month
manual  a push without a commit: what is new on the branch, otherwise what the daily run does
"""
import dataclasses
import datetime
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import next_version  # noqa: E402
import release_notes  # noqa: E402
import release_scope  # noqa: E402
from registry import look  # noqa: E402
from shell import git, main, must, older, output, patiently, run, summary  # noqa: E402

# A push to dev that changes one of these runs the short tests, also when the image stays the same.
LAB_FILES = ("tests/lab/", "tests/ui/", "scripts/lab.sh", "scripts/pipeline/", ".github/workflows/")
MONTH = datetime.timedelta(days=30)
UPSTREAM_DIGEST = str(pathlib.Path(next_version.ROOT, "scripts/upstream_digest.py"))


@dataclasses.dataclass
class Plan:
    why: str
    build: bool = False
    because: str = ""      # "branch" for new code, "eugen" for his new image, "debian" for fresh packages under the same code
    commit: str = ""       # what goes into the image
    lab_commit: str = ""   # whose tests judge it
    version: str = ""
    release: bool = False
    lab_only: bool = False # only the tests changed, so they run on the image that is out
    tests: str = "full"    # or "quick", for a push to dev on the image of Eugen that :dev has already. The full ones judge everything else
    fresh: bool = False    # without the layers of earlier builds


def changed(since, until):
    """The files that differ, or None when the older commit is not known any more."""
    done = run("git", "diff", "--name-only", since, until) if since else None
    return done.stdout.split("\n")[:-1] if done and done.returncode == 0 else None


def same_image(since, until):
    names = changed(since, until)
    return names is not None and not any(release_scope.in_image(name) for name in names)


def tags_at(commit):
    return next_version.versions_in(git("tag", "--points-at", commit).split())


def number(version):
    return next_version.format_version(version)


def next_number():
    return next_version.decide(next_version.read_git_tags(), next_version.read_version_file())


def dev_number(head):
    here = tags_at(head)
    return (number(min(here)) if here else next_number()) + "-dev"


def new_on_dev(head, now, before, upstream):
    waiting = patiently("git", "ls-remote", "origin", "refs/heads/dev").split()
    if waiting and waiting[0] != head and older(head, waiting[0]):
        return Plan("A newer push to dev is waiting and will be built instead.")
    if now and same_image(now.commit, head):
        names = changed(before, head)
        lab_only = names is None or any(name.startswith(LAB_FILES) for name in names)
        return Plan("Nothing in the image changed, so :dev stays." + (" The tests changed, so they run." if lab_only else ""), lab_only=lab_only, tests="quick")
    # On a new image of Eugen the short tests are not enough: :dev would stand on something that no full run has seen, and the daily run
    # would take it for tested and close its issue.
    tests = "quick" if now and now.upstream == upstream else "full"
    return Plan("dev has changes that :dev does not have yet.", True, "branch", head, head, dev_number(head), tests=tests)


def new_on_main(head, now):
    released = next_version.highest(next_version.read_git_tags())
    here = tags_at(head)
    if here:
        if min(here) < released:
            return Plan(f"v{number(min(here))} is an old release, and v{number(released)} is out.")
        if now and now.version == number(released):
            return Plan(f"v{number(released)} is already out.")
        why = f"v{number(released)} has its tag, but its image did not get to :latest."
        return Plan(why, True, "branch", head, head, number(min(here)), release=True)
    if released and older(head, f"v{number(released)}^{{commit}}"):
        return Plan(f"v{number(released)} is newer than this commit.")
    if release_scope.from_git(False) == "skip":
        return Plan("Nothing changed that a host runs or sees in Unraid, so there is no release.")
    version = next_number()
    release_notes.notes_for(f"v{version}")  # no summary, no release: better now than after the tests
    return Plan(f"main has changes that no release has yet. They become v{version}.", True, "branch", head, head, version, release=True)


def old(image):
    """Whether Debian may have repaired something since this image was built. One that does not say when never counts."""
    if not image or not image.created:
        return False
    today, built = (datetime.datetime.fromisoformat(text) for text in (must("date", "-u", "+%Y-%m-%dT%H:%M:%SZ"), image.created))
    return today - built >= MONTH


def out_again(branch, head, now, upstream, force):
    """The code that is out, built again on what is below it."""
    same, month = bool(now) and now.upstream == upstream, old(now)
    if same and not month and not force:
        return Plan("Eugen's image has not changed, and ours is less than 30 days old.")
    commit, version = (now.commit, now.version) if now else ("", "")
    if not version or run("git", "cat-file", "-e", commit + "^{commit}").returncode != 0:
        # An image from before 1.30, which does not say what it was built from.
        released = number(next_version.highest(next_version.read_git_tags()))
        commit, version = (head, dev_number(head)) if branch == "dev" else (git("rev-parse", f"v{released}^{{commit}}"), released)
    # Tests that were repaired since then count, as long as they are about the same product.
    lab_commit = head if same_image(commit, head) else commit
    if run("git", "cat-file", "-e", f"{lab_commit}:tests/lab/parts.py").returncode != 0:
        return Plan(f"{version} is from before this test lab, so nothing can judge it on a new image. It stays until the next release.")
    if force:
        why = f"{version} is built again because somebody asked for it."
    elif same:
        why = f"The image of {version} is more than 30 days old, so it is built again with today's Debian packages."
    else:
        why = f"Eugen has a new image, so {version} is built on it."
    return Plan(why, True, "debian" if same else "eugen", commit, lab_commit, version, fresh=force or month)


def decide(branch, event, now, upstream, head, before="", force=False):
    plan = Plan("")
    if event != "daily":
        plan = new_on_dev(head, now, before, upstream) if branch == "dev" else new_on_main(head, now)
        plan.fresh = force
    if event == "daily" or (event == "manual" and not plan.build):
        plan = out_again(branch, head, now, upstream, force)
    return plan


def from_environment():
    image, branch = os.environ["IMAGE"], os.environ["BRANCH"]
    if branch not in ("dev", "main"):
        raise ValueError(f"only dev and main have an image, not {branch}")
    channel = "dev" if branch == "dev" else "latest"
    upstream = os.environ.get("UPSTREAM") or patiently(sys.executable, UPSTREAM_DIGEST)
    plan = decide(branch, os.environ["EVENT"], look(f"{image}:{channel}"), upstream, git("rev-parse", "HEAD"),
                  os.environ.get("BEFORE", ""), os.environ.get("FORCE") == "true")
    values = dataclasses.asdict(plan)
    why = values.pop("why")
    output(image=image, channel=channel, upstream=upstream, **values)
    summary(f"**{'Build ' + plan.version if plan.build else 'Nothing to build'}**: {why}")


if __name__ == "__main__":
    main(from_environment)
