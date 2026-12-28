#!/usr/bin/env python3
"""The files of the page without a browser: what the content policy needs, what may never slip in, and that the lists fit together."""
import json
import os
import pathlib
import re
import sys
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
WEBUI = REPO / "webui"
sys.path.append(str(REPO))

from webui import files  # noqa: E402

HTML = (WEBUI / "index.html").read_text()
SCRIPTS = {path.name: path.read_text() for path in [WEBUI / "look.js", *(WEBUI / "js").glob("*.js")]}
STYLES = {name: (WEBUI / name).read_text() for name in ("app.css", "themes.css")}


class PageFiles(unittest.TestCase):
    def test_nothing_the_content_policy_would_block(self):
        self.assertIsNone(re.search(r"\sstyle=|\son[a-z]+=|<style|<script(?![^>]*\ssrc=)", HTML))
        for name, text in SCRIPTS.items():
            self.assertIsNone(re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|setAttribute\(\"style\"", text), name)

    def test_nothing_from_the_internet(self):
        for name, text in {"index.html": HTML, **SCRIPTS, **STYLES}.items():
            found = set(re.findall(r"https?://[^\s\"'`)]+", text)) - {"http://www.w3.org/2000/svg"}
            self.assertEqual(found, set(), name)

    def test_every_file_the_page_names_is_served(self):
        served = files.load(WEBUI)
        named = set(re.findall(r'(?:src|href)="(/[^"]+)"', HTML)) | set(re.findall(r'url\("(/[^"]+)"\)', STYLES["app.css"]))
        named |= {f"/icons/{name}.svg" for name in ("default", "chart")}
        self.assertEqual(named - set(served), set())
        self.assertGreater(len(named), 20)

    def test_an_iphone_makes_no_phone_link_out_of_a_workshop_id(self):
        self.assertIn('<meta name="format-detection" content="telephone=no">', HTML)

    def test_the_oldest_browsers_are_the_same_everywhere(self):
        oldest = set(re.findall(r"(?:Safari|Firefox|Chrome|Edge) [0-9.]+[0-9]", re.search(r'id="too-old".*', HTML)[0]))
        self.assertEqual(len(oldest), 4)
        for name in ("INSTALL-UNRAID.md", "TESTING.md"):
            text = (REPO / "docs" / name).read_text()
            self.assertEqual({one for one in oldest if one not in text}, set(), name)

    def test_every_module_is_asked_for_at_once(self):
        ahead = set(re.findall(r'rel="modulepreload" href="/js/([^"]+)"', HTML))
        self.assertEqual(ahead | {"main.js"}, set(SCRIPTS) - {"look.js"})
        for name, text in SCRIPTS.items():
            for other in re.findall(r'from "\./([^"]+)"', text):
                self.assertIn(other, SCRIPTS, name)

    def test_every_symbol_is_there(self):
        drawn = set(re.findall(r'<symbol id="([^"]+)"', HTML))
        used = set(re.findall(r'href="#([^"]+)"', HTML)) | {name for text in SCRIPTS.values() for name in re.findall(r'"(g-[a-z]+)"', text)}
        self.assertEqual(used - drawn, set())

    def test_every_element_the_scripts_look_for(self):
        there = set(re.findall(r'\sid="([^"]+)"', HTML)) | {name for text in SCRIPTS.values() for name in re.findall(r'\bid: "([^"]+)"', text)}
        there |= {name for text in SCRIPTS.values() for name in re.findall(r'button\("([^"]+)"', text)}
        there |= {name for name in re.findall(r'restartButton\(server, "([^"]+)"', SCRIPTS["notices.js"])}
        for name, text in SCRIPTS.items():
            self.assertEqual({found for found in re.findall(r'byId\("([^"]+)"\)', text)} - there, set(), name)

    def test_ten_looks_with_the_same_names(self):
        blocks = re.findall(r'\[data-palette="(\w+)"\]\[data-theme="(\w+)"\] \{(.*?)\n\}', STYLES["themes.css"], re.S)
        self.assertEqual(len({(palette, light) for palette, light, _ in blocks}), 10)
        self.assertEqual(len({frozenset(re.findall(r"(--[\w-]+):", body)) for _, _, body in blocks}), 1)

    def test_fonts_are_small_and_have_their_licences(self):
        fonts = list((WEBUI / "fonts").glob("*.woff2"))
        self.assertEqual(len(fonts), 2)
        self.assertLess(sum(font.stat().st_size for font in fonts), 200 * 1024)
        for licence in (WEBUI / "fonts").glob("OFL-*.txt"):
            self.assertIn("SIL Open Font License", licence.read_text())
        self.assertEqual(len(list((WEBUI / "fonts").glob("OFL-*.txt"))), 2)


@unittest.skipUnless((WEBUI / "maps").is_dir(), "the page works without maps/, too")
class Maps(unittest.TestCase):
    def setUp(self):
        self.index = json.loads((WEBUI / "maps/index.json").read_text())
        self.lists = {entry["id"] for group in json.loads((WEBUI / "scenarios.json").read_text())["groups"] for entry in group["scenarios"]}

    def test_the_index_fits_the_lists_and_the_sheets(self):
        self.assertGreater(len(set(self.index["maps"]) & self.lists), 50)
        self.assertEqual({use["sheet"] for use in self.index["maps"].values()}, set(self.index["sheets"]))
        self.assertEqual({path.stem for path in (WEBUI / "maps").iterdir()} - {"index"}, set(self.index["sheets"]))

    def test_a_map_with_zones_has_both_sides(self):
        self.assertGreater(sum(bool(use["zones"]) for use in self.index["maps"].values()), 50)
        for name, use in self.index["maps"].items():
            if use["zones"]:
                self.assertEqual({spawn["side"] for spawn in use["spawns"]}, {"nato", "pact"}, name)
                # The page measures from the outline of a start, not from its middle.
                self.assertEqual([spawn for spawn in use["spawns"] if not re.fullmatch(r"M[-\d. MmLlHhVv]+z", spawn.get("d", ""))], [], name)
                self.assertTrue(all(zone["points"] >= 1 and re.fullmatch(r"M[MmLlHhVvZz0-9 .-]+", zone["d"]) for zone in use["zones"]), name)

    def test_only_drawings(self):
        """Our own lines and areas, and nothing that could be a picture."""
        for path in (WEBUI / "maps").iterdir():
            text = path.read_text()
            self.assertIsNone(re.search(r"data:|base64|\.(png|jpe?g|webp|dds)", text), path.name)
            if path.stem != "index":
                self.assertLessEqual(set(json.loads(text)), {"contours", "water", "woods", "built", "roads", "runways"}, path.name)
        for path in WEBUI.rglob("*"):
            self.assertNotIn(path.suffix.lower(), (".png", ".jpg", ".jpeg", ".webp", ".gif", ".dds"), os.fspath(path))


if __name__ == "__main__":
    unittest.main()
