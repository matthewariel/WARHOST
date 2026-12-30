#!/usr/bin/env python3
"""The weekly look at the outside world (.github/workflows/outside.yml), without the outside world.

It runs the scripts of scripts/outside/ in the order of the workflow. git is real, and so is WARHOST's own code that asks
Steam. Steam, docker and GitHub are stand-ins (tests/outside/, tests/pipeline/fake_gh.py).
"""
import contextlib
import datetime
import http.client
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts/pipeline"), str(ROOT / "scripts/outside")]
os.environ["PIPELINE_WAITS"] = "0 0"
import ask  # noqa: E402
import issues  # noqa: E402
import judge  # noqa: E402
import lists  # noqa: E402
import pull_request  # noqa: E402
import refresh_lists  # noqa: E402
import released  # noqa: E402
import tell  # noqa: E402
import trial  # noqa: E402

READ = lists.read


def in_step(root):
    """The lists as they are, and checked for the newest WARNO that one of their mods is made for. An author can be faster than we are."""
    found = READ(root)
    return found._replace(game=max([found.game, *(mod.built_for for mod in found.mods.values())], key=int))


lists.read = in_step
LISTS = lists.read(ROOT)
PACKS = [mod for mod in LISTS.mods.values() if mod.setups]
# A pack that writes size and rule into its names, and has enough of them.
PACK = max((mod for mod in PACKS if all(refresh_lists.SIZE.search(name) and refresh_lists.RULE.search(name) for name in mod.setups)), key=lambda mod: len(mod.setups))
PLAIN = next(mod for mod in LISTS.mods.values() if not mod.setups)
TESTS = ["page-chromium", "page-firefox", "page-webkit", "walker", "soak", "install"]
MONDAY = datetime.datetime(2026, 12, 28, 8, tzinfo=datetime.timezone.utc)
RELEASES = "repos/SteamRE/DepotDownloader/releases/"
DOWNLOADER = re.search(r"DEPOTDOWNLOADER_VERSION=(\S+)", (ROOT / "Dockerfile").read_text())[1]


def moved(name):
    """The same map after its author gave the ground another name: _3x3_WFulda_4v4_DEST is _3x3_WFuldaB_4v4_DEST."""
    ground = refresh_lists.stem(name)
    return ground + "B" + name[len(ground):]


def quietly(function, *args):
    """(what it gave back, what it printed)"""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        return function(*args), said.getvalue()


