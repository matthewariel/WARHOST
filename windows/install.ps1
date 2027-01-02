# Installs WARHOST on a Windows PC, updates it, or puts it right again. Made for the PowerShell 5.1 of Windows 11, and works in 7 too.
# People start it by pasting this line into Terminal:
#
#   irm https://raw.githubusercontent.com/matthewariel/WARHOST/main/windows/install.ps1 | iex
#
# It looks at what is there and does only what is missing. That is why the same line goes on after a restart, updates, and repairs.
# It installs WSL and Docker Desktop, opens the Windows firewall, writes the folder WARHOST in the user's folder, and starts the
# container. It never changes power settings, never touches firewall rules of other programs, and leaves other containers alone.
# What needs administrator rights runs in one second window, so Windows asks once.
#
# For tests, $env:WARHOST_BRANCH and $env:WARHOST_IMAGE name another branch and image. ". install.ps1" only loads the functions.
# The functions in the first part are all that ask Windows, Docker, or the user. tests/windows/install_test.ps1 replaces them.
#
# Three things to know before changing it. This file stays plain ASCII, because PowerShell 5.1 misreads anything else. It never calls
# "exit" itself, because that would close the window people pasted the line into. And it only keeps $ErrorActionPreference inside
# functions, or it would stay changed in that window.


# ---- Windows, Docker, and the user ----------------------------------------------------------------------------------------------

# Writes a line for the user.
function Say([string]$Text, [string]$Color = 'Gray') { Write-Host $Text -ForegroundColor $Color }

# Asks a question and gives back what was typed.
function Ask([string]$Question) { Read-Host $Question }

# Asks for something that nobody should see on the screen while it is typed.
function Ask-Hidden([string]$Question) {
    $hidden = Read-Host $Question -AsSecureString
    $memory = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($hidden)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($memory) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($memory) }
}

function Get-Now { Get-Date }

function Wait-Moment { Start-Sleep -Seconds 2 }

# What this PC is. Once anything uses virtualization, the processor no longer says that it is on, but then Windows reports a hypervisor.
function Get-Pc {
    $system = Get-CimInstance Win32_OperatingSystem
    $computer = Get-CimInstance Win32_ComputerSystem
    $processor = Get-CimInstance Win32_Processor | Select-Object -First 1
    [pscustomobject]@{
        Is64 = ($processor.Architecture -eq 9 -and [Environment]::Is64BitOperatingSystem)  # 9 is x64. An Arm processor is 12
        Build = [int]$system.BuildNumber
        Virtualization = [bool]($computer.HypervisorPresent -or $processor.VirtualizationFirmwareEnabled)
        Memory = [long]$computer.TotalPhysicalMemory
    }
}

# Whether WSL is installed. Asking wsl.exe would not do: without WSL that program offers to install it and waits for a key.
function Test-Wsl { Test-Path "$env:ProgramFiles\WSL\wsl.exe" }

function Test-Winget { [bool](Get-Command winget.exe -ErrorAction SilentlyContinue) }

# The folders Docker Desktop can be in: the one it has told Windows, which somebody may have chosen, the usual one for everybody on the PC,
# which is where winget puts it, and the one for a single user.
function Get-DockerPlaces {
    $entry = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Docker Desktop' -ErrorAction SilentlyContinue
    @($entry.InstallLocation, "$env:ProgramFiles\Docker\Docker", "$env:LOCALAPPDATA\Programs\DockerDesktop") | Where-Object { $_ }
}

# The first of these folders that really has Docker Desktop, or nothing.
function Find-Docker([string[]]$Places) {
    $Places | Where-Object { Test-Path "$_\resources\com.docker.backend.exe" } | Select-Object -First 1
}

function Test-DockerRunning { [bool](Get-Process 'Docker Desktop', 'com.docker.backend' -ErrorAction SilentlyContinue) }

