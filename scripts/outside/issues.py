"""One GitHub issue for each subject: opened, written again when something new happened, closed when it is over.

Every issue carries a line nobody sees, with its subject and its facts. Closed by hand, an issue stays closed until there
is a new fact, or until it was over and begins again: that is how the owner says that it does not matter.
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "pipeline"))
from shell import must, patiently  # noqa: E402

LABEL = "outside-world"
# Another walk goes another way, so a good one does not mean that the fault is gone. The owner closes this one.
LASTING = ("walker",)
MARK = re.compile(r"<!-- warhost-outside (\{.*\}) -->\s*$")
OVER = "over"


def mark(subject, facts):
    text = json.dumps({"subject": subject, "facts": facts}, ensure_ascii=True)
    return "<!-- warhost-outside " + text.replace("<", "\\u003c").replace(">", "\\u003e").replace("--", "-\\u002d") + " -->"


def body(finding, facts, subject, day, url):
    steps = [f"{number}. {step}" for number, step in enumerate(finding.steps, 1)]
    end = ("Close it when it is repaired, because a good run cannot prove that. It comes back only with something new." if subject in LASTING else
           "The issue closes by itself when it is over. If it does not matter to you, close it: it comes back only with something new, or when it was over and begins again.")
    return "\n".join([
        *finding.happened, "", "### What players and hosts notice", "", finding.notice, "", "### How urgent is it", "", finding.urgent, "", "### What to do", "", *steps, "",
        "To hand it to Claude Code, open it in the WARHOST folder and paste this:", "", "```text", finding.claude, "```", "", "---",
        f"Found by the [weekly look at the outside world]({url}) on {day}. This text changes when something new happens. {end}", "", mark(subject, facts)]) + "\n"


class Desk:
    def __init__(self, owner, day, url):
        self.owner, self.day, self.url = owner, day, url
        self.known = {}
        # Newest first, so of two about one subject the newest counts.
        for issue in json.loads(patiently("gh", "issue", "list", "--state", "all", "--label", LABEL, "--limit", "200", "--json", "number,state,title,body")):
            about = MARK.search(issue["body"] or "")
            if about:
                facts = json.loads(about[1])
                self.known.setdefault(facts["subject"], {**issue, "facts": facts["facts"]})
        self.done = []

    def settle(self, subject, finding):
        """Brings the issue about this subject in line with what is known now. `finding` is None when all is well."""
        issue = self.known.get(subject)
        is_open = bool(issue) and issue["state"] == "OPEN"
        if finding is None:
            if is_open and subject not in LASTING:
                self._close(issue)
            elif issue and not is_open and subject not in LASTING and issue["facts"] != OVER:
                self._over(issue)
            return
        fresh = [fact for fact in finding.facts if not issue or issue["facts"] == OVER or fact not in issue["facts"]]
        text = body(finding, finding.facts, subject, self.day, self.url)
        # The steps change without a new fact: the pull request is there now, or it is merged.
        if is_open and (fresh or sorted(issue["facts"]) != sorted(finding.facts) or any(step not in issue["body"] for step in finding.steps)):
            patiently("gh", "issue", "edit", str(issue["number"]), "--title", finding.title, "--body", text)
            if fresh:  # only a comment sends a mail
                must("gh", "issue", "comment", str(issue["number"]), "--body", "Something new happened, and the text above is up to date:\n\n" + "\n".join(f"- `{fact.replace('`', chr(39))}`" for fact in fresh[:15]))
            self._say(f"Issue {issue['number']} has news: {finding.title}")
        elif not is_open and fresh:
            self._open(finding, text)

    def _open(self, finding, text):
        patiently("gh", "label", "create", LABEL, "--force", "--color", "5B8DB8", "--description", "Opened and closed by the weekly look at the outside world")
        # Not tried twice: an answer that got lost would leave two issues, and the next run is a week away at most.
        must("gh", "issue", "create", "--title", finding.title, "--label", LABEL, "--assignee", self.owner, "--body", text)
        self._say(f"New issue: {finding.title}")

    def _over(self, issue):
        """With this mark the subject may come back later. Changing the text of an issue sends no mail."""
        patiently("gh", "issue", "edit", str(issue["number"]), "--body", MARK.sub(lambda _: mark(json.loads(MARK.search(issue["body"])[1])["subject"], OVER), issue["body"]))

    def _close(self, issue):
        number = str(issue["number"])
        self._over(issue)  # first, because a close by hand keeps the facts
        must("gh", "issue", "close", number, "--comment", f"This is over: the [run of {self.day}]({self.url}) found nothing wrong here any more.")
        self._say(f"Issue {number} is closed: {issue['title']}")

    def drop_all_but(self, subjects):
        """Closes what nobody asks about any more, such as a mod that has left the lists."""
        for subject, issue in self.known.items():
            if subject not in subjects and issue["state"] == "OPEN":
                self._close(issue)

    def _say(self, text):
        print(text)
        self.done.append(text)
