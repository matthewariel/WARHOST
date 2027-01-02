# Acts as the person in front of Windows: opens Terminal, pastes, presses keys, reads what Terminal shows, and takes a picture.
#
# windows.py copies this file into the VM with one call of Invoke-Step at its end, and runs it in the session of the signed-in user.
# The last line it prints is JSON. Terminal's text comes through the interface that screen readers use, so nobody has to guess from a
# picture or wait a fixed time. All white space is taken out of that text, because Terminal breaks long lines wherever they end.
#
# It stays plain ASCII, because PowerShell 5.1 misreads anything else. The short sleeps are the pauses between two looks.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type -Namespace Vm -Name User32 -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint what, uint x, uint y, uint data, System.IntPtr extra);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr window, int how);
[DllImport("user32.dll")] public static extern bool SetWindowPos(System.IntPtr window, System.IntPtr after, int x, int y, int w, int h, uint how);
[DllImport("user32.dll")] public static extern bool GetWindowRect(System.IntPtr window, out Box box);
public struct Box { public int Left; public int Top; public int Right; public int Bottom; }
'@
# Without this Windows gives other numbers for the same place when the screen is set to more than 100 %.
[void][Vm.User32]::SetProcessDPIAware()
$script:Closed = @()

# Looks again and again until the answer is yes, and gives back whether that happened in time.
function Wait-For([scriptblock]$Ready, [int]$Limit) {
    $over = (Get-Date).AddSeconds($Limit)
    while (-not (& $Ready)) {
        if ((Get-Date) -ge $over) { return $false }
        Start-Sleep -Milliseconds 300
    }
    $true
}

# The window of Terminal, or nothing as long as there is none.
function Get-Terminal {
    $there = Get-Process WindowsTerminal -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if ($there) { $there.MainWindowHandle }
}

# Everything that stands in Terminal, without white space. It is empty while the window is still being built.
function Get-Screen {
    try {
        $name = [Windows.Automation.AutomationElement]::ClassNameProperty
        $wanted = New-Object Windows.Automation.PropertyCondition $name, 'TermControl'
        $window = [Windows.Automation.AutomationElement]::FromHandle((Get-Terminal))
        $box = $window.FindFirst([Windows.Automation.TreeScope]::Descendants, $wanted)
        $box.GetCurrentPattern([Windows.Automation.TextPattern]::Pattern).DocumentRange.GetText(-1) -replace '\s', ''
    }
    catch { '' }
}

# Closes the welcome windows of Docker and WSL when they are open, as the guide tells people to.
function Close-Welcome {
    foreach ($one in Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match '^Docker Desktop|^Welcome to Windows Subsystem' }) {
        if ($one.CloseMainWindow()) { $script:Closed += $one.MainWindowTitle }
    }
}

# Brings Terminal to the front. Keys go to the window in front, and Windows does not let a program in the background choose that window.
# So Terminal is put above all others for a moment and gets a click, which works as it does for a person.
function Show-Terminal {
    $window = Get-Terminal
    if (-not $window) { throw 'Terminal is not open.' }
    $front = Wait-For {
        if ([Vm.User32]::GetForegroundWindow() -eq $window) { return $true }
        [void][Vm.User32]::ShowWindow($window, 9)                                   # 9 brings it back from the taskbar
        [void][Vm.User32]::SetWindowPos($window, [IntPtr](-1), 0, 0, 0, 0, 0x43)    # -1 is above all, 0x43 keeps place and size
        $box = New-Object Vm.User32+Box
        [void][Vm.User32]::GetWindowRect($window, [ref]$box)
        [void][Vm.User32]::SetCursorPos(($box.Left + $box.Right) / 2, ($box.Top + $box.Bottom) / 2)
        [Vm.User32]::mouse_event(2, 0, 0, 0, [IntPtr]::Zero)                        # left button down, and up again
        [Vm.User32]::mouse_event(4, 0, 0, 0, [IntPtr]::Zero)
        $false
    } 20
    [void][Vm.User32]::SetWindowPos($window, [IntPtr](-2), 0, 0, 0, 0, 0x43)        # -2 ends "above all"
    if (-not $front) { throw 'Terminal did not come to the front, so nothing was typed.' }
}

# Opens a new Terminal and waits for its prompt. Right after Windows has started, a first try can come to nothing, so it tries again.
function Open-Terminal([int]$Limit) {
    Get-Process WindowsTerminal -ErrorAction SilentlyContinue | Stop-Process -Force
    $app = "shell:AppsFolder\$((Get-AppxPackage Microsoft.WindowsTerminal).PackageFamilyName)!App"
    $script:Tried = [datetime]::MinValue
    [void](Wait-For {
        Close-Welcome
        if (-not (Get-Terminal) -and ((Get-Date) - $script:Tried).TotalSeconds -gt 45) { Start-Process explorer.exe $app; $script:Tried = Get-Date }
        (Get-Screen) -match '>$'
    } $Limit)
}

# Pastes a text and presses Enter when it is there. A hidden question shows a star for each character, so $Shown says what to look for.
function Send-Text([string]$Text, [string]$Shown) {
    Show-Terminal
    Set-Clipboard $Text
    [Windows.Forms.SendKeys]::SendWait('^v')
    $ending = $Shown -replace '\s', ''
    if (-not (Wait-For { (Get-Screen).EndsWith($ending) } 20)) { throw "The pasted text did not appear in Terminal: $ending" }
    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
}

# Saves a picture of the whole desktop.
function Save-Picture([string]$File) {
    $screen = [Windows.Forms.SystemInformation]::VirtualScreen
    $picture = New-Object Drawing.Bitmap $screen.Width, $screen.Height
    [Drawing.Graphics]::FromImage($picture).CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
    $picture.Save($File)
}

# One step: do something, wait until Terminal's text fits $Until, take a picture, and say what was seen.
# welcome waits for both welcome windows. They do not always come, so running out of time is no mistake there.
function Invoke-Step([string]$Do, [string]$Text, [string]$Shown, [string]$Until, [int]$Limit, [string]$Picture) {
    $done = $true
    switch ($Do) {
        'open' { Open-Terminal $Limit }
        'paste' { Send-Text $Text $Shown }
        'keys' { Show-Terminal; [Windows.Forms.SendKeys]::SendWait($Text) }
        'welcome' { [void](Wait-For { Close-Welcome; @($script:Closed | Select-Object -Unique).Count -ge 2 } $Limit) }
    }
    if ($Until) { $done = Wait-For { Close-Welcome; (Get-Screen) -cmatch $Until } $Limit }
    # A locked screen or a missing picture must not hide what Terminal said.
    try { Save-Picture $Picture } catch { }
    ConvertTo-Json -Compress @{ done = [bool]$done; screen = "$(Get-Screen)"; closed = @($script:Closed | Select-Object -Unique) }
}
