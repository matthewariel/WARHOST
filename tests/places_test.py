#!/usr/bin/env python3
"""Which servers WARHOST finds in the Settings Folder: every way an owner can have it, as a folder on the disk."""
import json
import os
import pathlib
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from warhost import places  # noqa: E402
from warhost.lobby import DEFAULT_NAME  # noqa: E402
from warhost.log import Refused  # noqa: E402

LOBBY = "ServerName = Test\n"


class Places(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-places-")
        self.addCleanup(folder.cleanup)
        self.mount = pathlib.Path(folder.name) / "settings"
        self.mount.mkdir()

    def put(self, *paths, **remembered):
        for path in paths:
            file = self.mount / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(remembered) if file.name == "warhost.json" else LOBBY)

    def look(self, first_port=10400):
        before = sorted(str(path) for path in self.mount.rglob("*"))
        layout = places.look(str(self.mount), first_port)
        self.assertEqual(sorted(str(path) for path in self.mount.rglob("*")), before, "a look changes nothing")
        return layout

    def found(self, first_port=10400):
        return {one.port: one.folder for one in self.look(first_port).servers}

    def test_every_file_of_a_server_makes_the_folder_one_for_a_single_server(self):
        """Owners delete variables.ini to get a new one, and that must not turn the whole folder around."""
        for name in (*places.FILES, *places.OLDER, places.OLDER_TOGETHER):
            with self.subTest(name):
                names = [name] if isinstance(name, str) else name
                self.put(*names)
                layout = self.look(12000)
                self.assertEqual((layout.many, [(one.port, one.folder, one.settings) for one in layout.servers]), (False, [(12000, "", str(self.mount))]))
                for name in names:
                    (self.mount / name).unlink()

    def test_an_empty_folder_is_one_for_many(self):
        for name in (None, "warhost.lock", "banned_clients.ini"):
            if name:
                self.put(name)
            layout = self.look()
            self.assertEqual((layout.many, layout.servers, layout.doubles, layout.strays, layout.loose), (True, (), {}, (), False), name)
            if name:
                (self.mount / name).unlink()

    def test_the_folder_of_the_template_and_the_one_of_the_compose_file(self):
        self.put("10400/settings/variables.ini", "10401/variables.ini", "10402/settings/login.ini", "10403/warhost.lock", "10404/settings/warhost.lock")
        self.assertEqual(self.found(), {10400: "10400/settings", 10401: "10401", 10402: "10402/settings"})

    def test_the_port_a_server_has_written_down_counts_more_than_its_folder(self):
        self.put("10400/settings/variables.ini", "warno-pve/variables.ini")
        self.put("10400/settings/warhost.json", port=12000, auto_start=True)
        self.put("warno-pve/warhost.json", port=10401)
        self.assertEqual([(one.port, one.folder, one.auto_start) for one in self.look().servers],
                         [(10401, "warno-pve", False), (12000, "10400/settings", True)])

    def test_a_senseless_port_in_the_file_does_not_count(self):
        for port in (0, -1, 32768, "10405", True, 10405.0, None):
            self.put("10401/settings/warhost.json", port=port)
            self.assertEqual(list(self.found()), [10401], port)
        for text in ("", "{", "[]", "[" * 5000):
            (self.mount / "10401/settings/warhost.json").write_text(text)
            self.assertEqual(list(self.found()), [10401], text[:5])

    def test_the_folder_before_1_00_is_the_first_server(self):
        self.put("settings/variables.ini")
        self.assertEqual(self.found(10500), {10500: "settings"})

    def test_two_folders_with_one_port_are_nobody_s(self):
        self.put("10400/settings/variables.ini", "10400/variables.ini", "old/variables.ini", "older/variables.ini")
        for name in ("old", "older"):
            self.put(f"{name}/warhost.json", port=10401)
        layout = self.look()
        self.assertEqual((layout.servers, layout.doubles, layout.strays), ((), {10400: ("10400/settings", "10400"), 10401: ("old", "older")}, ()))

    def test_a_copy_does_not_take_the_server_that_is_named_after_the_port(self):
        """Owners copy a folder before they try something. The server must not be off after the next reboot because of that."""
        self.put("10400/settings/variables.ini", "10400 - Copy/settings/variables.ini", "settings/variables.ini", "10401/variables.ini", "10402/settings/variables.ini")
        for name in ("10400/settings", "10400 - Copy/settings"):
            self.put(f"{name}/warhost.json", port=10400)
        self.put("10402/settings/warhost.json", port=10401)
        layout = self.look()
        self.assertEqual(({one.port: one.folder for one in layout.servers}, layout.doubles), ({10400: "10400/settings", 10401: "10401"}, {}))
        self.assertEqual(set(layout.strays), {("10400 - Copy/settings", "copy"), ("settings", "copy"), ("10402/settings", "copy")})

    def test_a_name_can_hold_anything_and_there_can_be_many(self):
        self.put("two\nlines/variables.ini", *(f"backup {number}/variables.ini" for number in range(50)))
        with open(bytes(self.mount) + b"/bytes \xff", "w"):
            pass
        strays = dict(self.look().strays)
        self.assertEqual(len(strays), places.MOST_STRAYS)
        self.assertEqual(places.shown("two\nlines \udcff"), "two?lines ?")

    def test_what_is_a_server_but_cannot_be_used_is_named(self):
        outside = self.mount.parent / "outside"
        (outside / "settings").mkdir(parents=True)
        (outside / "variables.ini").write_text(LOBBY)
        (outside / "settings/variables.ini").write_text(LOBBY)
        (self.mount / "10401").symlink_to(outside)
        (self.mount / "10402").mkdir()
        (self.mount / "10402/settings").symlink_to(outside)
        self.put("warno-pve/variables.ini", "010403/variables.ini", "40000/settings/variables.ini", "10404/settings/warhost-servers.txt",
                 "10404/settings/10404/settings/variables.ini", "another-game/login.ini")
        layout = self.look()
        self.assertEqual(layout.servers, ())
        self.assertEqual(set(layout.strays), {("10401/settings", "link"), ("10401", "link"), ("10402/settings", "link"), ("warno-pve", "name"),
                                              ("010403", "name"), ("40000/settings", "name"), ("10404/settings", "nested")})

    def test_a_visit_to_v1_22_does_not_turn_the_folder_around(self):
        places.mark(str(self.mount))
        self.put("10400/settings/variables.ini", "variables.ini", "login.ini")
        layout = self.look()
        self.assertEqual((layout.many, layout.loose, [one.folder for one in layout.servers]), (True, True, ["10400/settings"]))
        before = (self.mount / places.MARKER).stat().st_mtime_ns
        places.mark(str(self.mount))
        self.assertEqual((self.mount / places.MARKER).stat().st_mtime_ns, before)

    def test_the_folder_was_changed_while_the_container_still_ran_1_22(self):
        """1.22 made a server with the default name right in it. The owner's own one is below, on this container's game port."""
        self.put("10400/settings/variables.ini", "10401/settings/variables.ini", "login.ini", "warhost.lock")
        for text, many in ((f"ServerName = {DEFAULT_NAME}\nMap = x\n", True), (LOBBY, False)):
            (self.mount / "variables.ini").write_text(text)
            layout = self.look()
            self.assertEqual((layout.many, layout.loose, [one.port for one in layout.servers]), (True, True, [10400, 10401]) if many else (False, False, [10400]), text)
        (self.mount / "variables.ini").unlink()
        self.assertTrue(self.look().many, "its owner has deleted what 1.22 made")
        self.assertFalse(self.look(10402).many, "without a server of this container below, the one at the top is the one it always ran")
        outside = self.mount.parent / "outside"
        (self.mount / "10400").rename(outside)
        (self.mount / "10400").symlink_to(outside)
        self.assertFalse(self.look().many, "a link is not followed")

    def test_the_settings_folder_was_one_step_too_low_once(self):
        """.../warno/10400 instead of .../warno. That leaves the marker in the server's own folder, and nothing is wrong with it."""
        self.put("10400/settings/variables.ini", "10400/warhost-servers.txt")
        layout = self.look()
        self.assertEqual((self.found(), layout.strays), ({10400: "10400/settings"}, ()))
        self.put("10400/10401/settings/variables.ini")
        layout = self.look()
        self.assertEqual((self.found(), layout.strays), ({10400: "10400/settings"}, (("10400", "nested"),)))

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_a_folder_nobody_can_write_to_any_more(self):
        places.mark(str(self.mount))
        self.mount.chmod(0o555)
        self.addCleanup(self.mount.chmod, 0o755)
        with self.assertRaises(Refused) as problem:
            places.mark(str(self.mount))
        self.assertEqual((problem.exception.code, "Permission denied" in str(problem.exception)), ("folder", True))

    def test_five_at_most_and_the_ones_the_owner_most_likely_means(self):
        self.put(*(f"{port}/settings/variables.ini" for port in (10300, 10400, 10401, 10402, 10403, 10404, 10405, 10500)))
        self.put("10500/settings/warhost.json", auto_start=True)
        shown, others = places.choose(self.look().servers, 10400)
        self.assertEqual(([one.port for one in shown], [one.port for one in others]), ([10400, 10401, 10402, 10403, 10500], [10300, 10404, 10405]))
        shown, others = places.choose(self.look().servers, 10600)
        self.assertEqual(([one.port for one in shown], len(others)), ([10300, 10400, 10401, 10402, 10500], 3))
        self.assertEqual([one.port for one in places.choose(self.look().servers, 10600, 1)[0]], [10500])

    def test_free_ports(self):
        for first, used, count, wanted in ((10400, set(), 5, [10400, 10401, 10402, 10403, 10404]), (10400, {10400, 10402, 11400}, 3, [10401, 10403, 10404]),
                                           (11399, {11400}, 2, [11399, 11401]), (32766, set(), 5, [32766, 32767]), (10400, set(), 0, []), (10400, set(), -1, [])):
            self.assertEqual(places.free_ports(str(self.mount), first, used, count), wanted)

    def test_a_port_whose_folder_has_a_server_of_another_port_is_not_free(self):
        """An owner copies 10401/settings to 10402/settings. The copy says that it is 10401."""
        self.put("10401/settings/variables.ini", "10402/settings/variables.ini", "10403/login.ini")
        for port in (10401, 10402):
            self.put(f"{port}/settings/warhost.json", port=10401)
        self.assertEqual(self.look().strays, (("10402/settings", "copy"),))
        # 10403 has a server that WARHOST has not seen yet. `create` takes it as it is.
        self.assertEqual(places.free_ports(str(self.mount), 10400, {10401}, 3), [10400, 10403, 10404])
        for port in (10402, 10403, 10404):
            self.put("10404/settings/warhost-servers.txt")
            with self.assertRaises(Refused) as problem:
                places.make(str(self.mount), places.new_place(str(self.mount), port))
            self.assertIn("Nothing was changed.", str(problem.exception))

    def test_a_new_place_is_made_and_a_link_on_the_way_is_refused(self):
        place = places.new_place(str(self.mount), 10400)
        places.make(str(self.mount), place)
        places.make(str(self.mount), place)
        self.put("10400/settings/warhost.lock")
        places.make(str(self.mount), place)
        self.assertTrue((self.mount / "10400/settings").is_dir())
        outside = self.mount.parent / "outside"
        outside.mkdir()
        for name in ("10401", "10402/settings"):
            (self.mount / name).parent.mkdir(exist_ok=True)
            (self.mount / name).symlink_to(outside)
        (self.mount / "10403").write_text("")
        for port in (10401, 10402, 10403):
            with self.assertRaises(Refused, msg=port) as problem:
                places.make(str(self.mount), places.new_place(str(self.mount), port))
            self.assertEqual(problem.exception.code, "folder")
        self.assertEqual(list(outside.iterdir()), [])

    def test_the_folder_for_five_as_unraid_calls_it(self):
        table = self.mount.parent / "mountinfo"
        shfs = "1 2 0:50 {} /server/settings rw,noatime - fuse.shfs shfs rw,user_id=0\n"
        for line, wanted in ((shfs.format("/appdata/warno/10400/settings"), "/mnt/user/appdata/warno"), (shfs.format("/appdata/warno/10400"), "/mnt/user/appdata/warno"),
                             (shfs.format("/my\\040share/warno/10400/settings"), "/mnt/user/my share/warno"), (shfs.format("/appdata/warno/settings"), ""),
                             (shfs.format("/appdata/warno-pve"), ""), (shfs.format("/10400/settings"), ""), ("nonsense\n\n", ""),
                             ("1 2 0:50 /appdata/warno/10400/settings /server/settings rw - btrfs /dev/sdb1 rw\n", "")):
            table.write_text("1 2 0:36 / / rw - overlay overlay rw\n" + line)
            self.assertEqual(places.folder_for_five("/server/settings", str(table)), wanted, line)
        self.assertEqual(places.folder_for_five("/server/settings", str(self.mount / "nothing")), "")


if __name__ == "__main__":
    unittest.main()
