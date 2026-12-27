"""Splits a suite over several machines. Each check is in exactly one part."""

# About how many seconds the slow checks take: from runs on 2026-12-27, and those with a browser from 2026-12-24, where ui-load and
# ui-set-up are guesses. A wrong number costs time and never a check. The others count as USUAL.
USUAL = 7
SECONDS = {"ui-lists": 97, "new-mods-steam-hangs": 78, "mod-update-while-running": 76, "stop-when-empty": 74,
           "restart-when-empty": 68, "eugen-unreachable": 62, "players-in-log": 51, "stop-when-empty-and-someone-comes": 46,
           "eight-mods-steam-hangs": 45, "disks-can-sleep": 45, "idle-cost": 43, "two-folders-one-port": 39, "full-disk": 39,
           "old-one-still-runs": 38, "game-dies": 38, "ui-stop-with-people": 33, "stub-matches-real": 33, "port-comes-free": 32,
           "ui-next-map": 26, "five-at-once": 26, "several-become-one": 25, "sign-in": 23, "ui-looks": 23, "ui-mod-update": 19,
           "ui-gone-and-back": 18, "page-comes-back": 18, "first-start": 18, "wrong-login": 17, "ui-five-servers": 16, "ui-accessibility": 16,
           "ui-set-up": 15, "ui-load": 14, "ui-failed-start": 14, "old-mount-as-before": 14, "mods-looked-up-for-the-page": 14,
           "auto-start-after-update": 13, "shared-folder": 13, "new-install-stays-off": 12, "stop-and-start": 12, "auto-start-decides": 11}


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
