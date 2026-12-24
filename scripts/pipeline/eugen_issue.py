"""One issue for as long as Eugen's newest image does not work with WARHOST.

  CHANNEL=latest VERSION=1.30 STAGE=build|tests UPSTREAM=sha256:... RUN_URL=... python3 scripts/pipeline/eugen_issue.py broken REPORTS
  CHANNEL=latest python3 scripts/pipeline/eugen_issue.py works

`broken` opens the issue, or writes the newest state into the one that is open. `works` closes it. REPORTS is the folder
with the lab's report.json files.
"""
import datetime
import json
import os
import pathlib
import sys

from shell import main, must, patiently

LABEL = "eugen-image"
TITLES = {"latest": "Eugen's new server image does not pass WARHOST's tests",
          "dev": "Eugen's new server image does not pass the tests of WARHOST's dev version"}

FOR_HOSTS = {
    "latest": """**If you run a WARHOST server, there is nothing you have to do.** Your server keeps working. `:latest` is still version {version} on Eugen's previous image, the last one that passed all tests, and an update in Unraid gives you exactly that one.

Please do not put Eugen's image or another tag into your container to get around this. When a new version passes, Unraid shows an update as always, and this issue closes by itself.""",
    "dev": """**This is about the dev version only.** `:dev` stays as it was. Servers on `:latest` have an issue of their own when they are concerned.""",
}


def failed_checks(folder):
    """(what each failed check promises and what it saw, whether all tests ran to their end)"""
    lines, reports = [], sorted(pathlib.Path(folder).rglob("report.json"))
    complete = bool(reports)
    for path in reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        complete = complete and report["exit"] in (0, 1)
        for check in report["checks"]:
            if check["status"] == "fail":
                # As code, so that nothing out of a log becomes a link or names a person.
                saw = " ".join(check["message"].replace("`", "'").split())[:300]
                lines.append(f"- {check['what']}. This is what did not work (`{check['name']}`): `{saw}`")
    return lines, complete


def text(channel, version, stage, upstream, url, folder, today):
    if stage == "build":
        broke = ["WARHOST could not even be built on the new image. Either something it needs from Eugen's image is gone or has moved, or a download failed. The run below says which."]
    else:
        lines, complete = failed_checks(folder)
        broke = ["The new image was built and then tested with Eugen's real server. Each line is something that has to work and did not:", "", *lines] if lines else []
        if not complete or not lines:
            broke += ["", "The tests did not get to their end. So this may not be all, and the fault may lie with the test machine and not with Eugen's image."]
    return "\n".join([
        "Eugen published a new image of the WARNO server. WARHOST builds itself on it once a day and tests the result before anybody gets it. This time it did not pass.",
        "", FOR_HOSTS[channel].format(version=version), "", "### What broke", "", *broke, "",
        "### For the maintainer", "",
        f"- [The run with all reports and logs]({url})", f"- Eugen's image: `eugensystems/warno@{upstream}`", f"- Last try: {today}. It is tried again every day.", "",
        "If the fault is in a test and not in WARHOST, repair the test on `main`. The next daily run uses it."]).strip() + "\n"


def open_issue(channel):
    found = json.loads(patiently("gh", "issue", "list", "--state", "open", "--label", LABEL, "--limit", "50", "--json", "number,title"))
    return next((str(issue["number"]) for issue in found if issue["title"] == TITLES[channel]), "")


def broken(channel, body):
    number = open_issue(channel)
    if number:
        patiently("gh", "issue", "edit", number, "--body", body)
        print(f"Issue {number} has the newest state.")
        return
    patiently("gh", "label", "create", LABEL, "--force", "--color", "D4A72C", "--description", "Opened and closed by the daily build")
    # Not tried twice: an answer that got lost would leave two issues, and tomorrow is another day.
    print(must("gh", "issue", "create", "--title", TITLES[channel], "--label", LABEL, "--body", body))


def works(channel):
    number = open_issue(channel)
    if number:
        words = "WARHOST works with Eugen's newest server image again."
        if channel == "latest":
            words += " If Unraid shows an update for your container, you can install it."
        must("gh", "issue", "close", number, "--comment", words)
        print(f"Issue {number} is closed.")


def from_arguments():
    channel = os.environ["CHANNEL"]
    if sys.argv[1] == "works":
        return works(channel)
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    get = os.environ.__getitem__
    return broken(channel, text(channel, get("VERSION"), get("STAGE"), get("UPSTREAM"), get("RUN_URL"), sys.argv[2], today))


if __name__ == "__main__":
    main(from_arguments)
