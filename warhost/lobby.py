"""The lobby as the page sees it, read from variables.ini and params_for_ai.json and written back.

Plain functions from text to text. PID 1 calls them, and never trusts what the page sends.

A lobby is a dictionary with these fields. Numbers are numbers when they come from here, and may be text when they come in.

    serverName, map, gameType, combatRule, initMoney, timeLimit, scoreLimit, incomeRate, upkeep
    players, team, minPlayers     size of the lobby, players per team, and how many it takes to start
    mods                          the ids that are on. Their Version numbers are PID 1's business
    setup                         "pvp", or "pve" for players against AI
    humanSide                     1 when people play the first side of gameType, 2 for the second. The computer has the other
    decks                         {"0": [{name, deckContent, iaLevel}], "1": []}, by side. Side 0 is the first one
    ai                            only from here: how many computer players such a lobby opens with
    other                         only from here: {players, team, minPlayers} of the setup that is not in use, or null
"""
import json
import unicodedata

from warhost import ini, mods
from warhost.form import is_number
from warhost.log import Refused

DEFAULT_NAME = "WARHOST - Default Server Name"
DEFAULT_MAP = "_2x2_Hesse_2vs2_CONQ"
SEED = f"""\
ServerName = {DEFAULT_NAME}
NbMaxPlayer = 4
NbMinPlayer = 2
MaxTeamSize = 2
GameType = 0
CombatRule = 2
Map = {DEFAULT_MAP}
MapRotationType = 0
InitMoney = 750
TimeLimit = 1200
ScoreLimit = 2000
WarmupCountdown = 60
LoadingTimeMax = 120
DeploiementTimeMax = 120
DebriefingTimeMax = 60
DeltaMaxTeamSize = 0
IncomeRate = 3
Upkeep = 0
AllowObservers = 1
ObserverDelay = 120
"""

# Field -> (name in variables.ini, what Eugen's server takes when the line is missing, what the page offers).
RULES = {
    "gameType": ("GameType", 0, (0, 1, 2, 3)),
    "combatRule": ("CombatRule", 2, (1, 2)),
    "initMoney": ("InitMoney", 750, (500, 750, 1000, 1500, 2000, 2500, 3000)),
    "timeLimit": ("TimeLimit", 1200, (1200, 1800, 2400, 3600, 0)),
    "scoreLimit": ("ScoreLimit", 2000, (1000, 2000, 4000)),
    "incomeRate": ("IncomeRate", 3, (0, 1, 2, 3, 4, 5)),
    "upkeep": ("Upkeep", 0, (0, 5, 7)),
}
SIZES = {"players": ("NbMaxPlayer", 20), "team": ("MaxTeamSize", 10), "minPlayers": ("NbMinPlayer", 10)}
SHOWN = {"ServerName", "Map", "ModList", "ModTagList", "CoopVsAI", *(rule[0] for rule in RULES.values()), *(size[0] for size in SIZES.values())}
# WARHOST's own first lobby has these, so the page does not call them unknown.
KNOWN = SHOWN | {key for key in ini.read(SEED)[0]}
LARGEST = 20
MOST_DECKS, MOST_MODS = 50, 50


def refuse(message):
    raise Refused(message)


# Reading


def number(values, key, default):
    text = values.get(key, "")
    return int(text) if is_number(text) and len(text) < 10 else default


def readable(text):
    """Bytes that are not UTF-8 come from an older Windows editor, so they are read as one would have meant them."""
    try:
        text.encode()
        return text
    except UnicodeEncodeError:
        return text.encode("utf-8", "surrogateescape").decode("cp1252", "replace")


def wants_ai(values):
    return (values.get("CoopVsAI") or "0") != "0"


def against_ai(values):
    """The two values the page can show. Eugen's server also takes others."""
    return number(values, "CoopVsAI", 0) in (1, 2)


def ai_is_off(values, raw_decks):
    """Whether the lobby is set against AI and Eugen's server will turn that off, because a side has no deck.

    He reads files that are no strict JSON, with // comments for example. Such a file counts as one with decks.
    """
    decks = parse_decks(raw_decks)
    if decks is None and (raw_decks or "").strip():
        return False
    return wants_ai(values) and not all(sides_with_decks(decks).values())


def counts_ai(values, raw_decks):
    """Whether the server's number of players has computer players in it. AutoFillAI fills empty places with them."""
    return wants_ai(values) and not ai_is_off(values, raw_decks) or (values.get("AutoFillAI") or "0") != "0"


