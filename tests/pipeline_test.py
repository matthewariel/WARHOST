#!/usr/bin/env python3
"""What the pipeline does in each case of docs/RELEASING.md: which image gets which name, and what happens on GitHub.

It runs the scripts of scripts/pipeline/ in a small repository of its own, in the order and under the conditions of
rebuild-image.yml. git is real. The registry and GitHub are stand-ins (tests/pipeline/).

  python3 tests/pipeline_test.py
  python3 tests/pipeline_test.py --registry localhost:5999/warhost    the same cases with real builds and a real registry

The second one needs Docker with buildx, a registry that may be written to, and the builder that docker buildx uses now
must reach it. It shows what the stand-in for docker only claims.
"""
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

ROOT = pathlib.Path(__file__).resolve().parent.parent
FAKES = ROOT / "tests/pipeline"
REGISTRY = ""
OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64  # two images of Eugen
PASS = {"exit": 0, "checks": [{"name": "stop", "what": "docker stop works", "status": "pass", "message": ""}]}
FAIL = {"exit": 1, "checks": [{"name": "first-start", "what": "An empty settings folder gives a running server", "status": "fail",
                               "message": "no `warno-server` process,\nsays @nobody"}]}


def run(*command, cwd=None, env=None, check=True):
    done = subprocess.run([str(part) for part in command], cwd=cwd, env=env, capture_output=True, text=True)
    if check and done.returncode:
        raise AssertionError(f"{command}: {done.stdout}\n{done.stderr}")
    return done


