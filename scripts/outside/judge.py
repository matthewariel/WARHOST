"""What the answers mean for WARHOST: for each subject that something is wrong, that all is well, or that nobody knows.

A subject is one issue. Its `facts` are what the issue is about in short words. An issue is written again only when they
change, so a date or a link never belongs into them. scripts/outside/known.json names facts that do not matter, with a reason.
"""
import dataclasses
import datetime
import difflib
import fnmatch
import json
import pathlib
import re

KNOWN = pathlib.Path(__file__).with_name("known.json")
OLD_TOOL = 120  # days
WORKSHOP = "https://steamcommunity.com/sharedfiles/filedetails/?id="
BROWSERS = {"chromium": "Chrome and Edge", "firefox": "Firefox", "webkit": "Safari"}
PUBLISH = "publish: type `/publish` in Cursor, in the WARHOST folder"
RELEASE = f"When it is merged into `dev`, {PUBLISH}. Servers get the new lists with that release."


@dataclasses.dataclass
class Finding:
    title: str
    facts: list      # short and stable, see above
    happened: list   # lines of Markdown
    notice: str      # what players and hosts notice
    urgent: str
    steps: list
    claude: str      # one sentence for Claude Code


@dataclasses.dataclass
class Doubt:
    """Nobody can say this time. An issue about it stays as it is."""
    why: str


FINE = None


def code(text, limit=300):
    """Text from outside, as code: so nothing in it becomes a link, a command to GitHub, or somebody's name."""
    return "`" + " ".join(str(text).replace("`", "'").split())[:limit] + "`"


def matters(subject, facts, known):
    return [fact for fact in facts if not any(entry["subject"] == subject and fnmatch.fnmatchcase(fact, entry["what"]) for entry in known)]


def known():
    return json.loads(KNOWN.read_text(encoding="utf-8"))


# ---------- the Workshop

def renamed(gone, new):
    """{old: new} for names that are so alike that it is one map with another name."""
    pairs, left = {}, list(new)
    for name in gone:
        close = difflib.get_close_matches(name, left, 1, 0.85)
        if close:
            pairs[name] = close[0]
            left.remove(close[0])
    return pairs


def workshop(facts, ours, dev, pull):
    """Verdicts on every mod, on reading their versions, and on the lists of maps."""
    steam = facts["steam"]
    seen = steam["mods"]
    verdicts = {f"mod-{mod}": gone(listed, dev) if mod in seen and not seen[mod]["shown"] else FINE if mod in seen else Doubt(steam["problem"] or "Steam said nothing about it.")
                for mod, listed in ours.mods.items()}
    verdicts["versions"] = versions(facts, ours)
    verdicts["maps"] = maps(facts, ours, dev, pull)
    return verdicts


def gone(mod, dev):
    what = "map pack" if mod.setups else "mod"
    return Finding(
        f"The {what} {mod.name} is gone from the Steam Workshop", [f"{mod.id} hidden"],
        [f"Steam does not show [{mod.name}]({WORKSHOP}{mod.id}) (`{mod.id}`) any more. Its author has hidden or deleted it, or Steam has taken it down. WARHOST still offers it on the page."],
        f"Players who do not have the {what} already cannot get it, so they cannot join a server that uses it. A server that runs with it goes on with the version it knows. "
        "WARHOST's page says at the mod that Steam does not show it.",
        "Not today. Authors sometimes hide a mod for a few days while they repair it. After two weeks it should leave the lists.",
        [f"Open [its Workshop page]({WORKSHOP}{mod.id}). If it is back, do nothing. This issue closes by itself.",
         "If it is gone for good, or there is a new item in its place, let Claude Code change the lists.", *([] if mod.id in dev.mods else ["On `dev` it has left the lists already."]), RELEASE],
        f"The WARNO Workshop {what} {mod.name} ({mod.id}) is gone from Steam: check that, look for a successor by the same author, and take it out of WARHOST's lists or replace it "
        "(README.md tables, webui/make_catalog.py, webui/scenarios.json, webui/maps, and tests that name it), so that a server that still has it switched on keeps starting, then run sh scripts/check_repo.sh.")


