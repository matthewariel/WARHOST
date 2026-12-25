"""The last step of the weekly look: reads what all parts found, and keeps the issues.

  RUN_URL=... GH_REPO=OWNER/REPO VERSION=1.30 [PULL_URL=...] python3 scripts/outside/tell.py FOUND BEFORE DEV SUBJECT...

FOUND has facts.json and the results of the long tests. BEFORE has doubts.json of the last run, or nothing. DEV is a copy
of the dev branch. The SUBJECTs are the long tests that were meant to run. FOUND/doubts.json is written for the next run.
"""
import datetime
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "pipeline"), str(HERE)]
import issues  # noqa: E402
import judge  # noqa: E402
import lists  # noqa: E402
from shell import main, summary  # noqa: E402

ROOT = HERE.parent.parent
APART = datetime.timedelta(hours=20)  # two runs by hand within an hour are not "twice in a row"


def read(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def carried(doubts, before, now):
    """{subject: {since, why}} for the next run, and {subject: why} for what nobody could say in the last run either."""
    before = before or {}
    kept = {subject: {"since": before.get(subject, {}).get("since", now.isoformat(timespec="seconds")), "why": doubt.why} for subject, doubt in doubts.items()}
    return kept, {subject: entry["why"] for subject, entry in kept.items() if now - datetime.datetime.fromisoformat(entry["since"]) >= APART}


def tell(found, before, dev, expected, pull, version, desk, now):
    results = {result["subject"]: result for path in sorted(found.rglob("*.json")) if isinstance(result := read(path), dict) and "subject" in result}
    facts = next((read(path) for path in found.rglob("facts.json")), None)
    verdicts = judge.everything(facts, results, lists.read(ROOT), lists.read(dev), pull, expected, version)
    doubts = {subject: verdict for subject, verdict in verdicts.items() if isinstance(verdict, judge.Doubt)}
    kept, twice = carried(doubts, read(before / "doubts.json"), now)
    for subject, verdict in verdicts.items():
        if subject not in doubts:
            desk.settle(subject, verdict)
    desk.settle("blind", judge.blind(twice) if twice else judge.FINE)
    desk.drop_all_but({*verdicts, "blind"})
    (found / "doubts.json").write_text(json.dumps(kept, indent=1) + "\n", encoding="utf-8")
    lines = [f"- {'?' if subject in doubts else 'ok' if verdict is judge.FINE else 'NEWS'} {subject}" + (f": {judge.code(verdict.why)}" if subject in doubts else "") for subject, verdict in verdicts.items()]
    summary("\n".join(["**The weekly look**", "", *lines, "", *(desk.done or ["No issue had to be opened, changed or closed."])]))


def from_arguments():
    found, before, dev = map(pathlib.Path, sys.argv[1:4])
    found.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    desk = issues.Desk(os.environ["GH_REPO"].partition("/")[0], now.strftime("%Y-%m-%d"), os.environ["RUN_URL"])
    tell(found, before, dev, sys.argv[4:], os.environ.get("PULL_URL", ""), os.environ.get("VERSION", ""), desk, now)


if __name__ == "__main__":
    main(from_arguments)
