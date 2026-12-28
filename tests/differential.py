#!/usr/bin/env python3
"""Runs the start script of v1.22 and today's start code side by side and compares all they do.

    python3 tests/differential.py [--only TEXT] [--random N] [--seed N] [--jobs N] [--fast] [--show]

Each case is one settings folder, one form, one fake Steam and one or more starts. Both sides
get the same folder path, one after the other. Compared are the exit codes, the log on both
streams, every file with its mode and owner, which mods Steam was asked about and how each
download was started, and what Eugen's entrypoint2.sh was given: arguments, environment,
folder, umask, signals.

What is meant to differ in every case stands in INTENDED, and nowhere else. A single case that
is meant to differ says so and checks the new result instead: see DIFFERENT. The first lobby of
a new install is another one since 1.30, so the copy of v1.22 that runs here writes the new one:
see FIRST_LOBBY.

Not compared, and tested elsewhere:
- when a line is said that only today's code has (tests/start_code_test.py, tests/engine_test.py)
- the page, what it is given, and everything the owner can do on it (the same two)
- how long either side waits for a slow or silent Steam, because the fakes answer or fail at once (tests/start_code_test.py)
- a server that crashes or is refused while the page is on: v1.22 ended the container, 1.30 does not (tests/engine_test.py)

No Docker and no network. In the published image /bin/sh is dash, so run it there as well:
    docker run --rm --init --network none -v "$PWD:/repo:ro" --entrypoint python3 IMAGE -B /repo/tests/differential.py
"""
import argparse
import concurrent.futures
import difflib
import os
import pathlib
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

import control_client

REPO = pathlib.Path(__file__).resolve().parent.parent
LOGIN, KEY = "YOUR_EUGEN_LOGIN_HERE", "YOUR_EUGEN_DEDICATED_KEY_HERE"
RED_DRAGON, OSLO, RAMSTEIN, ARSENAL = "3811913066", "3474588989", "3705706772", "3415339374"
UNLISTED = "3999999998"
HESSE, JUNGLE = "_2x2_Hesse_2vs2_CONQ", "RDPort_JungleLaw_2v2_CONQ"
CACHE = "warhost-workshop-versions.txt"
# Any of these says that a server has been here, see warhost/places.py.
TRACES = ("variables.ini", "params_for_ai.json", "login.ini", CACHE, ".warhost-status.log")

# Everything that is meant to be different in every case. It is taken out of both sides before they are compared.
INTENDED = (
    # The log says which WARHOST this is, and names what is still an example from the guide.
    r"^This is WARHOST .*\n",
    r"^warning: (Eugen login|Eugen dedicated key) still has the example text\..*\n",
    # A server that died is no longer the silent end of the log, and neither is a Steam that hangs.
    r"^The dedicated server ended by itself.*\n",
    r"^Waiting for Steam to answer.*\n",
    # PID 1 watches the page itself, so what it says about the page comes at another moment.
    r"^WebUI (still )?listening .*\n",
    r"^If the Docker button opens .*\n",
    # A page port that is taken has a line of its own, and any other works.
    r"^warning: WebUI Port is still .* while Game Port is .*\n",
    # Its status file is outside the settings folder, so that disks can sleep.
    r"^argument -statusfile=.*/(settings/\.warhost-status|run/status)\n",
    # The old page needed to know the settings folder, and v1.22 told the game server too.
    r"^SETTINGS_DIR=.*/server/settings\n",
    # The folder PID 1 is in. It no longer moves into the server's one.
    r"^OLDPWD=.*\n",
    # One container has all the servers now.
    r"^Next container on this host: .*\n",
)
# The page comes before the settings now, so that a refused start leaves it up. Its lines are compared without their place.
PAGE_LINES = re.compile(r"^(?:WebUI is off|warning: WebUI ).*\n", re.M)
# Files that only one of the two leaves in the settings folder. WARHOST removes the ones of v1.22.
INTENDED_FILES = ("warhost.json", ".warhost-status", ".warhost-supervisor.pid", ".warhost-upstream.pid", ".warhost-webui.pid", ".warhost-webui.ready",
                  ".warhost-webui.log")
# What the advice after it says has changed. The page can let a mod follow, and nobody needs another container for another server.
SAME_ADVICE = re.compile(r"((?:To follow updates, remove /[0-9]+ from ModList in variables\.ini)|(?:That pin is behind the Red Dragon pack\.)"
                         r"|(?:Game port [0-9]+ is already in use)|(?:This settings folder is already used by a running container\.)).*")

# In place of the page of v1.22, which is not in this repository any more.
OLD_PAGE = """#!/bin/sh
echo 'WebUI listening on http://127.0.0.1/.'
"""

WGET = r"""#!/bin/sh
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
printf 'wget %s\n' "$*" >> "$root/calls"
for arg in "$@"; do
  case $arg in itemcount=*) ids=$(printf '%s\n' "$arg" | tr '&' '\n' | sed -n 's/^publishedfileids.*=//p') ;; esac
done
if [ -e "$root/no-answer" ]; then
  for id in $ids; do if [ ! -f "$root/$id.json" ]; then exit 4; fi; done
fi
printf '{"response":{"result":1,"publishedfiledetails":['
comma=
for id in $ids; do
  printf '%s' "$comma"
  if [ -f "$root/$id.json" ]; then cat "$root/$id.json"; else printf '{"publishedfileid":"%s","result":9}' "$id"; fi
  comma=,
done
printf ']}}'
"""

DEPOT_DOWNLOADER = r"""#!/bin/sh
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
printf 'DepotDownloader %s\n' "$*" >> "$root/calls"
while [ "$#" -gt 0 ]; do
  case $1 in
    -pubfile) id=$2; shift 2 ;;
    -dir) dir=$2; shift 2 ;;
    -filelist) list=$2; shift 2 ;;
    *) shift ;;
  esac
done
{ cat "$list"; pwd; umask; stat -c '%a' .; env | grep -v -e '^PWD=' -e '^OLDPWD=' -e '^SHLVL=' -e '^_=' | sort; } >> "$root/calls"
if [ -e "$root/saved-meanwhile" ]; then mv "$root/saved-meanwhile" "$(dirname "$(dirname "$dir")")/variables.ini"; fi
if [ -e "$root/refuse-$id" ]; then printf 'Encountered 401 for depot manifest %s. Aborting.\n' "$id"; exit 1; fi
if [ -e "$root/offline" ]; then
  printf 'one\ntwo\nConnection to Steam failed. Trying again (#10)...\nCould not connect to Steam after 10 tries\nUnable to get steam3 credentials.\nError: InitializeSteam failed\n\n'
  exit 1
fi
if [ -e "$root/$id.ini" ]; then
  mkdir -p "$dir/.DepotDownloader"
  cp -P "$root/$id.ini" "$dir/Config.ini"
  printf 'Total downloaded: 416 bytes (551 bytes uncompressed) from 1 depots\n'
  exit 0
fi
printf 'Unable to locate manifest ID for published file %s\nDisconnected from Steam\n' "$id"
"""