def versions(facts, ours):
    seen, tools = facts["steam"]["mods"], facts["tools"]
    if "own code stopped" in facts["steam"]["problem"]:
        broken, facts_ = [f"- WARHOST's own code for asking Steam stopped: {code(facts['steam']['problem'])}"], ["own code"]
        everything = True
    else:
        asked = {mod: seen[mod] for mod in ours.mods if mod in seen and seen[mod]["shown"]}
        unread = {mod: about for mod, about in asked.items() if not (about["version"] and about["built_for"])}
        silent = [mod for mod in unread if unread[mod]["away"]]
        if not asked:
            return Doubt(facts["steam"]["problem"] or "Steam said nothing about any mod.")
        if len(unread) == len(asked):
            return Doubt("No version of any mod could be read: " + " ".join([next(iter(unread.values()))["problem"], *next(iter(unread.values())).get("log", [])]))
        for mod in silent:
            del unread[mod]
        if not unread:
            return Doubt(f"Steam went silent before it had answered for {', '.join(ours.mods[mod].name for mod in silent)}.") if silent else FINE
        everything = False
        facts_ = [f"{mod} unread" for mod in unread]
        broken = [f"- [{ours.mods[mod].name}]({WORKSHOP}{mod}) (`{mod}`): "
                  + ("the version is there, but not which WARNO it is made for. " if about["version"] else "")
                  + code(" ".join([about["problem"], *about.get("log", [])])) for mod, about in unread.items()]
    hint = newer_downloader(tools)
    return Finding(
        "WARHOST cannot read the version of every Workshop mod", facts_,
        ["WARHOST has to read a version number from each Workshop mod, because players with another number are refused. The image that is out was asked to do that for every mod in the lists, "
         "three times within an hour, and could not do it for these:", "", *broken, *(["", hint] if hint else [])],
        "Servers still start, on the last number they know. After the next update of such a mod, players are refused and nobody is told why. A new server may not start with it.",
        "**High.** " + ("It concerns every server with a mod." if everything else "It concerns every server with one of these mods."),
        ["Let Claude Code find the cause. It is most often a DepotDownloader that is too old, or a mod with an unusual `Config.ini`.", f"Merge the repair into `dev`, then {PUBLISH}."],
        "WARHOST cannot read the version of some WARNO Workshop mods from Steam any more: reproduce it with scripts/outside/ask.py against ghcr.io/matthewariel/warhost:latest, "
        "find the cause in warhost/steam.py, DepotDownloader or the mod, repair it with a test, and run sh scripts/check_repo.sh.")


def newer_downloader(tools):
    if isinstance(tools, dict):
        return ""
    tool = next((tool for tool in tools if tool["name"] == "DepotDownloader"), None)
    return f"DepotDownloader {tool['newest']} is out, and WARHOST has {tool['ours']}. That may be the whole repair." if tool and newer(tool) else ""


def newer(tool):
    """Whether there is a newer one. GitHub's "latest" can also be a repair of an older line."""
    numbers = lambda version: [int(number) for number in re.findall(r"\d+", version)]
    return "newest" in tool and numbers(tool["newest"]) > numbers(tool["ours"])


def off(facts, listed):
    """What does not fit in these lists: ({mod: [fact]}, [the packs nobody can say anything about])."""
    seen, entries, found, unknown = facts["steam"]["mods"], known(), {}, []
    for mod, about in listed.mods.items():
        if mod in seen and not seen[mod]["shown"]:
            continue
        if "setups" not in facts["steam"]["maps"].get(mod, {}):
            unknown.append(about.name)
            continue
        there, title = facts["steam"]["maps"][mod]["setups"], seen.get(mod, {}).get("title") or about.title
        lines = [*(f"{mod} gone {name}" for name in about.setups if name not in there), *(f"{mod} new {name}" for name in there if name not in about.setups),
                 *([f"{mod} called {title}"] if title != about.title else [])]
        if matters("maps", lines, entries):
            found[mod] = matters("maps", lines, entries)
    return found, unknown


