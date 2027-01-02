#!/usr/bin/env python3
"""Installs WARHOST on a real Windows 11 in a VM the way a person does, and then sees whether it survives restarts.

    python3 tests/windows/vm/run.py --pc HOST --ssh NAME --switch NAME --branch BRANCH --image IMAGE [--lock FILE]
        [--only install,closed,servers,restarts,guide] [--restarts 4] [--hours 8] [--clean clean] [--keep-on]

It runs before each release that changes the files for Windows, and takes about 35 minutes. --pc is the address of the VM. --ssh is an ssh name
that opens PowerShell in it as administrator. --switch is one that understands status, start, stop, off and back NAME (docs/TESTING.md).

What may surprise: `install` throws away everything in the VM and goes back to the saved state --clean. It refuses while the VM is on, because
somebody may be working in it. No game server starts before `closed` has shown that containers cannot reach the internet, so nothing here ever
talks to Eugen or Steam. At the end the VM is shut down, also after a failure or Ctrl+C. --keep-on leaves it on for a look.

build/lab/windows-.../ has report.json, report.txt, pictures of each step, and everything Terminal has shown.
Exit 0 pass, 1 something failed, 2 the test could not work or was stopped.
"""
import argparse
import datetime
import fcntl
import ipaddress
import json
import os
import pathlib
import re
import signal
import sys
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tests/lab")]

import ports  # noqa: E402
import windows  # noqa: E402
from common import Failed, expect  # noqa: E402
from page import Page  # noqa: E402
from windows import quietly, quote, wait_for  # noqa: E402

# What each part shows, in the order they run, and the parts without which it makes no sense.
PARTS = {
    "install": ("From a clean Windows to the page with one pasted line, with typing mistakes and a restart on the way", ()),
    "closed": ("No container reaches the internet, over TCP or UDP", ("install",)),
    "servers": ("Five servers run, all 16 ports answer, and UDP reaches the real games", ("install", "closed")),
    "restarts": ("After restarts and power cuts all ports work again and no setting is lost", ("install", "closed", "servers")),
    "guide": ("The guide's commands copy the settings, remove WARHOST, and bring it back, also after the settings were deleted", ("install", "closed", "servers")),
    "long": ("All ports stay open for hours", ("install", "closed", "servers")),
}
NOT_TESTED = (
    "Windows' question whether PowerShell may make changes: this VM answers it by a setting, so neither Yes nor No was clicked",
    "sleep: this VM cannot do it", "a PC that had Docker before", "a login that Eugen accepts, and a match with players",
)

# The limits of the trial, in seconds: how long until all ports are back.
BACK = {"container": 60, "docker": 240, "windows": windows.POWER_LIMIT, "power": windows.POWER_LIMIT}
# The first four are one of each, for a release. Twenty are the mix of the trial: 8, 6, 4 and 2.
MIX = ("container", "docker", "windows", "power", "container", "container", "container", "docker", "docker", "windows")
LATER = 20          # an open bug of Docker Desktop is a port that works first and is dead half a minute later
MINUTE = 60

LOGIN, KEY = "trial-login", "Tri'al$1#!%x-1234"
FIRST_PORT, THIRD_PORT = ports.GAMES[0], ports.GAMES[2]
MAPS = ("_2x3_Ripple_2vs2_CONQ", "_3x3_Airport_3vs3_CONQ")
SCORES = (1000, 2000, 4000)  # the page takes no others
NOBODY = "203.0.113.10"  # an address that belongs to no one (RFC 5737), so WARHOST does not look for the real one

# What windows/install.ps1 says. run_test.py looks whether it still says so, which is quicker than finding out in the VM.
GO_ON = "Press Enter to go on, or type n and press Enter to stop"
STOPPED = "Stopped. Nothing was changed."
ASK_LOGIN, ASK_KEY = "Eugen login", "Eugen dedicated key (stays hidden while you type or paste)"
FAULT = "Copy only the login or the key, without the words around it."
ASK_RESTART = "Type y and press Enter to restart. Enter alone does not restart"
PLAN = "This will happen on this PC:"
FIRST_END, LATER_END = "WARHOST runs. Set up your first server on its page:", "WARHOST runs. Its page:"
PROMPT = r"PS[A-Z]:\\[^<>|]*>$"  # Terminal waits for the next command