# Stands in for Eugen's entrypoint2.sh. It writes down all it was given, then stays until
# the case lets it go.
UPSTREAM = r"""#!/bin/sh
{
  printf 'argument %s\n' "$@"
  tr '\0' '\n' < /proc/$$/environ | grep -v -e '^_=' -e '^SHLVL=' | sort
  # Read without starting a program, because sh blocks every signal while it starts one.
  # The file is made anew for every read, so a number above that grows by one digit can swallow a line. Then it looks again.
  for try in 1 2 3 4 5 6 7 8 9; do
    blocked= ignored=
    while read -r what rest; do case $what${#rest} in SigBlk:16) blocked=$rest ;; SigIgn:16) ignored=$rest ;; esac; done < /proc/$$/status
    [ -z "$blocked" ] || [ -z "$ignored" ] || break
  done
  printf 'SigBlk: %s\nSigIgn: %s\n' "$blocked" "$ignored"
  printf 'umask %s\nfolder %s\ninput %s\n' "$(umask)" "$(readlink /proc/$$/cwd)" "$(readlink /proc/$$/fd/0)"
  read -r pid name state parent group session rest < /proc/$$/stat
  [ "$pid" = "$session" ] && [ "$pid" = "$group" ] && echo 'a session of its own'
  for link in /proc/$$/fd/*; do
    case $(readlink "$link") in *warhost.lock) echo 'holds the lock' ;; esac
  done
} >> "$STARTS" 2>&1
echo started >> "$STARTS.count"
HOLD
exit CODE
"""


class Case:
    """One comparison. `files` maps a name in the settings folder to its text, bytes, or a Link or Folder."""

    def __init__(self, name, files=None, env=None, steam=None, arguments=(), steps=(), code=0, tables=None,
                 modes=None, differs=None, without=(), hold=0.3):
        self.name, self.files, self.env, self.steam = name, files or {}, env or {}, steam or {}
        self.arguments, self.steps, self.code, self.tables = arguments, steps, code, tables or {}
        self.modes, self.differs, self.without, self.hold = modes or {}, differs, without, hold


class EndedEarly(Exception):
    """The start was refused, so the steps after it make no sense."""


class Link(str):
    pass


class Folder:
    pass


def lobby(mods=None, name="WARHOST - Default Server Name", map=HESSE, tags=None, extra=""):
    lines = [f"ServerName = {name}", "NbMaxPlayer = 4", "NbMinPlayer = 2", "MaxTeamSize = 2", f"Map = {map}"]
    if mods is not None:
        lines.append(f"ModList = {mods}")
    if tags is not None:
        lines.append(f"ModTagList = {tags}")
    return "\n".join(lines + ["InitMoney = 750"]) + "\n" + extra


def details(mod, updated):
    """What Steam answers. The description holds an escaped decoy, as a quoted changelog would."""
    return ('{"publishedfileid":"%s","result":1,"description":"Patch notes \\"time_updated\\":5","time_created":1790955484,'
            '"time_updated":%s,"visibility":0}' % (mod, updated))


def config(version, end="\n"):
    return end.join(["[Properties]", "Name = Fixture", "ModGenVersion = 201602 ; do not modify", f"Version = {version} ; Value to increment",
                     "DeckFormatVersion = 0", ""])


def published(**versions):
    """published(_123=(time, version)) puts mods on the fake Steam."""
    found = {}
    for mod, (updated, version) in versions.items():
        found[f"{mod[1:]}.json"] = details(mod[1:], updated)
        found[f"{mod[1:]}.ini"] = config(version)
    return found


AWAY = {"no-answer": "", "offline": ""}


def table(*rows):
    head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
    return head + "".join(f"{number:4}: {local} {remote} {state} 00000000:00000000 00:00000000 00000000     0        0 {number} 1 0 100\n"
                          for number, (local, remote, state) in enumerate(rows))


PAGE_ON = {"WEB_UI": "true", "WEB_PORT": "FREE"}


