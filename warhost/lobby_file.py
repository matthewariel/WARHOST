"""variables.ini: the first lobby, reading single settings, and the two lines a start may rewrite.

Every other line stays as the owner wrote it. Plain functions from text to text.
"""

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


def lines(text):
    found = text.split("\n")
    return found if found[-1] else found[:-1]


def setting(line):
    """("Map", "x") for the line "Map = x". Any other spelling is not a setting here, although Eugen's server reads more."""
    key, sign, value = line.removesuffix("\r").partition(" = ")
    return (key, value) if sign else (None, None)


def read(text):
    """All settings, and the names of those that are there more than once. The last one counts."""
    values, repeated = {}, set()
    for line in lines(text):
        key, value = setting(line)
        if key in values:
            repeated.add(key)
        if key is not None:
            values[key] = value
    return values, repeated


def shown_name(name):
    """The server name as players see it, without the quotes around it."""
    return name[1:-1] if len(name) > 1 and name[0] == name[-1] == '"' else name


def needs_quotes(name):
    """Eugen's server stops at a name with [ ] or =, unless it is in quotes. After ; it reads a comment, so
    only what stands before that can stop it. A name that works is not changed."""
    return '"' not in name and any(sign in name.partition(";")[0] for sign in "[]=")


def replace(text, key, change):
    """The text with change(value) at every line of that key."""
    result = []
    for line in lines(text):
        found, value = setting(line)
        result.append(f"{key} = {change(value)}" if found == key else line)
    return "\n".join(result) + "\n"


def with_quoted_name(text):
    return replace(text, "ServerName", lambda name: f'"{name}"')


def with_mods(text, mods):
    return replace(text, "ModList", lambda _: mods)