class World(unittest.TestCase):
    """GitHub, Steam and the rest, all in the state that WARHOST's lists describe, and a clone of dev."""

    GIT = False   # whether dev is a clone, or only its files
    REAL = False  # whether the question to Steam goes through the stand-in for docker and WARHOST's own code

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-outside-")
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.programs, self.file, self.week = self.folder / "bin", self.folder / "world.json", 0
        self.programs.mkdir()
        for name in ("wget", "DepotDownloader"):
            shutil.copy(ROOT / "tests/outside/fake_steam.py", self.programs / name)
        shutil.copy(ROOT / "tests/outside/fake_docker.py", self.programs / "docker")
        shutil.copy(ROOT / "tests/pipeline/fake_gh.py", self.programs / "gh")
        (self.programs / "server").write_text(str(ROOT))
        self.steam = {"away": 0, "silent": False, "mods": {mod.id: {
            "updated": 1790000000, "title": mod.title, "version": mod.version, "built_for": mod.built_for,
            "files": [f"Scenarios/{name}{end}.dat" for name in mod.setups for end in ("_Assets", "_Details")]} for mod in LISTS.mods.values()}}
        self.news = [("v" + LISTS.game + ": Patch Notes", "", 1797000000), ("Black Birds - Preview", "", 1798000000)]
        self.npm = {}
        out = {"published_at": "2020-01-01T00:00:00Z", "tag_name": f"DepotDownloader_{DOWNLOADER}", "assets": []}
        self.world = {"answers": {RELEASES + "latest": out, RELEASES + f"tags/DepotDownloader_{DOWNLOADER}": out}, "issues": [], "pulls": [], "releases": {}, "log": [], "github_fails": "", "token_of": ""}
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            for name, version in re.findall(r"uses: ([\w-]+/[\w-]+)\S*@\w+  # (v\S+)", path.read_text()):
                self.world["answers"].update({f"repos/{name}/releases/latest": {"published_at": "2020-01-01T00:00:00Z", "tag_name": version},
                                              f"repos/{name}/releases/tags/{version}": {"published_at": "2020-01-01T00:00:00Z", "tag_name": version}})
        self.write()
        self.origin, self.dev = self.folder / "origin.git", self.folder / "dev"
        for name in [*pull_request.FILES, *(path.relative_to(ROOT) for path in [ROOT / "Dockerfile", ROOT / "tests/ui/package.json", *(ROOT / ".github/workflows").glob("*.yml")])]:
            (self.dev / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.dev / name)
        environment = {"PATH": f"{self.programs}:{os.environ['PATH']}", "FAKE_WORLD": str(self.file), "GH_REPO": "somebody/warhost", "GIT_CONFIG_GLOBAL": os.devnull,
                       "IMAGE": "ghcr.io/somebody/warhost@sha256:1", "GITHUB_OUTPUT": "", "GITHUB_STEP_SUMMARY": ""}
        for patch in (mock.patch.dict(os.environ, environment), mock.patch.object(ask, "fetch", self.fetch), mock.patch.object(ask, "WAITS", [0, 0])):
            patch.start()
            self.addCleanup(patch.stop)
        if not self.REAL:
            for patch in (mock.patch.object(ask, "inside", self.inside), mock.patch.object(ask, "on_github", lambda path: self.world["answers"][path])):
                patch.start()
                self.addCleanup(patch.stop)
        for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
            del os.environ[name]
        for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            # Set in the shell of whoever runs this, they would beat the name that is checked here.
            os.environ.pop(name, None)
        if self.GIT:
            self.git("init", "-q", "-b", "dev", cwd=self.dev)
            self.commit("dev", "2026-10-01T12:00:00Z")
            subprocess.run(["git", "clone", "-q", "--bare", self.dev, self.origin], check=True)
            self.git("remote", "add", "origin", self.origin)

    def git(self, *args, cwd=None, **more):
        return subprocess.run(["git", *args], cwd=cwd or self.dev, check=True, capture_output=True, text=True, env={**os.environ, **more}).stdout.strip()

    def commit(self, text, when):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-q", "-m", text, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)

    def write(self):
        (self.programs / "steam.json").write_text(json.dumps(self.steam))
        self.file.write_text(json.dumps(self.world))

    def inside(self, image, mods, packs):
        """What the image answers, without starting thirty programs. Asking.test_the_short_cut compares it with the real thing."""
        steam = self.steam
        answer = {"mods": {}, "maps": {}, "problem": ""}
        if mods and (steam["away"] or steam["silent"]):
            answer["problem"] = "Steam did not say when the mods were updated."
        silent = False
        for mod in [] if answer["problem"] else mods:
            about = steam["mods"][mod]
            found = answer["mods"][mod] = {"shown": not about.get("hidden"), "title": "", "version": "", "built_for": "", "problem": "", "asked": not about.get("hidden") and not silent, "away": False}
            if about.get("hidden"):
                found["problem"] = "Steam does not show this mod."
                continue
            found["title"] = " ".join(about["title"].split())[:80]
            if silent:
                found.update(away=True, problem="This mod was updated, but its new Version could not be read yet. WARHOST tries again at the next check.")
            elif about.get("silent"):
                silent = True
                found.update(away=True, problem="DepotDownloader exited with status 1.", log=["Could not connect to Steam after 10 tries", "Error: InitializeSteam failed"])
            elif about.get("refused"):
                found.update(problem="DepotDownloader exited with status 1.", log=[f"Encountered 401 for depot manifest {mod}. Aborting."])
            else:
                found.update(version=about["version"], built_for=about["built_for"])
        for mod in packs:
            about = steam["mods"][mod]
            if steam["away"]:
                answer["maps"][mod] = {"problem": "Steam gave no list of files.", "log": ["Could not connect to Steam after 10 tries", "Error: InitializeSteam failed"]}
            elif about.get("hidden"):
                answer["maps"][mod] = {"problem": "Steam gave no list of files.", "log": [f"Unable to locate manifest ID for published file {mod}"]}
            else:
                answer["maps"][mod] = {"setups": sorted(file[10:-12] for file in about["files"] if file.endswith("_Details.dat"))}
        steam["away"] = max(0, steam["away"] - 1)
        self.write()
        return answer

    def fetch(self, url):
        if url == ask.NEWS:
            if self.news is None:
                raise OSError("connection refused")
            return {"appnews": {"newsitems": [{"title": title, "contents": text, "date": date, "url": "https://example.org/post/1"} for title, text, date in self.news]}}
        name = url.removeprefix(ask.NPM)
        ours = json.loads((ROOT / "tests/ui/package.json").read_text())["dependencies"][name]
        newest, since = self.npm.get(name, (ours, "2020-01-01"))
        return {"time": {ours: since + "T00:00:00Z"}, "dist-tags": {"latest": newest}}

    # The jobs of the workflow

    def asked(self, day=None):
        """The facts of one run."""
        self.write()
        path = self.folder / "facts.json"
        with mock.patch.object(sys, "argv", ["ask.py", str(path), str(self.dev)]):
            quietly(ask.from_arguments)
        self.steam = json.loads((self.programs / "steam.json").read_text())
        self.world = json.loads(self.file.read_text())
        facts = json.loads(path.read_text())
        if day:
            path.write_text(json.dumps({**facts, "day": day}))
        return json.loads(path.read_text())

    def look(self, facts="ask", pull="", hours=168, version="1.30", **results):
        """One weekly run up to the issues. `results` are exit codes of the long tests, or (exit code, failed checks). All pass if nothing is said."""
        now = MONDAY + datetime.timedelta(hours=hours * self.week)
        self.week += 1
        found, before = self.folder / f"found-{self.week}", self.folder / f"found-{self.week - 1}"
        (found / "outside-facts").mkdir(parents=True)
        facts = self.asked(now.strftime("%Y-%m-%d")) if facts == "ask" else facts
        if facts:
            (found / "outside-facts/facts.json").write_text(json.dumps(facts))
        for subject in TESTS:
            result = results.get(subject.replace("-", "_"), 0)
            if result is not None:
                status, failed = result if isinstance(result, tuple) else (result, [])
                (found / f"{subject}.json").write_text(json.dumps({"subject": subject, "exit": status, "failed": failed, "said": "FAIL  it", "tail": "the end", "tries": 1}))
        self.write()
        desk = issues.Desk("somebody", now.strftime("%Y-%m-%d"), "https://example.org/run")
        said = quietly(tell.tell, found, before, self.dev, TESTS, pull, version, desk, now)[1]
        self.world = json.loads(self.file.read_text())
        return said

    def open(self):
        return [issue for issue in self.world["issues"] if issue["open"]]

    def only(self, words):
        """The one issue that is open."""
        issue, = self.open()
        self.assertIn(words, issue["title"])
        return issue

    # What Steam has

    def rename(self, old, new):
        self.steam["mods"][PACK.id]["files"] = [name.replace(f"/{old}_", f"/{new}_") for name in self.steam["mods"][PACK.id]["files"]]

    def add(self, name, mod=PACK):
        self.steam["mods"][mod.id]["files"].append(f"Scenarios/{name}_Details.dat")

    def remove(self, name):
        self.steam["mods"][PACK.id]["files"] = [file for file in self.steam["mods"][PACK.id]["files"] if not file.startswith(f"Scenarios/{name}_")]


