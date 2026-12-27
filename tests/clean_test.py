#!/usr/bin/env python3
"""The clean-up that scripts/print_template_fetch.sh prints, run with a stand-in for Docker in a temporary folder.

What a container still uses must stay. Every absolute path in the printed script is moved into the temporary folder first.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
PARENT = "/mnt/user/appdata/warno"
IMAGE = "ghcr.io/matthewariel/warhost:dev"

DOCKER = """#!{python}
import json, pathlib, sys
state = pathlib.Path({state!r})
containers = json.loads(state.read_text())
words = sys.argv[1:]
name = words[-1]
if words[0] == "inspect":
    if name not in containers or containers[name] == "silent":
        sys.exit(1)
    if "--format" in words:
        if '.Destination "/server/settings"' not in words[2]:
            sys.exit("a question this stand-in does not know")
        print("\\n".join(source for source, target in containers[name] if target == "/server/settings"))
elif words[0] == "ps":
    print("\\n".join(containers))
elif words[0] == "rm":
    if state.with_name("stuck").exists():
        sys.exit(1)
    del containers[name]
    state.write_text(json.dumps(containers))
elif words[:2] == ["image", "inspect"] or words[0] in ("stop", "rmi"):
    pass
else:
    sys.exit("a command this stand-in does not know: " + " ".join(words))
"""


class CleanUp(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(prefix="warhost-clean-")
        self.addCleanup(box.cleanup)
        self.box = pathlib.Path(box.name)
        for name in ("bin", "tmp"):
            (self.box / name).mkdir()

    def server(self, folder):
        """A folder with the settings of one server."""
        path = pathlib.Path(f"{self.box}{folder}")
        path.mkdir(parents=True)
        (path / "login.ini").write_text("x")
        return path

    def template(self, folder):
        path = self.box / "boot/config/plugins/dockerMan/templates-user/my-WARHOST-dev.xml"
        path.parent.mkdir(parents=True)
        path.write_text(f'<Config Name="Settings Folder" Target="/server/settings" Default="{self.box}{PARENT}" Type="Path">{self.box}{folder}</Config>\n')
        return path

    def clean(self, *branches, **containers):
        """`containers` has a name, with _ for -, and its Settings Folder, or "silent" for one that Docker cannot say anything about."""
        mounts = {name.replace("_", "-"): folder if folder == "silent" else [["/etc/localtime", "/etc/localtime"], [f"{self.box}{folder}", "/server/settings"]]
                  for name, folder in containers.items()}
        state = self.box / "docker.json"
        state.write_text(json.dumps(mounts))
        docker = self.box / "bin/docker"
        docker.write_text(DOCKER.format(python=sys.executable, state=str(state)))
        docker.chmod(0o755)

        words = [word for branch in branches or ("dev",) for word in ("--branch", branch)]
        script = subprocess.run(["sh", REPO / "scripts/print_template_fetch.sh", "--clean", *words], text=True, capture_output=True, check=True).stdout
        script = re.sub(r"/(mnt|boot|var)/", lambda found: f"{self.box}{found[0]}", script)
        self.assertEqual(re.findall(rf"(?<!{re.escape(str(self.box))})/(?:mnt|boot|var)/", script), [], "the script would leave the temporary folder")
        done = subprocess.run(["sh", "-c", script], text=True, capture_output=True, cwd=self.box, timeout=60,
                              env={"PATH": f"{self.box}/bin:{os.environ['PATH']}", "TMPDIR": str(self.box / "tmp")})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list((self.box / "tmp").iterdir()), [], "a temporary file was left behind")
        self.left = list(json.loads(state.read_text()))
        return done.stdout + done.stderr

    def test_nothing_goes_that_a_container_with_the_parent_folder_uses(self):
        folders = [self.server(f"{PARENT}/{port}/settings") for port in (10400, 10401)]
        said = self.clean(WARHOST_dev=f"{PARENT}/10401/settings", Mine=PARENT)
        self.assertEqual(self.left, ["Mine"])
        self.assertTrue(all((folder / "login.ini").is_file() for folder in folders), said)
        self.assertIn("10401/settings in place; still used by Mine", said)

    def test_two_containers_with_the_parent_folder(self):
        folder = self.server(f"{PARENT}/10400/settings")
        self.clean(WARHOST_dev=PARENT, Mine=PARENT)
        self.assertTrue((folder / "login.ini").is_file())

    def test_a_container_with_the_parent_folder_takes_its_servers_along(self):
        folders = [self.server(f"{PARENT}/{port}/settings") for port in (10400, 10401, 10402)]
        named, flat, marker = self.server(f"{PARENT}/pve/settings"), self.server(f"{PARENT}/10404"), pathlib.Path(f"{self.box}{PARENT}/warhost-servers.txt")
        marker.write_text("x")
        said = self.clean(WARHOST_dev=PARENT, Old=f"{PARENT}/10402/settings")
        self.assertEqual([folder.exists() for folder in folders], [False, False, True], said)
        # Never the parent, and nothing whose name is no game port.
        self.assertTrue(named.is_dir() and flat.is_dir() and marker.is_file(), said)
        for folder in (named, flat):
            self.assertIn(f"left settings path in place: {folder}", said)

    def test_the_folder_in_the_template_counts_as_well(self):
        one, two = self.server(f"{PARENT}/10400/settings"), self.server(f"{PARENT}/10401/settings")
        template = self.template(PARENT)
        self.clean(Old=f"{PARENT}/10400/settings")
        self.assertEqual((one.exists(), two.exists(), template.exists()), (True, False, False))

    def test_other_names_of_the_same_folder(self):
        for source in (f"{PARENT}/", "/mnt/cache/appdata/warno", "/mnt/cache/appdata/warno/10400/settings", "/mnt/user/appdata", "/mnt/user", "/mnt/user0/"):
            with self.subTest(source):
                self.setUp()
                folder = self.server(f"{PARENT}/10400/settings")
                self.assertIn("still used by Mine", self.clean(WARHOST_dev=PARENT, Mine=source))
                self.assertTrue((folder / "login.ini").is_file())

    def test_a_folder_with_nearly_the_same_name_is_no_reason_to_keep_one(self):
        folder, other = self.server(f"{PARENT}/10400/settings"), self.server(f"{PARENT}/104001/settings")
        said = self.clean(WARHOST_dev=f"{PARENT}/10400/settings", Mine=f"{PARENT}/104001/settings", Third="/mnt/user/appdata/warn")
        self.assertEqual((folder.exists(), other.exists()), (False, True), said)

    def test_a_link_is_not_followed(self):
        real = self.server("/mnt/user/appdata/elsewhere/settings")
        pathlib.Path(f"{self.box}{PARENT}").mkdir()
        pathlib.Path(f"{self.box}{PARENT}/10400").symlink_to(real.parent)
        self.clean(WARHOST_dev=PARENT)
        self.assertTrue((real / "login.ini").is_file())

    def test_in_doubt_everything_stays(self):
        folder = self.server(f"{PARENT}/10400/settings")
        (self.box / "stuck").touch()
        self.assertIn("still used by WARHOST-dev", self.clean(WARHOST_dev=PARENT))
        self.assertTrue((folder / "login.ini").is_file())
        (self.box / "stuck").unlink()
        self.clean(WARHOST_dev=PARENT, Mine="silent")
        self.assertTrue((folder / "login.ini").is_file())


if __name__ == "__main__":
    unittest.main()
