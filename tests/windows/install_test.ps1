# Tests for windows/install.ps1 against a made-up PC. Nothing is installed, downloaded, or asked.
#
#   powershell -NoProfile -File tests/windows/install_test.ps1     on Windows, and the same with pwsh
#   docker run --rm -v "$PWD:/w" -w /w mcr.microsoft.com/powershell pwsh -NoProfile -File tests/windows/install_test.ps1
#
# It loads the functions of the script and replaces those that ask Windows, Docker, or the user with stand-ins, which read and change
# $global:World. Then it runs the script from start to end, as people do, and looks at what the PC is like afterwards and what was said.
# The stand-ins know only what was seen in a real Windows 11 on 2027-01-02. They do not prove that Windows behaves like that.
# On GitHub's own Windows machine it also tries the real firewall, the real second window, and the real questions to Windows. There that
# harms nobody, because the machine is thrown away. Everywhere else that part is left out, and the last line says so.
# Exit code 0 when everything passed.

$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot '../../windows/install.ps1'
. $script

# Kept for the tests of these two themselves, because the stand-ins below take their names.
$realInvokeDocker = (Get-Item function:Invoke-Docker).ScriptBlock
$realShowDocker = (Get-Item function:Show-Docker).ScriptBlock

$root = Join-Path ([IO.Path]::GetTempPath()) "warhost-test-$PID"
$exe = 'resources/com.docker.backend.exe'
$key = 'FAKE-KEY-FOR-TESTS-7Q4Z'
$utf8 = New-Object Text.UTF8Encoding $false


# ---- The made-up PC --------------------------------------------------------------------------------------------------------------

# A new PC with nothing on it, where all goes well, and somebody who presses Enter at the plan and then types login and key. Give the
# values that are different.
function New-Pc([hashtable]$Different = @{}) {
    if (Test-Path $root) { Remove-Item -Recurse -Force $root }
    foreach ($name in 'user', 'roaming', 'local', 'programs') { New-Item -ItemType Directory -Force (Join-Path $root $name) | Out-Null }
    $env:USERPROFILE = Join-Path $root 'user'
    $env:APPDATA = Join-Path $root 'roaming'
    $env:LOCALAPPDATA = Join-Path $root 'local'
    $env:ProgramFiles = Join-Path $root 'programs'
    $env:WARHOST_BRANCH = ''
    $env:WARHOST_IMAGE = ''
    $global:World = @{
        Said = @(); Asked = @(); Answers = @('', 'me@example.com'); Hidden = @($key); Did = @(); Admin = @(); Order = @()
        Is64 = $true; Build = 26100; Virtualization = $true; Memory = 16GB
        Wsl = $false; Winget = $true; WslCode = 0; WingetWorks = $true; AnswerToWindows = 'yes'; FirewallWorks = $true
        Features = 'Disabled,Disabled'; InstallNeedsRestart = $true; Mark = $false
        Rules = @(); Running = $false; StartSeconds = 136; NeverReady = $false; Hangs = $false; NeedsWsl = $true; Containers = @(); SettingsFile = $true
        PullCode = 0; UpCode = 0; ConfigCode = 0; Warhost = $false; Foreign = $null; PageWorks = $true; Sleep = 0; Address = '192.168.1.20'; Now = [datetime]'2027-01-02'
    }
    foreach ($name in $Different.Keys) { $World[$name] = $Different[$name] }
}

# A PC where the install is through, with the typed login and key.
function New-FinishedPc([hashtable]$Different = @{}) {
    New-Pc @{ InstallNeedsRestart = $false }
    Install-Warhost
    if (-not $World.Warhost) { throw "the install did not get through: $($World.Said -join ' / ')" }
    foreach ($name in 'Said', 'Asked', 'Did', 'Admin', 'Answers', 'Hidden', 'Order') { $World[$name] = @() }
    foreach ($name in $Different.Keys) { $World[$name] = $Different[$name] }
}

function Get-DockerFolder { Join-Path $env:ProgramFiles 'Docker/Docker' }
function Add-Docker {
    New-Item -ItemType Directory -Force (Join-Path (Get-DockerFolder) 'resources') | Out-Null
    Set-Content (Join-Path (Get-DockerFolder) $exe) 'not a program'
}
function Get-SettingsPath { Join-Path $env:APPDATA 'Docker/settings-store.json' }
function Set-Settings([string]$Text) {
    New-Item -ItemType Directory -Force (Split-Path (Get-SettingsPath)) | Out-Null
    [IO.File]::WriteAllText((Get-SettingsPath), $Text)
}
function Get-Env { [IO.File]::ReadAllText((Join-Path $env:USERPROFILE 'WARHOST/.env')) }
function Set-Env([string]$Text) {
    New-Item -ItemType Directory -Force (Join-Path $env:USERPROFILE 'WARHOST') | Out-Null
    [IO.File]::WriteAllText((Join-Path $env:USERPROFILE 'WARHOST/.env'), $Text)
}