def written_cases():
    yield Case("first start in an empty folder")
    yield Case("first start with arguments", arguments=("--from-unraid", "two words", "", "-rcon_port=1"))
    yield Case("the server ends with an error", code=7)
    yield Case("the server ends at once", hold=0, code=3, differs="race")
    yield Case("no page", env={"WEB_UI": "false"})
    yield Case("unset page and port fields", env={"WEB_UI": None, "WEB_PORT": None, "WRITE_CONFIG": None})
    yield Case("empty page and port fields", env={"WEB_UI": "", "WEB_PORT": "", "WRITE_CONFIG": ""})
    for text in ("TRUE", "Yes", "1", "FALSE", "nO", "0", "true\n", "maybe", " true"):
        yield Case(f"write config {text!r}", env={"WRITE_CONFIG": text},
                   files={"login.ini": "mine\n", "variables.ini": lobby(), "params_for_ai.json": "{}\n"})
    for text in ("NO", "0", "maybe", "false\n"):
        yield Case(f"web ui {text!r}", env={"WEB_UI": text})

    # The form
    for name, value in (("EUGEN_LOGIN", None), ("EUGEN_LOGIN", ""), ("EUGEN_LOGIN", "two words"), ("EUGEN_LOGIN", 'quo"te'), ("EUGEN_LOGIN", "back\\slash"),
                        ("EUGEN_LOGIN", "two\nlines"), ("EUGEN_LOGIN", "carriage\rreturn"), ("EUGEN_LOGIN", "tab\tbed"),
                        ("EUGEN_DEDICATED_KEY", None), ("EUGEN_DEDICATED_KEY", "abc"), ("EUGEN_DEDICATED_KEY", "abcd"), ("EUGEN_DEDICATED_KEY", "a b c d"),
                        ("EUGEN_DEDICATED_KEY", 'quo"ted'), ("EUGEN_DEDICATED_KEY", "back\\slash"), ("EUGEN_DEDICATED_KEY", "two\nlines"),
                        ("EXPOSEDIP", "1.2.3.4 "), ("EXPOSEDIP", "1.2.3.4\n"),
                        ("EXPOSEDPORT", None), ("EXPOSEDPORT", "ten"), ("EXPOSEDPORT", "32766"), ("EXPOSEDPORT", "-5"), ("EXPOSEDPORT", "10400\n"), ("EXPOSEDPORT", "1"),
                        ("UPSTREAM_ENTRYPOINT", "relative/entrypoint2.sh"), ("UPSTREAM_ENTRYPOINT", "/nowhere/entrypoint2.sh")):
        yield Case(f"form {name} {value!r}", env={name: value})
    for name, value in (("EXPOSEDIP", None), ("EXPOSEDIP", "my.name.example"), ("EXPOSEDIP", "http://1.2.3.4"), ("EXPOSEDIP", "1.2.3.4:10400"), ("EXPOSEDIP", "300.1.1.1"),
                        ("EXPOSEDIP", "0.0.0.0"), ("EXPOSEDIP", "YOUR_PUBLIC_WAN_IP_HERE"), ("EXPOSEDIP", "192.168.1.50"), ("EXPOSEDIP", "203.0.113.010"),
                        ("EXPOSEDPORT", "0"), ("EXPOSEDPORT", "32767"), ("EXPOSEDPORT", "32768"), ("EXPOSEDPORT", "65535"), ("EXPOSEDPORT", "65536")):
        yield Case(f"form {name} {value!r}", env={name: value}, differs="form")
    yield Case("form values that need care", env={"EUGEN_LOGIN": "$HOME`id`%s*é", "EUGEN_DEDICATED_KEY": "%d$(id)'%s!*"})
    yield Case("old lobby fields", env={"SERVER_NAME": "Bad=Name", "MAP": "Jungle Law", "MOD_LIST": "none", "NB_MAX_PLAYER": "4"})
    yield Case("old lobby fields that are empty", env={"SERVER_NAME": "", "MAP": "", "COMBAT_RULE": ""})
    yield Case("foreign variables reach the server", env={"RCON": "a b=c", "WARHOST_WEBUI_KEEP": "1", "LC_ALL": "C", "UMLAUT": "é"})
    yield Case("a locale of the owner's", env={"LC_CTYPE": "C", "LANG": "C"})
    yield Case("SETTINGS_DIR from outside", env={"SETTINGS_DIR": "/somewhere", "WEB_UI": "false"})

    # The page's port
    for port, web in (("10401", "11400"), ("10400", "11400"), ("10401", "10401"), ("10401", "nope"), ("10401", "0"), ("10401", "65536"), ("10401", "65535"),
                      ("10401", ""), ("10400", "80"), ("10401", " 11401")):
        yield Case(f"game port {port}, page port {web!r}", env={"EXPOSEDPORT": port, "WEB_PORT": web, "WEB_UI": "false"})
    yield Case("the page is on and has no port", env={"EXPOSEDPORT": "10401", "WEB_PORT": "nope", "WEB_UI": "true"})
    yield Case("leading zero in the game port", env={"EXPOSEDPORT": "010400"}, differs="ports")
    yield Case("leading zero in the page port", env={"WEB_PORT": "011400"}, differs="ports")
    yield Case("game port with twenty digits", env={"EXPOSEDPORT": "99999999999999999999"}, differs="ports")

    # Taken ports. 28A0 is 10400 and 2C88 is 11400.
    here, there = "00000000:28A0", "0100007F:9999"
    yield Case("game port listens", tables={"tcp": table((there, here, "01"), (here, there, "0A"))})
    yield Case("game port listens on IPv6", tables={"tcp6": table(("0" * 32 + ":28a0", "0" * 32 + ":0000", "0a"))})
    yield Case("game port in time wait", tables={"tcp": table((here, there, "06"))})
    yield Case("game port is a remote one", tables={"tcp": table((there, here, "0A")), "udp": table((there, here, "07"))})
    yield Case("game port has a UDP socket", tables={"udp": table((here, there, "07"))})
    yield Case("odd port tables", tables={"tcp": "header 1:28A0\n\n1: x\n   \n1: 00:28A0 00:00\n", "udp": "", "udp6": f"0: {here} {there} 07\n"})
    yield Case("page off and its port taken", env={"WEB_UI": "false"}, tables={"tcp": table(("00000000:2C88", there, "0A"))})

    # What stands in the settings folder already
    kept = {"login.ini": "old\n", "variables.ini": lobby(), "params_for_ai.json": '{"0": [], "1": []}'}
    yield Case("kept files", files=kept, modes={"variables.ini": 0o640, "params_for_ai.json": 0o604})
    yield Case("kept files with the page on", files=kept, env=PAGE_ON, steps=("stop",),
               modes={"variables.ini": 0o600, "params_for_ai.json": 0o666})
    yield Case("write config off", files=kept, env={"WRITE_CONFIG": "false", "EUGEN_LOGIN": None, "EUGEN_DEDICATED_KEY": None},
               modes={"login.ini": 0o666, "variables.ini": 0o444, "params_for_ai.json": 0o400})
    yield Case("write config off with mods", files={**kept, "variables.ini": lobby("not a list")}, env={"WRITE_CONFIG": "false"})
    for gone in kept:
        yield Case(f"write config off without {gone}", files={name: text for name, text in kept.items() if name != gone}, env={"WRITE_CONFIG": "false"})
    for name in kept:
        yield Case(f"a folder named {name}", files={name: Folder()})
        yield Case(f"a link named {name}", files={name: Link("../outside"), "../outside": "untouched\n"})
        yield Case(f"a dangling link named {name}", files={name: Link("nowhere")})
        yield Case(f"a link to a folder named {name}", files={name: Link("../outside"), "../outside": Folder()})
    yield Case("write config off and links", files={"login.ini": "x\n", "variables.ini": Link("../outside"), "../outside": lobby(), "params_for_ai.json": "{}"},
               env={"WRITE_CONFIG": "false"})
    yield Case("left stage folders", files={".warhost-stage.old": Folder(), ".warhost-stage.old/login.ini": "secret\n", ".warhost-stage.link": Link("../outside"),
                                           "../outside": Folder(), "../outside/keep": "me\n", ".warhost-stage.file": "a file\n"})
    yield Case("unknown files stay", files={"admins.ini": "a\n", "sub": Folder(), "sub/file": "b\n"}, modes={"admins.ini": 0o600})
    yield Case("left run files", files={".warhost-supervisor.pid": "99999\n", ".warhost-upstream.pid": "99999\n", ".warhost-status": "GameState=0\n"})
    yield Case("a link at the status history", files={".warhost-status.log": Link("../outside"), "../outside": "untouched\n"})
    yield Case("a folder at the status history", files={".warhost-status.log": Folder()})
    yield Case("a long status history", files={".warhost-status.log": "x" * 1048576, ".warhost-status.log.1": "older\n"})
    yield Case("a long status history and a folder", files={".warhost-status.log": "x" * 1048576, ".warhost-status.log.1": Folder()})
    yield Case("a long status history and a link", files={".warhost-status.log": "x" * 1048576, ".warhost-status.log.1": Link("../outside"), "../outside": "x\n"})
    for arguments in (("-statusfile=/tmp/none/x",), ("-statusfile", "own-status"), ("-statusfile",), ("-statusfile=",), ("-statusfile", "", "x")):
        yield Case(f"status file {arguments}", arguments=arguments)

    # variables.ini
    for name in ("[EU] Friday", "A = B", "[EU] Foo ; note", 'say "hi"', '"quoted [x]"', '"', '""', '"open', "NATO; PACT", "Foo ; see [notes] = x", "",
                 " leading", "Пехота | été", "tab\there", "back\\slash %s $HOME `id` *", "]"):
        yield Case(f"server name {name!r}", files={"variables.ini": lobby(name=name)}, differs="spelling" if name in (" leading", "NATO; PACT", "Foo ; see [notes] = x") else None)
    yield Case("a name to quote and a mod to look up", files={"variables.ini": lobby(OSLO, name="[EU]")}, steam=published(_3474588989=(9, 14)))
    yield Case("two server names", files={"variables.ini": lobby(name='"a" b', extra="ServerName = [x]\n")})
    yield Case("Windows line ends", files={"variables.ini": lobby(OSLO, name="[EU]").replace("\n", "\r\n")}, steam=published(_3474588989=(9, 14)))
    yield Case("no line end at the end", files={"variables.ini": f"Map = {HESSE}\nServerName = [x]\nLast = 1"})
    yield Case("two maps", files={"variables.ini": f"Map = {HESSE}\nMap = Other\n"})
    yield Case("loose spelling", files={"variables.ini": "ServerName=[x]\nMap  = a\n ModList = 5\nmodlist = 6\nModList =7\n"}, differs="spelling", steam=published(_5=(9, 1), _7=(9, 2)))
    yield Case("an empty lobby file", files={"variables.ini": ""})
    yield Case("only tags", files={"variables.ini": "ModTagList = Maps\n"})
    yield Case("bytes that are not UTF-8", files={"variables.ini": b"ServerName = [caf\xe9]\nMap = \xff\xfe\nNote = \xe9\n"})
    yield Case("zero bytes", files={"variables.ini": b"ServerName = [a\0b]\nMap = x\0\n"})
    yield Case("two mod lists", files={"variables.ini": lobby(OSLO, extra=f"ModList = {RAMSTEIN}\n")})
    for mods in ("not-an-id", "1/", "/1", "1--2", "-1", "1-", "1 - 2", "1/2/3", "1,2", "", " 5", "5 ", "none"):
        yield Case(f"mod list {mods!r}", files={"variables.ini": lobby(mods)}, steam=AWAY, differs="spelling" if "5" in mods or mods == "1 - 2" else None)
    yield Case("tags without mods", files={"variables.ini": lobby(tags="Maps-Scenarios")})
    yield Case("a mod map without mods", files={"variables.ini": lobby(map="_2x2_Oslo_Conquest", tags="Maps-Scenarios")})
    yield Case("a Red Dragon map without mods", files={"variables.ini": lobby(map=JUNGLE)})
    for mods in (f"{RED_DRAGON}/15", f"{RED_DRAGON}/0-{RED_DRAGON}/15", f"{RED_DRAGON}/27", f"5/0-{RED_DRAGON}/15-6/1", RED_DRAGON):
        for map_id in (HESSE, JUNGLE):
            yield Case(f"mods {mods} on {map_id}", files={"variables.ini": lobby(mods, map=map_id)}, steam=published(_3811913066=(9, 15)))

    # Mods and Steam
    both = published(_3474588989=(200, 14), _3705706772=(200, 9))
    saved = f"{OSLO} 100 12\n{RAMSTEIN} 200 9\n"
    yield Case("two bare mods", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}")}, steam=both)
    yield Case("the same mod twice", files={"variables.ini": lobby(f"{OSLO}-{OSLO}")}, steam=both)
    yield Case("a pin and the same mod bare", files={"variables.ini": lobby(f"{OSLO}/3-{OSLO}")}, steam=both)
    yield Case("the same mod bare and a pin", files={"variables.ini": lobby(f"{OSLO}-{OSLO}/3")}, steam=both)
    yield Case("one mod changed, one unchanged", files={"variables.ini": lobby(f"{OSLO}/12-{RAMSTEIN}/9"), CACHE: saved}, steam=both)
    yield Case("Steam away with a saved number", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}/9"), CACHE: saved}, steam=AWAY)
    yield Case("downloads fail with a saved number", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}/9-{ARSENAL}"), CACHE: saved},
               steam={f"{OSLO}.json": details(OSLO, 300), f"{RAMSTEIN}.json": details(RAMSTEIN, 300), "offline": ""})
    yield Case("a refused mod with a saved number", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}"), CACHE: f"{OSLO} 100 12\n{RAMSTEIN} 100 8\n"},
               steam={**both, f"refuse-{OSLO}": ""})
    yield Case("Steam away and a listed mod", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}")}, steam=AWAY)
    yield Case("Steam away and an unknown mod", files={"variables.ini": lobby(UNLISTED)}, steam=AWAY)
    yield Case("Steam away, a listed and an unknown mod", files={"variables.ini": lobby(f"{OSLO}-{UNLISTED}")}, steam=AWAY)
    yield Case("a mod Steam does not know", files={"variables.ini": lobby(UNLISTED)})
    yield Case("a mod without a Version line", files={"variables.ini": lobby(UNLISTED)}, steam={f"{UNLISTED}.ini": "[Properties]\nModGenVersion = 5\nVersion = x\n"})
    yield Case("a Config.ini that is a link", files={"variables.ini": lobby(UNLISTED)}, steam={f"{UNLISTED}.ini": Link("/etc/passwd")})
    yield Case("odd Version lines", files={"variables.ini": lobby(f"{UNLISTED}-{OSLO}")},
               steam={f"{UNLISTED}.ini": " \tVersion\t=\t007x9\nVersion = 8\n", f"{OSLO}.ini": config(14, "\r\n")})
    yield Case("a first pin", files={"variables.ini": lobby(f"{OSLO}/9")}, steam=both)
    yield Case("a first pin with Steam away", files={"variables.ini": lobby(f"{OSLO}/9")}, steam=AWAY)
    yield Case("a pin behind Steam", files={"variables.ini": lobby(f"{OSLO}/9"), CACHE: f"{OSLO} 200 14 pin\n"}, steam=both)
    yield Case("a pin with an old lookup", files={"variables.ini": lobby(f"{OSLO}/9"), CACHE: f"{OSLO} 100 12\n"}, steam=both)
    yield Case("a pin saved without a time", files={"variables.ini": lobby(f"{OSLO}/9"), CACHE: f"{OSLO} 0 12 pin\n"}, steam=AWAY)
    yield Case("a pin like the saved number", files={"variables.ini": lobby(f"{OSLO}/12"), CACHE: f"{OSLO} 100 12 pin\n"}, steam=both)
    yield Case("a pin with a leading zero", files={"variables.ini": lobby(f"{OSLO}/012"), CACHE: f"{OSLO} 100 12\n"}, steam=both)
    yield Case("an odd saved file", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}-{ARSENAL}"), CACHE:
               f"\n  {OSLO}\t100   5   \n{OSLO} x 7\n{RAMSTEIN} 200 9\r\n{ARSENAL} 1 2 pin  of  x\n{ARSENAL}\nlast 1 2"}, steam=both)
    yield Case("a saved file without a line end", files={"variables.ini": lobby(OSLO), CACHE: f"{OSLO} 200 5"}, steam=both)
    yield Case("a link at the saved numbers", files={"variables.ini": lobby(OSLO), CACHE: Link("../outside"), "../outside": f"{OSLO} 200 5\n"}, steam=both)
    yield Case("a folder at the saved numbers", files={"variables.ini": lobby(OSLO), CACHE: Folder()}, steam=both)
    yield Case("no DepotDownloader and a pin", files={"variables.ini": lobby(f"{OSLO}/9")}, steam=both, without=("DepotDownloader",))
    yield Case("no DepotDownloader and a listed mod", files={"variables.ini": lobby(OSLO)}, steam=both, without=("DepotDownloader",))
    yield Case("no DepotDownloader and an unknown mod", files={"variables.ini": lobby(UNLISTED)}, without=("DepotDownloader",))
    yield Case("no wget", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}/9"), CACHE: saved}, steam=both, without=("wget",))

    # More than one start
    yield Case("two starts", steps=("start",))
    yield Case("two starts with a mod that moves on", files={"variables.ini": lobby(OSLO)}, steam=both,
               steps=(("steam", published(_3474588989=(300, 15))), "start", ("steam", AWAY), "start"))
    yield Case("Save and restart", steps=("restart", "stop"), env={**PAGE_ON, "SERVER_NAME": "x"})
    yield Case("Save and restart with a mod", files={"variables.ini": lobby(OSLO, name="[EU]")}, steam=both, env=PAGE_ON, arguments=("-one", "two words"),
               steps=(("steam", published(_3474588989=(300, 15))), "restart", ("files", {"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}")}), "restart", "stop"))
    yield Case("Save and restart with write config off", files=kept, env={**PAGE_ON, "WRITE_CONFIG": "false"}, steps=("restart", "stop"))
    yield Case("docker stop", steps=("stop",))
    yield Case("an interrupt", steps=("interrupt",))
    yield Case("the page saves another lobby during a lookup", files={"variables.ini": lobby(f"{OSLO}-{RAMSTEIN}")}, steam={**both,
               "saved-meanwhile": lobby(ARSENAL, name="Saved meanwhile"), f"{ARSENAL}.json": details(ARSENAL, 5), f"{ARSENAL}.ini": config(22)}, differs="save")
    yield Case("the page turns all mods off during a lookup", files={"variables.ini": lobby(OSLO)}, steam={**both, "saved-meanwhile": lobby()}, differs="save")

    # The status file
    often = {"WARHOST_STATUS_POLL": "1", "WARHOST_STATUS_HEARTBEAT": "300"}
    looks = (b"GameState=0\nNbPlayersAndIA=0\nTimestamp=NOW\n", b"Timestamp=NOW\r\nGameState = 0\r\nNbPlayersAndIA = 1\r\nServerName=x\r\n",
             b"Timestamp=NOW\nGameState=0\nNbPlayersAndIA=2", b"Timestamp=NOW\nGameState=0\nNbPlayersAndIA=2\nMore=1\n",
             b"Timestamp=NOW\nGameState=3\nNbPlayersAndIA=04\n", b"Timestamp=NOW\nGameState=\nNbPlayersAndIA=\n", b"GameState=0\nNbPlayersAndIA=5\n",
             b"Timestamp=1\nGameState=0\nNbPlayersAndIA=5\n", b"Timestamp=2\nGameState=0\nNbPlayersAndIA=6\n", b"Timestamp=NOW\nGameState=0\nNbPlayersAndIA=5\n",
             b"Timestamp=x\nGameState=-1\nNbPlayersAndIA=5 \n", b"NbPlayersAndIA=7\n\0GameState=0\n=\n==\nx=NbPlayersAndIA=9\n", b"x" * 65537, b"")
    for number, limits in enumerate(("NbMaxPlayer = 4\nNbMinPlayer = 2\nWarmupCountdown = 60\n", "NbMinPlayer = 1\n", "NbMaxPlayer = 8\nNbMinPlayer = x\n", "")):
        yield Case(f"status lines {number}", files={"variables.ini": limits}, env=often, steps=(*(("status", text) for text in looks), "stop"))
    yield Case("a repeated status line", env={"WARHOST_STATUS_POLL": "1", "WARHOST_STATUS_HEARTBEAT": "x"}, steps=(("status", looks[0]), ("status", looks[0]), "stop"))

    yield Case("the page and a mod", env=PAGE_ON, files={"variables.ini": lobby(OSLO)}, steam=both, steps=("stop",))