def maps(facts, ours, dev, pull):
    answers = [facts["steam"]["maps"][mod]["setups"] for mod, about in ours.mods.items() if about.setups and "setups" in facts["steam"]["maps"].get(mod, {})]
    if answers and not any(answers):
        return Doubt("Not one pack seems to have a map. More likely the files in the packs, or DepotDownloader's list of them, look different now.")
    found, unknown = off(facts, ours)
    if not found:
        return Doubt(f"Steam gave no list of files for {', '.join(unknown)}.") if unknown else FINE
    happened, lost = [], False
    for mod, lines in found.items():
        words = {word: [line.split(" ", 2)[2] for line in lines if line.split(" ")[1] == word] for word in ("gone", "new", "called")}
        pairs, lost = renamed(words["gone"], words["new"]), lost or bool(words["gone"])
        happened += ["", f"**[{ours.mods[mod].name}]({WORKSHOP}{mod})**", "",
                     *(["- None of the names WARHOST knows is there any more."] if words["gone"] and len(words["gone"]) == len(ours.mods[mod].setups) else []),
                     *(f"- {code(name)} " + (f"is called {code(pairs[name])} now." if name in pairs else "is gone.") for name in words["gone"]),
                     *(f"- {code(name)} is new." for name in words["new"] if name not in pairs.values()),
                     *(f"- The pack itself has a new name, {code(name)}." for name in words["called"])]
    if dev and not any(off(facts, dev)):
        steps = [f"The change is on `dev` already. Now {PUBLISH}. Then this closes by itself."]
    elif pull:
        steps = [f"Look at [the change that is ready for this]({pull}). When its checks are green, merge it.", RELEASE]
    else:
        steps = ["The lists could not be changed by themselves this time, so let Claude Code do it.", RELEASE]
    return Finding(
        "A map pack on Steam has changed its maps or its name", [line for lines in found.values() for line in lines],
        ["Authors have changed their map packs, and WARHOST's lists do not fit any more.", *happened],
        ("Whoever picks one of the maps that are gone gets a server that cannot open it. " if lost else "Nothing breaks. ")
        + "New maps are missing on the page until the next release. They show a sketch at first, because nobody has drawn them yet.",
        "This week. A host may pick such a map today." if lost else "Low. It can wait for the next release.", steps,
        "WARHOST's lists of Workshop maps are behind Steam: get the newest answers with IMAGE=ghcr.io/matthewariel/warhost:latest python3 scripts/outside/ask.py build/facts.json, "
        "apply them with python3 scripts/outside/refresh_lists.py build/facts.json, add by hand what the script could not, and run sh scripts/check_repo.sh.")


# ---------- WARNO itself

def newest_game(facts):
    """What the patch notes say, or a mod that is made for something newer still."""
    game = facts["game"]
    builds = [about["built_for"] for about in facts["steam"]["mods"].values() if about.get("built_for", "").isdigit()]
    if "version" in game and int(game["version"]) >= max(map(int, builds), default=0):
        return game
    return {"version": max(builds, key=int)} if builds and "version" in game else game


def new_game(facts, ours, dev):
    game = newest_game(facts)
    if "version" not in game:
        return Doubt(game["problem"])
    if int(game["version"]) <= int(ours.game):
        return FINE
    seen = facts["steam"]["mods"]
    builds = {mod: seen.get(mod, {}).get("built_for") or listed.built_for for mod, listed in ours.mods.items()}
    older = [mod for mod, build in builds.items() if build.isdigit() and int(build) < int(game["version"])]
    lines = [f"WARNO is at **v{game['version']}**" + (f" since {game['date']} ([patch notes]({game['url']}))" if "url" in game else "") + f". WARHOST's lists of maps and mods were checked for v{ours.game} ({ours.game_name})."]
    if older:
        lines += ["", "These mods are still made for an older version:", "", *(f"- [{ours.mods[mod].name}]({WORKSHOP}{mod}): v{builds[mod]}" for mod in older)]
    else:
        lines += ["", "All mods in the lists are made for the new version already."]
    steps = ["Read the patch notes. Look for new maps, and for anything about dedicated servers." if "url" in game else "Look for the patch notes on Steam. This version was only seen in the mods."]
    if int(dev.game) >= int(game["version"]):
        steps = [f"The lists on `dev` are checked for this version already. Now {PUBLISH}. Then this closes by itself."]
    else:
        steps += ["Are there new maps? Then start WARNO once, so that Steam updates it. The game's folder has a file `MAPS.txt` with the names of all maps. Give it to Claude Code.",
                  "No new maps? Then only the version in WARHOST's lists has to change. Claude Code does that without the file.", RELEASE]
    return Finding(
        "WARNO has a new version", [game["version"]], lines,
        "Servers go on as they are. When Eugen publishes a server image for the new version, WARHOST builds itself on it and tests it, and Unraid shows an update. "
        "Maps that came with this version are not on the page yet. A mod for an older version may not work until its author updates it, and the page says which ones those are.",
        "Low. Within a few weeks is fine, sooner when the patch brings new maps.", steps,
        f"WARNO v{game['version']} is out and WARHOST's lists were checked for v{ours.game}: read the patch notes on Steam, compare the base-game maps with the README table (I can give you the game's MAPS.txt), "
        "bring README.md, warhost/base_maps.py, GAME in webui/make_catalog.py and webui/scenarios.json up to date, and run sh scripts/check_repo.sh.")