# The stand-ins. Each has the name of the function it replaces.
function Say([string]$Text, [string]$Color) { $World.Said += $Text; $World.Order += "say: $Text" }
function Ask([string]$Question) {
    $World.Asked += $Question
    $World.Order += "ask: $Question"
    $answer, $rest = $World.Answers
    $World.Answers = @($rest | Where-Object { $null -ne $_ })
    "$answer"
}
function Ask-Hidden([string]$Question) {
    $World.Asked += $Question
    $World.Order += "ask: $Question"
    $answer, $rest = $World.Hidden
    $World.Hidden = @($rest | Where-Object { $null -ne $_ })
    "$answer"
}
function Get-Now { $World.Now }
function Wait-Moment { $World.Now = $World.Now.AddSeconds(2) }
function Get-Pc { [pscustomobject]@{ Is64 = $World.Is64; Build = $World.Build; Virtualization = $World.Virtualization; Memory = $World.Memory } }
function Test-Wsl { $World.Wsl }
function Test-Winget { $World.Winget }
function Test-DockerRunning { $World.Running }
function Start-DockerDesktop([string]$Folder) {
    $World.Did += 'start docker'
    $World.Order += 'start docker'
    $World.Running = $true
    $World.StartedAt = $World.Now
    if ($World.SettingsFile -and -not (Test-Path (Get-SettingsPath))) { Set-Settings '{"AutoStart": false, "SettingsVersion": 43}' }
}
function Invoke-Docker([string[]]$Words) {
    $code, $lines = 0, @()
    switch ($Words[0]) {
        'info' {
            $World.Order += 'question to docker'
            # Docker that came up with Windows keeps the one who asks waiting until it is ready.
            if ($World.Hangs -and $World.Running) { $World.Now = $World.StartedAt.AddSeconds($World.StartSeconds); $World.Hangs = $false }
            $ready = $World.Running -and ($World.Wsl -or -not $World.NeedsWsl) -and -not $World.Mark -and -not $World.NeverReady
            if (-not $ready -or ($World.Now - $World.StartedAt).TotalSeconds -lt $World.StartSeconds) { $code = 1 }
        }
        'ps' { $lines = $World.Containers }
        'desktop' { $World.Did += 'stop docker'; $World.Running = $false; $World.Containers = @() }
        'start' { $lines = @($Words | Select-Object -Skip 1 | Where-Object { $_ -ne 'made with --rm' }); $World.Containers = $lines }
        'container' {
            if ($null -ne $World.Foreign) { $lines = $World.Foreign } elseif ($World.Warhost) { $lines = 'warhost_settings ' } else { $code = 1 }
        }
        'compose' { $World.Did += 'docker config'; $code = $World.ConfigCode }
        default { throw "the stand-in for Docker does not know $Words" }
    }
    [pscustomobject]@{ Code = $code; Lines = $lines }
}
function Show-Docker([string[]]$Words) {
    if ($Words[0] -eq 'logs') { $World.Did += 'show the log'; return 0 }
    $World.Did += "docker $($Words[-1])" -replace '-d$', 'up'
    if ($Words -contains 'pull') { return $World.PullCode }
    if ($World.UpCode -eq 0) { $World.Warhost = $true }
    $World.UpCode
}
function Get-File([string]$Address, [string]$File) { $World.Did += "download $Address"; Set-Content $File '# windows/install.ps1 saves this file' }
function Get-PageVersion { if ($World.Warhost -and $World.PageWorks) { '1.31' } }
function Open-Page { $World.Did += 'open the page' }
function Get-HomeAddress { $World.Address }
function Get-SleepMinutes { $World.Sleep }
function Test-RestartMark { $World.Mark }
function Set-RestartMark { $World.Mark = $true }
# After the first restart Docker starts by itself, although its own switch for that is off.
function Restart-Pc {
    $World.Did += 'restart'; $World.Mark = $false; $World.Running = $false
    if (-not (Find-Docker (Get-DockerPlaces))) { return }
    Start-DockerDesktop ''
    $World.Hangs = $true
}
function Get-FirewallRules { $World.Rules | Where-Object { $_.Direction -eq 'Inbound' } }
function Add-FirewallRule($Rule, [string]$Program) {
    if (-not $World.FirewallWorks) { throw 'access denied' }
    $World.Rules += New-Rule $Rule.Name 'Allow' $Program $Rule.Ports $Rule.Title
}
function New-Rule([string]$Name, [string]$Action, [string]$Program, [string]$Ports = 'Any', [string]$Title = $Name) {
    [pscustomobject]@{ Name = $Name; Title = $Title; Direction = 'Inbound'; Action = $Action; Enabled = $true; Program = $Program; Ports = $Ports }
}
# These three are Windows' own commands, so that removing rules is tested with the script's real function. They go before the real part.
function Get-NetFirewallRule {
    [CmdletBinding()] param([string]$Name, [Parameter(ValueFromPipeline)]$Of)
    process { if ($Of) { $Of } else { $World.Rules | Where-Object { $_.Name -like $Name } } }
}
function Get-NetFirewallApplicationFilter { [CmdletBinding()] param([string]$Program) $World.Rules | Where-Object { $_.Program -eq $Program } }
function Remove-NetFirewallRule {
    [CmdletBinding()] param([Parameter(ValueFromPipeline)]$Rule)
    process { $World.Rules = @($World.Rules | Where-Object { $_.Name -ne $Rule.Name }) }
}
function Install-Wsl {
    $World.Did += 'install wsl'
    if ($World.WslCode -eq 0) { $World.Wsl = $true; if ($World.InstallNeedsRestart) { $World.Features = 'Enabled,Enabled' } }
    $World.WslCode
}
function Install-Docker {
    $World.Did += 'install docker'
    if (-not $World.WingetWorks) { return -1978335212 }
    Add-Docker
    0
}
function Get-Features { $World.Features }
function Test-RebootPending { $false }
# Runs the administrator's text as the second window would, only without a window. Inside it finds the same stand-ins.
function Start-AdminPart([string]$Code) {
    $World.Admin += $Code
    $World.Order += 'second window'
    if ($World.AnswerToWindows -eq 'no') { return 1223 }
    if ($World.AnswerToWindows -eq 'window closed') { return -1073741510 }
    @(& ([scriptblock]::Create($Code)))[-1]
}


# ---- Checks ----------------------------------------------------------------------------------------------------------------------

