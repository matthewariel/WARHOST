"""Splits a suite over several machines. Each check is in exactly one part."""

# About how many seconds the slow checks take, from two whole runs on 2026-12-24. A wrong number costs time and never a check.
# The others count as USUAL.
USUAL = 7
SECONDS = {"ui-lists": 97, "mod-update-while-running": 83, "new-mods-steam-hangs": 81, "stop-when-empty": 75,
           "restart-when-empty": 72, "eugen-unreachable": 69, "players-in-log": 53, "neighbour-off": 51,
           "stop-when-empty-and-someone-comes": 50, "eight-mods-steam-hangs": 47, "disks-can-sleep": 45, "idle-cost": 44,
           "full-disk": 40, "game-dies": 38, "stub-matches-real": 37, "one-sign-in": 36, "five-servers": 34,
           "port-comes-free": 34, "ui-stop-with-people": 33, "ui-switched-off": 31, "ui-next-map": 26, "sign-in": 23, "ui-looks": 23,
           "stopped-then-old-release": 22, "stopped-stays-stopped": 20, "older-neighbour": 20, "ui-mod-update": 19,
           "ui-gone-and-back": 18, "page-comes-back": 17, "ui-five-servers": 16, "ui-accessibility": 16, "ui-failed-start": 14,
           "upgrade-stuck-mod": 14, "mods-looked-up-for-the-page": 12}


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