def random_cases(count, seed):
    pick = random.Random(seed)
    mods = (RED_DRAGON, OSLO, RAMSTEIN, ARSENAL, UNLISTED, "123")

    def some(options, chance=0.5):
        return pick.choice(options) if pick.random() < chance else options[0]

    for number in range(count):
        files, steam, env = {}, {}, {}
        names = ("Plain", "[EU] x", "a=b", '"q"', 'x "q" [y]', "[a] ; b", "é] №", "", '"[a]" "b"')
        entries = [pick.choice(mods) + pick.choice(("", "", f"/{pick.randint(0, 30)}")) for _ in range(pick.randint(0, 4))]
        lines = [f"ServerName = {pick.choice(names)}", f"Map = {pick.choice((HESSE, JUNGLE, '_2x2_Oslo_Conquest', 'x y'))}", "NbMaxPlayer = 8", "; a comment",
                 pick.choice(("Upkeep=1", "", "NbMinPlayer = x"))]
        if entries or pick.random() < 0.2:
            lines.append("ModList = " + "-".join(entries) + some(("", "-", "/"), 0.1))
        if pick.random() < 0.3:
            lines.append(f"ModTagList = {pick.choice(('Maps', '', 'a-b'))}")
        if pick.random() < 0.1:
            lines.append(pick.choice(lines))
        pick.shuffle(lines)
        end = some(("\n", "\r\n"), 0.3)
        if pick.random() < 0.9:
            files["variables.ini"] = end.join(lines) + some((end, ""), 0.3)
        if pick.random() < 0.4:
            files["params_for_ai.json"] = pick.choice(("{}", '{"0": []}\n', ""))
        if pick.random() < 0.6:
            files[CACHE] = "".join(f"{pick.choice(mods)} {pick.choice((0, 100, 200))} {pick.randint(0, 30)}{some(('', ' pin'), 0.6)}\n"
                                   for _ in range(pick.randint(0, 5)))
        for mod in mods:
            if pick.random() < 0.7:
                steam[f"{mod}.json"] = details(mod, pick.choice((100, 200, 300)))
            if pick.random() < 0.7:
                steam[f"{mod}.ini"] = config(pick.randint(0, 30), some(("\n", "\r\n"), 0.3))
            if pick.random() < 0.1:
                steam[f"refuse-{mod}"] = ""
        if pick.random() < 0.2:
            steam["offline"] = ""
        if pick.random() < 0.2:
            steam = {name: text for name, text in steam.items() if not name.endswith(".json")}
            steam["no-answer"] = ""
        for name, options in (("EXPOSEDPORT", ("10400", "10401", "32766", "1")), ("WEB_PORT", ("11400", "", "0", "11401", "10401", "x", "65535")),
                              ("WRITE_CONFIG", ("true", "false", "YES", "")), ("WEB_UI", ("false", "no", "")), ("SERVER_NAME", (None, "x"))):
            env[name] = some(options, 0.4)
        modes = {name: pick.choice((0o600, 0o644, 0o666)) for name in files if pick.random() < 0.3}
        steps = pick.choice(((), (), ("start",)))
        yield Case(f"random {seed}-{number}", files, env, steam, steps=steps, modes=modes, code=pick.choice((0, 0, 1, 42)))


