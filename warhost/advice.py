"""Hints and warnings of a start. None of them stops it."""
from warhost.base_maps import BASE_GAME_MAPS
from warhost.log import say

RED_DRAGON = "3811913066"
# Numbers of the Red Dragon pack that are known to be behind.
OLD_RED_DRAGON = (f"{RED_DRAGON}/0", f"{RED_DRAGON}/15")


def about_mods(mods, map_id, tags, page=True):
    """The game server does not log a refused player. A joining game compares the number after the slash
    with Version in the mod's Config.ini. `mods` is the list with looked-up numbers left out."""
    if not mods:
        if map_id not in BASE_GAME_MAPS:
            say(f"warning: Workshop Mod List is empty and Map {map_id} is not a base-game scenario. Only a base-game map runs with no workshop mod. "
                "Turn that pack on in the WebUI, or set the map to a base-game ID such as _2x2_Hesse_2vs2_CONQ. warno-server still starts.")
        if tags:
            say(f"note: Workshop Mod Tags is {tags} and Workshop Mod List is empty. The tags are written. They label the server in the browser "
                "and do not select modded content.")
        return
    entries = mods.split("-")
    if not map_id.startswith("RDPort_") and any(entry.partition("/")[0] == RED_DRAGON for entry in entries):
        say(f"warning: Map {map_id} is not a Red Dragon scenario, and Workshop Mod List contains the Red Dragon map pack {RED_DRAGON}. "
            "Players without that mod cannot join. Turn that mod off in the WebUI. warno-server still starts with the mod listed.")
        return
    for entry in entries:
        if entry in OLD_RED_DRAGON:
            on_the_page = "Let this mod follow Steam on the page, or remove" if page else "Remove"
            say(f"warning: Workshop Mod List contains {entry}. That pin is behind the Red Dragon pack. {on_the_page} /{entry.partition('/')[2]} from "
                "ModList in variables.ini, then restart. warno-server still starts and logs nothing about the rejected join.")


def port_in_use(port):
    return f"Game port {port} is already in use by another container or program. Stop that one, because players and Eugen's server need this port."