# Everything but the home networks, and GitHub's two networks with the image in them (https://api.github.com/meta). The guide's install line
# asks there for a newer image, and for that the way out never has to be opened while servers could start.
CLOSED_NETS = ("1.0.0.0-9.255.255.255", "11.0.0.0-126.255.255.255", "128.0.0.0-140.82.111.255", "140.82.128.0-172.15.255.255",
               "172.32.0.0-185.199.107.255", "185.199.112.0-192.167.255.255", "192.169.0.0-223.255.255.255", "2000::/3")
# A rule that is there stays. Making it anew would open the way out for a moment, and after an earlier run servers may be running.
# The names of our firewall rules must not begin with "WARHOST-", in capitals or not. The install script removes all of those.
CLOSE = r"""$exe = "$env:ProgramFiles\Docker\Docker\resources\com.docker.backend.exe"
if (-not (Test-Path $exe)) { throw 'Docker Desktop is not where it is expected, so the rule would close nothing.' }
if (-not (Get-NetFirewallRule -Name warhost_test_closed -ErrorAction SilentlyContinue)) {
  foreach ($p in 'TCP', 'UDP') {
    New-NetFirewallRule -Name "warhost_test_echo_$p" -DisplayName warhost_test_echo -Direction Inbound -Program $exe -Protocol $p -LocalPort 12400-12404 -Action Allow | Out-Null
  }
  New-NetFirewallRule -Name warhost_test_closed -DisplayName warhost_test_closed -Direction Outbound -Program $exe -RemoteAddress @NETS@ -Action Block | Out-Null
}
ConvertTo-Json -Compress @{ dns = "$(@(Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled = TRUE' | Where-Object { $_.DefaultIPGateway })[0].DNSServerSearchOrder[0])" }
"""
# Windows' question cannot be clicked from a script, because it has a desktop of its own. With 0 an administrator is not asked.
NO_QUESTION = "Set-ItemProperty HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System ConsentPromptBehaviorAdmin 0"
UNTOUCHED = r"""ConvertTo-Json -Compress @{ folder = Test-Path "$env:USERPROFILE\WARHOST"; docker = Test-Path "$env:ProgramFiles\Docker" }"""
RESTART_MARK = "ConvertTo-Json -Compress @{ mark = Test-Path HKLM:\\SOFTWARE\\WARHOST-restart }"
INSTALLED = r"""$rules = foreach ($r in (New-Object -ComObject HNetCfg.FwPolicy2).Rules) {
  if ($r.Direction -eq 1 -and $r.Enabled -and $r.ApplicationName -like '*com.docker.backend.exe') { "$($r.Action)|$($r.Name)|$($r.LocalPorts)" }
}
$s = Get-Content "$env:APPDATA\Docker\settings-store.json" -Raw | ConvertFrom-Json
ConvertTo-Json -Compress @{ rules = @($rules); autostart = ($s.AutoStart -eq $true) }
"""
# The rules as INSTALLED gives them. 1 is allow, and 0 is block.
RULES = {"1|WARHOST game servers (TCP)|10400-10404", "1|WARHOST game servers (UDP)|10400-10404", "1|WARHOST page, same network only|11400"}
# Writes our two lines into .env and keeps the others, then lets Docker make the container anew with them.
SETTINGS = r"""Set-Location "$env:USERPROFILE\WARHOST"
$keep = @([IO.File]::ReadAllLines("$PWD\.env") | Where-Object { $_ -notmatch '^(EXPOSEDIP|WARHOST_IMAGE)=' })
[IO.File]::WriteAllText("$PWD\.env", (($keep + 'EXPOSEDIP=@ADDRESS@' + 'WARHOST_IMAGE=@IMAGE@') -join "`n") + "`n")
docker compose up -d
exit $LASTEXITCODE
"""
COPIED = r"""$d = (Get-Item "$([Environment]::GetFolderPath('Desktop'))\warhost-settings-*").FullName
$found = @{}
foreach ($f in Get-ChildItem $d -Recurse -Filter variables.ini) { $found[$f.FullName.Substring($d.Length + 1).Replace('\', '/')] = [IO.File]::ReadAllText($f.FullName) }
ConvertTo-Json -Compress $found
"""
FORGET_COPY = "Remove-Item \"$([Environment]::GetFolderPath('Desktop'))\\warhost-settings-*\" -Recurse -Force -ErrorAction SilentlyContinue"
MEMORY = r"""$o = Get-CimInstance Win32_OperatingSystem
ConvertTo-Json -Compress @{ windows_free_mb = [int]($o.FreePhysicalMemory / 1024); linux_mb = [int]((Get-Process vmmemWSL -ErrorAction SilentlyContinue).WorkingSet64 / 1MB); containers = @(docker stats --no-stream --format '{{.Name}} {{.MemUsage}}') }
"""


