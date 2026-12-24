"""The page's own files. Only the names listed here can be asked for."""
import gzip
import hashlib
from typing import NamedTuple

NAMES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    # Sets the chosen colours before the first paint. The page may not hold a script itself, see POLICY in answers.py.
    "/look.js": ("look.js", "text/javascript; charset=utf-8"),
    "/sheets.js": ("sheets.js", "text/javascript; charset=utf-8"),
    "/scenarios.json": ("scenarios.json", "application/json"),
}


class File(NamedTuple):
    kind: str
    plain: bytes
    zipped: bytes
    tag: str


def load(folder):
    """Address -> File, for all that are there. Read once at the start, so that no address ever becomes a path."""
    listed = {address: (folder / name, kind) for address, (name, kind) in NAMES.items()}
    for font in sorted((folder / "fonts").glob("*.woff2")):
        listed[f"/fonts/{font.name}"] = (font, "font/woff2")
    found = {}
    for address, (path, kind) in listed.items():
        if path.is_file():
            plain = path.read_bytes()
            # A font is packed already.
            zipped = b"" if kind.startswith("font/") else gzip.compress(plain, 6, mtime=0)
            found[address] = File(kind, plain, zipped, hashlib.sha256(plain).hexdigest()[:20])
    return found