# Where today's code is meant to behave differently. Each entry checks the new result instead.
def form_differs(case, new):
    """v1.22 said nothing about an address that cannot work, and took ports that Eugen's server refuses."""
    said, address = new["raw"], case.env.get("EXPOSEDIP")
    if "EXPOSEDIP" in case.env and (not address or "YOUR" in address):
        # v1.22 wanted it from the owner and took the example text. Now it is looked up, and here nobody answers.
        return new["codes"] == [1] and "could not look up the public IP address of your internet connection" in said
    if address == "192.168.1.50":
        return new["codes"] == [0] and "is an address inside a home network, so nobody can join from the internet." in said
    if address == "203.0.113.010":
        # Some programs read 010 as 8.
        return new["codes"] == [0] and "EXPOSEDIP=203.0.113.10" in str(new)
    if address:
        return new["codes"] == [0] and f"warning: Public WAN IP {address} is not the address of an internet connection." in said
    if case.env["EXPOSEDPORT"] == "32767":
        return new["codes"] == [0] and "on port 32767." in said
    return new["codes"] == [1] and "Game port must be from 1 to 32767." in said


def spelling_differs(case, new):
    """v1.22 saw only settings written with one space on each side of =. Eugen's server takes the others too, so they count now."""
    if "loose" in case.name:
        return new["codes"] == [1] and "variables.ini has ModList more than once." in new["raw"]
    if "mod list" in case.name:
        # Nobody knows these mods, and Steam is away.
        return new["codes"] == [1] and re.search(r"Could not read Version for Workshop item [15]\.", new["raw"])
    name = next(word for word in ("NATO", "leading", "Foo") if word in case.name)
    return new["codes"] == [0] and f"Kept variables.ini for {name} on port 10400." in new["raw"]