# ---------- pinned tools

def tools(facts):
    found = facts["tools"]
    if isinstance(found, dict):
        return Doubt(found["problem"])
    today, entries, lines, all_facts = datetime.date.fromisoformat(facts["day"]), known(), [], []
    unknown = [f"{tool['name']}: {tool['problem']}" for tool in found if "problem" in tool]
    for tool in found:
        if "problem" in tool:
            continue
        age = (today - datetime.date.fromisoformat(tool["since"])).days
        # The newest there is can be as old as it likes. And Dependabot brings the rest once a month, so 120 days mean that nobody merged it.
        if not newer(tool) or (tool["name"] != "DepotDownloader" and age <= OLD_TOOL):
            continue
        fact = f"{tool['name']} {tool['newest']}"
        if matters("tools", [fact], entries):
            all_facts.append(fact)
            lines.append(f"- **{tool['name']}** {tool['ours']} in `{tool['where']}` is {age} days old. {code(tool['newest'])} is out."
                         + (f" SHA-256 of its `DepotDownloader-linux-x64.zip`: {code(tool['digest'].removeprefix('sha256:'))}" if tool.get("digest") else ""))
    if not all_facts:
        return Doubt(" ".join(unknown)) if unknown else FINE
    ours = any(fact.startswith("DepotDownloader ") for fact in all_facts)
    others = not ours or len(all_facts) > 1
    return Finding(
        "WARHOST uses an old version of a tool", all_facts, ["WARHOST names the exact version of every tool it uses, so nothing changes by accident. These have a newer one:", "", *lines],
        "Nothing today. " + ("DepotDownloader reads the versions of Workshop mods. An old one stops working on the day Steam changes something, and then players with an updated mod are refused."
                             if ours else "These are used for tests and builds only."),
        "Low, as long as there is no issue about reading the versions of mods." if ours else "Low.",
        [*(["Let Claude Code change the version and the checksum of DepotDownloader in the `Dockerfile` on `dev`. The push tests it."] if ours else []),
         *(["Merge the open pull requests of Dependabot, when their checks are green. Is there none? Then let Claude Code change the version."] if others else []),
         *([f"Then {PUBLISH}. Servers get the new tool with that release."] if ours else [])],
        "Bring the pinned tools of WARHOST up to date on dev (" + ", ".join(all_facts) + "): read their release notes, compute the checksum of a new DepotDownloader from the file itself, "
        "check with scripts/outside/ask.py that the new image reads every mod, and run sh scripts/check_repo.sh.")


# ---------- the long tests

