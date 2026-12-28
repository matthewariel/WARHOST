# Evidence

Reads and measurements that something in this repository still depends on, each with its date and source. [ARCHITECTURE.md](ARCHITECTURE.md) says what is true now. Read a source again before relying on an old value. What was never seen is in [ROADMAP.md](ROADMAP.md).

## Eugen's image

- **2026-11-05 and 2026-11-06**, manifest digest `sha256:055aff521b57dd98fe503837308e5945ea6235b23290af2537f2c687d9eda366`, config created `2026-11-04T15:37:52Z`: Debian trixie with `wget`, `sha256sum`, `timeout`, `flock`, `setsid`, `mktemp`, `useradd`, and `apt-get`. No `python3`, `curl`, `unzip`, or ICU library. `/bin/sh` is `dash`. The image read on 2026-10-09 still had `python3`. Its disappearance broke [the rebuild of 2026-11-05](https://github.com/matthewariel/WARHOST/actions/runs/42047508017).
- `entrypoint2.sh` is 145 bytes. It downloads nothing. The address of Eugen's matchmaking server is left out here:

  ```sh
  #!/bin/sh

  cd settings

  exec ../warno-server -listenport=$EXPOSEDPORT -ip=$EXPOSEDIP -port=$EXPOSEDPORT -ipmms <address> -portmms 10002 "$@"
  ```

- **2026-12-14**, manifest digest `sha256:653a65b01e3759d276afd61f2fcfb3f819a75f13ca3bec051c37fae27b1dbfa3`, created `2026-11-13T09:11:52Z`: the same `entrypoint2.sh`, a new `warno-server`. On 2026-12-23 it was still the newest.
- **2026-12-23**, `warno-server --helpfull` in that image: `-allow_all_game_version (Allow any client to connect to the server provided they are all at same game version) type: bool default: true`, and `-forced_game_version (Force clients to be at a specific version) type: int32 default: 0`. No join was tried.
- The [Docker Hub API](https://hub.docker.com/v2/repositories/eugensystems/warno/) had no license field and the description named no license on 2026-10-09.

## Eugen's settings page

From [Docker Hub](https://hub.docker.com/r/eugensystems/warno), read 2026-10-09 to 2026-11-08:

- `GameType` `0` is NATO against PACT. A later sentence calls the same mode Allies against Axis. WARHOST follows the table.
- `NbMaxPlayer` is at most 20. `MaxTeamSize` is the "Maximum number of players in each team." Nothing ties either to the size in a scenario ID.
- `NbMinPlayer` is how many players start the countdown and should not be higher than `NbMaxPlayer` (read 2026-10-31).
- `CoopVsAI`: `0` off, `1` humans on the first team, `2` humans on the second. The server does the reverse, see [below](#computer-players-on-the-real-server). `AutoFillAI` fills empty slots and cannot be combined with it. `iaLevel` is 1 to 6.
- The `ModList` version "is usually always 0". That is wrong for mods whose `Config.ini` has another `Version`, see [Workshop mods and scenario IDs](#workshop-mods-and-scenario-ids).
- Status file (read 2026-11-06): `Timestamp`, `GameState` (`0` while no game is in progress), and `NbPlayersAndIA`. The last two stay empty until startup finishes. A `Timestamp` older than about 30 seconds means that the file is no longer updated.
- It recommends the host network, and a private one is allowed when the public address and port are set and TCP and UDP are forwarded (read 2026-11-08).
- On 2026-12-14 the page no longer had the table of map IDs. It says that the game installation has a `MAPS.txt` with every scenario.

## Computer players on the real server

The runs in this section and the next were made on 2026-12-23 and 2026-12-24 with the real `warno-server` of Eugen's 2026-11-13 image, in containers with no network. `tests/lobby_test.py` holds WARHOST to the results.

- `CoopVsAI = 1` or `2` needs at least one deck on both sides of `params_for_ai.json`. Otherwise the server logs `you have not specified deck for some alliances, ai won't be available` and sets `CoopVsAI` to `0`. A deck without a name works, and so do one with a name of 90 characters and one of `iaLevel` 0.
- `CoopVsAI = 1` puts the computer on side 0 and `2` on side 1. `3` gives them `PlayerAlliance` 2.
- Computer players are added up to `NbMaxPlayer`, whatever `MaxTeamSize` is (tried with 2, 3, 6, 8, 10, 16, and 19 places). At 20 there are 19, and the log says `Cannot add new IA since there won't be one slot for a player`. `NbIA = 2` in the file changes nothing.
- `AutoFillAI = 1` alone added nobody within 2 seconds.

## What `variables.ini` may look like

- `ServerName = [EU] Friday Night` without quotes ends the server with `Fatal error: Line 1: .INI parsing error`. So do `My Server [EU]`, `]`, and `A = B`. `NATO; PACT` is read as `NATO`. In quotes all of them are read in full. A double quote inside quotes is also fatal. `#`, `|`, `'`, `:`, and UTF-8 text work without quotes.
- `NbMaxPlayer=6`, `  NbMaxPlayer  =  6  `, `NbMaxPlayer = 6 ; six`, `NbMaxPlayer = "6"`, Windows line ends, and a byte order mark are all read as 6. `CoopVsAI`, `Map`, and `ModList` are read in quotes too. `ModList =` with nothing behind it is no list. Keys are read in their exact case.
- `;` starts a comment, `#` does not: `# hash` ends the server with `Fatal error: Line 1: Invalid key name: '# hash'`. So does any line without `=`. A key that is there twice ends it with `.INI parsing error, duplicate key 'NbMaxPlayer' in section ''`. Settings below a `[Section]` line are ignored.
- Without the lines, the server takes `NbMaxPlayer` 20, `NbMinPlayer` 10, `MaxTeamSize` 10, `DeltaMaxTeamSize` 10, `InitMoney` 750, `TimeLimit` 1200, `ScoreLimit` 2000, `CombatRule` 2, `IncomeRate` 3, `Upkeep` 0.
- `-listenport=32767` works. `32768` ends it with `ERROR: failed validation of new value '32768' for flag 'listenport'`.
- Offline it logs `Failed to connect to match making server`, tries again, and writes a status file with `GameState=0` and `NbPlayersAndIA=0`.

## The page and five servers, 2026-12-24

Measured by the lab in the image of `3643108`, on a machine with 12 cores and other work on it (load 12 to 31), with Eugen's real server offline:

- One idle server with its page 0.48 % of one core and 41 MiB. The same one stopped 0.38 % and 34 MiB. Five side by side 0.75 % each and 143 MiB together.
- The page answers 0.97 s after the start of the container. The full state of a server takes 5.6 ms in the middle of 50.
- Stop from the page 0.73 s. `docker stop` 0.24 s.
- Eight mods that were never looked up and a Steam that never answers, when the limit for waiting was 80 seconds: 81.5 s to the open lobby at load 19, and 100.3 s at load 28.
- 5 starts, 15 restarts, and 5 idle minutes: memory from 24.8 to 27.4 MiB over the restarts, and 4.6 MiB more over the idle minutes. In a second run of 15 idle minutes it went down by 5.3 MiB.

## Five servers in one container, 2026-12-27

Measured with Eugen's real server in a container without a network. Each of the five ran in a folder of its own, with a link to the program and links to its settings.

- There were five TCP and five UDP ports. Each server had its own name and wrote its own status file.
- About 7 MB of memory for each server.
- The server creates `banned_clients.ini` when it is missing, also through a link that leads nowhere yet: the file then is where the link points to. It wrote nothing else into its settings folder.
- Left alone for 30 minutes, a container with five servers needed about 0.3 % of one core. With the page open it was 0.5 to 0.7 %. The page and WARHOST grow by about 11 MB in the first two minutes and then stay as they are.
- A game server that cannot reach Eugen's matchmaking tries again every 20 seconds, and each failed try leaves one connection open for good. That costs about 4 KB of memory each and one of its open files (`ulimit -n`). With a limit of 40 it took 10 minutes until it wrote `Failed to open status file`, then `Server will exit as soon as possible.`, and ended with exit code 0. With the usual 1024 or 2048 that is after 6 to 12 hours without contact, added up since its start. v1.22 does the same, and its container ended with it and stayed off. Since 1.30 the server is started again 5 seconds later.

## DepotDownloader measurements

DepotDownloader 3.4.0 without a Steam account, 2026-10-10:

| Item | Size of the mod | `Config.ini` transferred | Manifest |
| --- | --- | --- | --- |
| `3811913066` Red Dragon | 9,059,324,422 bytes | 416 bytes | 419,989 bytes |
| `3474588989` Highway to Oslo | 148,918,317 bytes | 384 bytes | 13,745 bytes |

- For an item that does not exist it prints `Unable to locate manifest ID for published file 1` and exits `0`. So WARHOST wants to see `Config.ini` on the disk.
- Without a network it prints `Could not connect to Steam after 10 tries` and exits `1` after about 55 seconds.
- `-filelist` filters the manifest before anything is queued ([ContentDownloader.cs](https://raw.githubusercontent.com/SteamRE/DepotDownloader/DepotDownloader_3.4.0/DepotDownloader/ContentDownloader.cs)). A list that cannot be read downloads nothing ([Program.cs](https://raw.githubusercontent.com/SteamRE/DepotDownloader/DepotDownloader_3.4.0/DepotDownloader/Program.cs)).
- The release zip has 33,442,357 bytes and SHA-256 `a999dec66b4850fc961bd50366696d23c2d0fad7b18790e6a5647b2f19097a53`.
- The .NET runtime creates an empty `/tmp/.dotnet/shm` whatever `TMPDIR` says.

## Workshop mods and scenario IDs

**`Version` is what counts.** On 2026-10-09 the maintainer's server with `3811913066/0` registered with matchmaking and refused a client without a line in its log. With `3811913066/15`, the `Version` in the mod's `Config.ini` that day, the client got in. The comment in `Config.ini` says to increment `Version` when an update is incompatible.

**Numbers read on 2026-12-23** with DepotDownloader inside `ghcr.io/matthewariel/warhost:latest`:

| Item | `Version` | `ModGenVersion` |
| --- | --- | --- |
| `3811913066` Red Dragon | 27 | 201602 |
| `3363584349` West Fulda | 1043 | 217301 |
| `3474588989` Highway to Oslo | 17 | 217301 |
| `3705706772` Ramstein Air Base | 14 | 217301 |
| `3415339374` Arsenal | 23 | 217301 |
| `3762638679` Helbe | 46 | 217301 |
| `3595948209` Galactic Divide | 16 | 201602 |
| `3388575848` A World in Flames | 9 | 217301 |

**`ModGenVersion`** is the game build a mod was made for. The notes of [v210942](https://store.steampowered.com/news/app/1611600) say that maps have to be generated again for that update. Comments on the Red Dragon page from 2026-11-14 to 2026-12-10 say its maps no longer show in game. `compat_201602` is a public Steam beta branch of WARNO, described as compatibility for mods, saves, and replays based on 201602: <https://steamraw.com/app/1611600/warno> (read 2026-12-23).

**Scenario IDs** are the file names in a mod's `Scenarios/` folder before `_Assets.dat`, `_Definition.dat`, `_Details.dat`, and `_GameData.dat`. The Workshop pages do not have them. Files named `SM_...` are Army General and were never tried as a `Map`. Galactic Divide and A World in Flames have an empty `Scenarios/` folder (2026-10-09). `TagList` is `Scenarios,Maps` for each map pack.

**Zones and starts of the base game.** Read from the game's own files of v217301 on the maintainer's PC on 2026-12-27: all 159 base-game scenarios have zones and starts for both sides, and all 46 battlefields have heights. The game keeps one copy of its archives per version, and the newest holds only what that version changed, so older copies have to be read too. A start is an area, up to almost the whole edge of the map. Alquizar and Urban Frontlines are flat, so their sheets have no height lines.

**Maps of the Tropic Storm expansion.** Eugen's [release post of 2026-11-12](https://store.steampowered.com/news/app/1611600) says that only owners of Tropic Storm can host battles on its eight maps, and that others can play on them. Whether that holds for a dedicated server is unverified.

**Base-game IDs.** 151 come from the game's own `MAPS.txt` on v212400, read on 2026-12-14. [Steam news](https://store.steampowered.com/news/app/1611600) lists v217301 (Nemesis #9) on 2026-12-14 with new Destruction scenarios on eight Tropic Storm maps. Those eight were added on 2026-12-24, so `README.md`, `webui/scenarios.json`, and `warhost/base_maps.py` have 159.

**Authors** in the lists are the "Created by" names on the Workshop pages, read 2026-10-11. `Config.ini` has no author.

## Public address

- On 2026-12-28 `checkip.amazonaws.com` and `ipv4.icanhazip.com` were asked from the published image on the maintainer's connection. Each answered in about 0.2 seconds with the same IPv4 address and nothing else.
- Cloudflare has run `icanhazip.com` [since June 2021](https://major.io/p/a-new-future-for-icanhazip). No page was found that limits questions from programs, for either service.
- A field with `Required="true"` cannot be saved empty in Unraid, and its **Remove** button shows only in Advanced View ([CreateDocker.php](https://github.com/unraid/webgui/blob/7.3/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php), read 2026-12-28, not tried).

## Unraid

- On host networking `[PORT:n]` in `<WebUI>` is not rewritten, and a Port value does not change the WebUI box: [DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php) `getControlURL`, [CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php) `prepareConfig`, [Helpers.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php) `xmlToCommand`, read 2026-11-08.
- The Template dropdown shows the file name without `my-`. Unraid saves `my-<Name>.xml` and keeps the case (CreateDocker.php, and `getUserTemplatePath` in DockerClient.php, 2026-10-09). On Unraid 7.3.3 the label for `my-WARHOST.xml` was WARHOST the same day.
- Apply on an Add Container tab that was already open writes that tab back over a newer file (seen 2026-10-09).
- Unraid 6.10 removed the Template Repositories field, says the [author of Community Applications](https://forums.unraid.net/topic/112170-allow-template-repositories-to-be-hosted-from-other-sources/).
- Community Applications ignores `<Description>` when `<Overview>` is there ([template schema thread](https://forums.unraid.net/topic/38619-docker-template-xml-schema/)).
- The plugin CA Cleanup Appdata lists each folder that a saved template names and no installed container mounts under exactly that path. A container that mounts the folder above does not take it off the list ([exec.php](https://github.com/Squidly271/ca.cleanup.appdata/blob/master/source/ca.cleanup.appdata/usr/local/emhttp/plugins/ca.cleanup.appdata/include/exec.php), `getOrphanAppdata`, read 2026-12-27, not tried on Unraid). So it offers `/mnt/user/appdata/warno/10401/settings` for deletion once the old container is removed.
- On 2026-10-13 the maintainer reported that the install from the template works (container up, key only in the settings files, Hesse running) and that the listing is published.

## The old account name

- On 2026-11-10 the GitHub account `suchamoneypit` became `matthewariel`. GitHub [redirects web links](https://docs.github.com/en/account-and-profile/reference/username-reference), and the container registry does not redirect image names: a request to pull `suchamoneypit/warhost` returned HTTP 403 that day and on 2026-12-21.
- On 2026-12-21 `https://github.com/suchamoneypit` returned HTTP 404, so the name was free to register. The Community Apps feed named the new image, and its repository entry and the first post of the [support thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/) still had the old links.
- `moved/Dockerfile` was built and started locally that day and printed the move notice.