class Asking(World):
    REAL = True

    def test_the_short_cut_of_the_other_tests_answers_like_the_image(self):
        ids, hidden, refused, odd = list(LISTS.mods), *list(LISTS.mods)[:3]  # and Steam goes away in the middle
        self.steam["mods"][hidden]["hidden"] = self.steam["mods"][refused]["refused"] = True
        self.steam["mods"][odd]["built_for"] = ""
        self.steam["mods"][ids[5]]["silent"] = True
        for state in ({}, {"away": 1}, {"silent": True}):
            self.steam.update(state)
            self.write()
            real = ask.inside("image", ids, ids)
            self.assertEqual(real, self.inside("image", ids, ids), state)

    def test_every_mod_says_its_version_its_warno_and_its_maps(self):
        found = self.asked()["steam"]
        self.assertEqual({mod: (about["version"], about["built_for"], about["title"]) for mod, about in found["mods"].items()},
                         {mod.id: (mod.version, mod.built_for, mod.title) for mod in LISTS.mods.values()})
        self.assertEqual({mod: about["setups"] for mod, about in found["maps"].items()}, {mod.id: sorted(mod.setups) for mod in LISTS.mods.values()})

    def test_no_game_server_can_start_or_be_reached(self):
        self.asked()
        commands = [json.loads(line) for line in (self.programs / "docker.log").read_text().splitlines()]
        self.assertEqual([command[0] for command in commands], ["network", "run", "network"])
        run = commands[1]
        # Eugen's program and the only file that knows his address are empty in there, and nothing can change that.
        for part in ("/dev/null:/server/warno-server:ro", "/dev/null:/server/entrypoint2.sh:ro", "--read-only"):
            self.assertIn(part, run)
        self.assertEqual([run[run.index(name) + 1] for name in ("--user", "--cap-drop", "--security-opt", "--entrypoint")], ["warhost-web", "ALL", "no-new-privileges", "timeout"])
        self.assertEqual(run[run.index("--network") + 1], commands[0][-1])
        self.assertFalse({"-p", "--publish", "--privileged", "host"} & set(run))
        self.assertNotIn("EUGEN", " ".join(run))

    def test_a_short_silence_of_steam_is_waited_out(self):
        self.steam["away"] = 2
        found = self.asked()["steam"]
        self.assertEqual((found["problem"], len(found["mods"]), len(found["maps"])), ("", len(LISTS.mods), len(LISTS.mods)))

    def test_only_what_is_missing_is_asked_for_again(self):
        self.steam["mods"][PACK.id]["refused"] = True
        self.asked()
        runs = [json.loads(line) for line in (self.programs / "docker.log").read_text().splitlines() if line.startswith('["run"')]
        self.assertEqual([len(run[run.index("--mods") + 1:run.index("--packs")]) for run in runs], [len(LISTS.mods), 1, 1])
        self.assertEqual([len(run[run.index("--packs") + 1:]) for run in runs], [len(LISTS.mods), 0, 0])

    def test_one_mod_that_hangs_does_not_hide_the_others(self):
        self.steam["mods"][list(LISTS.mods)[0]]["silent"] = True
        found = self.asked()["steam"]["mods"]
        self.assertEqual([mod for mod in found if not ask.complete(found[mod])], [list(LISTS.mods)[0]])

    def test_an_image_from_before_this_code_is_not_asked(self):
        os.environ["IMAGE"] = ""
        self.assertIn("before WARHOST 1.30", self.asked()["steam"]["problem"])
        self.assertFalse((self.programs / "docker.log").exists())

    def test_the_newest_version_of_warno_is_found_among_the_posts(self):
        post = lambda title, date=1, text="": {"title": title, "contents": text, "date": date, "url": "https://example.org/a"}
        newest = lambda *posts: ask.newest_game({"appnews": {"newsitems": list(posts)}})["version"]
        self.assertEqual(newest(post("Summer Break"), post("v217301: Patch Notes"), post("v212400: Hot fix 2", 9)), "217301")
        self.assertEqual(newest(post("Something Big", text="Update 220001 - Balance")), "220001")
        self.assertEqual(newest(post("WARNO - Patch Notes v220002"), post("v217301: Patch Notes")), "220002")
        # A hot fix may keep the number. The first post has the news.
        twice = ask.newest_game({"appnews": {"newsitems": [post("v197351: Hot fix", 900000), post("v197351: Patch notes", 100000)]}})
        self.assertEqual((twice["title"], twice["date"]), ("v197351: Patch notes", "1970-01-02"))
        self.news = [("Summer Break in 2027", "We are back on 100000 fronts", 1)]
        self.assertIn("no post", self.asked()["game"]["problem"])

    def test_an_answer_that_breaks_off_does_not_cost_the_others(self):
        with mock.patch.object(ask, "fetch", side_effect=http.client.IncompleteRead(b"")), mock.patch.object(ask, "inside", side_effect=ask.Problem("docker network create failed")):
            found = self.asked()
        self.assertIn("IncompleteRead", found["game"]["problem"])
        self.assertIn("docker network", found["steam"]["problem"])
        self.assertIn("newest", found["tools"][0])

    def test_a_question_of_warhost_that_does_not_work_any_more_is_told_at_once(self):
        broken = self.folder / "server"
        shutil.copytree(ROOT / "warhost", broken / "warhost", ignore=shutil.ignore_patterns("__pycache__"))
        steam = broken / "warhost/steam.py"
        steam.write_text(steam.read_text().replace("def updated(self, mods, waits=False):", "def updated(self, mods, waits=False):\n        raise KeyError('response')"))
        (self.programs / "server").write_text(str(broken))
        self.look()
        self.assertIn("KeyError", self.only("cannot read the version")["body"])