def squeeze(text):
    """Takes out all white space, as desktop.ps1 does with what Terminal shows."""
    return re.sub(r"\s", "", text)


def ends(*texts):
    """A pattern for Terminal's text that ends with these sentences, one after the other."""
    return re.escape(squeeze("".join(texts))) + "$"


def guide_commands(text):
    """Takes the commands out of docs/INSTALL-WINDOWS.md: the install line, the copy and the way back from it, the lines that
    remove WARHOST but keep its settings, and the one that deletes them."""
    blocks = {}
    for part in re.split(r"^#+ ", text, flags=re.M)[1:]:
        blocks[part.splitlines()[0]] = [block.strip().splitlines() for block in re.findall(r"```powershell\n(.*?)```", part, re.S)]
    try:
        found = {"line": blocks["1. Install"][0][0], "copy": blocks["Copy your settings"][0], "remove": blocks["Remove it"][0],
                 "delete": blocks["Remove it"][1], "put back": blocks["Put a copy back"][0]}
    except (KeyError, IndexError):
        raise Failed("docs/INSTALL-WINDOWS.md has other headings or commands now. Change guide_commands() in tests/windows/vm/run.py") from None
    expect(not any("--volumes" in line for line in found["copy"] + found["remove"]), "the guide's first command to remove WARHOST would delete the settings")
    return found


class Run:
    """One run: its options, the PC, the page, and what the parts have noted for the report."""

    def __init__(self, options, report):
        self.options, self.report = options, report
        self.pc = windows.Windows(options.ssh, options.switch, report)
        self.page = Page(f"http://{options.pc}:{ports.PAGE}", FIRST_PORT)
        self.notes, self.rounds = [], []
        self.guide = guide_commands((ROOT / "docs/INSTALL-WINDOWS.md").read_text(encoding="utf-8"))
        line = self.guide["line"].replace("/main/", f"/{options.branch}/")
        self.line = f"$env:WARHOST_BRANCH='{options.branch}'; $env:WARHOST_IMAGE='{options.image}'; {line}"

    def note(self, text):
        print(f"        {text}", flush=True)
        self.notes.append(text)

    def paste_line(self, name, limit=180):
        """Pastes the install line and gives back what stands below it when the script asks its first question."""
        text = self.pc.step(name, "paste", self.line, until=f"({ends(GO_ON, ':')}|{ends(ASK_RESTART, ':')})", limit=limit)
        # The script itself shows the line once more when it asks for the restart. The pasted one stands behind a prompt.
        return text[text.rfind(">" + squeeze(self.line)):]

    def bad_ports(self, seconds):
        """Waits until all 16 ports work, and gives back what is still wrong when the time is over."""
        end = time.monotonic() + seconds
        while (bad := ports.bad_ports(self.options.pc)) and time.monotonic() < end:
            time.sleep(windows.PAUSE)
        return bad

    def udp_in(self):
        return ports.udp_in(self.options.pc, lambda: self.pc.docker("exec warhost cat /proc/net/snmp"))

    def settings(self):
        """Everything an owner has set, of all five servers."""
        states = {port: self.page.state(port) for port in ports.GAMES}
        return {port: [state["saved"], state["nickname"], state["auto_start"]] for port, state in states.items()}

    def lobbies(self, seconds):
        """Waits until all five servers have a lobby."""
        def look():
            tiles = self.page.servers()
            return all(tiles.get(port, {}).get("state") == "lobby" for port in ports.GAMES)
        return wait_for(look, seconds, "a lobby on all five servers")

    def container(self, name="warhost"):
        """What Docker knows about a container."""
        return windows.last_json(self.pc.docker(f"inspect --format '{{{{json .}}}}' {name}"))

    def started(self):
        """When both containers were started, as a proof that something did restart."""
        return {name: self.container(name)["State"]["StartedAt"] for name in ("warhost", "warhost-echo")}


