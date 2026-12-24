#!/usr/bin/env python3
"""Brings the lists of maps and mods up to date with what Steam said.

  python3 scripts/outside/refresh_lists.py FACTS [--root FOLDER] [--notes FILE]

FACTS comes from scripts/outside/ask.py. This changes README.md, webui/make_catalog.py and webui/scenarios.json in FOLDER,
which is this repository unless another one is named: versions of mods, the WARNO each one is made for, names of packs, and
maps that are new, gone or have another name. What it cannot know, it leaves alone and names. FILE gets that as JSON, for
the pull request.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import judge  # noqa: E402
import lists  # noqa: E402

PLAIN = re.compile(r"[A-Za-z0-9_]{3,90}")
SIZE = re.compile(r"(?<!\d)(1|2|3|4|10)(?:v|vs)\1(?!\d)")
RULE = re.compile(r"_(CONQ|Conquest|DEST|Destruction)(?=_|NS|$)")
OLDER = re.compile(r"On \d{4}-\d\d-\d\d [^.]*? still made for v\d+, while the game was at v\d+\.")


class Page:
    """One text file that is changed piece by piece."""

    def __init__(self, path):
        self.path = path
        self.text = self.before = path.read_text(encoding="utf-8")

    def swap(self, old, new):
        if self.text.count(old) != 1:
            raise SystemExit(f"{self.path.name} has {self.text.count(old)} times: {old[:80]}")
        self.text = self.text.replace(old, new)

    def save(self):
        if self.text != self.before:
            self.path.write_text(self.text, encoding="utf-8")


def stem(name):
    """The ground a setup plays on: _5x3_HelbeStream_3v3_DEST is on _5x3_HelbeStream."""
    size, rule = SIZE.search(name), RULE.search(name)
    ends = [found.start() for found in (size, rule) if found]
    return name[:min(ends)].rstrip("_") if ends else name


def spoken(ground):
    """A name for the page until somebody knows a better one: RDPort_BackToInchon is Back To Inchon."""
    text = re.sub(r"^(_\d+x\d+_|RDPort_)", "", ground).replace("_", " ")
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).strip()


class Table:
    """The scenario table of one pack in the README."""

    def __init__(self, readme, mod):
        self.readme = readme
        # A pack's part is the one with its maps in it. The list of the mods above says nothing about <details>.
        parts = re.findall(r"<details>\n.*?</details>", readme.text, re.S)
        self.part = self.old = next(part for part in parts if f"`{mod.setups[0]}`" in part)
        self.rows = [line for line in self.part.splitlines() if re.match(r"\| .*\| `[^`]+` \|", line)]

    def cells(self, row):
        name, setup, size = [cell.strip() for cell in row.strip("|").split("|")][:3]
        return name, setup.strip("`"), size

    def remove(self, setup):
        row = next(row for row in self.rows if self.cells(row)[1] == setup)
        self.part = self.part.replace(row + "\n", "")
        self.rows.remove(row)

    def add(self, setup, name=None):
        """The new row, or None when the name of the setup does not say its size and its rule."""
        size, rule = SIZE.search(setup), RULE.search(setup)
        same = [row for row in self.rows if stem(self.cells(row)[1]) == stem(setup)]
        if not size and same:  # a pack such as Ramstein has one size, and does not write it into the names
            size = re.match(r"\d+v\d+", self.cells(same[0])[2])
        if not size or not rule:
            return None
        size, words = size[0].replace("vs", "v"), {"C": "Conquest", "D": "Destruction"}[rule[1][0]]
        in_words = any(" " in self.cells(row)[2] for row in self.rows)
        row = f"| {name or (self.cells(same[0])[0] if same else spoken(stem(setup)))} | `{setup}` | {size}{' ' + words if in_words else ''} |"
        after = (same or self.rows)[-1]
        self.part = self.part.replace(after + "\n", f"{after}\n{row}\n")
        self.rows.insert(self.rows.index(after) + 1, row)
        return row

    def rename(self, old, new):
        row = next(row for row in self.rows if self.cells(row)[1] == old)
        # The same map keeps the name it has on the page.
        done = self.add(new, self.cells(row)[0])
        if done:
            self.remove(old)
        return done

    def save(self):
        self.part = re.sub(r"\(\d+ scenario IDs?\)", f"({len(self.rows)} scenario IDs)", self.part, count=1)
        if self.part != self.old:
            self.readme.swap(self.old, self.part)


def refresh_mods(readme, code, facts, ours, notes):
    """Versions, builds and titles. True when a build has changed."""
    builds = False
    for mod, listed in ours.mods.items():
        about = facts["steam"]["mods"].get(mod, {})
        if not about.get("shown"):
            continue
        if about["version"] and about["version"] != listed.version:
            readme.swap(f"`{mod}/{listed.version}`", f"`{mod}/{about['version']}`")
            if listed.setups:
                code.swap(f'"{mod}/{listed.version}"', f'"{mod}/{about["version"]}"')
            notes["versions"].append(f"{listed.name}: version {listed.version} is {about['version']} now")
        if about["built_for"] and about["built_for"] != listed.built_for:
            code.swap(f'"{mod}": "{listed.built_for}"', f'"{mod}": "{about["built_for"]}"')
            notes["changes"].append(f"{listed.name}: made for WARNO v{about['built_for']} now, not for v{listed.built_for}")
            builds = True
        title = re.sub(r"[^\w .:,&'!+()-]", "", about["title"]).strip()
        if title and title != listed.title and not re.search(r"[\[\]|]", listed.title):
            if about["title"] != title:
                notes["by_hand"].append(f"{listed.name} has a new name on Steam with odd characters in it")
                continue
            readme.swap(f"| [{listed.title}]({judge.WORKSHOP}{mod})", f"| [{title}]({judge.WORKSHOP}{mod})")
            notes["changes"].append(f"{listed.name}: Steam calls it {title} now")
            if listed.setups:
                notes["by_hand"].append(f"The page still calls the pack {listed.name}. Its name is in GROUPS of webui/make_catalog.py")
    return builds


def refresh_older(readme, code, facts, ours, notes):
    """The sentence under the README's table that says which mods are made for an older WARNO."""
    game = judge.newest_game(facts).get("version", ours.game)
    builds = {mod: facts["steam"]["mods"].get(mod, {}).get("built_for") or listed.built_for for mod, listed in ours.mods.items()}
    older = [(ours.mods[mod].name, build) for mod, build in builds.items() if build.isdigit() and int(build) < int(game)]
    words = {name for _, name in older}
    if older and len(words) == 1 and OLDER.search(readme.text):
        names = [name for name, _ in older]
        together = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        readme.text = OLDER.sub(f"On {facts['day']} {together} {'was' if len(names) == 1 else 'were'} still made for v{words.pop()}, while the game was at v{game}.", readme.text, count=1)
    notes["by_hand"].append("Read the paragraph \"A mod is made for one WARNO version\" in the README once. It names the mods for an older version and what players do about them")
    code.text = re.sub(r"(ModGenVersion in its Config\.ini, read )\d{4}-\d\d-\d\d", rf"\g<1>{facts['day']}", code.text)