def ai_players(players):
    """Measured: the lobby opens with as many computer players as it has places, but Eugen's server keeps one of 20 free."""
    return min(players, LARGEST - 1)


def parse_decks(raw):
    """params_for_ai.json as {"0": list, "1": list} with everything in it, or None when it is not that."""
    try:
        data = json.loads(raw or "")
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(side, []), list) for side in "01"):
        return None
    return {**data, "0": data.get("0", []), "1": data.get("1", [])}


def plays(row):
    """Whether Eugen's server takes this deck. Measured: the name does not matter, and a strength below 0 or above 6 does."""
    if not isinstance(row, dict) or not isinstance(row.get("deckContent"), str) or not row["deckContent"].strip():
        return False
    return type(row.get("iaLevel")) is int and 0 <= row["iaLevel"] <= 6


def sides_with_decks(decks):
    """{"0": whether that side has a deck the server takes, "1": the same}. Also counts the decks the page cannot show."""
    return {side: any(plays(row) for row in (decks or {}).get(side, [])) for side in "01"}


def shown_deck(row):
    """One deck as the page shows it, or None when it cannot. Eugen's own file has decks without a name."""
    if not isinstance(row, dict):
        return None
    name, code, level = row.get("name", ""), row.get("deckContent"), row.get("iaLevel")
    if not isinstance(name, str) or not isinstance(code, str) or type(level) is not int:
        return None
    try:
        return checked_deck({"name": name, "deckContent": code, "iaLevel": level})
    except Refused:
        return None


def with_shown(rows):
    """[(the deck as the page shows it or None, the row itself)] of one side."""
    result, count = [], 0
    for row in rows:
        deck = shown_deck(row) if count < MOST_DECKS else None
        count += deck is not None
        result.append((deck, row))
    return result


def shown_decks(decks):
    return {side: [deck for deck, _ in with_shown((decks or {}).get(side, [])) if deck] for side in "01"}


def human_side(values, has_decks, remembered):
    """Measured: CoopVsAI = 1 puts the computer on side 0, so people have the second side, and 2 the other way round."""
    if not against_ai(values):
        return remembered.get("humanSide") if remembered.get("humanSide") in (1, 2) else 1
    side = 2 if number(values, "CoopVsAI", 0) == 1 else 1
    computer, people = ("0", "1") if side == 2 else ("1", "0")
    # The page of v1.22 had the two mixed up and asked for one side's decks only. Its lobbies never worked. This is what it meant.
    if has_decks[people] and not has_decks[computer]:
        side = 3 - side
    return side


def read(text, raw_decks, remembered=None):
    """The lobby in these two files. `remembered` is other_setup from warhost.json."""
    remembered = remembered or {}
    values, _ = ini.read(SEED if text is None else text)
    decks = parse_decks(raw_decks)
    # Cut, so that a file somebody has ruined cannot make an answer the page does not take.
    lobby = {"serverName": readable(values.get("ServerName", ""))[:500], "map": readable(values.get("Map", ""))[:500]}
    lobby.update({field: number(values, key, default) for field, (key, default, _) in RULES.items()})
    lobby.update({field: number(values, key, default) for field, (key, default) in SIZES.items()})
    lobby["mods"] = list(dict.fromkeys(mod for mod, _ in mods.split(values.get("ModList", ""))))
    lobby["setup"] = "pve" if against_ai(values) else "pvp"
    lobby["humanSide"] = human_side(values, sides_with_decks(decks), remembered)
    lobby["decks"] = shown_decks(decks)
    lobby["ai"] = 0 if ai_is_off(values, raw_decks) else ai_players(lobby["players"])
    lobby["other"] = {field: remembered[field] for field in SIZES} if all(field in remembered for field in SIZES) else None
    return lobby


def why_no_ai(text, raw_decks, page=True):
    """A sentence for a lobby that is set against AI and opens without it, or "". The page of v1.22 saved such lobbies."""
    values, _ = ini.read(SEED if text is None else text)
    if not against_ai(values) or not ai_is_off(values, raw_decks):
        return ""
    one_side = any(sides_with_decks(parse_decks(raw_decks)).values())
    repair = ("Give each side a deck in params_for_ai.json." if not page else "Press Save and restart to repair it." if one_side else
              "Add a deck for the computer, then press Save and restart.")
    return f"This server is set to play against AI, but Eugen's server turns the AI off, because {'one side has' if one_side else 'the sides have'} no deck. {repair}"


