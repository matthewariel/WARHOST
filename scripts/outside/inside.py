"""Runs inside the image that is out: asks Steam with WARHOST's own code, and lists the maps of each pack.

  docker run ... --entrypoint python3 IMAGE -B - --mods ID ID --packs ID ID < scripts/outside/inside.py

The last line is the answer as JSON. The game server is never started here, see ask.py.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading

APP = "1611600"
LISTING = 150  # seconds for the list of files of one pack. All of them have to fit into WHOLE of ask.py


def versions(ids):
    """What the check does that a running server makes every 30 minutes, for mods it knows nothing of yet."""
    from warhost import mods, steam

    class Listening(steam.Steam):
        """Keeps why a download failed, which a server only says in its log, and whether that was the mod or Steam."""
        def __init__(self, *args):
            super().__init__(*args)
            self.said, self.silent = {}, set()

        def config(self, mod, *args, **more):
            self.said[mod] = super().config(mod, *args, **more)
            if self.no_downloads:
                self.silent.add(mod)
            return self.said[mod]

    with tempfile.TemporaryDirectory() as folder:
        asked = Listening(folder, dict(os.environ), threading.Event())
        found = mods.look_again(asked, ids, {})
    if found is None:
        return {}
    answer = {}
    for mod, about in found.items():
        said, shown = asked.said.get(mod), "title" in about
        # `away`: Steam went silent at this mod or before it, so nothing is known about the mod itself.
        answer[mod] = {"shown": shown, "title": about.get("title", ""), "version": about.get("version", ""), "built_for": about.get("built_for", ""),
                       "problem": about.get("note", ""), "asked": said is not None, "away": shown and (said is None or mod in asked.silent)}
        if said is not None and said.problem:
            answer[mod].update(problem=said.problem, log=list(said.log))
    return answer


def setups(pack):
    """The names of a pack's setups, from its list of files. Nothing of it is downloaded."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            done = subprocess.run(["DepotDownloader", "-app", APP, "-pubfile", pack, "-manifest-only", "-dir", folder], cwd=folder, timeout=LISTING,
                                  capture_output=True, text=True, errors="replace", env={**os.environ, "HOME": folder, "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1"})
        except (subprocess.TimeoutExpired, OSError) as problem:
            return {"problem": f"The list of files did not come ({type(problem).__name__})."}
        files = [line for path in pathlib.Path(folder).glob("manifest_*.txt") for line in path.read_text(errors="replace").splitlines()]
        if not files:
            return {"problem": "Steam gave no list of files.", "log": (done.stdout + done.stderr).strip().splitlines()[-5:]}
        # Size, chunks, SHA, flags and the name. The game's own separator may be either one.
        found = {name[1] for line in files if (name := re.search(r"\sScenarios[/\\]([^/\\]+)_Details\.dat$", line))}
        return {"setups": sorted(found)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mods", nargs="*", default=[])
    parser.add_argument("--packs", nargs="*", default=[])
    options = parser.parse_args()
    sys.path.insert(0, os.environ.get("OUTSIDE_SERVER", "/server"))
    answer = {"mods": {}, "maps": {}, "problem": ""}
    try:
        answer["mods"] = versions(options.mods) if options.mods else {}
        if options.mods and not answer["mods"]:
            answer["problem"] = "Steam did not say when the mods were updated."
    except Exception as problem:  # whatever it is, the owner has to hear of it, and the lists of files can still be read
        answer["problem"] = f"WARHOST's own code stopped with {type(problem).__name__}: {problem}"
    answer["maps"] = {pack: setups(pack) for pack in options.packs}
    print("\n" + json.dumps(answer))


if __name__ == "__main__":
    main()