# Starts Docker Desktop. From an administrator's window it goes through Explorer, because Docker would otherwise run as administrator
# and then not answer the same user in a normal window.
function Start-DockerDesktop([string]$Folder) {
    $program = "$Folder\Docker Desktop.exe"
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Start-Process explorer.exe -ArgumentList "`"$program`"" }
    else { Start-Process $program }
}

# A terminal that was open before the install does not know Docker's programs yet. Downloads also need the one that keeps sign-ins.
function Add-DockerToPath([string]$Folder) {
    $programs = "$Folder\resources\bin"
    if (($env:Path -split ';') -notcontains $programs) { $env:Path = "$programs;$env:Path" }
}

# Asks Docker something without showing it. Code 0 means that it worked. Programs write progress and warnings to the error output, and
# PowerShell 5.1 would stop at the first such line, so stopping is switched off in here. The context names Docker Desktop on this PC.
# Without it somebody who steers the Docker of another machine from here would get WARHOST on that one.
function Invoke-Docker([string[]]$Words) {
    $ErrorActionPreference = 'Continue'
    $lines = @(& docker --context desktop-linux $Words 2>$null)
    [pscustomobject]@{ Code = $LASTEXITCODE; Lines = $lines }
}

# Runs Docker so that the user sees its progress, and gives back its code.
function Show-Docker([string[]]$Words) {
    $ErrorActionPreference = 'Continue'
    & docker --context desktop-linux $Words | Out-Host
    $LASTEXITCODE
}

# Downloads a file. It gets its name only when it is complete.
function Get-File([string]$Address, [string]$File) {
    $ProgressPreference = 'SilentlyContinue'  # the progress bar of 5.1 makes downloads many times slower
    Invoke-WebRequest -UseBasicParsing -Uri $Address -OutFile "$File.new"
    Move-Item -Force "$File.new" $File
}

# The version WARHOST's page gives, or nothing as long as it does not answer.
function Get-PageVersion {
    try { (Invoke-RestMethod -Uri 'http://127.0.0.1:11400/api/hello' -TimeoutSec 5).warhost } catch { $null }
}

function Open-Page { Start-Process 'http://127.0.0.1:11400/' }

# This PC's address at home: that of the network connection that leads to the router. Docker and WSL have connections without a router.
function Get-HomeAddress {
    Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled = TRUE' -ErrorAction SilentlyContinue |
        Where-Object { $_.DefaultIPGateway } | Sort-Object IPConnectionMetric | Select-Object -First 1 |
        ForEach-Object { @($_.IPAddress | Where-Object { $_ -notmatch ':' })[0] }  # the ones with a colon are IPv6
}

# After how many minutes without use the PC sleeps while plugged in. 0 is never, and nothing means that Windows did not say.
# The words of powercfg are in the language of Windows, so this goes by the order of its numbers: lowest, highest, step, plugged in.
function Get-SleepMinutes {
    $ErrorActionPreference = 'Continue'
    $numbers = [regex]::Matches((& powercfg.exe /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE 2>$null | Out-String), '0x([0-9a-fA-F]{8})')
    if ($numbers.Count -ge 4) { [math]::Ceiling([Convert]::ToInt64($numbers[3].Groups[1].Value, 16) / 60) }
}

# Whether Windows still waits for the restart that this script asked for. Set-RestartMark has the other half.
function Test-RestartMark { Test-Path 'HKLM:\SOFTWARE\WARHOST-restart' }

# Restarts at once. With a waiting time Windows would close programs without asking about unsaved work.
function Restart-Pc { & shutdown.exe /r /t 0 }

# The inbound firewall rules that matter here: everything that blocks, and our own. It asks Windows' older interface for them, which needs
# half a second. Get-NetFirewallRule took 53 seconds for the same on a new PC with 309 rules.
function Get-FirewallRules {
    foreach ($rule in (New-Object -ComObject HNetCfg.FwPolicy2).Rules) {
        if ($rule.Direction -ne 1) { continue }  # 1 is inbound, and for the action 0 is block and 1 is allow
        if ($rule.Action -ne 0 -and $rule.Name -notlike 'WARHOST *') { continue }
        [pscustomobject]@{
            Title = $rule.Name
            Action = @('Block', 'Allow')[$rule.Action]
            Enabled = [bool]$rule.Enabled
            Program = [Environment]::ExpandEnvironmentVariables("$($rule.ApplicationName)")
            Ports = "$($rule.LocalPorts)"
        }
    }
}

# Starts the administrator's part in a window of its own, waits for it, and gives back its code. 1223 is Windows' own number for the
# answer No. The .NET call is used and not Start-Process, which keeps that number to itself and only has a text in the user's language.
function Start-AdminPart([string]$Code) {
    $file = [IO.Path]::GetTempFileName()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Code)
        [IO.File]::WriteAllBytes($file, $bytes)
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
        $start.Arguments = Get-AdminArguments $file $bytes
        $start.Verb = 'runas'
        $start.UseShellExecute = $true
        try { $window = [Diagnostics.Process]::Start($start) }
        catch {
            if ($_.Exception.GetBaseException().NativeErrorCode -eq 1223) { return 1223 }
            throw
        }
        $window.WaitForExit()
        $window.ExitCode
    }
    finally { Remove-Item $file -ErrorAction SilentlyContinue }
}


# ---- The administrator's part. These functions are sent to the second window as text, see Get-AdminCode ---------------------------

# The firewall rules WARHOST needs. The ports are those of docker-compose.windows.yml, and scripts/check_compose.py holds them together.
function Get-WantedRules {
    @{ Name = 'WARHOST-games-TCP'; Title = 'WARHOST game servers (TCP)'; Protocol = 'TCP'; Ports = '10400-10404'; From = 'Any' }
    @{ Name = 'WARHOST-games-UDP'; Title = 'WARHOST game servers (UDP)'; Protocol = 'UDP'; Ports = '10400-10404'; From = 'Any' }
    @{ Name = 'WARHOST-page'; Title = 'WARHOST page, same network only'; Protocol = 'TCP'; Ports = '11400'; From = 'LocalSubnet' }
}

# Removes our own rules, and the rules that block this one program for connections from outside. Nothing else.
function Remove-OldRules([string]$Program) {
    Get-NetFirewallRule -Name 'WARHOST-*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction Stop
    Get-NetFirewallApplicationFilter -Program $Program -ErrorAction SilentlyContinue | Get-NetFirewallRule |
        Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' } | Remove-NetFirewallRule -ErrorAction Stop
}

function Add-FirewallRule($Rule, [string]$Program) {
    New-NetFirewallRule -Name $Rule.Name -DisplayName $Rule.Title -Direction Inbound -Action Allow -Profile Any -Program $Program `
        -Protocol $Rule.Protocol -LocalPort $Rule.Ports -RemoteAddress $Rule.From -ErrorAction Stop | Out-Null
}

