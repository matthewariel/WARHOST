"""Drives the Windows PC of the test from outside: switches it, runs PowerShell in it, and acts at its desktop.

run.py uses it. It needs two ssh names: one that opens PowerShell as administrator in the VM, for the same user whose desktop is on the
screen, and one that switches the VM. ssh lands in a session without a desktop. What needs one, such as Terminal or Docker Desktop, goes
through a scheduled task (desktop()).

No script ever stands in quotes on a command line. Three programs would read those quotes, each in its own way. Scripts go as a file or as
-EncodedCommand. What comes back is read with errors="replace" and without NUL, because Windows' own programs answer in several encodings.
"""
import base64
import json
import pathlib
import subprocess
import tempfile
import time

from common import Failed, expect

HERE = pathlib.Path(__file__).resolve().parent
OPTIONS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4")
FOLDER = "C:/test/warhost/vm"
POWER_LIMIT = 420  # Windows and Docker in it, after a restart or with the plug pulled
PAUSE = 1.0        # between two looks from here

START = r"""$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$env:Path += ";$env:ProgramFiles\Docker\Docker\resources\bin"
"""

# Empty until somebody is signed in and has a desktop. Before that, nothing can be done there.
WHO = r"""$c = Get-CimInstance Win32_ComputerSystem
if ($c.UserName -and (Get-Process explorer -ErrorAction SilentlyContinue)) {
  New-Item -ItemType Directory -Force C:/test/warhost/vm | Out-Null
  ConvertTo-Json -Compress @{ boot = [long]((Get-CimInstance Win32_OperatingSystem).LastBootUpTime.Ticks / 1e7); desktop = $c.UserName; me = [Security.Principal.WindowsIdentity]::GetCurrent().Name }
}
"""

# The wrapper writes the exit code last, so when it is there, everything else is written too. conhost --headless opens no window, which
# would otherwise lie in front of Terminal. The task has one fixed name, and a new one replaces what an aborted run has left.
# It is made through the old interface of the Task Scheduler. PowerShell's own commands for it take seven seconds longer each time.
DESK = r"""$d = 'C:/test/warhost/vm'; $n = 'warhost-vm-desk'
$s = New-Object -ComObject Schedule.Service; $s.Connect(); $f = $s.GetFolder('\')
try { $f.GetTask($n).Stop(0) } catch { }
Remove-Item $d/desk.log, $d/desk.code -ErrorAction SilentlyContinue
Set-Content $d/desk.cmd "@powershell -NoProfile -ExecutionPolicy Bypass -File $d/desk.ps1 > $d/desk.log 2>&1", "@> $d/desk.code echo %errorlevel%"
$t = $s.NewTask(0); $t.Settings.DisallowStartIfOnBatteries = $false
$t.Principal.RunLevel = 0                                                             # as a normal program, without administrator rights
$a = $t.Actions.Create(0); $a.Path = 'conhost.exe'; $a.Arguments = '--headless cmd.exe /c C:\test\warhost\vm\desk.cmd'
# 6 makes it or replaces it, and 3 runs it at the desktop where this user is signed in.
$task = $f.RegisterTaskDefinition($n, $t, 6, [Security.Principal.WindowsIdentity]::GetCurrent().Name, $null, 3)
[void]$task.Run($null)
$end = (Get-Date).AddSeconds(LIMIT)
do { Start-Sleep -Milliseconds 300; $code = Get-Content $d/desk.code -ErrorAction SilentlyContinue } while (-not $code -and (Get-Date) -lt $end)
if (Test-Path $d/desk.log) { Get-Content $d/desk.log -Encoding UTF8 }
if (-not $code) { $task.Stop(0); 'It did not end in time.'; exit 124 }
$f.DeleteTask($n, 0)
exit [int]"$code".Trim()
"""


def quote(text):
    """Writes a text so that PowerShell takes every character as it is."""
    return "'" + str(text).replace("'", "''") + "'"