$global:Failed = 0
$global:Passed = 0
function Check([string]$What, [scriptblock]$Test) {
    try { & $Test | Out-Null; $global:Passed++; Write-Host "ok    $What" }
    catch { $global:Failed++; Write-Host "FAIL  $What`n      $($_.Exception.Message) (line $($_.InvocationInfo.ScriptLineNumber))" -ForegroundColor Red }
}
function Assert($Right, [string]$Otherwise) { if (-not $Right) { throw $Otherwise } }
function Assert-Same($Want, $Got) { if ("$Want" -cne "$Got") { throw "wanted <$Want>, got <$Got>" } }
function Assert-Said([string]$Words) { Assert ("$($World.Said -join "`n")".Contains($Words)) "nobody said <$Words>, but: $($World.Said -join ' / ')" }
function Assert-NotSaid([string]$Words) { Assert (-not "$($World.Said -join "`n")".Contains($Words)) "somebody said <$Words>" }
function Assert-Untouched {
    Assert-Same '' ($World.Did -join ', ')
    Assert-Same 0 $World.Admin.Count
    Assert (-not (Test-Path (Join-Path $env:USERPROFILE 'WARHOST'))) 'the folder WARHOST was made'
}
# Looks whether the first of these came before the second. Both have to be there.
function Assert-Before([string]$First, [string]$Second) {
    $one, $two = $First, $Second | ForEach-Object { $words = $_; for ($i = 0; $i -lt $World.Order.Count; $i++) { if ($World.Order[$i].StartsWith($words)) { $i; break } } }
    Assert ($null -ne $one -and $null -ne $two -and $one -lt $two) "<$First> has to come before <$Second>, but: $($World.Order -join ' / ')"
}
function Assert-NoMark([string]$File) { Assert ([IO.File]::ReadAllBytes($File)[0] -ne 0xEF) "$File starts with the invisible mark that Docker may not read" }