def ports_differ(case, new):
    text = new["log"][0] + new["log"][1]
    if case.env.get("EXPOSEDPORT") == "010400":
        return "on port 10400." in text and "Nothing is listening on port 11400." in text
    if case.env.get("WEB_PORT") == "011400":
        return "Nothing is listening on port 11400." in text
    return "Game port must be from 1 to 32767." in text and new["codes"] == [1]


def race_differs(case, new):
    # v1.22 sometimes saw a server that lives for milliseconds and printed a status line, and sometimes not.
    return new["codes"] == [case.code] and "ended by itself with exit code 3" in new["raw"]


def save_differs(case, new):
    # v1.22 wrote the old mod list over the newer file, or stopped when that had none.
    wanted = f"ModList = {ARSENAL}/22" if "another" in case.name else lobby().replace("\n", "\\n")
    return new["codes"] == [0] and wanted in new["files"] and OSLO not in new["files"].replace("warhost-workshop", "")


DIFFERENT = {"form": form_differs, "spelling": spelling_differs, "ports": ports_differ, "race": race_differs, "save": save_differs}


def plant(folder, files, modes=None):
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or path.is_file():
            path.unlink()
        if isinstance(content, Folder):
            path.mkdir(exist_ok=True)
        elif isinstance(content, Link):
            path.symlink_to(content)
        else:
            path.write_bytes(content if isinstance(content, bytes) else content.encode())
            path.chmod((modes or {}).get(name, 0o644))


def picture(folder):
    """Every path below a folder with its kind, mode, owner and content."""
    found = {}
    for place, folders, names in os.walk(folder):
        for name in folders + names:
            path = pathlib.Path(place, name)
            about = path.lstat()
            if path.is_symlink():
                entry = f"link to {os.readlink(path)}"
            elif path.is_dir():
                entry = f"folder {about.st_mode & 0o7777:o} {about.st_uid}:{about.st_gid}"
            elif not path.is_file():
                entry = "something else"
            else:
                content = path.read_bytes()
                if path.name == ".warhost-status.log":
                    # Every line has the time in front since 1.30.
                    content = re.sub(rb"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+ (?=status: |warning: )", b"", content)
                entry = f"file {about.st_mode & 0o7777:o} {about.st_uid}:{about.st_gid} {content!r}"
            found[str(path.relative_to(folder))] = entry
    return found


def tidy(text):
    """Without what is meant to differ, and without names that are different at every start."""
    for pattern in INTENDED:
        text = re.sub(pattern, "", text, flags=re.M)
    # Where sh is bash, v1.22 has this to say on top.
    text = re.sub(r"^.*: warning: command substitution: ignored null byte in input\n", "", text, flags=re.M)
    text = SAME_ADVICE.sub(r"\1", text)
    return re.sub(r"\.warhost-stage\.[A-Za-z0-9.]+", ".warhost-stage.X", text)


def questions(calls):
    """The mods Steam was asked about, and every download with all it was given. v1.22 asked for each mod on its own."""
    asked, downloads = set(), []
    for line in calls.splitlines():
        if line.startswith("wget"):
            asked.update(re.findall(r"publishedfileids%5B[0-9]+%5D=([0-9]+)", line))
        else:
            downloads.append(line)
    return asked, tidy("\n".join(downloads))