# ---- The parts ---------------------------------------------------------------------------------------------------------------------

def install(run):
    """Goes the way of a new user, with the mistakes people make, and then looks at what has come of it."""
    pc = run.pc
    pc.switch("back", run.options.clean)
    pc.switch("start")
    boot = pc.ready()
    pc.admin(NO_QUESTION)
    pc.step("terminal", "open", until=PROMPT, limit=240)

    run.paste_line("the-plan")
    text = pc.step("answer-n", "keys", "n{ENTER}", until=PROMPT)
    expect(squeeze(STOPPED) in text, f"after the answer n the script did not say \"{STOPPED}\": {text[-300:]}")
    left = pc.ask(UNTOUCHED)
    expect(left == {"folder": False, "docker": False}, f"the answer n has left something behind: {left}")

    run.paste_line("the-plan-again")
    pc.step("enter", "keys", "{ENTER}", until=ends(ASK_LOGIN, ":"))
    pc.step("login-with-a-space", "paste", "trial login", until=ends(FAULT, ASK_LOGIN, ":"))
    pc.step("login", "paste", LOGIN, until=ends(ASK_KEY, ":"))
    pc.step("key-with-a-quote", "paste", 'tri"al1', "*" * 7, ends(FAULT, ASK_KEY, ":"))
    pc.step("key", "paste", KEY, "*" * len(KEY), ends(ASK_RESTART, ":"), 900)  # WSL and Docker are downloaded and installed here
    expect(pc.ask(RESTART_MARK)["mark"], "the script asks for a restart but has left no mark for the next run")

    pc.step("no-restart-yet", "keys", "{ENTER}", until=PROMPT)
    text = run.paste_line("the-line-without-a-restart")
    expect(squeeze(ASK_RESTART) in text and squeeze(PLAN) not in text, "without the restart the line did not ask for it again")
    # Windows may be gone before this step has answered. Whether it did restart is seen at its start time.
    quietly(pc.step, "restart", "keys", "y{ENTER}")
    pc.ready(boot)

    pc.step("welcome-windows", "welcome", limit=90)
    pc.step("terminal-after-the-restart", "open", until=PROMPT, limit=240)
    text = run.paste_line("the-line-after-the-restart")
    expect(squeeze(PLAN) in text, "after the restart the line still asks for one")
    text = pc.step("to-the-page", "keys", "{ENTER}", until=PROMPT, limit=1200)  # Docker's first start and the download of the image
    expect(squeeze(FIRST_END) in text, f"the script did not get to the page. It ends with: {text[-500:]}")
    run.note(f"welcome windows that were closed: {', '.join(sorted(pc.closed)) or 'none came'}")

    box, found = run.container()["Config"], pc.ask(INSTALLED)
    given = dict(one.split("=", 1) for one in box["Env"])
    blocked = [rule for rule in found["rules"] if rule.startswith("0|")]
    log = pc.admin('cmd /c "docker logs warhost 2>&1"')  # the log comes out of both outputs, and only cmd puts them together quietly
    facts = {
        "the login in the container is what was typed": given.get("EUGEN_LOGIN") == LOGIN,
        "the key in the container is what was typed": given.get("EUGEN_DEDICATED_KEY") == KEY,
        f"the container runs {run.options.image}, and not {box['Image']}": box["Image"] == run.options.image,
        f"no firewall rule blocks Docker ({blocked})": not blocked,
        f"the three firewall rules of WARHOST are there ({found['rules']})": RULES <= set(found["rules"]),
        "Docker Desktop starts when somebody signs in": found["autostart"],
        "the page opens from another PC": ports.page(run.options.pc, ports.PAGE) == "ok",
        "the log names the address of the page": f"http://127.0.0.1:{ports.PAGE}/" in log,
    }
    wrong = [what for what, true in facts.items() if not true]
    expect(not wrong, "not true: " + "; ".join(wrong))


