"""Hints and warnings of a start. None of them stops it."""
from warhost.base_maps import BASE_GAME_MAPS
from warhost.form import LAST_GAME_PORT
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


def next_container(form, page_port, others=()):
    """How to set up one more server on this host. `others` are the ones the page has met there, those that are off included."""
    page = _free(page_port, 65535, {other.get("port") for other in others})
    game = _free(form.port, LAST_GAME_PORT, {other.get("game_port") for other in others})
    ports = f"{f'Game Port {game}' if game else 'a free Game Port'}, {f'WebUI Port {page}' if game and page else 'a free WebUI Port'}"
    if not form.unraid:
        say(f"Next container on this host: {ports}, a settings folder of its own, and a different server name in the WebUI.")
        return
    settings = f"settings folder /mnt/user/appdata/warno/{game}/settings" if game else "its own settings folder"
    button = f"set WebUI to http://[IP]:[PORT:{page}]/" if game and page else "set WebUI to that WebUI Port"
    say(f"Next container on this host: {ports}, {settings}, and a different server name in the WebUI. "
        f"In Advanced View, {button} so the Docker button opens that page.")


def _free(port, last, taken):
    """The number after `port` that no other server here has, or None."""
    return next((number for number in range(port + 1, last + 1) if number not in taken), None) if port else None


def port_in_use(form):
    port, following = form.port, form.next_port
    if following and form.unraid:
        what_to_do = (f"Set this container's Game Port to {following}, forward {following} as TCP and UDP, and set Settings Folder to "
                      f"/mnt/user/appdata/warno/{following}/settings. Give it a different Server Name in the WebUI.")
    else:
        what_to_do = "Pick a free Game Port, forward it as TCP and UDP, and give this container its own settings folder and a Server Name in the WebUI."
    return f"Game port {port} is already in use. {what_to_do} Players join by Server Name."