def kept_unseen(text, raw_decks):
    """What the page keeps but does not show, in a sentence or two. "" when there is nothing."""
    text = SEED if text is None else text
    values, repeated = ini.read(text)
    notes, broken = [], ini.broken_lines(text)
    if broken or repeated:
        what = [f"line {number} cannot be read" for number in broken[:3]] + [f"{readable(key)[:40]} is there more than once" for key in sorted(repeated)[:3]]
        notes.append(f"variables.ini has a mistake that stops Eugen's server: {', '.join(what)}. The next save turns such lines into comments.")
    odd = mods.odd_parts(values.get("ModList", ""))
    if odd:
        notes.append(f"ModList in variables.ini has a part that cannot be read: {readable(odd[0])[:60] or 'an empty one'}. It stays until you change the mods here.")
    if wants_ai(values) and not against_ai(values):
        notes.append(f"CoopVsAI is {readable(values['CoopVsAI'])[:20]}, which this page cannot show. It stays until you change the setup.")
    if no_ai := why_no_ai(text, raw_decks):
        notes.append(no_ai)
    unknown = sorted(readable(key)[:40] for key in values if key not in KNOWN)
    if unknown:
        notes.append(f"variables.ini has settings this page keeps but does not show: {', '.join(unknown[:8])}{' and more' if len(unknown) > 8 else ''}.")
    if number(values, "MapRotationType", 0):
        notes.append("Map rotation is on, so Eugen's server takes its maps from maps.txt and not the map chosen here.")
    decks = parse_decks(raw_decks)
    if decks is None and (raw_decks or "").strip():
        notes.append("params_for_ai.json cannot be read, so its decks are not shown. It stays as it is until you save other decks, and then a copy is kept.")
    elif decks and sum(len(decks[side]) for side in "01") > sum(map(len, shown_decks(decks).values())):
        notes.append("params_for_ai.json has decks this page keeps but does not show.")
    return " ".join(notes)


# Saving


def whole(value, what):
    """A whole number from the page, as a number or as text."""
    if type(value) is int:
        return value
    if isinstance(value, str) and is_number(value.strip()) and len(value.strip()) < 10:
        return int(value)
    return refuse(f"{what} must be a whole number.")


def between(value, low, high, what):
    found = whole(value, what)
    return found if low <= found <= high else refuse(f"{what} must be from {low} to {high}.")