Check 'A PC with an Arm processor is told so, and nothing is changed' {
    New-Pc @{ Is64 = $false }; Install-Warhost
    Assert-Said '64-bit Intel or AMD'; Assert-Untouched
}
Check 'Windows 11 22H2 is told to update, and nothing is changed' {
    New-Pc @{ Build = 22621 }; Install-Warhost
    Assert-Said 'Windows Update'; Assert-Untouched
}
Check 'With virtualization off it names the switch in the BIOS, and nothing is changed' {
    New-Pc @{ Virtualization = $false }; Install-Warhost
    Assert-Said 'AMD-V'; Assert-Untouched
}
Check 'Windows 11 23H2, the oldest that works, gets through' {
    New-Pc @{ Build = 22631; InstallNeedsRestart = $false }; Install-Warhost
    Assert $World.Warhost 'WARHOST was not started'
}
Check 'Little memory is a warning and no stop' {
    New-Pc @{ Memory = 8GB }; Install-Warhost
    Assert-Said '8 GB of memory'; Assert-Same 1 $World.Admin.Count
}
Check 'A PC with 16 GB, of which graphics takes a part, gets no warning' {
    New-Pc @{ Memory = 15.2GB }; Install-Warhost
    Assert-NotSaid 'of memory'; Assert-Same 1 $World.Admin.Count
}
Check 'Before the first change it lists what will happen and names the terms of Docker Desktop' {
    New-Pc @{ Answers = @('n') }; Install-Warhost
    foreach ($words in 'Install WSL', 'Install Docker Desktop', 'firewall', 'https://docs.docker.com/subscription-billing/desktop-license/') { Assert-Said $words }
    Assert-Said 'Nothing was changed'; Assert-Untouched
}
Check 'A bare PC gets WSL, Docker and the firewall with one question, and then the restart' {
    New-Pc; Install-Warhost
    Assert-Same 1 $World.Admin.Count
    Assert-Same 'install wsl, install docker' ($World.Did -join ', ')
    Assert-Same 'WARHOST-games-TCP WARHOST-games-UDP WARHOST-page' ($World.Rules.Name -join ' ')
    Assert-Said 'irm https://raw.githubusercontent.com/matthewariel/WARHOST/main/windows/install.ps1 | iex'
    Assert-Said 'Windows has to restart'
    Assert-Same 4 $World.Asked.Count
}
Check 'Login and key are asked for before anything is installed and before Docker opens its windows' {
    New-Pc @{ InstallNeedsRestart = $false }; Install-Warhost
    Assert-Before 'ask: Press Enter' 'ask: Eugen login'; Assert-Before 'ask: Eugen dedicated key' 'second window'; Assert-Before 'second window' 'start docker'
    Assert-Before 'say:   - Ask for your Eugen login and key' 'ask: Press Enter'
}
Check 'Enter alone does not restart the PC, y does' {
    New-Pc; Install-Warhost; Assert ($World.Did -notcontains 'restart') 'it restarted after Enter'
    New-Pc @{ Answers = @('', 'me', 'y') }; Install-Warhost
    Assert ($World.Did -contains 'restart') 'no restart after y'
}
Check 'The same line without the restart only asks for the restart again' {
    New-Pc; Install-Warhost; $World.Did = @(); Install-Warhost
    Assert-Same '' ($World.Did -join ', '); Assert-Same 1 $World.Admin.Count
}
Check 'After the restart it goes on without an administrator, up to the page' {
    New-Pc @{ Answers = @('', 'me', 'y') }; Install-Warhost
    $World.Did = @(); $World.Said = @(); $World.Asked = @(); $World.Order = @(); Install-Warhost
    Assert-Same 1 $World.Admin.Count; Assert-Same 1 $World.Asked.Count
    Assert-Same 'stop docker, start docker, download https://raw.githubusercontent.com/matthewariel/WARHOST/main/docker-compose.windows.yml, docker config, docker pull, docker up, open the page' ($World.Did -join ', ')
    Assert-Said 'http://192.168.1.20:11400/'; Assert-Said '10400 to 10404 to 192.168.1.20'; Assert-Said 'signed in'
    Assert-NotSaid 'https://docs.docker.com/subscription-billing'
}
Check 'Docker that starts with Windows keeps nobody waiting before the plan, and then it says what it waits for' {
    New-Pc @{ Answers = @('', 'me', 'y') }; Install-Warhost
    $World.Order = @(); Install-Warhost
    Assert-Before 'ask: Press Enter' 'question to docker'; Assert-Before 'say: Waiting until Docker Desktop is ready' 'question to docker'
    Assert-Before 'say: Docker and WSL may each open a welcome window' 'question to docker'
}
Check 'Docker that runs without WSL is asked, and WSL is not installed beside it' {
    New-Pc @{ NeedsWsl = $false; Running = $true; StartedAt = [datetime]'2026-12-31' }; Add-Docker; Install-Warhost
    Assert ($World.Did -notcontains 'install wsl') 'WSL was installed'; Assert $World.Warhost 'WARHOST was not started'
}
Check 'Without a need for a restart it goes on in the same run' {
    New-FinishedPc
    Assert $World.Warhost 'WARHOST was not started'
}
Check 'The second run asks for nothing twice and only brings the newest version' {
    New-FinishedPc; $before = Get-Env; $settings = [IO.File]::ReadAllText((Get-SettingsPath)); Install-Warhost
    Assert-Same 0 $World.Admin.Count; Assert-Same 1 $World.Asked.Count
    Assert-Same 'docker config, docker pull, docker up, open the page' (($World.Did | Where-Object { $_ -notlike 'download*' }) -join ', ')
    Assert-Same $before (Get-Env); Assert-Same $settings ([IO.File]::ReadAllText((Get-SettingsPath))); Assert-Same 3 $World.Rules.Count
    Assert-Said 'every match on them ends'
    Assert-Said 'Its page:'; Assert-NotSaid 'Set up your first server'
}
Check 'The answer No to Windows gets a sentence, and nothing goes on' {
    New-Pc @{ AnswerToWindows = 'no' }; Install-Warhost
    Assert-Said 'answer Yes'; Assert-Same '' ($World.Did -join ', ')
    # What was typed is kept for the next try.
    $World.AnswerToWindows = 'yes'; $World.Asked = @(); Install-Warhost
    Assert ($World.Asked -notcontains 'Eugen login') 'the login was asked for again'; Assert-Same 'install wsl, install docker' ($World.Did -join ', ')
}
Check 'A second window that was closed gets a sentence, and nothing goes on' {
    New-Pc @{ AnswerToWindows = 'window closed' }; Install-Warhost
    Assert-Said 'leave that window open'; Assert-Same '' ($World.Did -join ', ')
}
Check 'A PC without winget is told where to get it, before Windows asks anything' {
    New-Pc @{ Winget = $false }; Install-Warhost
    Assert-Said 'App Installer'; Assert-Same 0 $World.Admin.Count
}
Check 'A winget that fails gets a sentence, also when it only fails as administrator' {
    New-Pc @{ WingetWorks = $false }; Install-Warhost
    Assert-Said 'Docker Desktop could not be installed'; Assert ($World.Did -notcontains 'start docker') 'it went on'
    New-Pc
    Assert-Same 80 (& { function Test-Winget { $false }; Invoke-AdminPart $false $true $false (Get-DockerPlaces) })
}
Check 'An administrator account without winget is told to sign in once, and not to get what this account has' {
    New-Pc
    & { function Start-AdminPart { 80 }; Install-Warhost }
    Assert-Said 'Sign in to Windows with that account once'; Assert-NotSaid 'App Installer'
}
Check 'A compose file in our folder that is not ours stays as it is, and nothing is changed' {
    New-Pc; $file = Join-Path $env:USERPROFILE 'WARHOST/docker-compose.yml'
    New-Item -ItemType Directory (Split-Path $file) | Out-Null
    $theirs = [IO.File]::ReadAllText((Join-Path $PSScriptRoot '../../docker-compose.yml')).Replace('YOUR_EUGEN_LOGIN_HERE', 'typed-login'); [IO.File]::WriteAllText($file, $theirs)
    Install-Warhost
    Assert-Said 'did not write'; Assert-Same $theirs ([IO.File]::ReadAllText($file)); Assert-Same '' ($World.Did -join ', '); Assert-Same 0 $World.Asked.Count
    # And the one the script really saves has to be known again, or nobody could ever update.
    New-FinishedPc; Copy-Item (Join-Path $PSScriptRoot '../../docker-compose.windows.yml') (Join-Path $env:USERPROFILE 'WARHOST/docker-compose.yml')
    Install-Warhost; Assert-Same 1 $World.Asked.Count; Assert ($World.Did -contains 'docker up') 'our own file was taken for a stranger'
}
Check 'A container named warhost with other settings is left alone' {
    foreach ($theirs in '', 'somebody_settings ', 'my_warhost_settings_2 ') {
        New-Pc @{ InstallNeedsRestart = $false; Foreign = $theirs }; Install-Warhost
        Assert-Said 'did not make'; Assert ($World.Did -notcontains 'docker up') 'it was replaced'
    }
}
Check 'A file .env that Docker cannot read gets its own sentence, and Docker''s words with the key stay hidden' {
    New-FinishedPc @{ ConfigCode = 1 }; Install-Warhost
    Assert-Said 'cannot read the file .env'; Assert ($World.Did -notcontains 'docker pull') 'it went on'
}
Check 'WSL that fails gets a sentence, and Docker is not installed on top' {
    New-Pc @{ WslCode = 1 }; Install-Warhost
    Assert-Said 'WSL could not be installed'; Assert-Same 'install wsl' ($World.Did -join ', ')
}
Check 'A firewall that cannot be set is a warning, and WARHOST still runs' {
    New-Pc @{ FirewallWorks = $false; InstallNeedsRestart = $false }; Install-Warhost
    Assert-Said 'firewall could not be set'; Assert $World.Warhost 'WARHOST was not started'
}
Check 'Block rules of Docker go, and every other rule stays' {
    New-FinishedPc
    $docker = "$(Get-DockerPlaces | Select-Object -First 1)\resources\com.docker.backend.exe"
    $World.Rules += New-Rule 'TCP Query User{1}' 'Block' $docker.ToLower()
    $World.Rules += New-Rule 'UDP Query User{1}' 'Block' $docker
    $World.Rules += New-Rule 'somebody else' 'Block' 'C:\Games\other.exe'
    $World.Rules += New-Rule 'my own' 'Allow' $docker
    $World.Rules += New-Rule 'on the way out' 'Block' $docker
    $World.Rules[-1].Direction = 'Outbound'
    $World.Rules += New-Rule 'WARHOLA' 'Block' 'C:\Games\warhola.exe'
    Install-Warhost
    Assert-Same 1 $World.Admin.Count
    Assert-Same 'my own on the way out somebody else WARHOLA WARHOST-games-TCP WARHOST-games-UDP WARHOST-page' (($World.Rules.Name | Sort-Object) -join ' ')
}
Check 'Our own rules are put right when they have other ports or are switched off' {
    New-FinishedPc; $World.Rules[0].Ports = '10400'; Install-Warhost
    Assert-Same '10400-10404 10400-10404 11400' ($World.Rules.Ports -join ' '); Assert-Same 1 $World.Admin.Count
    New-FinishedPc; $World.Rules[2].Enabled = $false; Install-Warhost
    Assert-Same 1 $World.Admin.Count
}
Check 'Docker Desktop that was installed for one user is found, and the firewall opens for it' {
    New-Pc @{ Wsl = $true }
    $folder = Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop'
    New-Item -ItemType Directory -Force (Join-Path $folder 'resources') | Out-Null; Set-Content (Join-Path $folder $exe) 'x'
    Install-Warhost
    Assert ($World.Did -notcontains 'install docker') 'Docker was installed again'
    Assert ($World.Rules[0].Program -like '*DockerDesktop*') 'the rule is for another program'
}