# Lets players reach Docker, and the network this PC is in. The page is open in every network, because Windows calls many a home network
# a public one, and then nobody at home could open it. Windows makes block rules for Docker when its question about the firewall is closed
# without Allow, and a block rule wins over every other one. So those go, and only those: same program, inbound, and blocking.
function Set-Firewall([string]$Program) {
    Remove-OldRules $Program
    foreach ($rule in @(Get-WantedRules)) { Add-FirewallRule $rule $Program }
}

# Docker's installer leaves WSL out, and Docker Desktop then stops with "WSL not installed".
function Install-Wsl {
    & "$env:SystemRoot\System32\wsl.exe" --install --no-distribution | Out-Host
    $LASTEXITCODE
}

# winget checks the download against the checksum in Microsoft's list. Its entry for Docker accepts Docker's terms, so the user has to
# have read them before, see Confirm-Plan. Without --no-upgrade it would update a Docker that this script has not found, and so stop
# somebody's containers without asking.
function Install-Docker {
    & winget.exe install -e --id Docker.DockerDesktop --no-upgrade --accept-package-agreements --accept-source-agreements | Out-Host
    $LASTEXITCODE
}

# The two parts of Windows that WSL and Docker switch on, as one text that is different after a change.
function Get-Features {
    $states = foreach ($name in 'VirtualMachinePlatform', 'Microsoft-Windows-Subsystem-Linux') {
        (Get-WindowsOptionalFeature -Online -FeatureName $name -ErrorAction SilentlyContinue).State
    }
    $states -join ','
}

