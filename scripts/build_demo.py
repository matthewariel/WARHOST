#!/usr/bin/env python3
"""Put the demo together: the page without a server, for GitHub Pages.

    python3 scripts/build_demo.py FOLDER [--version 1.30]

FOLDER must be new or empty. It gets

    index.html   forwards to demo/
    demo/        webui/ as it ships, with demo/new/ in demo/example/ to answer its requests
    old/         demo/old/ as it is, the page of WARHOST 1.22

It works from any sub folder and asks no other address for anything. The page itself is not changed for it: here its
own addresses lose their leading slash, and four lines come into index.html.
"""
import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from webui import files  # noqa: E402
from webui.answers import POLICY  # noqa: E402

# An address of the page at the start of a quoted text: "/app.css", "/js/main.js", "/api/servers".
OWN_ADDRESS = re.compile(r"""(["'`])/(?=(?:%s)\b)""" % "|".join([*(re.escape(name[1:]) for name in files.NAMES if name != "/"), *files.FOLDERS, "api"]))
# What must not be left over. After a plus it is only the end of an address: "api/s/" + port + "/state".
ANY_ADDRESS = re.compile(r"""(?:(?<!\+ )["'`]|url\()/[A-Za-z][^"'`)\s]*|https?://(?!www\.w3\.org/2000/svg)[^"'`)\s]+""")
CHARSET, SCRIPT = '<meta charset="utf-8">', '<script type="module" src="js/main.js"></script>'
FORWARD = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="0; url=demo/">
<title>WARHOST demo</title>
<p><a href="demo/">Open the demo of WARHOST</a></p>
</html>
"""


class CannotBuild(Exception):
    pass


def with_relative_addresses(name, text):
    text = OWN_ADDRESS.sub(r"\1", text)
    left = ANY_ADDRESS.search(text)
    if left:
        raise CannotBuild(f"{name} names {left[0]}, which would lead out of the demo.")
    return text


def with_the_example(html, version):
    """The page's own content policy goes in as well, so that the browser itself lets nothing out of the folder."""
    policy = "; ".join(part for part in POLICY.split("; ") if not part.startswith("frame-ancestors"))  # that one only works as a header
    top = f'{CHARSET}\n<meta http-equiv="Content-Security-Policy" content="{policy}">\n<meta name="warhost-version" content="{version}">'
    last = f'<link rel="stylesheet" href="example/bar.css">\n<script type="module" src="example/main.js"></script>\n{SCRIPT}'
    for old, new in ((CHARSET, top), (SCRIPT, last)):
        if html.count(old) != 1:
            raise CannotBuild(f"webui/index.html must have this line once: {old}")
        html = html.replace(old, new)
    return html


def build(folder, version):
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise CannotBuild(f"{folder} is not empty.")
    made = {"index.html": FORWARD.encode()}
    for address, file in files.load(ROOT / "webui").items():
        name, content = address[1:] or "index.html", file.plain
        if not file.kind.startswith(("font/", "application/json", "image/")):
            text = with_relative_addresses(name, content.decode())
            content = (with_the_example(text, version) if name == "index.html" else text).encode()
        made[f"demo/{name}"] = content
    for source, place in ((ROOT / "webui/fonts", "demo/fonts"), (ROOT / "demo/new", "demo/example"), (ROOT / "demo/old", "old")):
        # The fonts are in already. Whoever passes them on must pass their licences on, too.
        made.update({f"{place}/{path.name}": path.read_bytes() for path in source.glob("OFL-*.txt" if place == "demo/fonts" else "*")})
    for name, content in made.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=pathlib.Path)
    parser.add_argument("--version", default="1.30", help="the WARHOST version the demo shows")
    chosen = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]{1,2}", chosen.version):
        parser.error("--version must look like 1.30")
    try:
        build(chosen.folder, chosen.version)
    except CannotBuild as problem:
        print(f"build_demo.py: {problem}", file=sys.stderr)
        return 1
    print(f"The demo is in {chosen.folder}. To look at it: python3 -m http.server --directory {chosen.folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