def run(*command, timeout):
    """Runs a program here and gives back its code and both of its outputs. Too late counts as code 124."""
    try:
        done = subprocess.run([str(part) for part in command], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer within {timeout:.0f} s"
    return done.returncode, *(part.decode(errors="replace").replace("\0", "").strip() for part in (done.stdout, done.stderr))


def last_json(said):
    """Reads the last line of what a script has printed."""
    try:
        return json.loads(said.splitlines()[-1])
    except (ValueError, IndexError):
        raise Failed(f"Windows gave no answer that can be read: {said[-300:]!r}") from None


def quietly(probe, *given):
    """Asks something that may not work yet. Nothing instead of a Failed, for the loops that try again."""
    try:
        return probe(*given)
    except Failed:
        return None


def wait_for(probe, seconds, what):
    """Asks again until there is an answer, and gives it back. A question that fails is asked again too."""
    end = time.monotonic() + seconds
    while not (value := quietly(probe)):
        expect(time.monotonic() < end, f"{what}: not within {seconds} s")
        time.sleep(PAUSE)
    return value


class Windows:
    """The PC of the test. `report` is the folder for pictures and for everything Terminal has shown."""

    def __init__(self, ssh, switch, report):
        self.ssh, self.switch_name, self.report = ssh, switch, report
        self.pictures, self.closed = 0, set()

    def switch(self, *words):
        """Says one word to the switch of the VM. `stop` may take three minutes there."""
        code, said, problem = run("ssh", *OPTIONS, self.switch_name, " ".join(words), timeout=240)
        expect(code == 0, f"the switch refused \"{' '.join(words)}\": {problem or said}")
        return said

    def is_off(self):
        return "shut off" in self.switch("status")

    def admin(self, script, timeout=60):
        """Runs a script as administrator, without a desktop, and gives back what it printed."""
        code, said, problem = run("ssh", *OPTIONS, self.ssh, "powershell -NoProfile -OutputFormat Text -EncodedCommand "
                                  + base64.b64encode((START + script).encode("utf-16-le")).decode(), timeout=timeout)
        expect(code == 0, f"Windows did not do \"{script.strip().splitlines()[0][:100]}\" (code {code}): {(said[-600:] + ' ' + problem[-600:]).strip()}")
        return said

    def ask(self, script, timeout=60):
        """Runs a script whose last line is JSON."""
        return last_json(self.admin(script, timeout))

    def docker(self, words, timeout=60):
        """Runs one docker command. The words go to PowerShell as they are."""
        return self.admin(f"docker {words}\nexit $LASTEXITCODE", timeout)

    def who(self):
        """When Windows started and who is at the desktop, or nothing when it is not that far."""
        said = self.admin(WHO, 30)
        return last_json(said) if said else None

    def ready(self, before=None):
        """Waits until Windows has a desktop. With the start time of before, only a later start counts, never the old one still running."""
        def look():
            now = self.who()
            # Windows works its start time out from the clock, so a second more or less is no restart.
            return now if now and (before is None or abs(now["boot"] - before) > 5) else None
        now = wait_for(look, POWER_LIMIT, "Windows with a signed-in user")
        expect(now["me"].lower() == now["desktop"].lower(), f"ssh signs in as {now['me']}, but {now['desktop']} is at the desktop. It has to be the same user")
        return now["boot"]

    def copy(self, here, there):
        """Copies a file into the VM, or out of it when the first name begins with the name of the VM."""
        code, _, problem = run("scp", "-q", *OPTIONS, here, there, timeout=60)
        expect(code == 0, f"could not copy {here}: {problem}")

    def desktop(self, script, limit):
        """Runs a script as the person at the desktop, without administrator rights, and gives back what it printed."""
        with tempfile.TemporaryDirectory() as folder:
            file = pathlib.Path(folder, "desk.ps1")
            file.write_text(script, encoding="ascii")
            self.copy(file, f"{self.ssh}:{FOLDER}/desk.ps1")
        return self.admin(DESK.replace("LIMIT", str(limit)), limit + 60)

    def step(self, name, do, text="", shown=None, until="", limit=60):
        """One thing a person does, and what Terminal shows afterwards, without white space. A picture goes into the report each time."""
        self.pictures += 1
        name = f"{self.pictures:02}-{name}"
        picture = f"{FOLDER}/step.png"
        call = (f"Invoke-Step -Do {do} -Text {quote(text)} -Shown {quote(text if shown is None else shown)} -Until {quote(until)} "
                f"-Limit {limit} -Picture {quote(picture)}")
        # The script may need its limit for the window and once more for the text, and a bit for itself.
        seen = last_json(self.desktop((HERE / "desktop.ps1").read_text(encoding="ascii") + "\n" + call + "\n", 2 * limit + 60))
        with open(self.report / "terminal.txt", "a", encoding="utf-8") as file:
            file.write(f"== {name}\n{seen['screen']}\n")
        self.closed.update(seen["closed"])
        quietly(self.copy, f"{self.ssh}:{picture}", self.report / f"{name}.png")
        expect(seen["done"], f"step {name}: Terminal did not show what was expected within {limit} s. It ends with: {seen['screen'][-400:]}")
        return seen["screen"]