function Test-RebootPending { Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending' }

# Remembers that Windows has to restart. Windows forgets a key of this kind at the restart, so nobody has to clean it up, and somebody
# who pastes the line again without a restart is told so. Shutting down is not enough: that keeps Windows' core for a faster start.
function Set-RestartMark {
    $key = [Microsoft.Win32.Registry]::LocalMachine.CreateSubKey('SOFTWARE\WARHOST-restart',
        [Microsoft.Win32.RegistryKeyPermissionCheck]::Default, [Microsoft.Win32.RegistryOptions]::Volatile)
    $key.Close()
}

# Everything that needs administrator rights. The only way back to the first window is the code of this one, so the answer is a sum:
# 64 always, which tells it from a window that was closed, 1 WSL failed, 2 Docker failed, 4 the firewall failed, 8 Windows has to
# restart, 16 there is no winget.
function Invoke-AdminPart([bool]$Wsl, [bool]$Docker, [bool]$Firewall, [string[]]$Places) {
    $ErrorActionPreference = 'Continue'
    Say 'WARHOST: the part that needs an administrator. This window closes by itself.' 'White'
    $code = 64
    $restart = $false
    $before = Get-Features
    if ($Wsl) {
        Say 'Installing WSL.'
        $said = Install-Wsl
        if ($said -eq 3010) { $restart = $true }  # Windows' number for "done, after a restart"
        elseif ($said -ne 0) { $code += 1; Say "WSL was not installed (code $said)." 'Yellow' }
    }
    if ($Docker -and $code -eq 64) {
        if (Test-Winget) {
            Say 'Installing Docker Desktop. This takes about 4 minutes.'
            $said = Install-Docker
            # Looks for the program, because winget has other codes than 0 for an install that worked.
            if (-not (Find-Docker $Places)) { $code += 2; Say "Docker Desktop was not installed (code $said)." 'Yellow' }
        }
        else { $code += 16; Say 'winget was not found.' 'Yellow' }
    }
    $folder = Find-Docker $Places
    if ($Firewall -and $folder) {
        Say 'Opening the firewall for WARHOST.'
        try { Set-Firewall "$folder\resources\com.docker.backend.exe" }
        catch { $code += 4; Say "The firewall could not be set: $($_.Exception.Message)" 'Yellow' }
    }
    if (($Wsl -or $Docker) -and ($restart -or (Get-Features) -ne $before -or (Test-RebootPending))) {
        Set-RestartMark
        $code += 8
    }
    # Otherwise the window closes before anybody can read what went wrong.
    if ($code -band 23) { Ask 'Press Enter to close this window' | Out-Null }
    $code
}


# ---- What to do, and when --------------------------------------------------------------------------------------------------------

# A text in single quotes for PowerShell. For PowerShell the curly apostrophe of a word processor ends a text too, and it can be in the name
# of a user's folder, so doubling the plain one would not be enough.
function ConvertTo-Quoted([string]$Text) { "'" + [Management.Automation.Language.CodeGeneration]::EscapeSingleQuotedStringContent($Text) + "'" }

# The administrator's part as one text: its functions as they stand above, and the call.
function Get-AdminCode($Need, [string[]]$Places) {
    $names = 'Say', 'Ask', 'Test-Winget', 'Find-Docker', 'Get-WantedRules', 'Remove-OldRules', 'Add-FirewallRule',
        'Set-Firewall', 'Install-Wsl', 'Install-Docker', 'Get-Features', 'Test-RebootPending', 'Set-RestartMark', 'Invoke-AdminPart'
    $parts = foreach ($name in $names) { "function $name {`n$((Get-Item "function:$name").ScriptBlock)`n}" }
    $list = ($Places | ForEach-Object { ConvertTo-Quoted $_ }) -join ','
    ($parts -join "`n") + "`nInvoke-AdminPart `$$($Need.Wsl) `$$($Need.Docker) `$$($Need.Firewall) @($list)"
}

# The words behind powershell.exe. The text goes through a file, because Windows cuts off a command for an administrator at about 2000
# characters (https://devblogs.microsoft.com/oldnewthing/20031210-00/?p=41553). Another program could swap that file, so the command
# has its checksum, reads it once, and runs only what it has read. 32 says that the file was not ours any more.
function Get-AdminArguments([string]$File, [byte[]]$Bytes) {
    $sum = [Convert]::ToBase64String([Security.Cryptography.SHA256]::Create().ComputeHash($Bytes))
    $command = "`$b=[IO.File]::ReadAllBytes($(ConvertTo-Quoted $File));" +
        "if([Convert]::ToBase64String([Security.Cryptography.SHA256]::Create().ComputeHash(`$b)) -cne '$sum'){exit 32};" +
        "exit @(iex ([Text.Encoding]::UTF8.GetString(`$b)))[-1]"
    '-NoProfile -EncodedCommand ' + [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
}

# Ends the script with a sentence for the user that says what is wrong and what to do.
function Stop-With([string]$Text) {
    $problem = New-Object InvalidOperationException $Text
    $problem.Data['plain'] = $true
    throw $problem
}

# The line to paste again. With a branch or image for tests, it has those too.
function Get-Line {
    $branch = Get-Branch
    $line = "irm https://raw.githubusercontent.com/matthewariel/WARHOST/$branch/windows/install.ps1 | iex"
    if ($env:WARHOST_IMAGE) { $line = "`$env:WARHOST_IMAGE='$env:WARHOST_IMAGE'; $line" }
    if ($branch -ne 'main') { $line = "`$env:WARHOST_BRANCH='$branch'; $line" }
    $line
}

function Get-Branch { if ($env:WARHOST_BRANCH) { $env:WARHOST_BRANCH } else { 'main' } }

# Asks $Ready again and again until it says yes, or until the time is over.
function Wait-Until([scriptblock]$Ready, [int]$Seconds) {
    $end = (Get-Now).AddSeconds($Seconds)
    while (-not (& $Ready)) {
        if ((Get-Now) -ge $end) { return $false }
        Wait-Moment
    }
    $true
}

# Looks whether Docker Desktop can run here, before anything is changed.
function Assert-Pc {
    $pc = Get-Pc
    if (-not $pc.Is64) {
        Stop-With 'WARHOST needs a PC with a 64-bit Intel or AMD processor. Eugen has no server for others, such as Arm. Use another PC.'
    }
    if ($pc.Build -lt 22631) {
        Stop-With "Docker Desktop needs Windows 11, version 23H2 or newer. Yours is older (build $($pc.Build)). Open Settings, Windows Update, install what it offers, and paste the line again."
    }
    if (-not $pc.Virtualization) {
        Stop-With "Virtualization is switched off on this PC, and Docker Desktop needs it. Switch it on in the PC's BIOS, where it is called Intel VT-x, AMD-V, or SVM: https://support.microsoft.com/windows/enable-virtualization-on-windows-c5578302-6e43-4b4b-a449-8ced115f58e1"
    }
    # Graphics inside the processor take a part of the memory, so a PC with 16 GB can say 14.
    if ($pc.Memory -lt 14GB) {
        Say "This PC has $([math]::Round($pc.Memory / 1GB)) GB of memory. WARHOST is meant for 16 GB or more, and Docker alone takes a few. It can work with one server and no game beside it." 'Yellow'
    }
}

# Whether the firewall is as WARHOST needs it: our rules are there, switched on, and for these ports, and nothing blocks Docker.
function Test-Firewall([string]$Program) {
    $rules = @(Get-FirewallRules)
    if ($rules | Where-Object { $_.Action -eq 'Block' -and $_.Enabled -and $_.Program -eq $Program }) { return $false }
    foreach ($wanted in @(Get-WantedRules)) {
        $there = $rules | Where-Object {
            $_.Title -eq $wanted.Title -and $_.Action -eq 'Allow' -and $_.Enabled -and $_.Program -eq $Program -and $_.Ports -eq $wanted.Ports
        }
        if (-not $there) { return $false }
    }
    $true
}

function Test-DockerAnswers { (Invoke-Docker 'info').Code -eq 0 }

# What this PC still lacks of the things that need an administrator.
function Get-Need([string[]]$Places) {
    $folder = Find-Docker $Places
    $wsl = Test-Wsl
    if ($folder) {
        Add-DockerToPath $folder
        # Docker can also run without WSL, and where it answers nothing is missing. It is only asked when WSL is not there, because while
        # Docker starts, which it does by itself after the first restart, the answer waits until it is ready.
        if (-not $wsl) { $wsl = Test-DockerAnswers }
    }
    [pscustomobject]@{
        Wsl = -not $wsl
        Docker = -not $folder
        Firewall = -not $folder -or -not (Test-Firewall "$folder\resources\com.docker.backend.exe")
    }
}

# Says what will happen on this PC and waits for Enter. The terms stand here because Docker's installer, run by winget, accepts them
# without showing them to anybody.
function Confirm-Plan($Need, [bool]$First, [string]$Folder) {
    Say ''
    Say 'This will happen on this PC:' 'White'
    if (Get-MissingFields $Folder) { Say "  - Ask for your Eugen login and key, and keep them in $Folder." }
    if ($Need.Wsl) { Say '  - Install WSL, the part of Windows that runs Linux programs.' }
    if ($Need.Docker) { Say '  - Install Docker Desktop, the program WARHOST runs in. Windows downloads it from Docker.' }
    if ($Need.Firewall) {
        Say '  - Open the Windows firewall for Docker Desktop: the game ports 10400 to 10404 for everybody,'
        Say '    and 11400, the page, for devices in the same network as this PC. Rules that block Docker Desktop are removed.'
    }
    if ($First) {
        Say '  - Let Docker Desktop start when you sign in to Windows.'
        Say '  - Download WARHOST and start it.'
    }
    else { Say '  - Download the newest WARHOST and start it. If there is a newer one, all servers stop and every match on them ends.' }
    Say ''
    if ($Need.Docker) {
        Say 'Docker Desktop has terms of its own. It is free for personal use and for small companies. By going on you accept them:'
        Say '  https://docs.docker.com/subscription-billing/desktop-license/' 'Cyan'
    }
    if ($Need.Wsl -or $Need.Docker -or $Need.Firewall) { Say 'Windows will ask once whether PowerShell may make changes. Answer Yes.' }
    if ((Ask 'Press Enter to go on, or type n and press Enter to stop') -match '^\s*n') { Stop-With 'Stopped. Nothing was changed.' }
}

# Runs the administrator's part, and turns its code into what the user has to know.
function Invoke-Need($Need, [string[]]$Places) {
    if (-not ($Need.Wsl -or $Need.Docker -or $Need.Firewall)) { return }
    if ($Need.Docker -and -not (Test-Winget)) { Stop-With (Get-NoWingetText) }
    Say 'A second window opens now for the part that needs an administrator.'
    $code = Start-AdminPart (Get-AdminCode $Need $Places)
    if ($code -eq 1223) { Stop-With 'You answered No when Windows asked, so nothing was installed. Without that, WARHOST cannot be installed. Paste the line again and answer Yes.' }
    if ($code -lt 64 -or $code -gt 127) { Stop-With "The second window ended before it was done (code $code). Paste the line again and leave that window open until it closes by itself." }
    # The first window has winget, or this would have stopped before. So another account's password was typed, and Windows gives winget to each
    # account only when it signs in for the first time.
    if ($code -band 16) { Stop-With 'The administrator account you used does not have winget yet, Windows'' own installer. Sign in to Windows with that account once and wait a few minutes, or install Docker Desktop by hand from https://docs.docker.com/desktop/setup/install/windows-install/. Then paste the line again in your own account.' }
    if ($code -band 1) { Stop-With 'WSL could not be installed. Look whether this PC is online, restart Windows, and paste the line again. If it fails again, follow https://learn.microsoft.com/windows/wsl/install and then paste the line.' }
    if ($code -band 2) { Stop-With 'Docker Desktop could not be installed. Look whether this PC is online and has 10 GB of free space, and paste the line again. If it fails again, install it by hand from https://docs.docker.com/desktop/setup/install/windows-install/ and then paste the line.' }
    if ($code -band 4) { Say 'The Windows firewall could not be set. WARHOST will run, but other devices and players may not reach it. Paste the line again later to try once more.' 'Yellow' }
}

function Get-NoWingetText {
    "Windows' own installer, winget, is missing. Get ""App Installer"" from the Microsoft Store (https://apps.microsoft.com/detail/9nblggh4nns1), or install Docker Desktop by hand from https://docs.docker.com/desktop/setup/install/windows-install/. Then paste the line again."
}

# Asks for the restart that Windows needs before Docker can run, and ends the script.
function Request-Restart {
    Say ''
    Say 'Windows has to restart before this can go on. Shutting down and switching on again is not enough.' 'White'
    Say 'After the restart, open Terminal and paste the same line again. It goes on from here:'
    Say "  $(Get-Line)" 'Cyan'
    if ((Ask 'Restart now? Save your work first. Type y and press Enter to restart. Enter alone does not restart') -match '^\s*y') { Restart-Pc }
}

# Starts Docker Desktop when it is not running, and waits until it answers. The words come before the first question to Docker, because
# while Docker starts, one answer waits until it is ready, and the window would look stuck.
function Wait-Docker([string]$Folder) {
    Say 'Waiting until Docker Desktop is ready. The first time this takes 2 to 3 minutes.'
    if (-not (Test-DockerRunning) -and -not (Test-DockerAnswers)) { Start-DockerDesktop $Folder }
    if (-not (Wait-Until { Test-DockerAnswers } 300)) {
        Stop-With 'Docker Desktop did not get ready within 5 minutes. Open it from the Start menu and look what it says. When it says "Engine running" at the bottom, paste the line again.'
    }
}

# Docker's settings with both switches on: start when the user signs in, and do so without opening its window. It changes only these two
# words in the text, so every other setting stays as it is. Gives back nothing when the text is not what it expects.
function Edit-DockerSettings([string]$Text) {
    foreach ($name in 'AutoStart', 'OpenUIOnStartupDisabled') {
        try { $settings = ConvertFrom-Json $Text } catch { return }
        if ($settings -isnot [Management.Automation.PSCustomObject]) { return }
        $pattern = "(`"$name`"\s*:\s*)(true|false)\b"
        $found = [regex]::Matches($Text, $pattern).Count
        if ($found -eq 1) { $Text = [regex]::Replace($Text, $pattern, '${1}true') }
        elseif ($found -eq 0 -and $settings.PSObject.Properties.Name -cnotcontains $name) {
            $comma = if (@($settings.PSObject.Properties).Count) { ',' } else { '' }
            $Text = ([regex]'\{').Replace($Text, "{`n  `"$name`": true$comma", 1)
        }
        else { return }
    }
    try { $settings = ConvertFrom-Json $Text } catch { return }
    if ($settings.AutoStart -eq $true -and $settings.OpenUIOnStartupDisabled -eq $true) { $Text }
}