def one_line(value, what, limit):
    if not isinstance(value, str) or not value.strip():
        refuse(f"{what} is empty.")
    if len(value) > limit:
        refuse(f"{what} is longer than {limit} characters.")
    if any(char != "\t" and unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") for char in value):
        refuse(f"{what} has a line break or another character the server cannot take.")
    return value.strip()


def quoted(name):
    """Eugen's server stops at the first line on [ ] or =, and cuts the name at ; unless it is in quotes."""
    return f'"{name}"' if any(char in "[]=;" for char in name) else name


def server_name(value, stored):
    name = one_line(value, "Server name", 64)
    # The server reads a double quote inside a plain name, but not at the start of one, and not inside a name
    # that needs quotes itself. A name that is in the file already and starts with one stays saveable.
    if '"' in name and ((name[0] == '"' and name != stored) or quoted(name) != name):
        refuse('Server name cannot start with ", or have " together with [ ] = or ;.')
    return name


def checked_map(value, stored, chosen, catalog):
    """Any map of this image's lists, the one in the file already, or any with a mod whose maps nobody here knows."""
    if value == stored:
        return value
    name = one_line(value, "Map", 100)
    if name in catalog.maps:
        return name
    if not all(char.isascii() and (char.isalnum() or char in "_-.") for char in name) or not any(mod not in catalog.mods for mod in chosen):
        refuse("Map must be a scenario ID from the list.")
    return name


def checked_mods(value):
    if not isinstance(value, list) or len(value) > MOST_MODS or not all(isinstance(mod, str) and is_number(mod) and len(mod) <= 20 for mod in value):
        refuse("The list of Workshop mods cannot be read.")
    if len(set(value)) != len(value):
        refuse("A Workshop mod is in the list twice.")
    return value


def checked_deck(row):
    if not isinstance(row, dict):
        refuse("A deck cannot be read.")
    name, code = row.get("name") or "", row.get("deckContent")
    if name:
        name = one_line(name, "A deck name", 64)
    code = one_line(code, "A deck code", 2000)
    if any(char.isspace() for char in code):
        refuse("A deck code must be one word, without spaces.")
    return {"name": name, "deckContent": code, "iaLevel": between(row.get("iaLevel"), 0, 6, "The strength of a deck")}


def checked_decks(value):
    if not isinstance(value, dict) or not all(isinstance(value.get(side, []), list) for side in "01"):
        refuse("The decks cannot be read.")
    if any(len(value.get(side, [])) > MOST_DECKS for side in "01"):
        refuse(f"Each side can have at most {MOST_DECKS} decks.")
    return {side: [checked_deck(row) for row in value.get(side, [])] for side in "01"}


def merged_decks(there, wanted):
    """`wanted` in the page's order, each as it stands in the file already where it does. What the page never saw keeps its place."""
    return {**there, **{side: merged_side(with_shown(there[side]), wanted[side]) for side in "01"}}


def merged_side(known, wanted):
    left, result = [(deck, row) for deck, row in known if deck], []
    for new in wanted:
        at = next((place for place, (deck, _) in enumerate(left) if deck == new), None)
        result.append({name: value for name, value in new.items() if value != ""} if at is None else left.pop(at)[1])
    for place, (deck, row) in enumerate(known):
        if not deck:
            result.insert(place, row)
    return result


def filled_decks(decks, computer, sample):
    """Measured: Eugen's server wants a deck on both sides, or it turns the AI off without a word to anybody."""
    people = "1" if computer == "0" else "0"
    has_decks = sides_with_decks(decks)
    if not has_decks[computer]:
        refuse("Players against AI needs a deck for the computer.")
    if has_decks[people]:
        return decks
    spare = shown_decks(parse_decks(sample))[people]
    if not spare:
        refuse("Eugen's server wants a deck on both sides, also on the one people play. Add one there too.")
    return {**decks, people: [*({**deck, "name": "Eugen's sample deck"} for deck in spare), *decks[people]]}


def mod_list(chosen, there, pins, known_version, looked_up):
    """ModList for these ids. One that is on already stays as it is. A new one gets its pin, or its number at the next start.

    Without `looked_up` nothing at a start fills numbers in, so there a new mod gets the newest one known.
    """
    numbers = dict(mods.split(there))
    entries = []
    for mod in chosen:
        number_now = numbers[mod] if mod in numbers else pins.get(mod, "")
        if mod not in numbers and not number_now and not looked_up:
            number_now = known_version(mod)
            if not number_now:
                refuse(f"The Version of Workshop item {mod} is not known, and with Write Config From Form off no start looks it up. "
                       f"Write it into ModList in variables.ini as {mod}/<Version from that mod's Config.ini>.")
        entries.append((mod, number_now))
    return mods.join(entries)


def save(new, text, raw_decks, catalog, sample="", remembered=None, pins=None, known_version=lambda mod: "", looked_up=True):
    """What the two files become: (variables.ini, params_for_ai.json or None when it stays, other_setup). Refused when `new` cannot be."""
    if not isinstance(new, dict):
        refuse("The page sent settings that cannot be read.")
    remembered = remembered or {}
    text = SEED if text is None else text
    now, (values, _) = read(text, raw_decks, remembered), ini.read(text)
    # A field the page did not send stays as it is.
    given = {**{name: now[name] for name in now if name not in ("ai", "other")}, **new}
    if given["setup"] not in ("pvp", "pve"):
        refuse("Setup must be players against players or players against AI.")
    ai = given["setup"] == "pve"

    want, spelled = {"ServerName": quoted(server_name(given["serverName"], now["serverName"]))}, ini.spelled(text, "ServerName")
    if ini.unquoted(want["ServerName"]) == ini.unquoted(spelled) and not ini.needs_quotes(spelled):
        # The same name in the file's own spelling. One that stops the server gets its quotes all the same.
        want["ServerName"] = spelled
    chosen = checked_mods(given["mods"])
    want["Map"] = checked_map(given["map"], now["map"], chosen, catalog)
    if want["Map"] == now["map"]:
        want["Map"] = values.get("Map", "")
    for field, (key, _, offered) in RULES.items():
        found = whole(given[field], key)
        if found not in offered and found != now[field]:
            refuse(f"{key} cannot be {found}.")
        want[key] = found
    place = catalog.maps.get(want["Map"])
    if place and place.rule != want["CombatRule"]:
        refuse(f"That map is {'Destruction' if place.rule == 1 else 'Conquest'} only.")
    if place and place.pack and place.pack not in chosen:
        refuse(f"That map needs the mod {catalog.name(place.pack)}. Turn it on, or pick another map.")
    sizes(given, now, want, ai)

    # Mods the owner did not touch keep their line, also one that this page cannot read as a whole.
    want["ModList"] = (values.get("ModList") if chosen == now["mods"] else
                       mod_list(chosen, values.get("ModList", ""), pins or {}, known_version, looked_up) or None)
    want["ModTagList"] = catalog.tags(chosen, values.get("ModTagList", "")) or None
    keeps_ai = same_ai(given, now, raw_decks)
    remembered = other_setup(given, now, values, want, ai, keeps_ai, remembered)
    decks = None if keeps_ai else new_decks(given, now, raw_decks, ai, sample)
    return written(ini.mended(text), want), decks, remembered


def same_ai(given, now, raw_decks):
    """Whether the save says nothing new about setup, sides and decks, so that CoopVsAI and the decks stay as they are.

    Except for a lobby against AI with decks on one side only: any save repairs that, see human_side().
    """
    side = between(given["humanSide"], 1, 2, "The side people play")
    if (given["setup"], side, checked_decks(given["decks"])) != (now["setup"], now["humanSide"], now["decks"]):
        return False
    return now["setup"] == "pvp" or len(set(sides_with_decks(parse_decks(raw_decks)).values())) == 1


def sizes(given, now, want, ai):
    players = between(given["players"], 2 if ai else 1, LARGEST, "Max players")
    # A file by hand often leaves the team size at the server's own 10, which does no harm.
    team = between(given["team"], 1, max(players, now["team"]), "Players per team")
    # Two full teams. Against AI nobody has measured whom the server counts, so only the whole lobby is a limit there.
    room = players if ai else min(players, 2 * team)
    least = between(given["minPlayers"], 1, LARGEST, "Minimum players")
    if least > room:
        refuse(f"Minimum players is {least}, but this lobby holds only {room}{'' if ai or room == players else f', two teams of {team}'}. "
               "A match would never start.")
    want.update(NbMaxPlayer=players, MaxTeamSize=team, NbMinPlayer=least)


def other_setup(given, now, values, want, ai, keeps_ai, remembered):
    """Switching between people and AI loses nothing: the numbers of the setup that is left wait in warhost.json."""
    was_ai = now["setup"] == "pve"
    if ai and not keeps_ai:
        want["CoopVsAI"] = 1 if between(given["humanSide"], 1, 2, "The side people play") == 2 else 2
    if ai and (not keeps_ai or want["NbMaxPlayer"] != now["players"]):
        # The computer players are all on one side, so the teams must be allowed to differ.
        want["DeltaMaxTeamSize"] = ai_players(want["NbMaxPlayer"])
    elif was_ai and not ai:
        want["CoopVsAI"] = 0
        want["DeltaMaxTeamSize"] = remembered.get("difference", 0)
    result = {**remembered, "humanSide": between(given["humanSide"], 1, 2, "The side people play")}
    if ai != was_ai:
        result.update({field: now[field] for field in SIZES})
        if ai:
            result["difference"] = number(values, "DeltaMaxTeamSize", 10)
    return result if result != {"humanSide": 1} else remembered


def new_decks(given, now, raw, ai, sample):
    """The new text of params_for_ai.json, or None when nothing in it changes."""
    there = parse_decks(raw)
    wanted = checked_decks(given["decks"])
    decks = there or {"0": [], "1": []}
    if wanted != now["decks"]:
        decks = merged_decks(decks, wanted)
    elif not ai:
        return None
    if ai:
        decks = filled_decks(decks, "1" if whole(given["humanSide"], "The side people play") == 1 else "0", sample)
    return None if decks == there else json.dumps(decks, indent=2, ensure_ascii=False) + "\n"


def written(text, want):
    """Only lines whose value changes are touched, and a line is added only when the server's own default is something else."""
    values, _ = ini.read(text)
    defaults = {key: str(default) for key, default, _ in RULES.values()} | {key: str(default) for key, default in SIZES.values()}
    defaults |= {"CoopVsAI": "0", "DeltaMaxTeamSize": "10", "Map": "", "ServerName": ""}
    for key, value in want.items():
        now = values.get(key)
        if value is None:
            text = ini.put(text, key, None) if now is not None else text
        elif isinstance(value, int) and now is not None and is_number(now) and int(now) == value:
            continue
        elif str(value) != (now if now is not None else defaults.get(key)):
            text = ini.put(text, key, str(value))
    return text


def with_mod(text, mod, version):
    """variables.ini with this number behind a mod that is on. "" lets it follow Steam again."""
    parts = mods.parts(ini.read(text)[0].get("ModList", ""))
    return ini.replace(text, "ModList", "-".join(mods.join([(mod, version)]) if (mods.entry(part) or ("",))[0] == mod else part for part in parts))
