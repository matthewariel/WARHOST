"""The release page on GitHub: a draft first, the tag and the public page once the image has its name."""
import json
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import release_notes  # noqa: E402
from shell import Problem, git, must, patiently, run  # noqa: E402

OWNER = "matthewariel"


def publisher():
    """(name, id) of the account the release is published as. RELEASE_TOKEN makes it the owner."""
    if os.environ.get("OWN_TOKEN") != "true":
        print("::warning title=RELEASE_TOKEN is not set::The release is published with the workflow's own token, so the "
              f"Releases page names github-actions. Add the secret to publish as {OWNER}.")
        return "github-actions[bot]", "41898282"
    name, number = patiently("gh", "api", "user", "--jq", "[.login, (.id|tostring)] | join(\" \")").split()
    if name != OWNER:
        raise Problem(f"RELEASE_TOKEN belongs to {name}, not to {OWNER}.")
    return name, number


def release(tag):
    """What GitHub has under this tag: "public", "draft" or "" for nothing."""
    text = patiently("gh", "release", "view", tag, "--json", "isDraft", missing=lambda said: "release not found" in said)
    return "" if text is None else "draft" if json.loads(text)["isDraft"] else "public"


def commit_of(tag):
    """The commit GitHub has under this tag, or "". Asked there, because a run may be days older than the tag."""
    lines = patiently("git", "ls-remote", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}").splitlines()
    return lines[-1].split()[0] if lines else ""


def prepare(tag, commit):
    """Everything that can go wrong with a release, before the image gets its number."""
    there = commit_of(tag)
    if there and there != commit:
        raise Problem(f"{tag} belongs to the commit {there[:7]} already, and this image was built from {commit[:7]}.")
    notes = release_notes.notes_for(tag)
    who = publisher()
    state = release(tag)
    if state == "public":
        return who
    # Without --target: GitHub refuses the workflow's token a commit whose workflow files differ from those on main, and
    # main may have moved on during the tests. publish() pushes the tag first, and the tag decides which commit it is.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt") as file:
        file.write(notes)
        file.flush()
        if state == "draft":
            patiently("gh", "release", "edit", tag, "--draft", "--notes-file", file.name)
        else:
            must("gh", "release", "create", tag, "--draft", "--title", tag, "--notes-file", file.name)
    print(f"{tag} is prepared as a draft, published by {who[0]}.")
    return who


def publish(tag, commit, who):
    name, number = who
    if not commit_of(tag):
        run("git", "tag", "--delete", tag)  # left by a try whose push failed
        git("-c", f"user.name={name}", "-c", f"user.email={number}+{name}@users.noreply.github.com",
            "tag", "--annotate", tag, "--message", f"WARHOST {tag}", commit)
        patiently("git", "push", "origin", f"refs/tags/{tag}")
    if release(tag) != "public":
        patiently("gh", "release", "edit", tag, "--draft=false")
    print(f"{tag} is released.")