class Side:
    """One run of one case through one of the two programs."""

    def __init__(self, case, side, entry, folder, tools, ports):
        self.case, self.side, self.entry, self.folder = case, side, entry, folder
        self.server, self.steam, self.settings = folder / "server", folder / "steam", folder / "server/settings"
        self.server.mkdir(parents=True)
        (self.steam / "bin").mkdir(parents=True)
        (folder / "ports").mkdir()
        plant(self.settings, case.files, case.modes)
        if not self.settings.exists() or not any((self.settings / name).exists() for name in TRACES):
            # A container of v1.22 has run here. A folder with nothing in it is a new install, which starts nothing by itself now.
            plant(self.settings, {".warhost-status.log": ""})
        self.set_steam(case.steam)
        for name, text in (("wget", WGET), ("DepotDownloader", DEPOT_DOWNLOADER)):
            if name not in case.without:
                self.script(self.steam / "bin" / name, text)
        for name, text in case.tables.items():
            (folder / "ports" / name).write_text(text)
        hold = 'while [ -e "$STARTS.hold" ]; do sleep 0.02; done' if self.steered() else f"sleep {case.hold}" if case.hold else ":"
        self.script(self.server / "entrypoint2.sh", UPSTREAM.replace("HOLD", hold).replace("CODE", str(case.code)))
        env = {"UPSTREAM_ENTRYPOINT": str(self.server / "entrypoint2.sh"), "EUGEN_LOGIN": LOGIN, "EUGEN_DEDICATED_KEY": KEY, "EXPOSEDIP": "203.0.113.10",
               "EXPOSEDPORT": "10400", "WEB_PORT": "11400", "WEB_UI": "false", "WARHOST_PORT_TABLE": str(folder / "ports"),
               # One is for Unraid's words, which v1.22 always used. The other is where today's code keeps its socket and status file.
               "HOST_OS": "Unraid", "WARHOST_RUN_DIR": str(folder / "run"),
               "PATH": f"{self.steam / 'bin'}:{tools}", "STARTS": str(folder / "starts"), "HOME": "/root", **case.env}
        if env["WEB_PORT"] in ("FREE", "TAKEN"):
            env["WEB_PORT"] = str(ports[env["WEB_PORT"]])
        self.env = {name: value for name, value in env.items() if value is not None}
        self.codes, self.output, self.errors, self.process = [], b"", b"", None

    def steered(self):
        return any(step in ("restart", "stop", "interrupt") for step in self.case.steps)

    @staticmethod
    def script(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def set_steam(self, files):
        for old in self.steam.iterdir():
            if old.is_file() and old.name != "calls":
                old.unlink()
        plant(self.steam, files)

    def count(self):
        path = self.folder / "starts.count"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def begin(self):
        if self.steered():
            (self.folder / "starts.hold").touch()
        self.out, self.err = open(self.folder / "out", "w+b"), open(self.folder / "err", "w+b")
        self.process = subprocess.Popen(["sh", str(self.entry), *self.case.arguments], env=self.env, stdin=subprocess.DEVNULL,
                                        stdout=self.out, stderr=self.err, cwd="/", umask=0o022)

    def finish(self):
        self.codes.append(self.process.wait(120))
        for stream, name in ((self.out, "output"), (self.err, "errors")):
            stream.seek(0)
            setattr(self, name, getattr(self, name) + stream.read())
            stream.close()

    def until(self, condition, what):
        end = time.monotonic() + 60
        while not condition():
            if self.process.poll() is not None:
                raise EndedEarly(what)
            if time.monotonic() > end:
                raise AssertionError(f"waited in vain for {what}")
            time.sleep(0.02)

    def running(self, number):
        """The server runs for the numberth time and the start script watches over it."""
        self.until(lambda: self.count() >= number, f"start {number} of the server")
        self.until(lambda: (self.settings / ".warhost-status.log").is_dir() or
                   (self.folder / "out").read_bytes().count(b"has not reported yet") >= number, "the first status line")

    def run(self):
        self.begin()
        if self.steered():
            try:
                self.steer()
            except EndedEarly:
                # Only the random cases may ask for more than a refused start allows.
                if not self.case.name.startswith("random"):
                    raise AssertionError("the start script ended early") from None
            self.finish()
        else:
            self.finish()
            for step in self.case.steps:
                if step == "start":
                    self.begin()
                    self.finish()
                else:
                    self.set_steam(step[1])
        return self.result()

    def steer(self):
        starts = 1
        for step in self.case.steps:
            self.running(starts)
            if step == "restart":
                if self.side == "old":
                    self.process.send_signal(signal.SIGUSR1)
                else:
                    answer = control_client.ask("restart", str(self.folder / "run/control.sock"))
                    if not answer["ok"]:
                        raise AssertionError(answer["error"])
                starts += 1
            elif step in ("stop", "interrupt"):
                self.process.send_signal(signal.SIGTERM if step == "stop" else signal.SIGINT)
            elif step[0] == "steam":
                self.set_steam(step[1])
            elif step[0] == "status":
                fresh = self.settings / "fresh"
                fresh.write_bytes(step[1].replace(b"NOW", str(int(time.time())).encode()))
                fresh.replace(self.settings / ".warhost-status" if self.side == "old" else self.folder / "run/status")
                # Two looks at one a second, so that a line that must not come has its chance.
                time.sleep(2.6)
            else:
                plant(self.settings, step[1])

    def result(self):
        files = {name: entry for name, entry in picture(self.server).items() if pathlib.Path(name).name not in INTENDED_FILES}
        outside = picture(self.folder)
        files.update({name: entry for name, entry in outside.items() if name.startswith("outside")})
        read = [text.decode(errors="backslashreplace") for text in (self.output, self.errors)]
        given = self.folder / "starts"
        calls = self.steam / "calls"
        return {"codes": self.codes, "raw": "".join(read), "log": [tidy(text) for text in read],
                "files": "\n".join(f"{name}: {entry}" for name, entry in sorted(files.items())),
                "server was given": tidy(given.read_text(errors="backslashreplace")) if given.exists() else "never started",
                "steam was asked": questions(calls.read_text() if calls.exists() else "")}


PROMISED = []


def free_port():
    """A port nobody else gets as long as this process runs. Not one the system picks: it gives those to every connection that goes out
    as well, so another program can have it before the page under test opens it. The tests of the page use the ports above 20000."""
    while True:
        port = random.SystemRandom().randrange(12000, 20000)
        # Two test files that run at the same time see each other's promise by this name. It is gone when the process ends.
        promise = socket.socket(socket.AF_UNIX)
        try:
            promise.bind(f"\0warhost-test-port-{port}")
            with socket.socket() as probe:
                probe.bind(("0.0.0.0", port))
        except OSError:
            promise.close()
            continue
        PROMISED.append(promise)
        return port


def compare(case, programs, tools, show, again=False):
    """Returns the differences of one case as text, or nothing."""
    with tempfile.TemporaryDirectory(prefix="warhost-diff-") as work, socket.socket() as holder:
        os.chmod(work, 0o755)
        holder.bind(("0.0.0.0", 0))
        holder.listen()
        ports = {"FREE": free_port(), "TAKEN": holder.getsockname()[1]}
        results = {}
        for side, entry in programs.items():
            folder = pathlib.Path(work, "run")
            run = None
            try:
                run = Side(case, side, entry, folder, tools, ports)
                results[side] = run.run()
            except (AssertionError, subprocess.TimeoutExpired) as problem:
                run.process.terminate()
                time.sleep(3)
                run.process.kill()
                # On a very busy machine v1.22, a shell script, can miss an interrupt. That says nothing about today's code, so the case gets one more try.
                if side == "old" and not again:
                    return compare(case, programs, tools, show, again=True)
                log = b"".join((folder / name).read_bytes() for name in ("out", "err"))
                return f"  {side}: {problem}\n{log.decode(errors='replace')}"
            finally:
                shutil.rmtree(folder, ignore_errors=True)
        old, new = results["old"], results["new"]
        if show:
            print(f"--- {case.name}\n{new['raw']}{new['files']}\n{new['server was given']}\n{new['steam was asked']}", flush=True)
        if KEY in new["raw"] or LOGIN in new["raw"]:
            return "  the login or the key is in the log"
        if case.steps and case.steps[-1] in ("stop", "interrupt") and "ended by itself" in new["raw"]:
            return "  a server that was stopped is called one that ended by itself"
        if case.differs:
            if DIFFERENT[case.differs](case, new):
                return ""
            return f"  this case is meant to differ ({case.differs}), but not like this:\n{new['codes']}\n{new['raw']}"
        problems = []
        if old["codes"] != new["codes"]:
            problems.append(f"  exit codes: v1.22 {old['codes']}, now {new['codes']}")
        if "settings/warhost.lock: " not in old["files"]:
            # The folder is locked first now, so that the page can be there to tell what is wrong with it.
            new["files"] = "\n".join(line for line in new["files"].splitlines() if not line.startswith("settings/warhost.lock: ")
                                     and (not line.startswith("settings: ") or "settings: " in old["files"]))
        about_page = [set(PAGE_LINES.findall(side["log"][0])) for side in (old, new)]
        if not about_page[0] <= about_page[1]:
            problems.append(f"  about the page: v1.22 {about_page[0]}, now {about_page[1]}")
        for side in (old, new):
            side["log"][0] = PAGE_LINES.sub("", side["log"][0])
        pairs = [("standard output", old["log"][0], new["log"][0]), ("standard error", old["log"][1], new["log"][1])]
        pairs += [(part, old[part], new[part]) for part in ("files", "server was given")]
        pairs.append(("steam was asked for downloads", old["steam was asked"][1], new["steam was asked"][1]))
        # Once Steam was silent, v1.22 did not ask about the rest. Now it is one question for all.
        if not old["steam was asked"][0] <= new["steam was asked"][0]:
            problems.append(f"  Steam was not asked about {old['steam was asked'][0] - new['steam was asked'][0]}")
        if "restart" in case.steps:
            # Now everything is written before the old server goes down, so the same lines come in another order.
            pairs = [(part, "\n".join(sorted(before.splitlines())), "\n".join(sorted(after.splitlines()))) if part.startswith("standard") else (part, before, after)
                     for part, before, after in pairs]
        for part, before, after in pairs:
            if before != after:
                lines = difflib.unified_diff(before.splitlines(), after.splitlines(), "v1.22", "now", lineterm="", n=0)
                problems.append(f"  {part}:\n" + "\n".join(f"    {line[:400]}" for line in lines))
        return "\n".join(problems)


# What v1.22 wrote into a new variables.ini -> what is written now. The last one is the map it names in the log.
FIRST_LOBBY = (("\nNbMaxPlayer = 4\nNbMinPlayer = 2\nMaxTeamSize = 2\n", "\nNbMaxPlayer = 6\nNbMinPlayer = 2\nMaxTeamSize = 3\n"),
               ("\nMap = _2x2_Hesse_2vs2_CONQ\n", "\nMap = _3x3_Airport_3vs3_CONQ\n"),
               ('lobby_map="_2x2_Hesse_2vs2_CONQ"', 'lobby_map="_3x3_Airport_3vs3_CONQ"'))


def with_first_lobby(script):
    """v1.22 word for word, except for the lobby it gives a new install. Stops when a part of that is not there exactly once."""
    for before, after in FIRST_LOBBY:
        assert script.count(before) == 1, f"tests/start-script-v1.22.sh has {script.count(before)} times: {before.strip()}"
        script = script.replace(before, after)
    return script


def lay_out(work):
    """Both programs beside the same page, and one folder with every tool except the ones a case fakes."""
    programs = {}
    for side, script in (("old", REPO / "tests/start-script-v1.22.sh"), ("new", REPO / "entrypoint-unraid.sh")):
        folder = work / side
        shutil.copytree(REPO / "webui", folder / "webui", ignore=shutil.ignore_patterns("run", "previews", "__pycache__"))
        if side == "old":
            (folder / "webui/launch.sh").write_text(OLD_PAGE)
            (folder / "webui/launch.sh").chmod(0o755)
        shutil.copy(script, folder / "entrypoint-unraid.sh")
        if side == "old":
            (folder / "entrypoint-unraid.sh").write_text(with_first_lobby(script.read_text()))
        if side == "new" and (REPO / "warhost").is_dir():
            shutil.copytree(REPO / "warhost", folder / "warhost", ignore=shutil.ignore_patterns("__pycache__"))
        programs[side] = folder / "entrypoint-unraid.sh"
    tools = work / "tools"
    tools.mkdir()
    for folder in os.environ.get("PATH", os.defpath).split(":"):
        if os.path.isdir(folder):
            for name in os.listdir(folder):
                if name not in ("wget", "DepotDownloader") and not os.path.lexists(tools / name):
                    (tools / name).symlink_to(os.path.join(os.path.realpath(folder), name))
    return programs, tools


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default="", help="run the cases whose name holds this text")
    parser.add_argument("--random", type=int, default=40, help="how many random cases")
    parser.add_argument("--seed", type=int, default=122)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--fast", action="store_true", help="without the random cases and the slow ones about the status file, for scripts/check_repo.sh")
    parser.add_argument("--show", action="store_true", help="print what today's code did")
    options = parser.parse_args()
    # A test run in the background or under nohup ignores these, and the two programs would inherit that.
    signal.signal(signal.SIGHUP, signal.SIG_DFL)
    signal.signal(signal.SIGQUIT, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.default_int_handler)
    cases = [*written_cases(), *random_cases(0 if options.fast else options.random, options.seed)]
    cases = [case for case in cases if options.only in case.name and not (options.fast and case.name.startswith("status lines"))]
    failed = 0
    with tempfile.TemporaryDirectory(prefix="warhost-diff-") as work:
        # In the image the page runs as a user of its own, who has to get at its files and at the socket.
        os.chmod(work, 0o755)
        programs, tools = lay_out(pathlib.Path(work))
        with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
            waiting = {pool.submit(compare, case, programs, tools, options.show): case for case in cases}
            for done in concurrent.futures.as_completed(waiting):
                problem = done.result()
                if problem:
                    failed += 1
                    print(f"DIFFERENT {waiting[done].name}\n{problem}", flush=True)
    meant = sum(bool(case.differs) for case in cases)
    print(f"{'FAIL' if failed else 'ok'} differential: {len(cases)} cases against v1.22, {failed} differ, {meant} checked against a meant difference")
    return 1 if failed or not cases else 0


if __name__ == "__main__":
    sys.exit(main())