def closed(run):
    """Closes the way out with a firewall rule and tries it from inside the container. A new install has started no game server yet."""
    try:
        wait_for(run.page.answers, windows.POWER_LIMIT, "the page")
        dns = run.pc.ask(CLOSE.replace("@NETS@", ",".join(quote(net) for net in CLOSED_NETS)))["dns"]
        check_closed(run, dns)
    except Failed as problem:
        # After an earlier run servers may be running already. They must not go on like this.
        quietly(run.pc.docker, "stop warhost")
        raise Failed(f"{problem}. Nothing more was started, because a game server could reach Eugen or Steam") from None
    run.pc.admin(SETTINGS.replace("@ADDRESS@", NOBODY).replace("@IMAGE@", run.options.image), 120)
    wait_for(run.page.answers, 120, "the page with the new settings")
    given = run.container()["Config"]
    expect(f"EXPOSEDIP={NOBODY}" in given["Env"] and given["Image"] == run.options.image, "the container did not take the settings from .env")


def check_closed(run, dns):
    """Runs ports.py in the container, which tries to get out. The DNS server at home has to answer, or the test over UDP proves nothing."""
    expect(ipaddress.ip_address(dns).is_private, f"the DNS server of the VM, {dns}, is not in the home network, so UDP cannot be tried")
    put_ports(run, "warhost")
    tried = windows.last_json(run.pc.docker(f"exec warhost python3 /tmp/ports.py out {dns}", 90))
    reached = [where for where, yes in tried["out"].items() if yes]
    expect(not reached, f"containers reach the internet: {', '.join(reached)}")
    silent = [what for what, yes in tried["control"].items() if not yes]
    expect(not silent, f"what has to work does not work over {' and '.join(silent)}, so this does not show that the way out is closed")


def put_ports(run, name):
    """Copies ports.py into a container."""
    run.pc.copy(HERE / "ports.py", f"{run.pc.ssh}:{windows.FOLDER}/ports.py")
    run.pc.docker(f"cp {windows.FOLDER}/ports.py {name}:/tmp/ports.py")


def servers(run):
    """Sets up five servers with Auto start and the stand-in beside them, and asks all ports."""
    run.pc.admin("if (docker ps -aq --filter 'name=^warhost-echo$') { docker rm -f warhost-echo }")
    run.pc.docker("create --name warhost-echo --restart unless-stopped -p 12400-12404:12400-12404/tcp -p 12400-12404:12400-12404/udp "
                  f"--entrypoint python3 {run.options.image} /tmp/ports.py echo {ports.ECHO[0]} {len(ports.ECHO)}")
    put_ports(run, "warhost-echo")
    run.pc.docker("start warhost-echo")
    for number, port in enumerate(ports.GAMES):
        for what, do in (("create", lambda: run.page.do("create", port)),
                         ("save", lambda: run.page.save(port, name=f"Server {number + 1}", map=MAPS[number % 2], score=SCORES[number % 3])),
                         ("about", lambda: run.page.do("about", port, auto_start=True, nickname=f"Nick {number + 1}")),
                         ("start", lambda: run.page.do("start", port))):
            reply = do()
            expect(reply.ok, f"{what} for the server on port {port} got {reply.status} {reply.text[:200]}")
    run.lobbies(120)
    bad = run.bad_ports(30)
    expect(not bad, f"these ports do not work: {bad}")
    udp = run.udp_in()
    run.note(f"UDP into the games: {udp}")
    expect(udp["fine"], f"UDP does not reach the games: {udp}")


def restart(run, kind, boot):
    """Restarts one thing, and comes back when the old one is surely gone, so that no answer from before counts. `boot` is when Windows started."""
    pc = run.pc
    if kind == "container":
        pc.docker("restart warhost warhost-echo", 120)
    elif kind == "docker":
        pc.desktop(windows.START + "docker desktop restart --timeout 200\nexit $LASTEXITCODE\n", 230)
    elif kind == "windows":
        quietly(pc.admin, "shutdown.exe /r /t 0")
        pc.ready(boot)
    else:
        pc.switch("off")
        wait_for(pc.is_off, 30, "the VM without power")
        pc.switch("start")
        pc.ready(boot)


