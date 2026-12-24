#!/usr/bin/env python3
"""Stands in for wget and DepotDownloader, whichever name it is copied to. steam.json beside it says what Steam has:

  {"mods": {id: {"updated", "title", "version", "built_for", "files": [...], "hidden", "refused", "silent"}}, "away": rounds, "silent": bool}

The answers and exit codes are the ones of the real programs, see docs/EVIDENCE.md.
"""
import json
import pathlib
import re
import sys

steam = json.loads(pathlib.Path(__file__).with_name("steam.json").read_text())
args = sys.argv[1:]
if pathlib.Path(__file__).name == "wget":
    if steam["away"] or steam["silent"]:
        sys.exit(4)
    details = []
    for mod in re.findall(r"publishedfileids%5B\d+%5D=(\d+)", " ".join(args)):
        about = steam["mods"].get(mod)
        details.append({"publishedfileid": mod, "result": 9} if not about or about.get("hidden") else {"publishedfileid": mod, "result": 1, "time_updated": about["updated"], "title": about["title"]})
    print(json.dumps({"response": {"result": 1, "publishedfiledetails": details}}))
    sys.exit()
mod, folder = args[args.index("-pubfile") + 1], pathlib.Path(args[args.index("-dir") + 1])
about = steam["mods"].get(mod)
if steam["away"]:
    sys.exit("Could not connect to Steam after 10 tries\nError: InitializeSteam failed")
if not about or about.get("hidden"):
    print(f"Unable to locate manifest ID for published file {mod}")
    sys.exit()
folder.mkdir(parents=True, exist_ok=True)
if "-manifest-only" in args:
    lines = ["Content Manifest for Depot 1611600 ", "", "          Size Chunks File SHA                                 Flags Name"]
    lines += [f"        172032      1 {'0' * 40}     0 {name}" for name in ["Config.ini", *about["files"]]]
    (folder / "manifest_1611600_1.txt").write_text("\n".join(lines) + "\n")
elif about.get("silent"):  # Steam goes away at this mod
    sys.exit("Could not connect to Steam after 10 tries\nError: InitializeSteam failed")
elif about.get("refused"):
    print(f"Encountered 401 for depot manifest {mod}. Aborting.")
    sys.exit(1)
else:
    (folder / "Config.ini").write_text(f"[Properties]\r\nName = X\r\nModGenVersion = {about['built_for']} ; do not modify\r\nVersion = {about['version']} ; Value to increment\r\n")
