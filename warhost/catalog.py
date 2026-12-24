"""webui/scenarios.json: the maps and mods this image knows, and the update of the game they were checked against."""
import json
from typing import NamedTuple

from warhost import folder
from warhost.form import is_number

TAG_WORDS = ("Gameplay", "Interface", "Maps", "Scenarios", "Music", "Sound")


class Mod(NamedTuple):
    id: str
    name: str
    author: str
    kind: str  # "maps" for a map pack, "mod" for the rest
    version: str
    tags: str
    # What the tags are when a map pack is on as well.
    tags_with_maps: str


class Map(NamedTuple):
    id: str
    players: int
    team: int
    rule: int
    pack: str


def mod_from(entry, kind):
    mod, _, version = (entry.get("modList") or "").partition("/")
    return Mod(mod, entry.get("name", ""), entry.get("author", ""), kind, version if is_number(version) else "", entry.get("modTags") or "",
               entry.get("tagsWithMapPack") or "")


class Catalog:
    def __init__(self, data):
        groups, others = data.get("groups", []), data.get("mods", [])
        self.game, self.game_name = data.get("game", {}).get("version", ""), data.get("game", {}).get("update", "")
        self.mods = {mod.id: mod for mod in [*(mod_from(group, "maps") for group in groups), *(mod_from(entry, "mod") for entry in others)] if mod.id}
        self.maps = {}
        for group in groups:
            for entry in group["scenarios"]:
                self.maps[entry["id"]] = Map(entry["id"], int(entry["players"]), int(entry["team"]), int(entry["rule"]), mod_from(group, "maps").id)

    def version(self, mod):
        """The number this image was built with, or ""."""
        return self.mods[mod].version if mod in self.mods else ""

    def name(self, mod):
        return self.mods[mod].name if mod in self.mods else ""

    def tags(self, chosen, before):
        """ModTagList for these mods: what players filter the server list by. `before` stays when this image knows none of them."""
        known = [self.mods[mod] for mod in chosen if mod in self.mods]
        if not known:
            return before if chosen else ""
        with_maps = any(mod.kind == "maps" for mod in known)
        texts = [text for mod in known if (text := mod.tags_with_maps if with_maps and mod.tags_with_maps else mod.tags)]
        if len(texts) == 1:
            return texts[0]
        words = dict.fromkeys(word for text in texts for word in text.split("-") if word)
        return "-".join([word for word in TAG_WORDS if word in words] + [word for word in words if word not in TAG_WORDS])


def load(path):
    """A list that is missing or broken must not keep a server from starting."""
    try:
        return Catalog(json.loads(folder.read_text(path) or "{}"))
    except (ValueError, TypeError, KeyError, AttributeError):
        return Catalog({})
