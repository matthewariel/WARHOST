"""What WARHOST's lists say today, read from a folder with the repository in it."""
import json
import pathlib
import re
from typing import NamedTuple


class Listed(NamedTuple):
    id: str
    name: str          # as the page shows it
    title: str         # as Steam does, from the README's table
    version: str
    built_for: str
    setups: tuple      # empty for a mod without maps of its own


class Lists(NamedTuple):
    game: str          # the WARNO version they were checked for
    game_name: str
    mods: dict         # id: Listed


def read(root):
    data = json.loads(pathlib.Path(root, "webui/scenarios.json").read_text(encoding="utf-8"))
    titles = {mod: title for title, mod in re.findall(r"^\| \[([^\]]+)\]\(\S+\?id=(\d+)\)", pathlib.Path(root, "README.md").read_text(encoding="utf-8"), re.M)}
    mods = {}
    for entry in [*data["groups"], *data["mods"]]:
        mod, _, version = entry["modList"].partition("/")
        if mod:
            mods[mod] = Listed(mod, entry["name"], titles.get(mod, entry["name"]), version, entry["builtFor"], tuple(one["id"] for one in entry.get("scenarios", [])))
    return Lists(data["game"]["version"], data["game"]["update"], mods)
