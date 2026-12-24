"""Splits a suite over several machines. Each check is in exactly one part."""

# About how many seconds the slow checks take. A wrong number costs time and never a check. The others count as USUAL.
USUAL = 5
SECONDS = {"new-mods-steam-hangs": 92, "stop-when-empty": 90, "mod-update-while-running": 88, "eugen-unreachable": 67, "players-in-log": 60,
           "disks-can-sleep": 53, "taken-game-port": 40, "eight-mods-steam-hangs": 46, "game-dies": 40, "stub-matches-real": 36, "five-servers": 35,
           "stopped-stays-stopped": 30, "idle-cost": 23, "ui-lists": 20, "dropped-connections": 14}


def needs_browser(name):
    return name.startswith("ui-")


def split(names, count):
    """`count` lists of names that take about the same time. The browser's checks stay together, so one machine installs it."""
    browser = [name for name in names if needs_browser(name)]
    blocks = [browser] if browser else []
    blocks += [[name] for name in names if not needs_browser(name)]
    seconds = lambda block: sum(SECONDS.get(name, USUAL) for name in block)
    parts = [[] for _ in range(count)]
    for block in sorted(blocks, key=seconds, reverse=True):
        min(parts, key=seconds).extend(block)
    return [[name for name in names if name in part] for part in parts]


def share(names, part):
    """The names of one part, written as 2/4."""
    number, _, count = part.partition("/")
    if not (number.isdigit() and count.isdigit() and 1 <= int(number) <= int(count)):
        raise ValueError(f"{part} is not a part such as 2/4")
    return split(names, int(count))[int(number) - 1]