# What is typed, and the line Docker has to find. Each of these pairs was read back with a real "docker compose config".
$allowed = @(
    @('plain', '"plain"'), @("it's", '"it''s"'), @('a$b', '"a\$b"'), @('${HOME}', '"\${HOME}"'), @('$$', '"\$\$"'), @('#a#b', '"#a#b"'), @('%PATH%!`', '"%PATH%!`"'),
    @("'quoted'", '"''quoted''"')
)
# WARHOST refuses these, and the script before it. Written and read back they still have to be right, or the script would not notice them.
$refused = @(
    @('a"b', '"a\"b"'), @('a\b', '"a\\b"'), @('ends in \', '"ends in \\"'), @('\$ \" \n', '"\\\$ \\\" \\n"'), @('a b  c', '"a b  c"'), @('a#b # c', '"a#b # c"'), @("a`tb", "`"a`tb`"")
)
Check 'Login and key arrive in .env so that Docker takes every character as it is' {
    foreach ($pair in $allowed) {
        New-Pc @{ InstallNeedsRestart = $false; Answers = @('', $pair[0]); Hidden = @($pair[0]) }; Install-Warhost
        $lines = (Get-Env) -split "`n"
        Assert ($lines -ccontains "EUGEN_LOGIN=$($pair[1])") "the login <$($pair[0])> became: $($lines -like 'EUGEN_LOGIN*')"
        Assert ($lines -ccontains "EUGEN_DEDICATED_KEY=$($pair[1])") "the key <$($pair[0])> became: $($lines -like 'EUGEN_DED*')"
        # The next run has to read it as good, and not ask again.
        $World.Asked = @(); Install-Warhost; Assert-Same 1 $World.Asked.Count
    }
}
Check 'A value in .env is read as Docker reads it' {
    foreach ($pair in $allowed + $refused) {
        $line = Set-EnvValue @() 'KEY' $pair[0]
        Assert-Same "KEY=$($pair[1])" $line; Assert-Same $pair[0] (Get-EnvValue $line 'KEY')
    }
    # Written by hand. Docker gave the same for each.
    foreach ($pair in @('abc # mine', 'abc'), @('"a\$b" # mine', 'a$b'), @("'a`$b' # mine", 'a$b'), @('#abc', '#abc'), @('ab#c', 'ab#c'), @('"a\\b"', 'a\b'), @('', '')) {
        Assert-Same $pair[1] (Get-EnvValue @('OTHER=1', "KEY=$($pair[0])") 'KEY')
    }
}
Check 'A login or key that WARHOST would refuse gets its sentence and is asked for again' {
    foreach ($pair in $refused) {
        New-Pc @{ InstallNeedsRestart = $false; Answers = @('', $pair[0], 'me'); Hidden = @($key) }; Install-Warhost
        Assert-Same 2 @($World.Asked -eq 'Eugen login').Count
        New-Pc @{ InstallNeedsRestart = $false; Hidden = @($pair[0], $key) }; Install-Warhost
        Assert-Same 2 @($World.Asked -like 'Eugen dedicated key*').Count
        if ($pair[0] -notmatch "`t") { Assert-Said 'cannot be spaces, quotes, or backslashes' }
        Assert ((Get-Env).Contains("EUGEN_DEDICATED_KEY=`"$key`"")) (Get-Env); Assert-NotSaid $pair[0]
    }
}
Check 'A value in .env that cannot work is asked for again with the reason, and a good one is not' {
    New-FinishedPc; Set-Env "EUGEN_LOGIN=`"a\`$b`"`nEUGEN_DEDICATED_KEY=`"SECRET\\1 x`"`n"
    $World.Hidden = @($key); Install-Warhost
    Assert-Same 2 $World.Asked.Count; Assert-Said 'EUGEN_DEDICATED_KEY in the file .env cannot be used. There cannot be spaces'; Assert-NotSaid 'SECRET'
    Assert-Same "EUGEN_LOGIN=`"a\`$b`"`nEUGEN_DEDICATED_KEY=`"$key`"`n" (Get-Env)
}
Check 'Login and key in .env are not asked for again, and only what is missing is' {
    New-FinishedPc
    Set-Env "# mine`nEUGEN_LOGIN='me'`nWEB_PASSWORD='p `$x'`nEUGEN_DEDICATED_KEY=YOUR_EUGEN_DEDICATED_KEY_HERE`nEXPOSEDIP=198.51.100.7`n"
    $World.Hidden = @($key); Install-Warhost
    Assert-Same 2 $World.Asked.Count
    Assert-Same "# mine`nEUGEN_LOGIN='me'`nWEB_PASSWORD='p `$x'`nEUGEN_DEDICATED_KEY=`"$key`"`nEXPOSEDIP=198.51.100.7`n" (Get-Env)
}
Check 'Empty answers, the examples, and a paste that went wrong are asked again' {
    New-Pc @{ InstallNeedsRestart = $false; Answers = @('', ' ', 'YOUR_EUGEN_LOGIN_HERE', '  me  '); Hidden = @('', 'YOUR_EUGEN_DEDICATED_KEY_HERE', [string][char]0x16, $key) }; Install-Warhost
    Assert ((Get-Env).Contains("EUGEN_LOGIN=`"me`"`nEUGEN_DEDICATED_KEY=`"$key`"")) (Get-Env)
    Assert-Said 'right mouse button'
}
Check 'Somebody without a login or without a key is told how to get them, and nothing is installed or saved' {
    New-Pc @{ Hidden = @() }; Install-Warhost
    Assert-Said 'How to get them'; Assert-Same 0 $World.Admin.Count; Assert-Same '' ($World.Did -join ', ')
    New-Pc @{ Answers = @(); Hidden = @() }; Install-Warhost
    Assert-Said 'How to get them'; Assert-Same 0 $World.Admin.Count; Assert-Same '' ($World.Did -join ', '); Assert (-not (Test-Path (Join-Path $env:USERPROFILE 'WARHOST/.env'))) '.env was written'
}
Check 'The key is never on the screen or in a command, only its last 4 characters' {
    New-Pc @{ InstallNeedsRestart = $false }; Install-Warhost
    Assert-NotSaid $key; Assert-Said 'ends in 7Q4Z'
    Assert (-not (($World.Did + $World.Asked + $World.Admin) -join ' ').Contains($key)) 'the key is in a question or a command'
    New-Pc @{ InstallNeedsRestart = $false; Answers = @('', 'me'); Hidden = @('short1') }; Install-Warhost
    Assert-NotSaid 'ort1'
}
Check 'Docker starts at sign-in from now on, and its other settings stay as they are' {
    New-Pc @{ InstallNeedsRestart = $false }
    Set-Settings "{`n  `"AutoStart`" : false,`n  `"Proxy`": {`"http`": `"<a>&'b'`"}, `"When`": `"2027-01-02T03:04:05Z`", `"One`": [1], `"Big`": 1.50`n}"
    Install-Warhost
    Assert-Same "{`n  `"OpenUIOnStartupDisabled`": true,`n  `"AutoStart`" : true,`n  `"Proxy`": {`"http`": `"<a>&'b'`"}, `"When`": `"2027-01-02T03:04:05Z`", `"One`": [1], `"Big`": 1.50`n}" ([IO.File]::ReadAllText((Get-SettingsPath)))
    Assert-NoMark (Get-SettingsPath); Assert-NoMark (Join-Path $env:USERPROFILE 'WARHOST/.env')
    # The file was there before the first start, so one start is enough.
    Assert-Same 1 @($World.Did -eq 'start docker').Count
    Assert-NotSaid 'does not start by itself'
}
Check 'Settings of Docker that look different are left alone, and the clicks are named' {
    Assert-Same '{"OpenUIOnStartupDisabled":true,"AutoStart":true}' ((Edit-DockerSettings '{}') -replace '\s')
    foreach ($text in '', 'nonsense', '[]', '"AutoStart"', '{"AutoStart": "no"}', '{"AutoStart": false, "x": {"AutoStart": false}}') {
        Assert-Same '' (Edit-DockerSettings $text)
    }
    New-Pc @{ InstallNeedsRestart = $false }; Set-Settings '{"AutoStart": "no"}'; Install-Warhost
    Assert-Same '{"AutoStart": "no"}' ([IO.File]::ReadAllText((Get-SettingsPath))); Assert-Said 'Settings, General'
    New-Pc @{ InstallNeedsRestart = $false; Answers = @('', 'me'); Hidden = @($key); SettingsFile = $false }; Install-Warhost
    Assert-Said 'Settings, General'; Assert $World.Warhost 'WARHOST was not started'
}
Check 'Docker with somebody''s own containers is only stopped after a yes' {
    foreach ($answer in '', 'y') {
        New-Pc @{ Wsl = $true; Running = $true; StartedAt = [datetime]'2026-12-31'; Containers = @('jellyfin'); Answers = @('', 'me', $answer) }
        Add-Docker; Set-Settings '{"AutoStart": false}'; Install-Warhost
        Assert-Said 'jellyfin'; Assert $World.Warhost 'WARHOST was not started'
        Assert-Same ($answer -eq 'y') ($World.Did -contains 'stop docker')
        Assert-Same ($answer -eq 'y') ([IO.File]::ReadAllText((Get-SettingsPath)) -match '"AutoStart": true')
        Assert-Same 'jellyfin' ($World.Containers -join ' '); Assert-NotSaid 'did not start again'
    }
    New-Pc @{ Wsl = $true; Running = $true; StartedAt = [datetime]'2026-12-31'; Containers = @('jellyfin', 'made with --rm'); Answers = @('', 'me', 'y') }
    Add-Docker; Set-Settings '{"AutoStart": false}'; Install-Warhost
    Assert-Said 'did not start again: made with --rm.'; Assert-Same 'jellyfin' ($World.Containers -join ' ')
}
Check 'Docker that already starts at sign-in is not stopped' {
    New-Pc @{ Wsl = $true; Running = $true; StartedAt = [datetime]'2026-12-31' }
    Add-Docker; Set-Settings '{"AutoStart": true, "OpenUIOnStartupDisabled": true}'; Install-Warhost
    Assert ($World.Did -notcontains 'stop docker') 'it was stopped'
}
Check 'A later run leaves the start at sign-in alone when somebody has turned it off' {
    New-FinishedPc; Set-Settings '{"AutoStart": false}'; Install-Warhost
    Assert-Same '{"AutoStart": false}' ([IO.File]::ReadAllText((Get-SettingsPath)))
}
Check 'A first run that broke off after the login still lets Docker start at sign-in on the next one' {
    New-Pc @{ InstallNeedsRestart = $false; NeverReady = $true }; Install-Warhost
    Assert ((Get-Env).Contains($key)) 'the key was not saved'; Assert-Same 'False' (ConvertFrom-Json ([IO.File]::ReadAllText((Get-SettingsPath)))).AutoStart
    $World.NeverReady = $false; $World.Asked = @(); Install-Warhost
    Assert-Same 1 $World.Asked.Count; Assert-Same 'True' (ConvertFrom-Json ([IO.File]::ReadAllText((Get-SettingsPath)))).AutoStart
    Assert $World.Warhost 'WARHOST was not started'
}
Check 'Docker that never gets ready is a stop after 5 minutes, not later' {
    New-Pc @{ InstallNeedsRestart = $false; NeverReady = $true }; Install-Warhost
    Assert-Said 'within 5 minutes'; Assert-Same 302 (($World.Now - [datetime]'2027-01-02').TotalSeconds + 2); Assert (-not $World.Warhost) 'it went on'
}
Check 'A failed download, a taken port, and a silent page each get a sentence, and the page is not opened' {
    foreach ($case in @(@{ PullCode = 1 }, 'could not be downloaded'), @(@{ UpCode = 1 }, '10400 to 10404 or 11400'), @(@{ PageWorks = $false }, 'Its log is above')) {
        New-FinishedPc $case[0]; $World.Warhost = $false; Install-Warhost
        Assert-Said $case[1]; Assert ($World.Did -notcontains 'open the page') 'the page was opened'
        Assert-Same ($case[1] -like '*log*') ($World.Did -contains 'show the log')
    }
    New-FinishedPc
    & { function Get-File { throw 'no connection' }; Install-Warhost }
    Assert-Said 'no connection'; Assert ($World.Did -notcontains 'docker pull') 'it went on'
}
Check 'Sleep while plugged in is named with its minutes, and only then' {
    New-FinishedPc @{ Sleep = 30 }; Install-Warhost; Assert-Said 'after 30 minutes'
    foreach ($never in 0, $null) { New-FinishedPc @{ Sleep = $never }; Install-Warhost; Assert-NotSaid 'goes to sleep' }
}
Check 'Without an address at home it says so in words' {
    New-FinishedPc @{ Address = $null }; Install-Warhost
    Assert-Said 'to the address of this PC'; Assert-NotSaid 'http://:'
}
Check 'A branch for tests is used for every download and in the line to paste' {
    New-Pc; $env:WARHOST_BRANCH = 'try'; $env:WARHOST_IMAGE = 'example.com/x:1'; Install-Warhost
    Assert-Said '$env:WARHOST_BRANCH=''try''; $env:WARHOST_IMAGE=''example.com/x:1''; irm https://raw.githubusercontent.com/matthewariel/WARHOST/try/windows/install.ps1 | iex'
    New-FinishedPc; $env:WARHOST_BRANCH = 'try'; Install-Warhost; $env:WARHOST_BRANCH = ''; $env:WARHOST_IMAGE = ''
    Assert ($World.Did -contains 'download https://raw.githubusercontent.com/matthewariel/WARHOST/try/docker-compose.windows.yml') "$($World.Did)"
}
Check 'An error nobody thought of ends in a sentence, and the window people typed in stays as it was' {
    New-Pc; $ErrorActionPreference = 'Continue'
    & { function Get-Pc { throw 'odd' }; Install-Warhost }
    Assert-Same 'Continue' $ErrorActionPreference
    Assert-Said 'does not know: odd'
}

# From here on real programs run: this PowerShell in a second process, and a small program called docker.
$shell = (Get-Process -Id $PID).Path
$onWindows = $env:OS -eq 'Windows_NT'
New-Pc

Check 'What Docker writes to the error output is no error' {
    $folder = Join-Path $root 'bin'; New-Item -ItemType Directory $folder | Out-Null
    if ($onWindows) { Set-Content (Join-Path $folder 'docker.cmd') "@echo off`r`necho progress 1>&2`r`necho answer`r`nif not %2==desktop-linux exit /b 9`r`nexit /b %3" -Encoding Ascii }
    else { [IO.File]::WriteAllText("$folder/docker", "#!/bin/sh`necho progress >&2`necho answer`n[ `$2 = desktop-linux ] || exit 9`nexit `$3`n"); chmod +x "$folder/docker" }
    $path = $env:PATH; $env:PATH = $folder + [IO.Path]::PathSeparator + $env:PATH
    try {
        $got = & $realInvokeDocker @('0'); Assert-Same '0 answer' "$($got.Code) $($got.Lines)"
        Assert-Same 7 (& $realInvokeDocker @('7')).Code
        Assert-Same 7 (@(& $realShowDocker @('7'))[-1])
    }
    finally { $env:PATH = $path }
}
# The words the second window gets, with this PowerShell and without administrator rights.
function Invoke-Second([string]$File, [byte[]]$Bytes) {
    $words = Get-AdminArguments $File $Bytes
    Assert ($words.Length -lt 1900) "the command has $($words.Length) characters. Windows cuts it off at about 2000"
    (Start-Process $shell -ArgumentList $words -Wait -PassThru -NoNewWindow).ExitCode
}
Check 'The second window runs the text it was given, and its code comes back' {
    # With the plain apostrophe and the curly one, which PowerShell takes for the same.
    $file = Join-Path $root "it's O$([char]0x2019)Neil's long name so that the command gets long.tmp"
    $bytes = $utf8.GetBytes("'some output'`n76"); [IO.File]::WriteAllBytes($file, $bytes)
    Assert-Same 76 (Invoke-Second $file $bytes)
}
Check 'A file that somebody swapped is not run' {
    $file = Join-Path $root 'swapped.tmp'; $proof = Join-Path $root 'proof'
    [IO.File]::WriteAllText($file, "Set-Content '$proof' x; 64")
    Assert-Same 32 (Invoke-Second $file $utf8.GetBytes('64')); Assert (-not (Test-Path $proof)) 'it ran'
}
Check 'The text for the second window has all functions it needs' {
    # Loads the real functions again, in here only, and asks the finished text for a part that changes nothing.
    $code = & { . $script; Get-AdminCode ([pscustomobject]@{ Wsl = $false; Docker = $false; Firewall = $false }) @("C:\it's", "D:\O$([char]0x2019)Neil") }
    $problems = $null; $tree = [Management.Automation.Language.Parser]::ParseInput($code, [ref]$null, [ref]$problems)
    Assert-Same 0 $problems.Count
    $has = $tree.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $true).Name
    $ours = [Management.Automation.Language.Parser]::ParseFile((Resolve-Path $script).Path, [ref]$null, [ref]$null).FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $true).Name
    $calls = $tree.FindAll({ $args[0] -is [Management.Automation.Language.CommandAst] }, $true) | ForEach-Object { $_.GetCommandName() }
    $missing = $calls | Where-Object { $ours -contains $_ -and $has -notcontains $_ }
    Assert-Same '' ($missing -join ', ')
}
Check 'A dot in front only loads the functions. The line with iex starts it, and the window stays open' {
    $copy = Join-Path $root 'copy.ps1'
    $text = [IO.File]::ReadAllText((Resolve-Path $script).Path).Replace('function Install-Warhost {', "function Install-Warhost {`n'STARTED'; return")
    [IO.File]::WriteAllText($copy, $text)
    Assert-Same 'STARTED still here' ((& $shell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -Raw '$copy' | iex; 'still here'") -join ' ')
    Assert-Same 'STARTED' ((& $shell -NoProfile -ExecutionPolicy Bypass -File $copy) -join ' ')
    Assert-Same 'still here' ((& $shell -NoProfile -ExecutionPolicy Bypass -Command ". '$copy'; 'still here'") -join ' ')
    Assert ($text -notmatch '(?m)^\s*exit\b') 'the script calls exit, which closes the window of the user'
}

# Only on GitHub's Windows machine, which is thrown away afterwards: the functions that were replaced above, for real.
$real = $onWindows -and $env:GITHUB_ACTIONS -eq 'true'
if ($real) {
    Remove-Item function:Get-NetFirewallRule, function:Get-NetFirewallApplicationFilter, function:Remove-NetFirewallRule
    & {
        $env:ProgramFiles = [Environment]::GetFolderPath('ProgramFiles')
        $env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
        . $script
        $docker = "$env:ProgramFiles\Docker\Docker\resources\com.docker.backend.exe"
        $other = "$env:SystemRoot\System32\notepad.exe"
        # This runs twice on the same machine, once in each PowerShell, so what the first run has left goes away here.
        Remove-NetFirewallRule -Name 'test-docker', 'test-other', 'WARHOST-*' -ErrorAction SilentlyContinue
        Remove-Item 'HKLM:\SOFTWARE\WARHOST-restart' -ErrorAction SilentlyContinue
        Check 'REAL: the firewall loses the block rule of Docker, keeps the one of another program, and gets ours' {
            New-NetFirewallRule -Name 'test-docker' -DisplayName 'Docker Desktop Backend' -Direction Inbound -Action Block -Program $docker.ToLower() | Out-Null
            New-NetFirewallRule -Name 'test-other' -DisplayName 'other' -Direction Inbound -Action Block -Program $other | Out-Null
            Assert (-not (Test-Firewall $docker)) 'it was fine before'
            Set-Firewall $docker
            Assert (Test-Firewall $docker) 'it does not see its own rules'
            Assert (-not (Get-NetFirewallRule -Name 'test-docker' -ErrorAction SilentlyContinue)) 'the block rule is still there'
            Assert (Get-NetFirewallRule -Name 'test-other' -ErrorAction SilentlyContinue) 'the rule of another program is gone'
            Assert-Same 'LocalSubnet' (Get-NetFirewallRule -Name 'WARHOST-page' | Get-NetFirewallAddressFilter).RemoteAddress
            New-NetFirewallRule -Name 'test-docker' -DisplayName 'Docker Desktop Backend' -Direction Inbound -Action Block -Program $docker.ToLower() | Out-Null
            Assert (-not (Test-Firewall $docker)) 'it does not see that Docker is blocked again'
            Set-Firewall $docker
            Assert-Same 3 @(Get-NetFirewallRule -Name 'WARHOST-*').Count
            # It took 53 seconds once, in front of a screen that did not say a word.
            $time = [Diagnostics.Stopwatch]::StartNew(); Test-Firewall $docker | Out-Null
            Assert ($time.Elapsed.TotalSeconds -lt 10) "reading the rules took $($time.Elapsed.TotalSeconds) s"
        }
        Check 'REAL: a second window as administrator gives back its code' { Assert-Same 77 (Start-AdminPart '77') }
        Check 'REAL: the mark for the restart is seen' {
            Assert (-not (Test-RestartMark)) 'it was there before'; Set-RestartMark; Assert (Test-RestartMark) 'it is not there'
        }
        Check 'REAL: Windows answers the questions about this PC' {
            $pc = Get-Pc
            Assert ($pc.Is64 -and $pc.Build -gt 20000 -and $pc.Memory -gt 1GB) "$pc"
            Assert ((Get-HomeAddress) -match '^\d+\.\d+\.\d+\.\d+$') "the address is <$(Get-HomeAddress)>"
            Assert ("$(Get-SleepMinutes)" -match '^\d*$') "sleep is <$(Get-SleepMinutes)>"
            Assert ((Get-Features) -match '^\w*,\w*$') "the features are <$(Get-Features)>"
        }
    }
}

Remove-Item -Recurse -Force $root
Write-Host "$Passed passed, $Failed failed, PowerShell $($PSVersionTable.PSVersion)$(if (-not $real) { '. Left out: the real firewall, the real second window, the real questions to Windows' })"
if ($Failed) { exit 1 }
exit 0