def trial(subject, result, version):
    if result is None:
        return Doubt("It did not run, or ran out of time.")
    if result["exit"] == 0:
        return FINE
    if result["exit"] != 1:
        return Doubt(f"The test could not work (exit code {result['exit']}): {result['tail'][-300:]}")
    kind, _, name = subject.partition("-")
    if not result["failed"]:
        return Doubt(f"It failed, but no check failed in every try: {result['tail'][-300:]}")
    failed = matters(subject, result["failed"], known())
    if not failed:
        return FINE
    # With the version, an issue that was closed after the repair comes back when the next release still has the fault.
    facts = [*failed, f"seen in WARHOST {version}"]
    saw = ["", *(f"- {code(line)}" for line in failed[:15]), *([f"- and {len(failed) - 15} more"] if len(failed) > 15 else []), "", "<details><summary>What the test said</summary>", "", "```text",
           result["said"].replace("```", "'''")[:8000], "```", "", "</details>"]
    fix = f"Merge the repair into `dev`, then {PUBLISH}."
    if kind == "page":
        browser = BROWSERS[name]
        return Finding(
            f"WARHOST's page has a fault in the newest {browser}", facts,
            [f"The page of the version that is out was tested in the newest engine of {browser}, twice, and the same checks failed both times. The browser has changed, not the page. This is what did not work:", *saw],
            f"Hosts with an up-to-date {browser} meet this now or within a few weeks, when the new version reaches them.", "**This week.** Everybody's browser updates by itself.",
            ["Let Claude Code repeat it and repair the page.", fix],
            f"WARHOST's page test fails in the newest {name}: run PAGE_BROWSER={name} PAGE_NEWEST=1 sh scripts/check_page.sh flows,controls,walker, find out whether the page or the test is wrong, repair it, "
            "and prove that it still passes in the pinned browsers too.")
    if kind == "walker":
        return Finding(
            "A walk through WARHOST's page found a fault", facts,
            ["A program pressed buttons on the page in random order for 20 minutes, as an impatient person would, and came to a point where something was wrong:", *saw],
            "Perhaps nothing yet: it needs a certain order of clicks. Somebody will find it.", "Within a few weeks.",
            ["Let Claude Code repeat the walk. The log names the number that makes it go the same way again.", fix],
            "The random walk through WARHOST's page (sh scripts/check_page.sh walker) found a fault: repeat it with the seed from the log in the GitHub issue \"A walk through WARHOST's page found a fault\", "
            "repair the page, and add a check to tests/ui/page_test.mjs that fails without the repair.")
    if kind == "install":
        return Finding(
            "WARHOST does not install as it should on the newest Unraid", facts,
            ["The version that is out was installed and updated with the code of the newest Unraid, and by the README's steps for plain Docker, twice. This did not work:", *saw],
            "People on that version of Unraid, when they install, edit or update the container. Running servers go on.", "**This week.**",
            ["Let Claude Code repeat it, and find out whether the form or the test has to change.", fix],
            "WARHOST's install tests fail with the newest Unraid: run python3 tests/install/run.py --image ghcr.io/matthewariel/warhost:latest --newest, compare the code of Unraid's Docker page with the version before, "
            "repair the form or the test, and add that version of Unraid to tests/install/unraid/versions.json.")
    return Finding(
        "The long test of the released WARHOST image failed", facts,
        ["The image that is out was started, stopped and left running for more than an hour with Eugen's real server. It passed the short tests before its release, so this only shows after a while:", *saw],
        "Possibly servers that get slower or stop after days.", "**This week.**",
        ["Let Claude Code run the same test again. When it fails there too, it is real.", fix],
        "The soak suite of WARHOST's test lab fails on the released image: run sh scripts/lab.sh --image ghcr.io/matthewariel/warhost:latest --suite soak, find the cause, and repair it with a test.")


def everything(facts, results, ours, dev, pull, expected, version):
    """{subject: Finding, FINE or Doubt}. `facts` and each result are None when that part of the run did not get to its end."""
    if facts is None:
        why = Doubt("The questions to Steam and the others were not asked to the end.")
        verdicts = {subject: why for subject in ("versions", "maps", "game", "tools", *(f"mod-{mod}" for mod in ours.mods))}
    else:
        verdicts = {**workshop(facts, ours, dev, pull), "game": new_game(facts, ours, dev), "tools": tools(facts)}
    # What scripts/outside/known.json lets pass is no news, whatever it is about.
    verdicts = {subject: FINE if isinstance(verdict, Finding) and not matters(subject, verdict.facts, known()) else verdict for subject, verdict in verdicts.items()}
    return {**verdicts, **{subject: trial(subject, results.get(subject), version) for subject in expected}}


def blind(doubts):
    """The issue about what nobody could say twice in a row. `doubts` is {subject: why}."""
    names = {"versions": "The versions of the Workshop mods", "maps": "The maps in the map packs", "game": "The newest version of WARNO", "tools": "New versions of the tools",
             "walker": "The random walk through the page", "soak": "The long test of the image",
             "install": "The install on the newest Unraid"}
    name = lambda subject: names.get(subject) or (f"The page in the newest {BROWSERS[subject[5:]]}" if subject.startswith("page-") else f"Workshop mod {subject[4:]}")
    return Finding(
        "The weekly look at the outside world gets no answer", sorted(doubts),
        ["Two weekly runs in a row could not find out about these. One time is nothing, Steam is away now and then. Twice means that something has changed:", "",
         *(f"- {name(subject)}: {code(why)}" for subject, why in sorted(doubts.items()))],
        "Perhaps nothing. But when it is Steam that answers in another way now, WARHOST on people's servers cannot follow mod updates either.",
        "**This week**, because until then nobody is watching these things.",
        ["Open the run at the end of this issue and read the log of the red or the yellow part.", "Let Claude Code repair it."],
        "WARHOST's weekly workflow .github/workflows/outside.yml got no answer two times in a row (see the open issue \"The weekly look at the outside world gets no answer\"): "
        "run its parts from scripts/outside/ by hand, find out what has changed, and repair the look, and WARHOST too if its servers are concerned.")