def refresh_maps(readme, facts, ours, notes):
    known = judge.known()
    for mod, listed in ours.mods.items():
        there = facts["steam"]["maps"].get(mod, {}).get("setups")
        if there is None or facts["steam"]["mods"].get(mod, {}).get("shown") is False:
            continue
        fresh = [name for name in there if name not in listed.setups and judge.matters("maps", [f"{mod} new {name}"], known)]
        away = [name for name in listed.setups if name not in there and judge.matters("maps", [f"{mod} gone {name}"], known)]
        if not listed.setups:
            notes["by_hand"] += [f"{listed.name} has maps of its own now, and WARHOST has no list for them: {judge.code(', '.join(fresh))}"] if fresh else []
            continue
        if len(away) == len(listed.setups):
            notes["by_hand"].append(f"{listed.name}: not one of its known maps is there any more. That needs a person")
            continue
        table = Table(readme, listed)
        for old, new in judge.renamed(away, fresh).items():
            if PLAIN.fullmatch(new) and table.rename(old, new):
                fresh.remove(new)
                away.remove(old)
                notes["changes"].append(f"{listed.name}: `{old}` is called `{new}` now")
        for name in fresh:
            row = PLAIN.fullmatch(name) and table.add(name)
            if row:
                notes["changes"].append(f"{listed.name}: `{name}` is new, as \"{table.cells(row)[0]}\"")
            else:
                notes["by_hand"].append(f"{listed.name}: {judge.code(name)} is new, but its name does not say how many players it is for and by which rule")
        for name in away:
            table.remove(name)
            notes["changes"].append(f"{listed.name}: `{name}` is gone")
        table.save()


def refresh(root, facts):
    """What was done: {changes, versions, by_hand}."""
    ours, notes = lists.read(root), {"changes": [], "versions": [], "by_hand": []}
    readme, code = Page(root / "README.md"), Page(root / "webui/make_catalog.py")
    builds = refresh_mods(readme, code, facts, ours, notes)
    if builds:
        refresh_older(readme, code, facts, ours, notes)
    refresh_maps(readme, facts, ours, notes)
    for mod, listed in ours.mods.items():
        if facts["steam"]["mods"].get(mod, {}).get("shown") is False:
            notes["by_hand"].append(f"{listed.name} is not on Steam any more. It is still in the lists")
    readme.save()
    code.save()
    if readme.text != readme.before or code.text != code.before:
        fit_counts(root, code)
        subprocess.run([sys.executable, "-B", str(root / "webui/make_catalog.py")], check=True)
        subprocess.run([sys.executable, "-B", str(root / "webui/make_catalog.py"), "--check"], check=True)
    return notes


def fit_counts(root, code):
    """make_catalog.py knows how many maps each part has, so that nobody loses one by accident."""
    numbers = [int(number) for number in re.findall(r"^<summary>.*\((\d+) scenario IDs\)</summary>$", (root / "README.md").read_text(encoding="utf-8"), re.M)]
    code.text = re.sub(r"counts != \[[\d, ]+\]", f"counts != {numbers}", code.text)
    code.save()


def main():
    parser = argparse.ArgumentParser(description="Bring the lists of maps and mods up to date with Steam.")
    parser.add_argument("facts", type=pathlib.Path)
    parser.add_argument("--root", type=pathlib.Path, default=HERE.parent.parent)
    parser.add_argument("--notes", type=pathlib.Path)
    options = parser.parse_args()
    notes = refresh(options.root, json.loads(options.facts.read_text(encoding="utf-8")))
    if options.notes:
        options.notes.write_text(json.dumps(notes, indent=1) + "\n", encoding="utf-8")
    for title, lines in (("Changed", notes["changes"] + notes["versions"]), ("Left for a person", notes["by_hand"])):
        print("\n".join([f"{title}:", *(f"- {line}" for line in lines or ["nothing"])]))


if __name__ == "__main__":
    main()
