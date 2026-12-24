#!/usr/bin/env python3
"""Stands in for docker: "in the image" is this repository, with the stand-in for Steam. Every command is written down beside it."""
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).parent
args = sys.argv[1:]
with open(HERE / "docker.log", "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if args[0] == "run":
    done = subprocess.run([sys.executable, *args[args.index("python3") + 1:]], env={**os.environ, "OUTSIDE_SERVER": (HERE / "server").read_text()}).returncode
    steam = json.loads((HERE / "steam.json").read_text())
    (HERE / "steam.json").write_text(json.dumps({**steam, "away": max(0, steam["away"] - 1)}))
    sys.exit(done)
