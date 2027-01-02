# Install WARHOST on Windows

WARHOST is made for Unraid. On a Windows PC it runs in Docker Desktop, with the same page and the same five servers. Your servers run only while the PC is on, awake, and you are signed in to Windows. When the PC goes to sleep, every match ends.

<!-- GAP: nobody has played a real match on a server on Windows yet. When somebody has, say here who, on which version, and what they noticed. -->

## What you need

- Windows 11, version 23H2 or newer, on a 64-bit Intel or AMD processor with virtualization turned on. Docker Desktop [asks for that](https://docs.docker.com/desktop/setup/install/windows-install/), and for 8 GB of memory. Take 16 GB if you want to play on the same PC or run several servers.
- A Windows account that may install programs.
- About 10 GB of free space.
- A dedicated-server **login and key** from Eugen. [How to get them](INSTALL-UNRAID.md#1-get-a-login-and-key-from-eugen).
- A router you can forward ports on.

Docker Desktop has [terms of its own](https://docs.docker.com/subscription-billing/desktop-license/). It is free for personal use and for small companies.

## 1. Install

Click the Start menu, type `Terminal`, and open it. Paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/matthewariel/WARHOST/main/windows/install.ps1 | iex
```

It first looks at your PC and lists what it is going to do. Nothing has changed until you press Enter. You can [read the script](../windows/install.ps1) before.

1. It asks for your Eugen login and key. The key stays hidden while you type or paste. Both are kept in the file `.env` in the folder `WARHOST` in your user folder.
2. Windows asks once whether PowerShell may make changes. Answer **Yes**. This part installs WSL and Docker Desktop if they are missing, and opens the Windows firewall for the game ports and, for devices in the same network, for the page.
3. If Windows has to restart, the script says so and asks. Save your work, type `y`, and press Enter.
4. It starts Docker Desktop, downloads WARHOST, and opens the page. Docker and WSL may each open a welcome window. Close both, you do not need an account.

The script also lets Docker Desktop start when you sign in. It does not change when your PC goes to sleep. If that is set, it tells you after how many minutes.

### After the restart

Open Terminal and paste the same line again. It goes on where it stopped and does not ask for the login and key again. Docker Desktop may open by itself before that. It then needs a few minutes until it is ready, and the script waits for it.

## 2. Set up your first server

The page is at `http://127.0.0.1:11400/` on this PC. The script shows the address for other devices in your home. Setting up a server is the same as on Unraid: [Set up your first server](INSTALL-UNRAID.md#4-set-up-your-first-server), from **Name it** on.

With **Auto start** a server comes back when you sign in to Windows and Docker Desktop has started.

## 3. Forward the ports

Forward `10400` to `10404` to this PC **as both TCP and UDP**, or only `10400` for a single server. Do not forward `11400`. [Prepare your network](INSTALL-UNRAID.md#2-prepare-your-network) has the steps on the router and how to find out whether a forward can reach you at all. Where it says Unraid server, take the address of this PC.

Then [join it](INSTALL-UNRAID.md#5-join-it).

## Settings

What you can change is in the file `.env` in the folder `WARHOST`. Open it with Notepad, change or add a line, save, and paste the install line again. That stops all servers and ends every match on them.

| Line | What it does |
| --- | --- |
| `EUGEN_LOGIN`, `EUGEN_DEDICATED_KEY` | From Eugen's reply. |
| `WEB_PASSWORD='...'` | A password for the page, without a `'` in it. [What it does](../README.md#password). |
| `EXPOSEDIP=...` | Your public address, only if WARHOST finds the wrong one. |

Leave `docker-compose.yml` beside it as it is. Every update replaces it.

Without a password, every device in the same network can open the page and change your servers. Set one on a laptop that you take along, because that also counts for the network of a hotel or a dorm.

Docker Desktop hides the addresses of visitors, so to WARHOST everybody on the page looks the same. If somebody types a wrong password several times, the next sign-in is slower for everybody, by up to 5 seconds.

## Update

Paste the install line again. It downloads the newest WARHOST and keeps your settings. If there is a new one, all servers stop and every match on them ends. The ones with **Auto start** come back.

## Look at the log

```powershell
docker logs -f warhost
```

`Ctrl+C` closes it, and the servers go on. [Some lines of Eugen's server look like errors but are normal](../README.md#logs).

## Copy your settings

Your servers, names, and mods are kept inside Docker, in a volume named `warhost_settings`. This puts a copy on your desktop:

```powershell
docker cp warhost:/server/settings "$([Environment]::GetFolderPath('Desktop'))\warhost-settings-$(Get-Date -Format yyyy-MM-dd-HHmm)"
```

Your Eugen login and key are in the copy, so do not share it.

### Put a copy back

WARHOST has to be installed for this. If it is not, paste the install line first. These lines take the newest copy on your desktop. They stop all servers, and replace the settings of every server that is in the copy:

```powershell
$copy = (Get-ChildItem "$([Environment]::GetFolderPath('Desktop'))\warhost-settings-*" | Sort-Object Name | Select-Object -Last 1).FullName
docker stop warhost
docker cp "$copy\." warhost:/server/settings
docker start warhost
```

## Remove it

Stop WARHOST and remove its container. Your settings stay, and the install line brings everything back:

```powershell
cd "$env:USERPROFILE\WARHOST"
docker compose down
```

The next command deletes the settings of all your servers. They cannot be brought back without a [copy](#copy-your-settings):

```powershell
docker compose down --volumes
```

Then delete the folder `WARHOST` in your user folder. To close the ports in the Windows firewall, right-click the Start button, choose **Terminal (Admin)**, and type:

```powershell
Remove-NetFirewallRule -Name 'WARHOST-*'
```

Docker Desktop is in **Settings**, **Apps**, **Installed apps**. Removing it deletes everything in it, also containers that have nothing to do with WARHOST. Remove the port forward on your router too.

## When something does not work

Pasting the install line again is safe at any time. It repairs what is missing and keeps your settings.

| What you see | What to do |
| --- | --- |
| The script says that virtualization is turned off | Turn it on in the BIOS of your PC. It is called Intel VT-x, AMD-V, or SVM there. [Microsoft's guide](https://support.microsoft.com/windows/enable-virtualization-on-windows-c5578302-6e43-4b4b-a449-8ced115f58e1) shows the way. |
| The script does not take your login or key | There cannot be spaces, double quotes, or backslashes in it. Copy only the login or the key from Eugen's reply. |
| The script says that the folder `WARHOST` or a container named `warhost` is already there | You have installed WARHOST in another way before, or downloaded its files. Nothing was changed. Update it the way you installed it. |
| You answered **No** when Windows asked about changes | Nothing was installed. Paste the line again and answer **Yes**. |
| You chose **Cancel** when the Windows firewall asked about Docker Desktop | Windows then blocks it, and nobody can reach your servers. Paste the line again, which removes the block. |
| Docker Desktop does not get ready | Open it from the Start menu and read what it says. If it is about WSL, type `wsl --update` in Terminal, restart the PC, and paste the line again. |
| The page does not open on this PC | Look whether Docker Desktop runs and says **Engine running**. Then look at [the log](#look-at-the-log). |
| The page opens on this PC, but not on other devices | Use the address that the script shows, not `127.0.0.1`. If it still does not open, paste the line again, which sets the firewall. A firewall of an antivirus program has settings of its own. |
| Nobody can join any more, but the page says that the server runs | Docker Desktop can [lose a UDP port](https://github.com/docker/desktop-feedback/issues/579). Type `docker restart warhost`, which ends every match. Some people had to do it more than once. |
| The servers are gone after a while | The PC went to sleep. Open **Settings**, **System**, **Power**, and set sleep while plugged in to **Never**. |
| The servers are gone after a restart of the PC | Sign in to Windows. If Docker Desktop does not start by itself then, open it, go to **Settings**, **General**, and turn on **Start Docker Desktop when you sign in to your computer**. |

Everything about the game itself is the same as on Unraid, see [its guide](INSTALL-UNRAID.md). Ask in the [forum thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/) if you are stuck, say that you are on Windows, and leave the Eugen key out.