class World:
    """GitHub with one repository, the registry, and a clock that the stand-in for `date` moves one hour a time."""

    def __init__(self, folder):
        self.folder, self.count = pathlib.Path(folder), 0
        self.image = f"{REGISTRY}-{os.getpid()}-{time.monotonic_ns()}" if REGISTRY else "ghcr.io/somebody/warhost"
        self.file = self.folder / "world.json"
        self.write(tags={}, images={}, releases={}, issues=[], pulls=[], log=[], away="", github_fails="", token_of="matthewariel")
        self.origin, self.work = self.folder / "origin.git", self.folder / "work"
        programs = self.folder / "bin"
        programs.mkdir()
        (programs / "gh").symlink_to(FAKES / "fake_gh.py")
        if not REGISTRY:
            (programs / "docker").symlink_to(FAKES / "fake_docker.py")
            clock = self.folder / "clock"
            clock.write_text("0")
            self.clock = clock
            (programs / "date").write_text(f'#!/bin/sh\nhour=$(cat "{clock}")\necho $((hour + 1)) > "{clock}"\n'
                                           'exec /usr/bin/env -i /bin/date -u -d "2026-12-24 00:00 UTC +$hour hours" +%Y-%m-%dT%H:%M:%SZ\n')
            (programs / "date").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{programs}:{os.environ['PATH']}", "FAKE_WORLD": str(self.file), "PIPELINE_WAITS": "0 0",
                    "IMAGE": self.image, "GH_REPO": "somebody/warhost", "GIT_CONFIG_GLOBAL": os.devnull, "OWN_TOKEN": "true",
                    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org"}
        for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
            self.env.pop(name, None)
        self.first_release()

    def first_release(self):
        """v1.22 as it is: released, on main and dev, and its image says only on which image of Eugen it stands."""
        run("git", "init", "-q", "--bare", self.origin)
        run("git", "init", "-q", "-b", "main", self.work)
        shutil.copytree(ROOT / "scripts", self.work / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        notes = self.work / "scripts/release_notes.py"
        notes.write_text(notes.read_text().replace("REQUIRED = {", 'WRITTEN["v1.23"] = "- New."\nWRITTEN["v1.24"] = "- Newer."\n\nREQUIRED = {', 1))
        for name in ("Dockerfile", "README.md", "templates/warhost.xml", "tests/lab/check.py", "tests/lab/parts.py", "warhost/engine.py", "webui/index.html"):
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text("1\n")
        (self.work / "Dockerfile").write_text("FROM eugensystems/warno:latest\nARG UPSTREAM_DIGEST\n"
                                              'LABEL warno.upstream.digest="${UPSTREAM_DIGEST}"\nCOPY warhost /server/warhost\n')
        self.git("add", ".")
        self.git("commit", "-q", "-m", "v1.22")
        self.git("tag", "-a", "v1.22", "-m", "v1.22")
        self.git("branch", "dev")
        self.git("remote", "add", "origin", self.origin)
        self.git("push", "-q", "origin", "main", "dev", "v1.22")
        world = self.read()
        world["releases"]["v1.22"] = {"draft": False}
        self.write(**world)
        if REGISTRY:
            names = [part for tag in ("latest", "dev", "1.22") for part in ("--tag", f"{self.image}:{tag}")]
            run("docker", "buildx", "build", "-q", "--provenance=false", "--push", *names, "--build-arg", f"UPSTREAM_DIGEST={OLD}",
                "--build-context", f"eugensystems/warno:latest=docker-image://docker.io/eugensystems/warno@{OLD}", self.work, env=self.env)
        else:
            digest = "sha256:" + "1" * 64
            world["images"][digest] = {"warno.upstream.digest": OLD}
            world["tags"] = {f"{self.image}:{tag}": digest for tag in ("latest", "dev", "1.22")}
            self.write(**world)

    def git(self, *args):
        return run("git", *args, cwd=self.work, env=self.env).stdout.strip()

    def read(self):
        return json.loads(self.file.read_text())

    def write(self, **world):
        self.file.write_text(json.dumps(world))

    def set(self, **values):
        self.write(**{**self.read(), **values})

    def push(self, branch, *names, text=None):
        """One push that changes these files. Its commit."""
        self.git("checkout", "-q", branch)
        for name in names:
            self.count += 1
            with open(self.work / name, "a", encoding="utf-8") as file:
                file.write((text or f"# {self.count}") + "\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", f"Change {' '.join(names)}")
        self.git("push", "-q", "origin", branch)
        return self.git("rev-parse", "HEAD")

    def merge_dev(self):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Publish", "dev")
        self.git("push", "-q", "origin", "main")
        return self.git("rev-parse", "HEAD")

    def look(self, tag):
        """(digest, labels) of a name in the registry, or None."""
        done = run("docker", "buildx", "imagetools", "inspect", f"{self.image}:{tag}", "--format", "{{json .}}", env=self.env, check=False)
        if done.returncode:
            return None
        facts = json.loads(done.stdout)
        return facts["manifest"]["digest"], facts["image"]["config"]["Labels"]

    def digest(self, tag):
        found = self.look(tag)
        return found and found[0]

    def days_later(self, days):
        self.clock.write_text(str(int(self.clock.read_text()) + 24 * days))

    def issues(self):
        return self.read()["issues"]


class Run:
    """One run of rebuild-image.yml. The conditions are the ones written there."""

    def __init__(self, world, branch, event="push", eugen=None, lab=PASS, checks=True, force=False, commit=None, before=""):
        self.world, self.branch, self.event, self.lab, self.checks = world, branch, event, lab, checks
        self.checkout = pathlib.Path(tempfile.mkdtemp(dir=world.folder))
        run("git", "clone", "-q", "--branch", branch, world.origin, self.checkout)
        if commit:
            run("git", "checkout", "-q", commit, cwd=self.checkout)
        env = {"BRANCH": branch, "EVENT": event, "UPSTREAM": eugen or OLD, "FORCE": str(force).lower(), "BEFORE": before}
        self.eugen = eugen or OLD
        self.built = self.published = self.error = None
        done, self.plan = self.script("plan.py", **env)
        if done.returncode:
            self.error = done.stdout + done.stderr
            return
        if self.plan["build"] == "true":
            self.build()
            if self.built and self.lab["exit"] == 0 and checks:
                self.publish()
        if event == "daily":
            self.tell()

    def script(self, name, *args, **env):
        facts = self.checkout / "outputs.txt"
        facts.write_text("")
        command = ["sh"] if name.endswith(".sh") else [sys.executable, "-B"]
        done = run(*command, f"scripts/pipeline/{name}", *args, cwd=self.checkout, env={**self.world.env, **env, "GITHUB_OUTPUT": str(facts)}, check=False)
        return done, dict(line.split("=", 1) for line in facts.read_text().splitlines())

    def build(self):
        product = self.checkout / "product"
        run("git", "clone", "-q", self.world.origin, product)
        run("git", "checkout", "-q", self.plan["commit"], cwd=product)
        done, out = self.script("build.sh", product, COMMIT=self.plan["commit"], VERSION=self.plan["version"], UPSTREAM=self.plan["upstream"], FRESH=self.plan["fresh"])
        self.build_output = done.stderr
        self.built = out.get("digest")
        if REGISTRY and not self.built:
            print(done.stderr[-1500:], file=sys.stderr)

    def publish(self):
        run("git", "fetch", "-q", "--tags", "origin", "+refs/heads/*:refs/remotes/origin/*", cwd=self.checkout)  # each job has a fresh clone
        done, out = self.script("publish.py", CHANNEL=self.plan["channel"], DIGEST=self.built, COMMIT=self.plan["commit"],
                                VERSION=self.plan["version"], RELEASE=self.plan["release"])
        self.published = out.get("published")
        self.error = (done.stdout + done.stderr) if done.returncode else None

    def tell(self):
        reports = self.checkout / "reports/lab-1/x"
        reports.mkdir(parents=True)
        (reports / "report.json").write_text(json.dumps(self.lab))
        env = {"CHANNEL": self.plan["channel"], "VERSION": self.plan["version"], "UPSTREAM": self.eugen, "RUN_URL": "https://example.org/run",
               "STAGE": "tests" if self.built else "build", "BECAUSE": self.plan["because"]}
        if self.plan["build"] == "true" and (not self.built or self.lab["exit"]):
            done, _ = self.script("eugen_issue.py", "broken", "reports", **env)
        elif self.plan["build"] != "true" or self.published:
            done, _ = self.script("eugen_issue.py", "works", **env)
        else:
            return
        assert done.returncode == 0, done.stdout + done.stderr


class Cases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-pipeline-")
        self.addCleanup(folder.cleanup)
        self.world = World(folder.name)
        self.before = {tag: self.world.digest(tag) for tag in ("dev", "latest")}

    def assertStays(self, *tags):
        for tag in tags:
            self.assertEqual(self.world.digest(tag), self.before[tag], f":{tag} moved")

    def assertOut(self, tag, done):
        self.assertIsNone(done.error)
        self.assertEqual(self.world.digest(tag), done.built, f":{tag} is not the image that was tested")

    # Pushes to dev

    def test_push_to_dev_gives_dev(self):
        commit = self.world.push("dev", "warhost/engine.py")
        done = Run(self.world, "dev")
        self.assertOut("dev", done)
        self.assertEqual(done.plan["tests"], "quick")
        self.assertStays("latest")
        labels = self.world.look("dev")[1]
        self.assertEqual((labels["org.opencontainers.image.version"], labels["org.opencontainers.image.revision"]), ("1.23-dev", commit))
        self.assertEqual(list(self.world.read()["releases"]), ["v1.22"])

    def test_docs_on_dev_build_nothing(self):
        Run(self.world, "dev", force=True, event="manual")
        self.before["dev"] = self.world.digest("dev")
        before = self.world.git("rev-parse", "dev")
        self.world.push("dev", "README.md")
        done = Run(self.world, "dev", before=before)
        self.assertEqual((done.plan["build"], done.plan["lab_only"]), ("false", "false"))
        self.assertStays("dev", "latest")

    def test_new_tests_on_dev_run_without_a_new_image(self):
        Run(self.world, "dev", force=True, event="manual")
        self.before["dev"] = self.world.digest("dev")
        before = self.world.git("rev-parse", "dev")
        self.world.push("dev", "tests/lab/check.py")
        done = Run(self.world, "dev", before=before)
        self.assertEqual((done.plan["build"], done.plan["lab_only"], done.plan["tests"]), ("false", "true", "quick"))
        self.assertStays("dev")

    def test_red_lab_on_dev(self):
        self.world.push("dev", "warhost/engine.py")
        Run(self.world, "dev", lab=FAIL)
        self.assertStays("dev", "latest")
        self.assertEqual(self.world.issues(), [])
        self.world.push("dev", "README.md")
        self.assertOut("dev", Run(self.world, "dev"))  # the change is still not out, so the next push tries again

    def test_a_push_to_dev_on_a_new_image_of_eugen_gets_the_full_suite(self):
        self.world.push("dev", "warhost/engine.py")
        Run(self.world, "dev")
        self.before["dev"] = self.world.digest("dev")
        Run(self.world, "dev", event="daily", eugen=NEW, lab=FAIL)
        self.world.push("dev", "warhost/engine.py")
        self.assertEqual(Run(self.world, "dev", eugen=NEW, lab=FAIL).plan["tests"], "full")
        self.assertStays("dev")
        self.assertTrue(self.world.issues()[0]["open"])
        self.world.push("dev", "warhost/engine.py")
        self.assertOut("dev", Run(self.world, "dev", eugen=NEW))
        self.world.push("dev", "warhost/engine.py")
        self.assertEqual(Run(self.world, "dev", eugen=NEW).plan["tests"], "quick")

    def test_two_pushes_to_dev(self):
        first = self.world.push("dev", "warhost/engine.py")
        self.world.push("dev", "warhost/engine.py")
        self.assertEqual(Run(self.world, "dev", commit=first).plan["build"], "false")
        self.assertStays("dev")
        self.assertOut("dev", Run(self.world, "dev"))

    def test_old_dev_run_started_again(self):
        self.world.push("dev", "warhost/engine.py")
        old = Run(self.world, "dev", checks=False)  # built and never published
        self.world.push("dev", "warhost/engine.py")
        new = Run(self.world, "dev")
        old.publish()
        self.assertEqual(old.published, "false")
        self.assertOut("dev", new)

    # Pushes to main

    def test_docs_on_main_publish_nothing(self):
        for name in ("README.md", "tests/lab/check.py", "scripts/lab.sh"):
            self.world.push("main", name)
            self.assertEqual(Run(self.world, "main", eugen=NEW).plan["build"], "false")
        self.assertStays("dev", "latest")
        self.assertEqual(self.world.read()["log"], [])

    def test_release(self):
        self.world.push("dev", "warhost/engine.py")
        commit = self.world.merge_dev()
        done = Run(self.world, "main")
        self.assertOut("latest", done)
        self.assertOut("1.23", done)
        day = self.world.look("latest")[1]["org.opencontainers.image.created"][:10].replace("-", "")
        self.assertOut(f"1.23-{day}", done)
        world = self.world.read()
        self.assertEqual({**world["releases"]["v1.23"], "notes": ""}, {"draft": False, "notes": ""})
        self.assertIn("- New.", world["releases"]["v1.23"]["notes"])
        self.assertEqual(run("git", "rev-parse", "v1.23^{commit}", cwd=self.world.origin).stdout.strip(), commit)
        if not REGISTRY:
            self.assertEqual(world["log"], ["build 1.23", "draft v1.23", f"image 1.23-{day}", "image 1.23", "release v1.23", "image latest"])
        self.assertStays("dev")
        self.assertEqual(self.world.digest("1.22"), self.before["latest"])
        self.assertEqual(Run(self.world, "main").plan["build"], "false")  # the same run once more

    def test_change_of_the_unraid_form_is_a_release_with_an_image(self):
        self.world.push("main", "templates/warhost.xml")
        self.assertOut("1.23", Run(self.world, "main"))

    def test_red_lab_on_main(self):
        self.world.push("main", "warhost/engine.py")
        for options in ({"lab": FAIL}, {"checks": False}):
            Run(self.world, "main", **options)
            self.assertStays("latest")
            self.assertIsNone(self.world.digest("1.23"))
            self.assertEqual(list(self.world.read()["releases"]), ["v1.22"])
        self.world.push("main", "tests/lab/check.py")  # only the test was wrong
        self.assertOut("1.23", Run(self.world, "main"))

    def test_release_without_a_summary_stops_before_the_build(self):
        self.world.push("main", "warhost/engine.py")
        self.world.push("main", "VERSION", text="9.90")  # a number the real notes will not have
        done = Run(self.world, "main")
        self.assertIn("no written summary for v9.90", done.error)
        self.assertEqual(self.world.read()["log"], [])
        notes = self.world.work / "scripts/release_notes.py"
        notes.write_text(notes.read_text().replace('WRITTEN["v1.23"] = "- New."', 'WRITTEN["v9.90"] = "- Big."'))
        self.world.push("main", "README.md")
        self.assertOut("9.90", Run(self.world, "main"))

    def test_token_of_somebody_else(self):
        self.world.set(token_of="somebody")
        self.world.push("main", "warhost/engine.py")
        done = Run(self.world, "main")
        self.assertIn("RELEASE_TOKEN belongs to somebody", done.error)
        self.assertStays("latest")
        self.assertIsNone(self.world.digest("1.23"))

    def test_number_taken_while_the_tests_ran(self):
        self.world.push("main", "warhost/engine.py")
        done = Run(self.world, "main", checks=False)
        self.world.git("tag", "v1.23", "v1.22^{commit}")
        self.world.git("push", "-q", "origin", "v1.23")
        done.publish()
        self.assertIn("v1.23 belongs to the commit", done.error)
        self.assertStays("latest")
        self.assertIsNone(self.world.digest("1.23"))

    def test_github_away_in_the_middle_of_a_release(self):
        self.world.push("main", "warhost/engine.py")
        self.world.set(github_fails="--draft=false")
        done = Run(self.world, "main")
        self.assertIn("Re-run failed jobs", done.error)
        self.assertStays("latest")
        self.assertTrue(self.world.read()["releases"]["v1.23"]["draft"])
        self.world.set(github_fails="")
        done.publish()
        self.assertOut("latest", done)
        self.assertFalse(self.world.read()["releases"]["v1.23"]["draft"])

    def test_release_is_finished_after_a_daily_run(self):
        Run(self.world, "main", event="manual", force=True)  # an image that says what it was built from
        self.world.push("main", "warhost/engine.py")
        self.world.set(github_fails="--draft=false")
        done = Run(self.world, "main")
        self.world.set(github_fails="")
        self.assertOut("latest", Run(self.world, "main", event="daily", eugen=NEW))
        self.world.push("main", "README.md")
        done.publish()
        self.assertOut("latest", done)
        self.assertEqual(run("git", "rev-parse", "v1.23^{commit}", cwd=self.world.origin).stdout.strip(), done.plan["commit"])
        next_day = Run(self.world, "main", event="daily", eugen=NEW)
        self.assertEqual(next_day.plan["version"], "1.23")
        self.assertOut("latest", next_day)

    def test_old_release_run_started_again(self):
        first = self.world.push("main", "warhost/engine.py")
        old = Run(self.world, "main", checks=False)  # its checks failed, and somebody starts only the last job again later
        self.world.push("main", "warhost/engine.py")
        new = Run(self.world, "main")
        old.publish()
        self.assertEqual(old.published, "false")
        self.assertOut("latest", new)
        self.assertOut("1.23", new)
        self.assertEqual(Run(self.world, "main", commit=first).plan["build"], "false")
        self.world.push("main", "warhost/engine.py")
        newest = Run(self.world, "main")
        self.assertEqual(newest.plan["version"], "1.24")
        self.assertEqual(Run(self.world, "main", commit=new.plan["commit"]).plan["build"], "false")
        self.assertOut("latest", newest)

    # The daily run

    def test_same_image_of_eugen(self):
        for branch in ("main", "dev"):
            self.assertEqual(Run(self.world, branch, event="daily").plan["build"], "false")
        self.assertStays("dev", "latest")

    def test_new_image_of_eugen(self):
        released = self.world.git("rev-parse", "v1.22^{commit}")
        self.world.push("main", "README.md")
        first = Run(self.world, "main", event="daily", eugen=NEW)
        self.assertOut("latest", first)
        self.assertOut("1.22", first)
        self.assertEqual((first.plan["commit"], first.plan["version"]), (released, "1.22"))
        self.assertEqual(first.plan["lab_commit"], self.world.git("rev-parse", "main"))  # today's tests
        self.assertEqual(list(self.world.read()["releases"]), ["v1.22"])
        self.assertEqual(Run(self.world, "main", event="daily", eugen=NEW).plan["build"], "false")
        self.assertStays("dev")
        again = Run(self.world, "main", event="manual", eugen=NEW, force=True)
        self.assertOut("latest", again)
        day = self.world.look("latest")[1]["org.opencontainers.image.created"][:10].replace("-", "")
        self.assertEqual(self.world.digest(f"1.22-{day}"), first.built)  # the first one of the day did not move
        self.assertEqual(self.world.digest(f"1.22-{day}-2"), again.built)

    def test_new_image_of_eugen_while_a_release_is_red(self):
        released = self.world.git("rev-parse", "v1.22^{commit}")
        self.world.push("main", "warhost/engine.py")
        Run(self.world, "main", lab=FAIL)
        done = Run(self.world, "main", event="daily", eugen=NEW)
        self.assertOut("latest", done)
        self.assertEqual((done.plan["commit"], done.plan["lab_commit"], done.plan["version"]), (released, released, "1.22"))

    def test_release_from_before_this_lab(self):
        self.world.git("checkout", "-q", "main")
        self.world.git("rm", "-q", "tests/lab/parts.py")
        self.world.push("main", "warhost/engine.py")
        self.world.git("tag", "-a", "v1.23", "-m", "v1.23")
        self.world.git("push", "-q", "origin", "v1.23")
        self.world.push("main", "warhost/engine.py", "tests/lab/parts.py")
        done = Run(self.world, "main", event="daily", eugen=NEW, lab=FAIL)
        self.assertEqual(done.plan["build"], "false")
        self.assertEqual(self.world.issues(), [])

    def test_daily_run_of_dev_builds_what_is_out(self):
        good = self.world.push("dev", "warhost/engine.py")
        Run(self.world, "dev")
        self.world.push("dev", "warhost/engine.py")
        Run(self.world, "dev", lab=FAIL)
        done = Run(self.world, "dev", event="daily", eugen=NEW)
        self.assertEqual(done.plan["commit"], good)
        self.assertOut("dev", done)

    def test_issue_opens_once_and_closes(self):
        for day in range(3):
            Run(self.world, "main", event="daily", eugen=NEW, lab=FAIL)
        self.assertStays("latest")
        issue, = self.world.issues()
        self.assertEqual((issue["open"], issue["edits"]), (True, 2))
        self.assertEqual(issue["assignee"], "somebody")  # so that GitHub sends a mail
        self.assertIn("still version 1.22", issue["body"])
        self.assertIn("An empty settings folder gives a running server", issue["body"])
        self.assertIn("`no 'warno-server' process, says @nobody`", issue["body"])  # as code, so it calls nobody
        Run(self.world, "dev", event="daily", eugen=NEW, lab=FAIL)
        self.assertEqual(len(self.world.issues()), 2)
        done = Run(self.world, "main", event="daily", eugen=NEW)
        self.assertOut("latest", done)
        self.assertEqual([issue["open"] for issue in self.world.issues()], [False, True])

    def test_eugen_takes_his_image_back(self):
        Run(self.world, "main", event="daily", eugen=NEW, lab=FAIL)
        Run(self.world, "main", event="daily", eugen=OLD)
        self.assertFalse(self.world.issues()[0]["open"])

    def test_old_daily_run_started_again(self):
        old = Run(self.world, "main", event="daily", eugen=OLD, force=True, checks=False)
        if REGISTRY:
            time.sleep(1.1)
        new = Run(self.world, "main", event="daily", eugen=NEW)
        old.publish()
        self.assertEqual(old.published, "false")
        self.assertOut("latest", new)

    def test_build_fails_on_the_new_image(self):
        self.world.push("main", "Dockerfile", text="RUN echo breaks the build; exit 1")
        self.world.git("tag", "-a", "v1.23", "-m", "v1.23")
        self.world.git("push", "-q", "origin", "v1.23")
        Run(self.world, "main", event="daily", eugen=NEW)
        self.assertStays("latest")
        self.assertIn("could not even be built", self.world.issues()[0]["body"])

    def test_lab_without_a_report(self):
        """One part of the lab broke before it had a report, and the others passed."""
        done = Run(self.world, "main", event="daily", eugen=NEW, lab=FAIL)
        (done.checkout / "reports/lab-1/x/report.json").write_text(json.dumps(PASS))
        done.script("eugen_issue.py", "broken", "reports", CHANNEL="latest", VERSION="1.22", BECAUSE="eugen", STAGE="tests", UPSTREAM=NEW, RUN_URL="https://example.org/run")
        self.assertIn("did not get to their end", self.world.issues()[0]["body"])

    def test_a_fault_with_both_kinds_of_folder_is_told_once(self):
        sys.path.insert(0, str(ROOT / "scripts/pipeline"))
        import eugen_issue
        def check(name):
            return {"name": name, "status": "fail", "what": f"What {name} promises", "message": "it was not so"}
        with tempfile.TemporaryDirectory() as folder:
            for layout, failed in (("many", ["starts"]), ("one", ["starts", "updates"])):
                pathlib.Path(folder, f"lab-{layout}-1").mkdir()
                pathlib.Path(folder, f"lab-{layout}-1/report.json").write_text(json.dumps({"exit": 1, "layout": layout, "checks": [check(name) for name in failed]}))
            lines, complete = eugen_issue.failed_checks(folder)
        self.assertTrue(complete)
        self.assertEqual(lines, ["- What starts promises. This is what did not work (`starts`): `it was not so`",
                                 "- What updates promises. This is what did not work only with the folder of a single server (`updates`): `it was not so`"])

    # Once a month

    def test_an_old_image_is_built_again_with_fresh_packages(self):
        if REGISTRY:
            self.skipTest("only the stand-in's clock can be moved")
        first = Run(self.world, "main", event="manual", force=True)  # an image that says when it was built
        self.world.push("main", "README.md")
        self.world.days_later(28)
        self.assertEqual(Run(self.world, "main", event="daily").plan["build"], "false")
        self.world.days_later(2)
        again = Run(self.world, "main", event="daily")
        self.assertEqual((again.plan["because"], again.plan["fresh"], again.plan["commit"], again.plan["version"]), ("debian", "true", first.plan["commit"], "1.22"))
        self.assertEqual(self.world.read()["log"][-4:], ["build 1.22 without the layers of before", "image 1.22-20270123", "image 1.22", "image latest"])
        self.assertOut("latest", again)
        self.assertEqual(self.world.digest("1.22-20261224"), first.built)  # the old one keeps its name
        self.assertEqual(list(self.world.read()["releases"]), ["v1.22"])
        self.assertEqual(Run(self.world, "main", event="daily").plan["build"], "false")
        self.assertStays("dev")

    def test_dev_gets_fresh_packages_as_well(self):
        if REGISTRY:
            self.skipTest("only the stand-in's clock can be moved")
        commit = self.world.push("dev", "warhost/engine.py")
        Run(self.world, "dev")
        self.world.push("dev", "README.md")
        self.world.days_later(31)
        done = Run(self.world, "dev", event="daily")
        self.assertOut("dev", done)
        self.assertEqual((done.plan["because"], done.plan["commit"]), ("debian", commit))
        self.assertStays("latest")

    def test_an_image_that_does_not_say_its_age_waits_for_the_next_release(self):
        if REGISTRY:
            self.skipTest("only the stand-in's clock can be moved")
        self.world.days_later(400)
        self.assertEqual(Run(self.world, "main", event="daily").plan["build"], "false")

    def test_fresh_packages_that_break_something(self):
        if REGISTRY:
            self.skipTest("only the stand-in's clock can be moved")
        Run(self.world, "main", event="manual", force=True)
        self.before["latest"] = self.world.digest("latest")
        self.world.days_later(31)
        for day in range(2):
            Run(self.world, "main", event="daily", lab=FAIL)
        self.assertStays("latest")
        issue, = self.world.issues()
        self.assertIn("Debian packages", issue["title"])
        self.assertNotIn("Eugen published", issue["body"])
        # Eugen's next image takes the same issue over, and it closes when that one passes.
        Run(self.world, "main", event="daily", eugen=NEW, lab=FAIL)
        issue, = self.world.issues()
        self.assertIn("Eugen's new server image", issue["title"])
        self.assertOut("latest", Run(self.world, "main", event="daily", eugen=NEW))
        self.assertFalse(self.world.issues()[0]["open"])

    # The registry

    def test_registry_away(self):
        if REGISTRY:
            self.skipTest("only the stand-in goes away when it is told to")
        self.world.push("main", "warhost/engine.py")
        self.world.set(away="ghcr.io")
        self.assertIn("connection refused", Run(self.world, "main").error)
        self.assertEqual(self.world.read()["log"], [])
        self.world.set(away="")
        done = Run(self.world, "main", checks=False)
        self.world.set(away=":1.23")
        done.publish()
        self.assertIn("connection refused", done.error)
        self.world.set(away="")
        self.assertStays("latest")
        self.assertNotIn("release v1.23", self.world.read()["log"])
        done.publish()
        self.assertOut("latest", done)


class Files(unittest.TestCase):
    """What can be read in the workflow files. actionlint checks the rest, see docs/RELEASING.md."""

    def setUp(self):
        self.workflows = {path.name: path.read_text() for path in (ROOT / ".github/workflows").glob("*.yml")}

    def test_actions_of_others_are_pinned(self):
        for name, text in self.workflows.items():
            for used in re.findall(r"uses: (.*)", text):
                self.assertRegex(used, r"^(\./\.github/workflows/[a-z-]+\.yml|\S+@[0-9a-f]{40}  # v\d+\.\d+\.\d+)$", name)

    def test_every_job_names_its_rights(self):
        for name, text in self.workflows.items():
            self.assertRegex(text, r"(?m)^permissions:( \{\}|\n  contents: read)$", name)
            self.assertNotIn("write-all", text, name)

    def test_only_the_pipeline_can_write_images(self):
        self.assertEqual(sorted(name for name, text in self.workflows.items() if "packages: write" in text), ["rebuild-image.yml", "release.yml"])

    def test_only_dev_gets_an_image_after_the_short_tests(self):
        def condition(job):
            return re.search(rf"(?m)^  {job}:\n(?:    .*\n)*?    if: (?:>-\n)?((?:.*\n)+?)    (?=[a-z])", self.workflows["rebuild-image.yml"])[1]
        self.assertIn("needs.plan.outputs.tests == 'full'", condition("lab"))
        self.assertIn("needs.plan.outputs.tests == 'quick'", condition("quick"))
        self.assertIn("needs.lab.result == 'success'", condition("release"))
        self.assertNotIn("quick", condition("release"))
        self.assertIn("(needs.quick.result == 'success' && needs.plan.outputs.channel == 'dev')", condition("publish"))

    def test_a_monthly_build_repairs_what_is_in_eugens_image(self):
        self.assertRegex((ROOT / "Dockerfile").read_text(), r"apt-get update \\\n && \S* ?apt-get upgrade -y")

    def test_schedules_are_kept_alive(self):
        """GitHub turns a schedule off after 60 quiet days. The daily run turns every one of them on again."""
        daily = self.workflows["rebuild-image.yml"]
        for name, text in self.workflows.items():
            if re.search(r"(?m)^  schedule:", text):
                self.assertIn(name, re.search(r"for name in (.*); do", daily)[1].split())

    def test_parts_of_the_lab(self):
        sys.path.insert(0, str(ROOT / "tests/lab"))
        import parts
        names = [f"check-{number}" for number in range(20)] + ["ui-one", "ui-two", "stop-when-empty"]
        split = [parts.share(names, f"{number}/4") for number in range(1, 5)]
        self.assertEqual(sorted(sum(split, [])), sorted(names))
        self.assertEqual(sum(any(parts.needs_browser(name) for name in part) for part in split), 1)
        matrix = re.search(r"part: \[(.*)\]", self.workflows["lab.yml"])[1].split(", ")
        self.assertEqual(self.workflows["lab.yml"].count(f"matrix.part }}}}/{len(matrix)}"), 2)
        # Whoever updates from 1.22 has the folder of a single server, and a new install has the one for five.
        self.assertIn("\n        layout: [many, one]\n", self.workflows["lab.yml"])
        self.assertIn('--part "$PART" --layout "$LAYOUT"', self.workflows["lab.yml"])
        for wrong in ("0/4", "5/4", "4", "x/4"):
            self.assertRaises(ValueError, parts.share, names, wrong)


if __name__ == "__main__":
    if "--registry" in sys.argv:
        at = sys.argv.index("--registry")
        REGISTRY = sys.argv[at + 1]
        del sys.argv[at:at + 2]
        # Two real images of Eugen, the newest one and the one before it.
        OLD = "sha256:055aff521b57dd98fe503837308e5945ea6235b23290af2537f2c687d9eda366"
        NEW = "sha256:653a65b01e3759d276afd61f2fcfb3f819a75f13ca3bec051c37fae27b1dbfa3"
    unittest.main()