def one_round(run, number, kind):
    """One restart right after a save. Everything that is wrong comes back as a list of sentences."""
    line = {"round": number, "kind": kind, "at": f"{datetime.datetime.now():%F %T}", "wrong": []}
    run.rounds.append(line)
    wrong = line["wrong"]
    try:
        before, wanted, boot = run.started(), run.settings(), run.pc.ready()
        name = f"Round {number} {kind} {int(time.time())}"
        reply = run.page.save(THIRD_PORT, name=name)
        expect(reply.ok, f"the save got {reply.status} {reply.text[:200]}")
        wanted[THIRD_PORT][0]["serverName"] = name
        if kind == "power":
            # Exactly half a second, because a save that was lost when the plug was pulled is what this looks for.
            time.sleep(0.5)
        began = time.monotonic()
        restart(run, kind, boot)
        bad = run.bad_ports(max(1, BACK[kind] - (time.monotonic() - began)))
        line["back_after"] = round(time.monotonic() - began)
        if bad:
            wrong.append(f"not back within {BACK[kind]} s: {bad}")
        if not quietly(run.lobbies, 60):
            wrong.append("not all five servers have a lobby")
        time.sleep(LATER)
        if bad := run.bad_ports(0):
            wrong.append(f"dead {LATER} s later: {bad}")
        line["udp"] = run.udp_in()
        if not line["udp"]["fine"]:
            wrong.append(f"UDP does not reach the games: {line['udp']}")
        now = run.settings()
        if lost := [port for port in ports.GAMES if now[port] != wanted[port]]:
            wrong.append(f"settings were lost on {lost}")
        if same := [box for box, when in run.started().items() if when == before[box]]:
            wrong.append(f"did not restart at all: {', '.join(same)}")
    except Failed as problem:
        wrong.append(str(problem))
    print(f"        {number}. {kind}: {'; '.join(wrong) or 'fine, back after %s s' % line['back_after']}", flush=True)


def restarts(run):
    """Restarts containers, Docker Desktop and Windows, and pulls the plug. Three bad rounds are enough to know."""
    for number in range(1, run.options.restarts + 1):
        one_round(run, number, MIX[(number - 1) % len(MIX)])
        if sum(bool(line["wrong"]) for line in run.rounds) >= 3:
            break
    bad = [f"{line['round']}. {line['kind']}: {'; '.join(line['wrong'])}" for line in run.rounds if line["wrong"]]
    run.note(f"{len(run.rounds) - len(bad)} of {run.options.restarts} restarts passed")
    expect(not bad, "\n".join(bad))


def guide(run):
    """Types the commands of docs/INSTALL-WINDOWS.md into Terminal. Several lines go one by one, because Terminal asks about more at once."""
    pc = run.pc
    wanted = run.settings()
    pc.admin(FORGET_COPY)
    pc.step("guide-terminal", "open", until=PROMPT, limit=240)
    for line in run.guide["copy"]:
        pc.step("guide-copy", "paste", line, until=PROMPT, limit=120)
    copied = pc.ask(COPIED)
    for port, (lobby, _, _) in wanted.items():
        there = [text for name, text in copied.items() if name.startswith(f"{port}/")]
        expect(any(lobby["serverName"] in text for text in there), f"the copy on the desktop does not have the settings of {port}. It has {sorted(copied)}")

    for line in run.guide["remove"]:
        pc.step("guide-remove", "paste", line, until=PROMPT, limit=120)
    expect("warhost" not in pc.docker("ps -a --format '{{.Names}}'").split(), "the container is still there after the guide's command to remove it")
    expect("warhost_settings" in pc.docker("volume ls -q").split(), "the settings are gone after a command that should keep them")

    def line_again(name):
        run.paste_line(f"{name}-the-line-again")
        text = pc.step(f"{name}-back-again", "keys", "{ENTER}", until=PROMPT, limit=600)
        expect(squeeze(LATER_END) in text[text.rfind(">" + squeeze(run.line)):], f"the line did not bring WARHOST back: {text[-500:]}")
        wait_for(run.page.answers, 60, "the page")

    def all_as_before():
        now = run.settings()
        lost = [port for port in ports.GAMES if now[port] != wanted[port]]
        expect(not lost, f"these servers came back with other settings: {lost}")
        run.lobbies(120)
        bad = run.bad_ports(60)
        expect(not bad, f"these ports do not work afterwards: {bad}")

    line_again("guide")
    all_as_before()

    # The worst case: the settings are deleted too, and only the copy on the desktop is left.
    for line in run.guide["delete"]:
        pc.step("guide-delete", "paste", line, until=PROMPT, limit=120)
    expect("warhost_settings" not in pc.docker("volume ls -q").split(), "the guide's command to delete the settings has left them there")
    line_again("guide-copy")
    for line in run.guide["put back"]:
        pc.step("guide-put-back", "paste", line, until=PROMPT, limit=120)
    wait_for(run.page.answers, 60, "the page")
    all_as_before()