function Get-DockerSettingsFile { Join-Path $env:APPDATA 'Docker\settings-store.json' }

# The text of Docker's settings, or nothing as long as there is no such file.
function Get-DockerSettings {
    $file = Get-DockerSettingsFile
    if (Test-Path $file) { [IO.File]::ReadAllText($file) }
}

# Writes both switches. Docker Desktop must not run, because it writes its own state over the file when it ends. WriteAllText leaves out
# the invisible mark at the start of the file that Set-Content of 5.1 would write, and that Docker may not be able to read.
function Save-AutoStart {
    $new = Edit-DockerSettings (Get-DockerSettings)
    if (-not $new) { return $false }
    [IO.File]::WriteAllText((Get-DockerSettingsFile), $new)
    $true
}

# Gets Docker Desktop going, and on a first install lets it start when the user signs in. Later runs leave that switch alone, because
# somebody may have turned it off on purpose.
function Start-Docker([string]$Folder, [bool]$First) {
    if (-not $First) { Wait-Docker $Folder; return }
    Say 'Docker and WSL may each open a welcome window. Close both, you do not need an account.'
    $done = $false
    # Docker makes its settings file at its first start. When it is there already and Docker is off, one start is enough.
    if (-not (Test-DockerRunning) -and (Get-DockerSettings)) { $done = Save-AutoStart }
    Wait-Docker $Folder
    $now = Get-DockerSettings
    if ($done -or ($now -and (Edit-DockerSettings $now) -ceq $now)) { return }
    if ($now -and (Edit-DockerSettings $now)) { $done = Restart-Docker $Folder }
    if (-not $done) {
        Say 'Docker Desktop does not start by itself yet. Open Docker Desktop, then Settings, General, turn on "Start Docker Desktop when you sign in to your computer", and choose Apply. Without it your servers stay off after a restart of the PC.' 'Yellow'
    }
}

