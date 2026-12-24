"""The page's own files. Only the names listed here can be asked for."""
import gzip
import hashlib
from typing import NamedTuple

SCRIPT, STYLE, JSON = "text/javascript; charset=utf-8", "text/css; charset=utf-8", "application/json"

NAMES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", STYLE),
    "/themes.css": ("themes.css", STYLE),
    # Sets the chosen colours before the first paint. The page may not hold a script itself, see POLICY in answers.py.
    "/look.js": ("look.js", SCRIPT),
    "/scenarios.json": ("scenarios.json", JSON),
}
# Folder -> (ending, kind). Everything in them with that ending belongs to the page.
FOLDERS = {
    "js": (".js", SCRIPT),
    "maps": (".json", JSON),
    "icons": (".svg", "image/svg+xml"),
    "fonts": (".woff2", "font/woff2"),
}


class File(NamedTuple):
    kind: str
    plain: bytes
    zipped: bytes
    tag: str


def load(folder):
    """Address -> File, for all that are there. Read once at the start, so that no address ever becomes a path."""
    listed = {address: (folder / name, kind) for address, (name, kind) in NAMES.items()}
    for name, (ending, kind) in FOLDERS.items():
        for path in sorted((folder / name).glob(f"*{ending}")):
            listed[f"/{name}/{path.name}"] = (path, kind)
    found = {}
    for address, (path, kind) in listed.items():
        if path.is_file():
            plain = path.read_bytes()
            # A font is packed already.
            zipped = b"" if kind.startswith("font/") else gzip.compress(plain, 6, mtime=0)
            found[address] = File(kind, plain, zipped, hashlib.sha256(plain).hexdigest()[:20])
    return found
