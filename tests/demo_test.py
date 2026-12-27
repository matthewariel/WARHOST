#!/usr/bin/env python3
"""The demo for GitHub Pages without a browser: what the build puts together, and that its example servers answer like PID 1."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "tests"), str(REPO / "scripts")]

import build_demo  # noqa: E402
import fake_engine  # noqa: E402

# One look at every server of every evening, as the page would get it.
LOOK = """
import { answerFor } from "./answers.js";
import { EVENINGS, serversOf } from "./evenings.js";
import fs from "node:fs";
const lists = JSON.parse(fs.readFileSync("../scenarios.json", "utf8")), found = {};
for (const evening of EVENINGS) {
  const machine = { servers: serversOf(evening, Date.now()), version: "1.30", lists }, ask = async (address) => await answerFor(machine, address, null, null);
  const [, all] = await ask("servers");
  found[evening.key] = { all, states: await Promise.all(all.servers.map((tile) => ask("s/" + tile.port + "/state"))) };
}
console.log(JSON.stringify(found));
"""


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="warhost-demo-")
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = pathlib.Path(temporary.name) / "site"
        build_demo.build(cls.folder, "1.31")

    def test_the_old_page_is_there_unchanged_and_not_for_search_engines(self):
        for path in (REPO / "demo/old").iterdir():
            self.assertEqual((self.folder / "old" / path.name).read_bytes(), path.read_bytes())
        self.assertIn('<meta name="robots" content="noindex">', (self.folder / "old/index.html").read_text())

    def test_the_first_page_forwards(self):
        self.assertIn('content="0; url=demo/"', (self.folder / "index.html").read_text())

    def test_the_new_page_has_its_version_and_the_example_before_its_own_script(self):
        html = (self.folder / "demo/index.html").read_text()
        self.assertIn('<meta name="warhost-version" content="1.31">', html)
        self.assertLess(html.index("example/main.js"), html.index('src="js/main.js"'))

    def test_nothing_that_is_there_already_is_written_over(self):
        with self.assertRaises(build_demo.CannotBuild):
            build_demo.build(self.folder, "1.31")

    def test_an_address_that_leads_out_stops_the_build(self):
        for text in ('fetch("https://example.org/")', 'location = "/somewhere"', 'src: url(/other.woff2)'):
            with self.assertRaises(build_demo.CannotBuild):
                build_demo.with_relative_addresses("x.js", text)

    def test_nothing_of_it_gets_into_the_image(self):
        self.assertIn("demo", (REPO / ".dockerignore").read_text().split())
        self.assertNotIn("demo", (REPO / "Dockerfile").read_text())

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_example_servers_answer_like_pid_1(self):
        done = subprocess.run(["node", "--input-type=module", "-e", LOOK], cwd=self.folder / "demo/example", capture_output=True, text=True, check=True)
        with tempfile.TemporaryDirectory() as folder:
            engine = fake_engine.Engine(pathlib.Path(folder) / "sock", "lobby", "held")
            real, closed, all_of_them = engine.snapshot(), engine.snapshot(1), {**engine.all(), "others": []}
            engine.close()
        catalog = fake_engine.CATALOG
        for evening, found in json.loads(done.stdout).items():
            tiles = found["all"]["servers"]
            self.assertEqual((len(tiles), set(found["all"]), found["all"]["layout"]), (5, set(all_of_them), "many"))
            for tile, (status, state) in zip(tiles, found["states"], strict=True):
                with self.subTest(evening=evening, server=tile["port"]):
                    self.assertEqual((status, set(state), set(tile)), (200, set(real), set(all_of_them["servers"][0])))
                    self.assertEqual((tile["port"], tile["state"]), (state["ports"]["game"], state["state"]))
                    if tile["state"] in ("closed", "empty"):
                        empty = ("saved", "running", "revision", "mods", "last_mod_check", "nickname", "auto_start", "example")
                        self.assertEqual(({name: state[name] for name in empty}, tile["lobby"]), ({name: closed[name] for name in empty}, {}))
                        self.assertIn(state["problem_code"], ("held",) if tile["state"] == "closed" else ("", "port"))
                        continue
                    lobby = tile["lobby"]
                    self.assertIn(lobby["map"], catalog.maps)
                    self.assertIn(catalog.maps[lobby["map"]].pack, [*lobby["mods"], "", None])
                    self.assertEqual(set(state["saved"]), set(real["saved"]))
                    self.assertEqual({name for mod in state["mods"] for name in mod}, set(real["mods"][0]))
                    self.assertEqual([mod["id"] for mod in state["mods"]], list(catalog.mods))
                    for part in ("versions", "ports"):
                        self.assertEqual(set(state[part]), set(real[part]))
                    # The real rules for a lobby take it, too.
                    engine_lobby = {name: value for name, value in state["saved"].items() if name not in ("ai", "other")}
                    fake_engine.lobbies.save(engine_lobby, None, None, catalog, fake_engine.SAMPLE)


if __name__ == "__main__":
    unittest.main()