class Issues(World):
    def test_nothing_is_written_when_all_is_well(self):
        for _ in range(3):
            self.assertIn("No issue had to be", self.look())
        self.assertEqual((self.world["issues"], self.world["log"]), ([], []))

    def test_steam_away_is_told_after_two_runs_in_a_row(self):
        self.steam["away"] = 99
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.look()
        issue = self.only("gets no answer")
        self.assertIn("The versions of the Workshop mods", issue["body"])
        self.look()
        self.assertEqual((issue["edits"], len(self.world["issues"])), (0, 1))
        self.steam["away"] = 0
        self.look()
        self.assertEqual(self.open(), [])

    def test_downloads_that_are_away_are_told_after_two_runs_as_well(self):
        for mod in self.steam["mods"].values():
            mod["refused"] = True
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.look()
        self.assertIn("Encountered 401", self.only("gets no answer")["body"])

    def test_steam_away_every_other_week_is_nothing(self):
        for away in (99, 0, 99, 0, 99):
            self.steam["away"] = away
            self.look()
        self.assertEqual(self.world["issues"], [])

    def test_two_tries_by_hand_within_an_hour_count_as_one(self):
        self.steam["away"] = 99
        for _ in range(3):
            self.look(hours=0.4)
        self.assertEqual(self.world["issues"], [])

    def test_a_silence_changes_nothing_about_other_issues(self):
        self.steam["mods"][PLAIN.id]["hidden"] = True
        self.look()
        self.steam["away"] = 99
        self.look()
        self.only(PLAIN.name)
        self.look(facts=None)  # the job that asks did not even finish
        self.assertIn(PLAIN.name, self.open()[0]["title"])

    def test_a_mod_that_is_gone_from_steam_and_comes_back(self):
        self.steam["mods"][PLAIN.id]["hidden"] = True
        self.look()
        issue = self.only(f"{PLAIN.name} is gone from the Steam Workshop")
        self.assertEqual((issue["assignee"], issue["label"]), ("somebody", "outside-world"))
        self.look()
        self.assertEqual((self.only("gone")["edits"], self.only("gone")["comments"]), (0, []))
        self.steam["mods"][PLAIN.id]["hidden"] = False
        self.look()
        self.assertEqual(self.open(), [])
        self.assertIn("This is over", self.world["issues"][0]["comments"][0])
        self.steam["mods"][PLAIN.id]["hidden"] = True
        self.look()
        self.only("gone")

    def test_a_mod_whose_version_cannot_be_read_is_urgent(self):
        self.steam["mods"][PACK.id]["refused"] = True
        self.look()
        body = self.only("cannot read the version of every Workshop mod")["body"]
        self.assertIn("**High.** It concerns every server with one of these mods", body)
        self.assertIn("Encountered 401", body)
        self.assertEqual(body.count("filedetails/?id="), 1)

    def test_a_mod_that_does_not_say_its_warno_is_told(self):
        self.steam["mods"][PACK.id]["built_for"] = ""
        self.look()
        self.assertIn("not which WARNO it is made for", self.only("cannot read")["body"])

    def test_steam_that_goes_away_in_the_middle_is_no_fault_of_a_mod(self):
        for mod in list(LISTS.mods)[4:]:
            self.steam["mods"][mod]["silent"] = True
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.look()
        self.assertIn("Steam went silent before", self.only("gets no answer")["body"])

    def test_packs_whose_files_look_different_are_not_told_as_empty(self):
        for mod in self.steam["mods"].values():
            mod["files"] = [name.replace("_Details", "_Info") for name in mod["files"]]
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.look()
        self.assertIn("Not one pack seems to have a map", self.only("gets no answer")["body"])

    def test_steam_that_answers_in_another_way_is_told_in_the_second_week(self):
        self.steam["silent"] = True  # the question about the mods fails, and the files are there
        self.look()
        self.assertEqual(self.open(), [])
        self.look()
        self.assertIn("answers in another way", self.only("gets no answer")["body"])

    def test_maps_that_are_new_gone_or_renamed(self):
        first, second = PACK.setups[0], PACK.setups[-1]
        self.remove(first)
        self.rename(second, moved(second))
        self.add("_9x9_Moon_2v2_CONQ")
        self.look(pull="https://example.org/pull/1")
        issue = self.only("changed its maps or its name")
        for line in (f"- `{first}` is gone.", f"- `{second}` is called `{moved(second)}` now.", "- `_9x9_Moon_2v2_CONQ` is new.", "gets a server that cannot open it", "(https://example.org/pull/1)"):
            self.assertIn(line, issue["body"])
        self.look(pull="https://example.org/pull/1")
        self.assertEqual(self.only("maps")["edits"], 0)
        self.add("_9x9_Moon_3v3_CONQ")
        self.look(pull="https://example.org/pull/1")
        issue = self.only("maps")
        self.assertEqual((issue["edits"], len(issue["comments"])), (1, 1))
        self.assertIn("_9x9_Moon_3v3_CONQ", issue["comments"][0])
        self.assertNotIn("_9x9_Moon_2v2_CONQ", issue["comments"][0])  # that one is no news

    def test_a_pack_with_a_new_name_is_told(self):
        self.steam["mods"][PACK.id]["title"] = "Other Name 2.0"
        self.look()
        issue = self.only("its name")
        self.assertIn("has a new name, `Other Name 2.0`", issue["body"])
        self.assertIn("Nothing breaks", issue["body"])
        self.assertNotIn("on `dev` already", issue["body"])

    def test_the_issue_says_when_dev_has_the_new_lists_already(self):
        self.add("_9x9_Moon_2v2_CONQ")
        quietly(refresh_lists.refresh, self.dev, self.asked())
        self.look()
        self.assertIn("The change is on `dev` already. Now publish", self.only("maps")["body"])

    def test_an_open_issue_follows_the_pull_request_without_another_mail(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.look()
        self.assertIn("could not be changed by themselves", self.only("maps")["body"])
        self.look(pull="https://example.org/pull/1")
        self.assertIn("(https://example.org/pull/1)", self.only("maps")["body"])
        quietly(refresh_lists.refresh, self.dev, self.asked())
        for _ in range(2):
            self.look()
        self.assertIn("on `dev` already", self.only("maps")["body"])
        self.assertEqual((self.only("maps")["edits"], self.only("maps")["comments"]), (2, []))

    def test_story_missions_do_not_count(self):
        self.add("SM_FO_9x9_Moon_01")
        self.look()
        self.assertEqual(self.world["issues"], [])

    def test_a_new_warno_names_the_mods_that_are_behind(self):
        new = str(10 ** len(LISTS.game))  # one digit more, so nobody may compare them as text
        self.news.append((f"v{new}: Patch Notes", "", 1799000000))
        self.steam["mods"][PLAIN.id]["built_for"] = new
        self.look()
        body = self.only("WARNO has a new version")["body"]
        self.assertIn(f"WARNO is at **v{new}** since 2027-01-03", body)
        self.assertIn(f"[{PACK.name}]", body)
        self.assertNotIn(f"[{PLAIN.name}]", body)
        self.look()
        self.assertEqual(self.only("WARNO")["edits"], 0)
        with mock.patch.object(judge, "known", lambda: [{"subject": "game", "what": new, "why": "a hot fix"}]):
            self.look()
        self.assertEqual(self.open(), [])

    def test_a_mod_that_is_known_to_be_hidden_is_no_news(self):
        self.steam["mods"][PLAIN.id]["hidden"] = True
        with mock.patch.object(judge, "known", lambda: [{"subject": f"mod-{PLAIN.id}", "what": "*", "why": "its author said it comes back"}]):
            self.look()
        self.assertEqual(self.world["issues"], [])

    def test_a_mod_can_be_the_first_to_show_a_new_warno(self):
        self.steam["mods"][PACK.id]["built_for"] = str(int(LISTS.game) + 7)
        self.look()
        self.assertIn("only seen in the mods", self.only("WARNO has a new version")["body"])

    def test_a_new_depotdownloader_is_told_and_another_tool_only_when_ours_is_old(self):
        self.npm["playwright"] = ("99.0.0", "2026-12-01")
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.npm["playwright"] = ("99.0.0", "2026-08-01")
        self.world["answers"][RELEASES + "latest"] = {"tag_name": "DepotDownloader_99.1.0", "published_at": "2026-12-20T00:00:00Z",
                                                      "assets": [{"name": "DepotDownloader-linux-x64.zip", "digest": "sha256:" + "c" * 64}]}
        self.look()
        body = self.only("old version of a tool")["body"]
        for text in ("**DepotDownloader**", "`99.1.0` is out", "c" * 64, "**playwright**", "Dependabot"):
            self.assertIn(text, body)

    def test_one_tool_nobody_answers_for_does_not_hide_the_others(self):
        del self.world["answers"]["repos/actions/checkout/releases/latest"]
        self.look()
        self.assertEqual(self.world["issues"], [])
        self.world["answers"][RELEASES + "latest"] = {"tag_name": "DepotDownloader_99.1.0", "published_at": "2026-12-20T00:00:00Z", "assets": []}
        self.look()
        self.assertIn("old version of a tool", " ".join(issue["title"] for issue in self.open()))

    def test_a_repair_of_an_older_line_is_no_newer_tool(self):
        self.world["answers"]["repos/actions/checkout/releases/latest"]["tag_name"] = "v2.99.0"
        self.look()
        self.assertEqual(self.world["issues"], [])

    def test_a_tool_that_is_new_on_dev_already_needs_nobody(self):
        self.world["answers"][RELEASES + "latest"] = out = {"tag_name": "DepotDownloader_99.1.0", "published_at": "2026-12-20T00:00:00Z", "assets": []}
        self.world["answers"][RELEASES + "tags/DepotDownloader_99.1.0"] = out
        (self.dev / "Dockerfile").write_text((ROOT / "Dockerfile").read_text().replace(f"VERSION={DOWNLOADER}", "VERSION=99.1.0"))
        self.look()
        self.assertEqual(self.world["issues"], [])

    def test_a_fault_in_a_new_browser(self):
        self.look(page_firefox=(1, ["the plate fits on a phone"]))
        issue = self.only("fault in the newest Firefox")
        self.assertIn("`the plate fits on a phone`", issue["body"])
        self.assertIn("PAGE_BROWSER=firefox PAGE_NEWEST=1 sh scripts/check_page.sh flows,controls,walker", issue["body"])
        self.look(page_firefox=(1, ["the plate fits on a phone"]))
        self.assertEqual(issue["edits"], self.only("Firefox")["edits"])
        self.look()
        self.assertEqual(self.open(), [])

    def test_a_long_test_that_cannot_work_is_no_fault_of_warhost(self):
        for result in (2, None):  # no browser could be installed, and the job ran out of time
            self.look(soak=result)
        self.assertIn("The long test of the image", self.only("gets no answer")["body"])

    def test_a_good_walk_does_not_prove_that_a_fault_is_gone(self):
        self.look(walker=(1, ["the page froze"]))
        self.look()
        self.assertIn("Close it when it is repaired", self.only("walk through")["body"])

    def test_an_issue_closed_by_hand_stays_closed_until_something_new_happens(self):
        fault = (1, ["the plate fits on a phone"])
        self.look(page_webkit=fault)
        self.world["issues"][0]["open"] = False
        self.look(page_webkit=fault)
        self.assertEqual(self.open(), [])
        self.look(page_webkit=(1, ["the plate fits on a phone", "the wall scrolls"]))
        self.only("Safari")
        self.world["issues"][-1]["open"] = False
        self.look(page_webkit=fault, version="1.31")  # the next release still has it
        self.only("Safari")

    def test_an_issue_closed_by_hand_comes_back_when_it_was_over_in_between(self):
        for hidden, still_open in ((True, 1), (True, 0), (False, 0), (True, 1)):
            self.steam["mods"][PLAIN.id]["hidden"] = hidden
            self.look()
            self.assertEqual(len(self.open()), still_open)
            for issue in self.open():
                issue["open"] = False

    def test_a_mod_that_left_the_lists_takes_its_issue_with_it(self):
        self.world["issues"].append({"title": "The mod Old is gone", "body": "text\n" + issues.mark("mod-1", ["1 hidden"]) + "\n", "label": issues.LABEL, "assignee": "", "open": True, "edits": 0, "comments": []})
        self.look()
        self.assertEqual(self.open(), [])

    def test_words_from_steam_cannot_do_anything_in_an_issue(self):
        self.steam["mods"][PACK.id]["title"] = "`@somebody` --> <img src=x> [a](b)"
        self.look()
        body = self.only("name")["body"]
        self.assertIn("`'@somebody' --> <img src=x> [a](b)`", body)
        self.assertEqual(body.count("-->"), 2)  # that title, as code, and the end of our own line
        self.look()
        self.assertEqual(self.only("name")["edits"], 0)  # and our own line can still be read

    def test_every_issue_says_what_to_do_and_what_to_paste(self):
        self.steam["mods"][PLAIN.id]["hidden"] = True
        self.steam["mods"][PACK.id].update(refused=True, title="Other")
        self.news.append((f"v{int(LISTS.game) + 1}: Patch Notes", "", 1799000000))
        self.world["answers"][RELEASES + "latest"] = {"tag_name": "DepotDownloader_99.1.0", "published_at": "2026-12-20T00:00:00Z", "assets": []}
        self.look(**{subject.replace("-", "_"): (1, ["x"]) for subject in TESTS})
        self.assertEqual(len(self.open()), 11)
        for issue in self.open():
            for part in ("### What players and hosts notice\n\n", "### How urgent is it\n\n", "### What to do\n\n1. ", "paste this:\n\n```text\n", "https://example.org/run"):
                self.assertIn(part, issue["body"], issue["title"])
            sentence = re.search(r"```text\n(.*)\n```\n\n---", issue["body"])[1]
            self.assertRegex(sentence, "WARHOST|WARNO")
            for script in re.findall(r"(?:scripts|tests|webui|warhost)/[\w/.-]+\.(?:py|sh|mjs|json)", sentence):
                self.assertTrue((ROOT / script).exists(), script)


class Lists(World):
    GIT = True

    def refresh(self):
        facts = self.asked("2026-12-28")
        return quietly(refresh_lists.refresh, self.dev, facts)[0], lists.read(self.dev)

    def changed(self):
        return self.git("status", "--porcelain").splitlines()

    def test_nothing_changes_when_steam_says_the_same(self):
        notes, _ = self.refresh()
        self.assertEqual((notes, self.changed()), ({"changes": [], "versions": [], "by_hand": []}, []))

    def test_versions_and_builds_reach_every_list(self):
        self.steam["mods"][PACK.id].update(version="7001", built_for="999999")
        self.steam["mods"][PLAIN.id].update(version="7002")
        notes, now = self.refresh()
        self.assertEqual((now.mods[PACK.id].version, now.mods[PACK.id].built_for, now.mods[PLAIN.id].version), ("7001", "999999", "7002"))
        self.assertEqual((len(notes["versions"]), len(notes["changes"])), (2, 1))
        self.assertEqual({mod: about for mod, about in now.mods.items() if mod not in (PACK.id, PLAIN.id)}, {mod: about for mod, about in LISTS.mods.items() if mod not in (PACK.id, PLAIN.id)})
        self.assertEqual(READ(self.dev).game, READ(ROOT).game)  # only somebody who has looked at the maps of the game may change that

    def test_maps_that_are_new_gone_or_renamed(self):
        first, last = PACK.setups[0], PACK.setups[-1]
        self.remove(first)
        self.rename(last, moved(last))
        self.add("_9x9_MoonBase_2v2_DEST")
        self.add("_9x9_Moon")
        self.add("_9x9_Moon|<b>_2v2_CONQ")
        notes, now = self.refresh()
        data = json.loads((self.dev / "webui/scenarios.json").read_text())
        entries = {entry["id"]: entry for group in data["groups"] for entry in group["scenarios"]}
        self.assertEqual(set(now.mods[PACK.id].setups), set(PACK.setups) - {first, last} | {moved(last), "_9x9_MoonBase_2v2_DEST"})
        self.assertEqual({key: entries["_9x9_MoonBase_2v2_DEST"][key] for key in ("name", "players", "team", "rule")}, {"name": "Moon Base", "players": 4, "team": 2, "rule": 1})
        ours = {entry["id"]: entry for group in json.loads((ROOT / "webui/scenarios.json").read_text())["groups"] for entry in group["scenarios"]}
        self.assertEqual(entries[moved(last)], {**ours[last], "id": moved(last)})
        self.assertEqual(len(notes["by_hand"]), 2)  # the one that does not say its size, and the odd one
        self.assertIn(f"({len(PACK.setups)} scenario IDs)", (self.dev / "README.md").read_text())

    def test_a_new_row_looks_like_the_others_in_its_table(self):
        sizes = {pack["modList"].split("/")[0]: [entry["size"] for entry in pack["scenarios"]] for pack in json.loads((ROOT / "webui/scenarios.json").read_text())["groups"]}
        for mod in PACKS:
            self.add("_9x9_Moon_3v3_DEST", mod)
        self.refresh()
        for pack in json.loads((self.dev / "webui/scenarios.json").read_text())["groups"]:
            for entry in pack["scenarios"]:
                if entry["id"] == "_9x9_Moon_3v3_DEST":
                    in_words = any("Conquest" in size for size in sizes[pack["modList"].split("/")[0]])
                    self.assertEqual((entry["size"], entry["name"]), ("3v3 Destruction" if in_words else "3v3", "Moon"), pack["name"])

    def test_a_pack_that_changed_completely_is_left_for_a_person(self):
        self.steam["mods"][PACK.id]["files"] = ["Scenarios/_9x9_Moon_2v2_CONQ_Details.dat"]
        notes, _ = self.refresh()
        self.assertIn("needs a person", notes["by_hand"][0])
        self.assertEqual(self.changed(), [])

    def test_a_hidden_mod_is_left_for_a_person(self):
        self.steam["mods"][PACK.id]["hidden"] = True
        notes, _ = self.refresh()
        self.assertEqual((len(notes["by_hand"]), self.changed()), (1, []))

    def test_silence_of_steam_changes_nothing(self):
        self.steam["away"] = 99
        self.refresh()
        self.assertEqual(self.changed(), [])

    def test_names_for_the_page(self):
        for name, ground, words in (("_5x3_HelbeStream_3v3_DEST", "_5x3_HelbeStream", "Helbe Stream"), ("RDPort_BackToInchon_3v3_CONQ", "RDPort_BackToInchon", "Back To Inchon"),
                                    ("_2x2_Oslo_ConquestNS", "_2x2_Oslo", "Oslo"), ("_3x3_New_Port_10v10_CONQ_DUEL", "_3x3_New_Port", "New Port")):
            self.assertEqual((refresh_lists.stem(name), refresh_lists.spoken(ground)), (ground, words))


class PullRequests(World):
    GIT = True

    def pull(self, checked=True, when="2026-10-01T12:00:00Z"):
        """The job `lists` of one run, from a fresh clone of dev. (the address, what it said)"""
        shutil.rmtree(self.dev)
        subprocess.run(["git", "clone", "-q", "--branch", "dev", self.origin, self.dev], check=True)
        notes = quietly(refresh_lists.refresh, self.dev, self.asked("2026-12-28"))[0]
        found = quietly(pull_request.publish, self.dev, notes, checked)
        self.world = json.loads(self.file.read_text())
        return found

    def branch(self):
        return self.git("ls-remote", str(self.origin), "refs/heads/" + pull_request.BRANCH).split()[:1]

    def test_new_maps_give_one_pull_request_with_its_tests(self):
        self.assertEqual(self.pull()[0], "")
        self.assertEqual((self.world["pulls"], self.branch()), ([], []))
        self.add("_9x9_Moon_2v2_CONQ")
        self.assertEqual(self.pull()[0], "https://example.org/pull/1")
        request, = self.world["pulls"]
        self.assertEqual((request["base"], request["assignee"], request["draft"]), ("dev", "somebody", False))
        self.assertIn("`_9x9_Moon_2v2_CONQ` is new", request["body"])
        self.assertIn("shows a sketch", request["body"])
        self.assertEqual(self.world["log"], ["run lab.yml on lists-from-steam"])
        head = self.branch()
        self.assertEqual(self.git("show", "--format=%an", "--name-only", head[0]).split("\n")[0], "github-actions[bot]")
        self.assertEqual(self.pull()[0], "https://example.org/pull/1")  # the next week, nothing new
        self.assertEqual((self.branch(), len(self.world["log"])), (head, 1))
        self.add("_9x9_Moon_3v3_CONQ")
        self.pull()
        self.assertEqual((len(self.world["pulls"]), len(self.world["log"])), (1, 2))
        self.assertIn("_9x9_Moon_3v3_CONQ", self.world["pulls"][0]["body"])

    def test_version_numbers_alone_wait_for_a_month(self):
        self.steam["mods"][PACK.id]["version"] = "7001"
        with mock.patch.object(time, "time", lambda: datetime.datetime(2026, 10, 20).timestamp()):
            self.assertIn("That can wait", self.pull()[1])
        with mock.patch.object(time, "time", lambda: datetime.datetime(2026, 11, 20).timestamp()):
            self.assertEqual(self.pull()[0], "https://example.org/pull/1")
        self.assertEqual(self.world["log"], ["run lab.yml on lists-from-steam"])

    def test_a_closed_pull_request_does_not_come_back_with_the_same(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.pull()
        self.world["pulls"][0]["state"] = "CLOSED"
        self.assertEqual(self.pull()[0], "")
        self.git("checkout", "-q", "dev", "--force")
        with (self.dev / "README.md").open("a") as readme:
            readme.write("Another sentence.\n")
        self.commit("README", "2026-12-29T12:00:00Z")
        self.git("push", "-q", "origin", "dev")
        self.assertEqual(self.pull()[0], "")
        self.add("_9x9_Moon_3v3_CONQ")
        self.assertEqual(self.pull()[0], "https://example.org/pull/2")

    def test_work_of_somebody_else_on_the_branch_is_kept(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.pull()
        self.git("checkout", "-q", "-B", "work", "origin/" + pull_request.BRANCH)
        (self.dev / "drawing.txt").write_text("a map")
        self.commit("A drawing", "2026-12-29T12:00:00Z")
        self.git("push", "-q", "origin", "HEAD:refs/heads/" + pull_request.BRANCH)
        mine = self.branch()
        self.add("_9x9_Moon_3v3_CONQ")
        self.assertEqual(self.pull()[0], "https://example.org/pull/1")
        self.assertEqual(self.branch(), mine)

    def test_the_owner_did_it_himself(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.pull()
        self.git("push", "-q", "origin", f"origin/{pull_request.BRANCH}:refs/heads/dev")
        self.assertEqual(self.pull()[0], "")
        self.assertEqual(self.world["pulls"][0]["state"], "CLOSED")

    def test_github_that_does_not_allow_it_gives_a_page_that_does(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.world["github_fails"] = "pr create"
        for _ in range(2):
            self.assertEqual(self.pull()[0], "https://github.com/somebody/warhost/compare/dev...lists-from-steam?expand=1")
        self.assertEqual(len(self.world["log"]), 1)
        self.git("checkout", "-q", "--force", "origin/dev")
        self.look(pull="https://github.com/somebody/warhost/compare/dev...lists-from-steam?expand=1")
        self.assertIn("compare/dev...lists-from-steam", self.only("maps")["body"])

    def test_lists_that_break_a_check_are_not_ready_to_merge(self):
        self.add("_9x9_Moon_2v2_CONQ")
        self.pull(checked=False)
        self.assertTrue(self.world["pulls"][0]["draft"])
        self.assertIn("do not merge this as it is", self.world["pulls"][0]["body"])


class Trials(unittest.TestCase):
    def run_it(self, script, tries=2):
        with tempfile.TemporaryDirectory() as folder:
            file = pathlib.Path(folder, "test.sh")
            file.write_text(f"cd '{folder}'\necho x >> tries\n{script}\n")
            return quietly(trial.try_out, "page-firefox", ["sh", str(file)], tries)[0]

    def test_a_test_that_fails_by_chance_is_no_news(self):
        result = self.run_it('[ "$(wc -l < tries)" = 2 ] || { echo "FAIL  by chance"; exit 1; }')
        self.assertEqual((result["exit"], result["tries"], result["failed"]), (0, 2, []))
        self.assertIs(judge.trial("page-firefox", result, "1.30"), judge.FINE)

    def test_a_test_that_fails_twice_names_what_failed(self):
        result = self.run_it('echo "pass  one"; echo "FAIL  two"; echo "      1.2 to 1"; echo "FAIL  three (12 ms)"; echo; echo "2 of 3 checks failed"; exit 1')
        self.assertEqual((result["exit"], result["tries"], result["failed"]), (1, 2, ["two", "three (N ms)"]))

    def test_two_tries_that_fail_at_different_checks_accuse_nobody(self):
        result = self.run_it('echo "FAIL  number $(wc -l < tries | sed s/1/one/)"; [ "$(wc -l < tries)" = 1 ] && echo "FAIL  other"; exit 1')
        self.assertEqual((result["exit"], result["failed"]), (1, []))
        self.assertIsInstance(judge.trial("page-firefox", result, "1.30"), judge.Doubt)

    def test_the_names_of_the_lab_and_of_a_walk(self):
        self.assertEqual(trial.failed_checks("FAIL  soak-idle                           12.3s  the status file is 99 s old\nFAIL: 1 passed, 1 failed"), ["soak-idle"])
        self.assertEqual(trial.failed_checks("FAIL  walk 123, 60 steps\n      the page says nothing for 25 s\n      Seed 123"), ["the page says nothing for N s"])

    def test_the_issue_has_the_number_of_the_walk_that_failed_early(self):
        log = "pass  walk 1, 60 steps\nFAIL  walk 7123, 60 steps\n      the page froze\n      Seed 7123, after 60 steps\n" + "pass  walk 8, 60 steps\n" * 1000 + "\n1002 walks, 60120 steps, 1 failed\n"
        with mock.patch.object(trial, "once", lambda _: (1, log)):
            result = quietly(trial.try_out, "walker", [], 1)[0]
        text = "\n".join(judge.trial("walker", result, "1.30").happened)
        self.assertIn("Seed 7123", text)
        self.assertNotIn("walk 8", text)

    def test_a_test_without_a_browser_says_nothing_about_the_page(self):
        result = self.run_it("echo 'no browser' >&2; exit 2")
        self.assertIsInstance(judge.trial("page-firefox", result, "1.30"), judge.Doubt)


class Files(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github/workflows/outside.yml").read_text()

    def test_the_last_step_knows_every_long_test(self):
        browsers = re.search(r"browser: \[(.*)\]", self.text)[1].split(", ")
        started = [f"page-{name}" for name in browsers] + re.findall(r"trial\.py ([a-z]+) found", self.text)
        self.assertEqual(re.search(r"tell\.py found before dev (.*)", self.text)[1].split(), started)
        self.assertEqual(started, TESTS)
        self.assertEqual(set(browsers), set(judge.BROWSERS))
        # And it runs whatever became of the others.
        last = self.text.partition("\n  tell:\n")[2]
        jobs = set(re.findall(r"(?m)^  (\w+):$", self.text.partition("\njobs:\n")[2]))
        self.assertEqual(set(re.search(r"needs: \[(.*)\]", last)[1].split(", ")), jobs - {"tell"})
        self.assertIn("!cancelled()", re.search(r"\n    if: (.*)", last)[1])
        self.assertEqual(re.search(r"name: (\w+)\n          path: found/doubts.json", last)[1], "doubts")
        # One failure on a busy machine is no fault. Only a walk goes another way the second time.
        self.assertEqual(re.findall(r"trial\.py (\S+) found --tries 2 --", self.text), ['"page-$PAGE_BROWSER"', "soak", "install"])

    def test_the_last_run_counts_also_when_it_was_red(self):
        """A test that ran out of time makes the run red. Before, only a good run was read, so nobody would ever have heard of it."""
        step = re.search(r"- name: What the last run could not say\n        run: \|\n(.*?)\n      - ", self.text, re.S)[1]
        with tempfile.TemporaryDirectory() as name:
            folder = pathlib.Path(name)
            shutil.copy(ROOT / "tests/pipeline/fake_gh.py", folder / "gh")
            run = lambda number, conclusion, status="completed", **more: {"number": number, "status": status, "conclusion": conclusion, "artifacts": more}
            # Newest first: this one, one that never came to the last step, one with a soak test that ran out of time, and an older one.
            runs = [run(4, "", "in_progress"), run(3, "failure"), run(2, "cancelled", doubts={"soak": 2}), run(1, "success", doubts={})]
            (folder / "world.json").write_text(json.dumps({"github_fails": "", "runs": runs}))
            subprocess.run(["bash", "-e", "-c", step], cwd=folder, check=True, capture_output=True, env={**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "FAKE_WORLD": str(folder / "world.json")})
            self.assertEqual(json.loads((folder / "before/doubts.json").read_text()), {"soak": 2})

    def test_new_lists_and_new_tools_go_through_dev_and_the_test_lab(self):
        self.assertIn("\n  workflow_dispatch:\n", (ROOT / ".github/workflows/lab.yml").read_text())
        dependabot = (ROOT / ".github/dependabot.yml").read_text()
        self.assertEqual(dependabot.count("target-branch: dev\n"), dependabot.count("package-ecosystem:"))

    def test_no_job_that_runs_strange_code_may_write(self):
        jobs = dict(re.findall(r"(?ms)^  (\w+):\n(.*?)(?=^  \w+:\n|\Z)", self.text.partition("\njobs:\n")[2]))
        self.assertEqual(sorted(name for name, job in jobs.items() if ": write" in job), ["lists", "tell"])
        self.assertNotIn("secrets.", self.text)

    def test_what_is_known_has_a_reason(self):
        for entry in judge.known():
            self.assertEqual(set(entry), {"subject", "what", "why"})
            self.assertTrue(entry["why"])

    def test_the_image_that_is_out_decides_which_tests_fit(self):
        image = lambda commit: mock.patch.object(released, "look", lambda name: released.plan.look and mock.Mock(commit=commit, version="1.30", created="2026-12-24", digest="sha256:1"))
        with mock.patch.dict(os.environ, {"IMAGE": "ghcr.io/somebody/warhost", "GITHUB_OUTPUT": "", "GITHUB_STEP_SUMMARY": ""}), mock.patch.object(released, "git", lambda *_: "head"):
            for same, commit in ((True, "head"), (False, "abc")):
                with image("abc"), mock.patch.object(released.plan, "same_image", lambda *_: same):
                    self.assertIn(f"commit={commit}\n", quietly(released.from_environment)[1])
            with image(""):
                self.assertIn("image=\ncommit=head\n", quietly(released.from_environment)[1])


if __name__ == "__main__":
    unittest.main()