def long(run):
    """Asks all ports once a minute for hours, and restarts nothing. Each minute goes into long.jsonl at once.

    One silent minute may be a lost packet or a busy PC. Three in a row count as an outage."""
    first, started, silent, wrong = run.settings(), run.started(), {}, []
    began, minutes = time.monotonic(), 0
    while True:
        last = time.monotonic() - began >= run.options.hours * 3600
        bad = ports.bad_ports(run.options.pc)
        line = {"at": f"{datetime.datetime.now():%F %T}", "bad": bad}
        silent = {name: silent.get(name, 0) + 1 for name in bad}
        wrong += [f"{line['at']}: {name} silent for three minutes" for name, times in silent.items() if times == 3]
        if minutes % 30 == 0 or last:
            line["udp"] = quietly(run.udp_in)
            if not line["udp"] or not line["udp"]["fine"]:
                wrong.append(f"{line['at']}: UDP into the games: {line['udp']}")
        if minutes % 60 == 0 or last:
            line["memory"] = quietly(run.pc.ask, MEMORY)
        with open(run.report / "long.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
        minutes += 1
        if last:
            break
        time.sleep(MINUTE - (time.monotonic() - began) % MINUTE)
    run.note(f"{minutes} minutes")
    if bad:
        wrong.append(f"at the end these ports do not work: {bad}")
    if run.settings() != first:
        wrong.append("settings have changed")
    if run.started() != started:
        wrong.append("a container has restarted by itself")
    expect(not wrong, "\n".join(wrong))


# ---- The run -----------------------------------------------------------------------------------------------------------------------

def attempt(run, name, results):
    """Runs one part, unless one that it needs did not pass, and notes what came of it."""
    missing = [need for need in PARTS[name][1] if results.get(need, "pass") != "pass"]
    began, run.notes = time.monotonic(), []
    if missing:
        status, said = "skipped", f"not tested, because {missing[0]} did not pass"
    else:
        print(f"{name}: {PARTS[name][0]}", flush=True)
        try:
            globals()[name](run)
            status, said = "pass", ""
        except Failed as problem:
            status, said = "fail", str(problem)
        except Exception as problem:  # a mistake in the test itself: never a pass
            status, said = "infra", f"{type(problem).__name__}: {problem}"
    results[name] = status
    seconds = round(time.monotonic() - began)
    print(f"{status.upper()}  {name}, {seconds} s" + "".join(f"\n        {line}" for line in said[:4000].splitlines()), flush=True)
    return {"name": name, "what": PARTS[name][0], "status": status, "message": said[:4000], "seconds": seconds, "notes": run.notes}


def shut_down(run):
    """Shuts the VM down. If Windows does not want to, the plug is pulled: a VM that stays on keeps its memory from everybody else."""
    for word in ("stop", "off"):
        quietly(run.pc.switch, word)
        if quietly(run.pc.is_off):
            return f"The VM is off ({word})."
    return "THE VM IS STILL ON. Shut it down by hand."


def write_report(run, checks, code, end):
    """Writes report.json for programs and report.txt for people, and shows the second one."""
    options = run.options
    left = [f"{name}: {what}" for name, (what, _) in PARTS.items() if name not in {check["name"] for check in checks if check["status"] != "skipped"}]
    data = {"suite": "windows", "exit": code, "branch": options.branch, "image": options.image, "checks": checks, "restarts": run.rounds,
            "not_tested": [*left, *NOT_TESTED], "end": end}
    (run.report / "report.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    lines = [f"WARHOST on Windows, branch {options.branch}, image {options.image}"]
    for title, status in (("Passed", ("pass",)), ("Failed", ("fail", "infra"))):
        chosen = [check for check in checks if check["status"] in status]
        lines += ["", f"{title}:"] + [f"- {check['name']}: {check['message'] or check['what']}" + "".join(f"\n    {note}" for note in check["notes"]) for check in chosen]
        lines += [] if chosen else ["- nothing"]
    lines += ["", "Not tested:"] + [f"- {what}" for what in data["not_tested"]]
    shut = any(check["name"] == "closed" and check["status"] == "pass" for check in checks)
    lines += ["", end, f"The disk of the VM is as this test has left it: containers {'cannot' if shut else 'can still'} reach the internet, and Windows does not ask "
              "administrators. Go back to a saved state before somebody uses it for something else."]
    text = "\n".join(lines) + "\n"
    (run.report / "report.txt").write_text(text, encoding="utf-8")
    print(f"\n{text}\n{run.report}", flush=True)


def stopped(number, _):
    """A request to end counts like Ctrl+C, so that the VM is shut down then too."""
    raise KeyboardInterrupt(signal.Signals(number).name)


def read_options(words):
    """Reads the command line. What --only leaves out was done by an earlier run, except for `closed`, which comes before every server."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, text in (("pc", "address of the VM"), ("ssh", "ssh name that opens PowerShell in it as administrator"), ("switch", "ssh name that switches the VM"),
                       ("branch", "branch with the install script to test"), ("image", "the WARHOST image to test")):
        parser.add_argument(f"--{name}", required=True, help=text)
    parser.add_argument("--only", default="", help=f"parts, with commas between them: {', '.join(PARTS)}")
    parser.add_argument("--restarts", type=int, default=4, help="4 is one of each kind, 20 the mix of the first trial")
    parser.add_argument("--hours", type=float, default=0, help="adds the part long")
    parser.add_argument("--clean", default="clean", help="name of the saved state with a clean Windows")
    parser.add_argument("--lock", help="file that is locked for the whole run, where several projects share the VM")
    parser.add_argument("--keep-on", action="store_true", help="do not shut the VM down at the end")
    options = parser.parse_args(words)
    wanted = {part for part in options.only.split(",") if part} or set(PARTS) - {"long"}
    if options.hours > 0:
        wanted.add("long")
    if unknown := wanted - set(PARTS):
        parser.error(f"there is no part {', '.join(sorted(unknown))}")
    if "long" in wanted and options.hours <= 0:
        parser.error("the part long needs --hours")
    if options.restarts < 1:
        parser.error("--restarts has to be 1 or more")
    if not re.fullmatch(r"[\w./-]+", options.branch) or not re.fullmatch(r"[\w./:@-]+", options.image):
        parser.error("--branch or --image has characters that do not belong there")
    if wanted - {"install"}:
        wanted.add("closed")
    options.parts = [part for part in PARTS if part in wanted]
    return options


def main(words=None):
    """Runs the chosen parts one after the other, and shuts the VM down whatever happens."""
    options = read_options(words)
    if options.lock:
        lock = open(options.lock, "a")  # stays open, and with it locked, until this program ends
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(f"Somebody else uses the VM ({options.lock} is locked). Try again when they are done.", file=sys.stderr)
            return 2
    report = ROOT / f"build/lab/windows-{datetime.datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    try:
        run = Run(options, report)
        off = run.pc.is_off()
        if "install" in options.parts:
            expect(off, "the VM is on, and going back to a clean Windows would throw away what somebody may be doing there. Shut it down first")
            expect(re.search(rf"^\s*{re.escape(options.clean)}\s", run.pc.switch("status") + "\n", re.M), f"the VM has no saved state called {options.clean}")
    except Failed as problem:
        print(f"Nothing was started: {problem}", file=sys.stderr)
        return 2
    report.mkdir(parents=True)
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, stopped)
    checks, results, code = [], {}, 2
    try:
        if "install" not in options.parts:
            if off:
                run.pc.switch("start")
            run.pc.ready()
        for name in options.parts:
            checks.append(attempt(run, name, results))
        states = set(results.values())
        code = 1 if "fail" in states else 2 if "infra" in states else 0
    except (Failed, KeyboardInterrupt) as problem:
        checks.append({"name": "the run", "what": "", "status": "infra", "message": f"stopped: {problem}", "notes": []})
    finally:
        # A second Ctrl+C must not leave the VM on.
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(number, signal.SIG_IGN)
        end = "The VM was left on (--keep-on)." if options.keep_on else shut_down(run)
        write_report(run, checks, code, end)
    return code if end.startswith("The VM") else max(code, 1)


if __name__ == "__main__":
    sys.exit(main())
