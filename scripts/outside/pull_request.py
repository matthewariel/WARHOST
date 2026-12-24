"""Turns what refresh_lists.py changed into one pull request into dev.

  GH_REPO=OWNER/REPO CHECKED=true|false python3 scripts/outside/pull_request.py FOLDER NOTES

FOLDER is a clone of dev with the changes in it, NOTES what refresh_lists.py wrote. There is one branch and at most one open
pull request. The branch is written again only when the lists differ, and never when somebody else has worked on it.
Prints url=..., the pull request, or the page that opens one when GitHub does not let a workflow do that.
"""
import json
import os
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipeline"))
from shell import Problem, git, main, must, output, patiently, run, summary  # noqa: E402

BRANCH = "lists-from-steam"
FILES = ["README.md", "webui/make_catalog.py", "webui/scenarios.json"]
ROBOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
TITLE = "The lists of maps and mods, as Steam has them now"
QUIET = 30  # days. New version numbers alone are no reason for a mail every week


def text(notes, checked):
    part = lambda title, lines: ["", f"### {title}", "", *(f"- {line}." for line in lines)] if lines else []
    sketch = any("is new, as" in line or "is called `" in line for line in notes["changes"])
    return "\n".join([
        "Authors have updated their mods on Steam. A script has read the new facts there and put them into WARHOST's lists. **All you have to do is merge this** when the checks below are green." if checked else
        "Authors have updated their mods on Steam. A script has put the new facts into WARHOST's lists, but **`sh scripts/check_repo.sh` fails with them**, so do not merge this as it is.",
        *part("What changed", notes["changes"]), *part("New versions", notes["versions"]), *part("What a script cannot know", notes["by_hand"]),
        *(["", "New maps have no drawing yet. The page shows a sketch for them until somebody draws them, and everything else works."] if sketch else []),
        "", "### What it means", "",
        "Servers look up the versions of mods by themselves, so the numbers here only count when Steam is away at the very first start. New and removed maps reach the page with the next release: "
        "merge this into `dev`, then type `/publish` in Cursor, in the WARHOST folder.", "",
        "To hand it to Claude Code, open it in the WARHOST folder and paste this:", "", "```text",
        f"Look at the pull request \"{TITLE}\" of WARHOST: compare it with Steam, do what its text says a script cannot know, run sh scripts/check_repo.sh and sh scripts/check_page.sh, and tell me whether I can merge it.",
        "```", "", "The checks were started by the script, because GitHub does not start them for changes that a workflow makes. They take most of an hour."]) + "\n"


def there(folder):
    """The commit of the branch on GitHub, or ""."""
    line = git("ls-remote", "origin", f"refs/heads/{BRANCH}", cwd=folder)
    if not line:
        return ""
    git("fetch", "-q", "origin", f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}", cwd=folder)
    return line.split()[0]


def pulls():
    return json.loads(patiently("gh", "pr", "list", "--head", BRANCH, "--base", "dev", "--state", "all", "--limit", "20", "--json", "number,state,url,headRefOid"))


def lists_are_young(folder):
    last = git("log", "-1", "--format=%ct", "--", FILES[2], cwd=folder)
    return time.time() - int(last or 0) < QUIET * 86400


def publish(folder, notes, checked):
    """The address for the owner, or ""."""
    repo = os.environ["GH_REPO"]
    changed = bool(run("git", "status", "--porcelain", "--", *FILES, cwd=folder).stdout.strip())
    branch, before = there(folder), pulls()
    now_open = next((pull for pull in before if pull["state"] == "OPEN"), None)
    if not changed:
        if now_open:
            must("gh", "pr", "close", str(now_open["number"]), "--comment", "`dev` has these lists by now, so this is not needed any more.")
            summary("The open pull request is closed, because `dev` is up to date.")
        return ""
    if not now_open and not notes["changes"] and lists_are_young(folder):
        summary("Only version numbers are new, and the lists were changed within the last month. That can wait.")
        return ""
    if branch and now_open and git("log", "-1", "--format=%ae", branch, cwd=folder) != ROBOT[1]:
        summary("Somebody has worked on the open pull request, so it is left alone.")
        return now_open["url"]
    # The rest of the README goes on without us. That must not bring back what was closed by hand.
    same = branch and run("git", "diff", "--quiet", branch, "--", *(FILES if now_open else FILES[2:]), cwd=folder).returncode == 0
    if same and any(pull["headRefOid"] == branch for pull in before):
        summary("There is a pull request with exactly this already.")
        return now_open["url"] if now_open else ""  # closed by hand: that was an answer
    if not same:
        push(folder, notes)
    return announce(folder, repo, notes, checked, now_open)


def push(folder, notes):
    name, email = ROBOT
    git("checkout", "-q", "-B", BRANCH, cwd=folder)
    git("add", "--", *FILES, cwd=folder)
    subject = "Lists: maps and mods as Steam has them now." if notes["changes"] else "Lists: new versions of mods."
    git("-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", subject, cwd=folder)
    git("push", "-q", "--force", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=folder)
    # What a workflow pushes starts no other workflow. This is the one way that does.
    patiently("gh", "workflow", "run", "lab.yml", "--ref", BRANCH)


def announce(folder, repo, notes, checked, now_open):
    body = text(notes, checked)
    if now_open:
        patiently("gh", "pr", "edit", str(now_open["number"]), "--body", body)
        summary(f"The pull request has the newest lists: {now_open['url']}")
        return now_open["url"]
    made = run("gh", "pr", "create", "--base", "dev", "--head", BRANCH, "--title", TITLE, "--body", body, "--assignee", repo.partition("/")[0], *([] if checked else ["--draft"]), cwd=folder)
    if made.returncode == 0:
        summary(f"New pull request: {made.stdout.strip()}")
        return made.stdout.strip().rpartition("\n")[2]
    url = f"https://github.com/{repo}/compare/dev...{BRANCH}?expand=1"
    summary(f"GitHub did not let the workflow open a pull request ({made.stderr.strip()[:300]}). The branch is there: {url}")
    return url


def from_arguments():
    folder, notes = pathlib.Path(sys.argv[1]), json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
    try:
        url = publish(folder, notes, os.environ.get("CHECKED") == "true")
    except Problem as problem:  # the issue about the maps then says how to do it by hand
        summary(f"No pull request this time: {problem}")
        url = ""
    output(url=url)


if __name__ == "__main__":
    main(from_arguments)
