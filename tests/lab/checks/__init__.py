"""The list of checks. Each says in one sentence what a server owner gets when it passes.

Write what WARHOST does, never how: the start script and the page will be replaced, and
these checks have to judge the old and the new code alike.
"""
import dataclasses
import importlib
from typing import Callable

ALL = []


@dataclasses.dataclass
class Check:
    name: str
    what: str
    suites: tuple
    limit: int
    needs_old: bool
    run: Callable


def check(name, what, suites=("release",), limit=180, needs_old=False):
    def keep(function):
        ALL.append(Check(name, what, suites, limit, needs_old, function))
        return function
    return keep


BOTH = ("quick", "release")

# tests/ui still knows the page of v1.22, and the page of 1.30 is not built yet. While this is off, a suite leaves out every
# check whose name begins with ui- and its report names them. Turn it on together with the new tests/ui.
BROWSER = False

for module in ("starting", "restarting", "switching", "mods", "upgrading", "serving", "players", "several", "browser", "long_runs"):
    importlib.import_module(f"checks.{module}")