# Stops Docker Desktop, switches the two settings on, and starts it again. Says whether that worked. Containers that run are somebody's
# own work, so it asks first.
function Restart-Docker([string]$Folder) {
    $running = @((Invoke-Docker 'ps', '--format', '{{.Names}}').Lines | Where-Object { $_ })
    if ($running) {
        Say "To start by itself from now on, Docker Desktop has to restart once. These containers run in it: $($running -join ', ')."
        if ((Ask 'Stop them for about a minute? Type y and press Enter. Enter alone leaves them running') -notmatch '^\s*y') { return $false }
    }
    Say 'Restarting Docker Desktop once, so that it starts by itself from now on.'
    Invoke-Docker 'desktop', 'stop' | Out-Null
    $done = $false
    if (Wait-Until { -not (Test-DockerRunning) } 90) { $done = Save-AutoStart }
    Wait-Docker $Folder
    if ($running) {
        # Docker itself only brings back those that were made with a restart policy, and most are not. It says the name of each one it started.
        $back = (Invoke-Docker (@('start') + $running)).Lines
        $gone = @($running | Where-Object { $back -notcontains $_ })
        if ($gone) { Say "These containers did not start again: $($gone -join ', '). Start them yourself." 'Yellow' }
    }
    $done
}

# A value for the .env file, so that Docker takes every character as it is. Docker reads \\ as \, \" as ", and \$ as $ between double
# quotes. Single quotes would not do: a value that ends in a backslash cannot be written in them.
# https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/
function ConvertTo-EnvValue([string]$Value) { '"' + $Value.Replace('\', '\\').Replace('"', '\"').Replace('$', '\$') + '"' }

# The value of a name in the .env file as Docker reads it, without the quotes and without a comment behind it, or an empty text.
# ConvertTo-EnvValue is the other way round.
function Get-EnvValue([string[]]$Lines, [string]$Name) {
    foreach ($line in $Lines) {
        if ($line -cnotmatch "^\s*(?:export\s+)?$Name\s*=\s*(.*?)\s*$") { continue }
        $value = $Matches[1]
        if ($value -match '^"((?:\\.|[^"\\])*)"\s*(#.*)?$') { return $Matches[1] -replace '\\(.)', '$1' }
        if ($value -match "^'([^']*)'\s*(#.*)?$") { return $Matches[1] }
        return $value -replace '\s+#.*$'
    }
    ''
}

# The lines of the .env file with this value in it. Other lines stay, such as a password for the page.
function Set-EnvValue([string[]]$Lines, [string]$Name, [string]$Value) {
    $new = "$Name=$(ConvertTo-EnvValue $Value)"
    $found = $false
    foreach ($line in $Lines) {
        if ($line -cnotmatch "^\s*(?:export\s+)?$Name\s*=") { $line }
        elseif (-not $found) { $found = $true; $new }
    }
    if (-not $found) { $new }
}

# What is wrong with a login or key, or nothing. The names of the examples in our own files are no login.
function Get-Fault([string]$Value) {
    if (-not $Value.Trim()) { return 'Nothing was typed.' }
    if ($Value -match 'YOUR_EUGEN_') { return 'That is the example. Use what stands in the mail from Eugen.' }
    # In an older window Ctrl+V does not paste into a hidden question. It types an invisible character instead.
    if ($Value -match '[\x00-\x1f]') { return 'That did not paste well. Paste with a click of the right mouse button.' }
    # WARHOST does not start with these, see check_login in warhost/form.py.
    if ($Value.Trim() -match '[\s\\"]') { return 'There cannot be spaces, quotes, or backslashes in it. Copy only the login or the key, without the words around it.' }
}

# Asks until there is a usable answer. After the fifth try it gives up, or it would ask forever when nobody is there.
function Read-Value([string]$Question, [bool]$Hidden) {
    for ($try = 1; $try -le 5; $try++) {
        $value = if ($Hidden) { Ask-Hidden $Question } else { Ask $Question }
        $fault = Get-Fault "$value"
        if (-not $fault) { return "$value".Trim() }  # a space at the end comes from copying
        Say $fault 'Yellow'
    }
    Stop-With 'WARHOST needs the login and the key from Eugen. How to get them: https://github.com/matthewariel/WARHOST#what-you-need. Paste the line again when you have them.'
}

# The lines of the .env file, or of a new one.
function Get-EnvLines([string]$Folder) {
    $file = Join-Path $Folder '.env'
    if (Test-Path $file) { return [IO.File]::ReadAllLines($file) }
    '# Your settings for WARHOST. Your Eugen key is in here, so do not share this file.'
    '# After a change, paste the install line again. WEB_PASSWORD=''...'' sets a password for the page.'
}

# Which of login and key are still missing, or are something WARHOST cannot start with.
function Get-MissingFields([string]$Folder) {
    $lines = @(Get-EnvLines $Folder)
    foreach ($field in @{ Name = 'EUGEN_LOGIN'; Question = 'Eugen login'; Hidden = $false },
            @{ Name = 'EUGEN_DEDICATED_KEY'; Question = 'Eugen dedicated key (stays hidden while you type or paste)'; Hidden = $true }) {
        if (Get-Fault (Get-EnvValue $lines $field.Name)) { $field }
    }
}

# Asks for the login and the key, and keeps them in the .env file. It comes before anything is installed: somebody without a key finds
# out before Docker is on the PC, and Docker's own windows, which open later, cannot hide the questions.
function Save-Login([string]$Folder) {
    $missing = @(Get-MissingFields $Folder)
    if (-not $missing) { Say "Login and key are in $(Join-Path $Folder '.env') already."; return }
    New-Item -ItemType Directory -Force $Folder | Out-Null
    $lines = @(Get-EnvLines $Folder)
    Say ''
    Say 'The login and the key from Eugen''s mail. The login is not your Steam name.' 'White'
    foreach ($field in $missing) {
        # Somebody who typed it into the file wants to know why it is asked for again.
        if (Get-EnvValue $lines $field.Name) { Say "$($field.Name) in the file .env cannot be used. $(Get-Fault (Get-EnvValue $lines $field.Name))" 'Yellow' }
        $value = Read-Value $field.Question $field.Hidden
        # The last 4 characters are enough to compare. Of a very short one they would be nearly everything.
        if ($field.Hidden -and $value.Length -gt 8) { Say "The key ends in $($value.Substring($value.Length - 4))." }
        $lines = @(Set-EnvValue $lines $field.Name $value)
    }
    [IO.File]::WriteAllText((Join-Path $Folder '.env'), ($lines -join "`n") + "`n")
}

function Get-ComposeFile([string]$Folder) { Join-Path $Folder 'docker-compose.yml' }

# Stops when the compose file in our folder is not the one this script saves. It may come from the README or from a copy of the whole
# repository. People type their login into that one, and it would be gone without a word.
function Assert-OwnFolder([string]$Folder) {
    $file = Get-ComposeFile $Folder
    if ((Test-Path $file) -and -not [IO.File]::ReadAllText($file).Contains('windows/install.ps1')) {
        Stop-With "The folder $Folder is already there, with a docker-compose.yml that this script did not write, so nothing was changed. If WARHOST runs from that folder, update it the way you installed it. Otherwise give the folder another name, for example WARHOST-old, and paste the line again."
    }
}

# Stops when Docker has a container named warhost that keeps its settings somewhere else than ours. Ours would take its place and start
# without its servers and its password.
function Assert-OwnContainer {
    $there = Invoke-Docker 'container', 'inspect', '--format', '{{range .Mounts}}{{.Name}} {{end}}', 'warhost'
    if ($there.Code -eq 0 -and "$($there.Lines)" -notmatch '(^|\s)warhost_settings(\s|$)') {
        Stop-With 'Docker already has a container named warhost that this script did not make, so it was left alone. Update it the way you installed it. To change over, write down its settings, delete the container in Docker Desktop, and paste the line again.'
    }
}

# Puts the newest compose file into the folder. It comes after Docker was set up, because a folder without it means a first install.
function Save-ComposeFile([string]$Folder) {
    $address = "https://raw.githubusercontent.com/matthewariel/WARHOST/$(Get-Branch)/docker-compose.windows.yml"
    try { Get-File $address (Get-ComposeFile $Folder) }
    catch { Stop-With "The file $address could not be downloaded: $($_.Exception.Message) Look whether this PC is online, and paste the line again." }
}

# Downloads the image, starts the container, and waits until its page answers.
function Start-Warhost([string]$Folder) {
    $compose = 'compose', '--project-directory', $Folder, '--file', (Get-ComposeFile $Folder)
    # Docker's own words stay hidden here, because they can have the key in them.
    if ((Invoke-Docker ($compose + 'config' + '-q')).Code -ne 0) { Stop-With "Docker cannot read the file .env in $Folder. Mostly a value has a single quote in it, or a quote in front and none at the end. Correct the line you changed last, and paste the line again." }
    Say 'Downloading WARHOST. The first time this can take several minutes.'
    if ((Show-Docker ($compose + 'pull')) -ne 0) { Stop-With 'WARHOST could not be downloaded. Look whether this PC is online and has 10 GB of free space, and paste the line again. Docker''s own words are above.' }
    if ((Show-Docker ($compose + 'up' + '-d')) -ne 0) { Stop-With 'Docker could not start WARHOST. Its own words are above. If they say that a port is not available, another program uses one of the ports 10400 to 10404 or 11400. Close that program and paste the line again.' }
    Say 'Waiting until the page answers.'
    if (-not (Wait-Until { Get-PageVersion } 120)) {
        Say 'The last lines of its log:'
        Show-Docker 'logs', '--tail', '6', 'warhost' | Out-Null
        Stop-With "WARHOST was started, but its page does not answer. Its log is above. If it is about the login or the key, correct it in the file .env in $Folder and paste the line again."
    }
}

# The last words: where the page is, which ports to forward, and when servers run.
function Show-End([bool]$First) {
    $address = Get-HomeAddress
    $there = if ($address) { $address } else { 'the address of this PC' }
    Say ''
    Say $(if ($First) { 'WARHOST runs. Set up your first server on its page:' } else { 'WARHOST runs. Its page:' }) 'Green'
    Say '  On this PC:             http://127.0.0.1:11400/' 'Cyan'
    if ($address) { Say "  Other devices at home:  http://${address}:11400/" 'Cyan' }
    Say "On your router, forward the ports 10400 to 10404 to $there, as TCP and UDP. Do not forward 11400."
    Say 'Your servers run only while this PC is on, awake, and you are signed in.'
    $minutes = Get-SleepMinutes
    if ($minutes) {
        Say "This PC goes to sleep after $minutes minutes without use, and then your servers are gone. To change that, open Settings, System, Power (on a laptop Power & battery), and set sleep while plugged in to Never." 'Yellow'
    }
    Say 'To update WARHOST, paste the same line again. Everything else: https://github.com/matthewariel/WARHOST/blob/main/docs/INSTALL-WINDOWS.md'
}

# The whole way from a bare PC to the page.
function Install-Warhost {
    $ErrorActionPreference = 'Stop'
    try {
        Say 'WARHOST: WARNO servers on this PC' 'White'
        Say 'Looking at what is there. Right after a restart this can take a minute.'
        Assert-Pc
        if (Test-RestartMark) { Request-Restart; return }
        $folder = Join-Path $env:USERPROFILE 'WARHOST'
        Assert-OwnFolder $folder
        $first = -not (Test-Path (Get-ComposeFile $folder))
        $places = Get-DockerPlaces
        $need = Get-Need $places
        Confirm-Plan $need $first $folder
        Save-Login $folder
        Invoke-Need $need $places
        if (Test-RestartMark) { Request-Restart; return }
        $docker = Find-Docker $places
        Add-DockerToPath $docker
        Start-Docker $docker $first
        Assert-OwnContainer
        Save-ComposeFile $folder
        Start-Warhost $folder
        Open-Page
        Show-End $first
    }
    catch {
        Say ''
        if ($_.Exception.Data['plain']) { Say $_.Exception.Message 'Yellow' }
        else {
            Say "Something went wrong that this script does not know: $($_.Exception.Message)" 'Yellow'
            Say "It happened in line $($_.InvocationInfo.ScriptLineNumber). Paste the line again. If it stays, ask in https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/ and leave your key out." 'Yellow'
        }
    }
}

# A dot in front only loads the functions. Everything else starts it.
if ($MyInvocation.InvocationName -ne '.') { Install-Warhost }
