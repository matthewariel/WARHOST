# Architecture

WARHOST is an Unraid template and a settings wrapper around Eugen Systems' official WARNO dedicated-server image, `eugensystems/warno`. The game server itself stays in Eugen's image. This page states how the repository works now. File roles are in `docs/PROJECT-MAP.md`. The dated reads, measurements, and operator observations behind these statements are in `docs/EVIDENCE.md`, and the dates of each source are under Sources below.

## Images and releases

`.github/workflows/rebuild-image.yml` publishes `ghcr.io/matthewariel/warhost:latest` from `main` and `ghcr.io/matthewariel/warhost:dev` from `dev`. The workflow writes the owner as `${{ github.repository_owner }}`. An existing container keeps the repository it was created with, and `ghcr.io/suchamoneypit/warhost` does not serve the package. A push to either branch that changes `Dockerfile`, `entrypoint-unraid.sh`, `warhost/`, `webui/`, or that workflow always rebuilds. A daily schedule and a manual run with force left false skip the build when the published image's `warno.upstream.digest` label already matches Eugen's digest. The `main` template's `<Repository>` is `:latest` and the `dev` template's is `:dev`. A publish sets the merged element to `:latest` and leaves `:dev` on `dev`. Package visibility is set in the package settings. A new package starts private, and Unraid can pull it once that setting is Public.

`.github/workflows/release.yml` runs on a push to `main`. `scripts/release_scope.py` prints `release` or `skip` from the diff against the latest version tag. `release` is `Dockerfile`, `entrypoint-unraid.sh`, `warhost/`, `templates/`, a shipped file under `webui/` (`make_catalog.py` and `run/` are not shipped), `VERSION`, or `LICENSE`. `skip` does not choose a number. `README.md`, `docs/`, `CLAUDE.md`, `.cursor/`, `.claude/`, `ca_profile.xml`, `icon.png`, `samples/`, `tests/`, and those unshipped WebUI paths do not start the workflow. With no version tags the first release is `v0.90`. Otherwise it adds one to the minor part (`v0.90` then `v0.91`, `v0.99` then `v1.00`). A `VERSION` file higher than the latest tag is used as written (`1.0` is `v1.00`). A file equal to or below the latest tag is ignored and the latest tag is incremented. The workflow creates an annotated tag only when that name is missing; a commit that already has a version tag keeps the lowest one. It opens a GitHub Release whose notes come from `scripts/release_notes.py`: a written summary of what a host would notice, with the compare link at the bottom. That release is created with the `RELEASE_TOKEN` secret. The job stops before the tag unless the token authenticates as `matthewariel`, and the annotated tag uses that account's noreply address. The tag ref is pushed with the checkout credential. The publish adds that summary before it merges, and only when this push will tag. A tag with no written summary fails that job before the tag is pushed. It does not push a commit. Daily and manual image rebuilds do not create a version.

`Dockerfile` builds `FROM eugensystems/warno:latest`. It installs Debian `python3`, then downloads `DepotDownloader-linux-x64.zip` from release [DepotDownloader_3.4.0](https://github.com/SteamRE/DepotDownloader/releases/tag/DepotDownloader_3.4.0), checks SHA-256 `a999dec66b4850fc961bd50366696d23c2d0fad7b18790e6a5647b2f19097a53`, and unpacks it with `python3 -m zipfile` into `/opt/depotdownloader` with its GPL-2.0 `LICENSE`; `/usr/local/bin/DepotDownloader` links to the self-contained binary. It copies `entrypoint-unraid.sh`, `warhost/` and `webui/`, adds the `warhost-web` user, and sets the wrapper as the entrypoint. It leaves `org.opencontainers.image.licenses` unset. `LICENSE` (MIT) covers the repository files only, and Community Apps treats the image license as separate ([submission help](https://ca.unraid.net/submit/help)). `.dockerignore` keeps templates, tests, samples, Markdown, and `.github` out of the build context.

Eugen's image, at manifest digest `sha256:055aff521b57dd98fe503837308e5945ea6235b23290af2537f2c687d9eda366` (config created `2026-11-04T15:37:52Z`), has working directory `/server` and entrypoint `./entrypoint2.sh`, so the wrapper runs `/server/entrypoint2.sh` (`UPSTREAM_ENTRYPOINT` can override it). That script does not download files. It is 145 bytes. It changes to the settings directory and runs `warno-server -listenport=$EXPOSEDPORT -ip=$EXPOSEDIP -port=$EXPOSEDPORT -ipmms 178.32.126.73 -portmms 10002 "$@"`. The wrapper appends `-statusfile=/server/settings/.warhost-status` unless the container was already started with `-statusfile`. The image has `wget`, `sha256sum`, `timeout`, `flock`, `setsid`, `mktemp`, and `useradd`; it has no `python3`, `curl`, `unzip`, or ICU library; its `/bin/sh` is `dash`; it declares no `ExposedPorts`. The Dockerfile installs `python3` for the start code, the WebUI, and unpacking DepotDownloader. The wrapper sets `DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1` because ICU is absent. `python3 scripts/upstream_digest.py` prints the current digest.

## Template and form

Community Applications lists the template from `main`, and an Unraid install has run with the container staying up, the key only in the settings files, and Hesse as the running map (both maintainer reports, 2026-10-13). The flash-drive copy from `scripts/print_template_fetch.sh` is the route for `dev`. `templates/warhost.xml` is `<Container version="2">` with `<Name>` `WARHOST`, `<Network>host</Network>`, and no port mapping. `<ExtraSearchTerms>` is `WARNO WARNO server dedicated server game server mods modded`. `<ReadMe>` and `<License>` are the raw `README.md` and `LICENSE` URLs on `main`. `<WebUI>` is `http://[IP]:[PORT:11400]/`. On host networking Unraid's `getControlURL` ([DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php), re-read 2026-11-08) replaces `[PORT:11400]` only when Docker has a NAT mapping for private port 11400. Host mode sets `$c['Ports']['host']` and does not read `PortBindings`, so the button stays on 11400. `xmlToCommand` in [Helpers.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php), re-read the same day, writes that URL into the label `net.unraid.docker.webui` and, on host networking, turns a `Type="Port"` config into an environment variable instead of `-p`. The button changes when the operator edits the Advanced View WebUI box (`contWebUI` in [CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php)) and Applies. The page itself listens on `WEB_PORT` when that variable is set, and on the Game Port plus 1000 when it is unset.

The form has eight fields:

- Settings Folder, container path `/server/settings`, default host folder `/mnt/user/appdata/warno/10400/settings`.
- Eugen Login (`EUGEN_LOGIN`) and Eugen Dedicated Key (`EUGEN_DEDICATED_KEY`), both `Mask="false"`.
- Public WAN IP (`EXPOSEDIP`), empty. The install guide points at <https://www.whatismyip.com/>.
- WebUI (`WEB_UI`), `Display="always"`, default `true`, after Public WAN IP. An unset `WEB_UI` still means off in the wrapper.
- Game Port (`EXPOSEDPORT`), default `10400`.
- WebUI Port (`WEB_PORT`), `Display="always"`, default `11400`, immediately after Game Port. An unset `WEB_PORT` still means the Game Port plus 1000, which is what a container saved before this field does.
- Write Config From Form (`WRITE_CONFIG`), `Display="advanced"`, default `true`.

Unraid's `templateDisplayConfig` ([CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php)) prints each field description under its input and appends `Display="advanced"` fields to Show more settings. Unraid fills the Add Container form from the template XML and only rewrites the `/config` and `/unraid` path defaults. In the Overview, `[` and `]` become tags, `<br>` becomes a newline, `strip_tags` runs, and the basic view turns newlines into line breaks. Field descriptions are one or two sentences; base-game scenario IDs and the named workshop mods are in `README.md`.

Server name, map, player counts, combat rule, and workshop mods are edited in the WebUI, not on the form. A saved container that still passes `SERVER_NAME`, `MAP`, `NB_MAX_PLAYER`, `NB_MIN_PLAYER`, `MAX_TEAM_SIZE`, `COMBAT_RULE`, `MOD_LIST`, or `MOD_TAG_LIST` still starts. The wrapper prints `Lobby settings on the Docker template are ignored. Change the server in the WebUI.` and does not apply those values.

## Start-up

`entrypoint-unraid.sh` replaces itself by `python3 warhost/__main__.py`, which stays the container's PID 1. These docs call that code the wrapper; its modules are listed in `docs/PROJECT-MAP.md`. It runs with `-I`, so no `PYTHON…` variable of the container and no file in the settings folder can change what it loads. `warhost/supervisor.py` goes through the states starting, running, stopping, and stopped, or failed when a start is refused or the game server ends by itself. Signal handlers are installed before anything else, and every wait ends when a signal comes, so `docker stop` also works at once while a start waits for Steam. A start that is stopped ends with exit code 143, removes its private folder, and leaves the settings as they were.

With `WRITE_CONFIG` true, the wrapper writes these files in the settings folder:

- `login.ini` from `EUGEN_LOGIN` and `EUGEN_DEDICATED_KEY`, on every start. The startup line names the last 4 characters of the key and nothing else of the key or the login.
- `variables.ini` only when that file is missing, from the seed in `warhost/lobby.py`. An existing regular file is kept, except that a followed mod in its `ModList` gets its `id/Version` (see Workshop Version at start), and a server name that would stop Eugen's server gets quotes. A symlink is replaced with the seed instead of followed.
- `params_for_ai.json` as two empty deck lists, `0` and `1`, only when that file is missing or a symlink. An existing regular file is kept. A directory at that name stops the start.
- `warhost-workshop-versions.txt`, only when `ModList` holds a mod.
- `warhost.json`, once there is something to remember: whether the owner stopped the server, pins, what is known of the mods, and the restarts of the last 24 hours. `warhost/memory.py` lists the fields. A missing file or field has its default, and v1.22 ignores the file.

The seed is a 2v2 Conquest server: server name `WARHOST - Default Server Name`, map `_2x2_Hesse_2vs2_CONQ`, `NbMaxPlayer = 4`, `NbMinPlayer = 2`, `MaxTeamSize = 2`, `CombatRule = 2`, no `ModList` or `ModTagList` line, and `GameType = 0`, `MapRotationType = 0`, `InitMoney = 750`, `TimeLimit = 1200`, `ScoreLimit = 2000`, `WarmupCountdown = 60`, `LoadingTimeMax = 120`, `DeploiementTimeMax = 120`, `DebriefingTimeMax = 60`, `DeltaMaxTeamSize = 0`, `IncomeRate = 3`, `Upkeep = 0`, `AllowObservers = 1`, `ObserverDelay = 120`. `samples/variables.ini.example` has the same values.

The wrapper writes the files as mode `600`. With WebUI on, `variables.ini` and `params_for_ai.json` are then set to `644`, so that an owner can still read them over a network share. The page does not read them. `login.ini` stays mode `600`. The wrapper creates a private mode-`700` `.warhost-stage.*` directory in the settings folder, writes the files there with their final modes, and renames them into place. A symlink at a final name is removed instead of followed; a directory at a final name stops the start. The lock file and the status history are never opened through a symlink either. If the page saves while mods are looked up, the wrapper starts over with the newer file. A save keeps the file before it as `variables.ini.bak` or `params_for_ai.json.bak`. After `warhost.lock` is held, leftover real directories with that prefix are removed and symlinks with that prefix are left. A crash, `SIGKILL`, or power loss can leave one until the next start of the container. `WRITE_CONFIG=false` leaves existing copies in place, sets `login.ini` to mode `600` unless it is a symlink, and refuses the start if any of the three files is missing.

Warnings about `variables.ini`, none of which stop the start:

- When `ModList` is set, clients compare each `id/Version` with `Version` in that mod's `Config.ini`. Every start looks up each followed mod again; see the 2026-12-23 decision for what counts as a pin. That client refusal does not appear in this log. The wrapper does not print a reminder of it.
- When `ModList` contains `3811913066` and Map does not start with `RDPort_`, players without that mod cannot join. That warning replaces the version warning, and the list is kept.
- On a Red Dragon map, the pairs `3811913066/0` and `3811913066/15` warn and stay in the file. A `Version` read from Steam never warns.
- When `ModList` is empty and Map is not one of the 151 base-game scenario IDs copied into the wrapper from the README table, it warns once.
- When `ModTagList` is set and `ModList` is empty, it notes that tags are written and do not select a mod.

The README workshop table gives the Red Dragon example: map `RDPort_JungleLaw_2v2_CONQ` with `3811913066` and tags `Maps-Scenarios`.

With `WEB_UI=true` the wrapper opens the control socket and starts `webui/server.py` before it looks at the settings, so that a start that is refused leaves the page up. It never gives the page the Eugen login, the key, or `WEB_PASSWORD`; with a password it hands over the values of `warhost/sign_in.py` through a pipe. The page drops to `warhost-web`, and does not run at all when that fails. It is started again when it ends, after 1, 2, 5, 10, 20, and then every 30 seconds, and the game server is not touched. A taken page port is named once and tried again every 30 seconds. The log prints `WebUI listening on http://<address>:<port>/.` once a connection to `127.0.0.1` succeeds. The address is the IPv4 a UDP connect to `192.0.2.1` port 9 would use, or the test seam `WARHOST_WEB_IP`. It is not `EXPOSEDIP`, and it can differ from the host Unraid puts in the Docker button. On Unraid, when the port is not 11400, the next line says to set Advanced View WebUI to `http://[IP]:[PORT:N]/` if the Docker button opens another server. With the page off the log says `WebUI is off. Nothing is listening on port N.`, or `WebUI is off. Port N is already in use.`. Unraid gives every container `HOST_OS=Unraid`; elsewhere the log leaves out Unraid's folders and buttons. The wrapper does not touch `admins.ini` or `banned_clients.ini`.

## WebUI backend

`webui/server.py` runs as `warhost-web`, talks to PID 1 over `/run/warhost/control.sock`, and never reads or writes the settings folder. The variables it is started with are listed at its top.

| Address | Answer |
| --- | --- |
| `GET /api/hello` | `{"warhost", "port", "password"}`, without a sign-in |
| `POST /api/sign-in` `{password}`, `POST /api/sign-out` | `{"ok": true}` and the cookie |
| `GET /api/servers` | `{"ok": true, "servers": [tile, ...]}`, at most five, by port |
| `GET /api/s/<page port>/state`, `POST /api/s/<page port>/<command>` | PID 1's own answer, from this server or from a neighbour |
| `POST /api/forget` `{port}` | `{"ok": true}` |

- A tile has `port` (the page's), `self`, `game_port`, `container`, `lobby` (what runs, or what is saved when nothing runs), and from the state `state`, `since`, `step`, `restarting`, `problem`, `problem_code`, `starts_again_at`, `players`, `players_known`, `counts_ai`, `stops_when_empty`, and `restarts_when_empty`.
- Besides PID 1's states a tile's `state` can be `away` (its container is off), `older` (a WARHOST before 1.30), `locked` (another password, or it has one and this server has none), `no_answer`, or `asking` (no answer yet since this page started). Such a tile has only its ports, `container`, and the last known `lobby`. `away` and `no_answer` appear after 10 seconds, so that a page that is only started again is not reported.
- A refusal is `{"ok": false, "error", "error_code"}`. The codes are `sign_in` and `wrong_password` (401), `needs_password`, `not_from_page` and `locked` (403), `not_found` and `unknown` (404), `wrong_method` (405), `changed_elsewhere` and `older` (409), `unreadable` (400, 408, 413, 415), `page_error` (500), `nonsense` (502), `no_engine` and `away` (503), `silent` and `no_answer` (504). A command that PID 1 refuses for another reason is 422 with its sentence.
- After `silent` and `no_answer` nobody knows whether a change happened. The page must read the state again before it offers to repeat it.
- Neighbours are found on `127.0.0.1`, ports 11400 to 11409, so a server whose WebUI Port is somewhere else does not show up in the others. PID 1 remembers them for the page in `warhost.json`, so that one whose container is off is still shown after an update. Servers that share a `WEB_PASSWORD` and the Eugen key accept each other's sign-in.
- A browser sends the cookie to every port of a host name. Two servers with different passwords under one name therefore sign each other out.
- A proxy in front of the page has to pass the `Host` header on unchanged, or every change is refused.

## WebUI

The page listens on `WEB_PORT` when that variable is set, and on the Game Port plus 1000 when it is unset. A value that is not a port from 1 to 65535, or that equals the Game Port, skips the page and the game still starts. `11400` with a Game Port other than `10400` warns and still tries that port.

It is standard HTML, CSS, and JavaScript modules, without a framework, a build step, or anything from the internet. `docs/PROJECT-MAP.md` lists the files. The content policy forbids scripts, styles, and `style` attributes in the markup, so sizes are set from script through CSS variables.

- **News.** While the tab is visible the page asks every 2 seconds for the tiles (`/api/servers`) and for the full state of the open server, one question at a time per address, and nothing while it is hidden. An answer to a question that was asked before the last command is dropped. A part of the page is only touched when what it shows has changed. The minutes of a match are counted by the server's clock, from the `Date` header.
- **No contact.** After 5 seconds without any answer the page says so, shows no numbers, and offers nothing that cannot work. After 4 seconds of silence from one server the same goes for that one. Both recover by themselves.
- **Commands.** A button answers at once, and the answer of the command is the new state. After `silent`, `no_answer`, an answer it cannot read, or none at all, the page reads the state again before it offers anything, and then says whether a save went through.
- **Changes that are not saved** live in the tab, per server, together with the saved settings they were made to, and survive a reload and a sign-in (`sessionStorage`). A save sends the lobby first, with its `revision`, and then the pins, each as a `mod` command. Save and restart and Save and start are a save followed by that command.
- **Somebody else saved.** When the saved settings change under open changes, the page lists both sides and offers "Take theirs" or "Keep mine", which puts the owner's changes on top of the new settings. Nothing is saved before that.
- **Computer players.** With `counts_ai` nobody knows who is in, so the page shows no "2 of 4", does not offer "when everyone has left", and says why. The number of computer players is shown and cannot be set.
- **Values it does not offer** and that are in the file by hand are shown as one more choice, a map that is not in the lists by its bare ID, and an unknown mod with its Workshop id. A save keeps them.
- **Maps.** `maps/index.json` has the zones, their values, and the starting sides of each map, and one file per battlefield has its ground: WARHOST's own drawings, no pictures from the game. The ground is fetched when its sheet comes near the screen. A map that is not in there is a sketch drawn from its name and says so. Without the folder every map is one.
- **Looks.** Five, each light and dark, one block of values each in `themes.css`. `look.js` sets the chosen one before the first paint. The browser keeps the choice (`localStorage`), and also whether this is Unraid or Docker, for the line on the sign-in page.

### Starting and stopping

The wrapper is the container's PID 1 and a state machine (`warhost/engine.py`): `stopped`, `starting`, `running`, `stopping`, `failed`. One thread owns it. Asking Steam, the control socket, and reading the server's output run beside it and only bring it messages. It sleeps until a signal, a message, or the next due look.

- **Start and Stop.** `wanted` in `warhost.json` is what the owner last chose. A container that starts with `stopped` serves the page and does not start the game server. `docker stop` does not change it. "When everyone has left" sets `stopped` at once and stops the server after two fresh reports in a row with `GameState` 0 and nobody in. With computer players (`CoopVsAI` or `AutoFillAI` set) that is refused, because Eugen's server counts them like people.
- **Save and restart** looks everything up and writes the files while the old server runs. Only then the old server goes down. A refusal leaves it running, and the settings stay saved.
- **Stopping.** `SIGTERM`, and `SIGKILL` after 2.5 seconds, to everything in the server's session. `docker stop` ends with exit code 143.
- **A server that ends by itself** is named in the log and starts again after 5, 20, and 60 seconds. After three ends within 10 minutes it stays `failed` until Start. After an hour of running the pauses are short again.
- **A refused start** is `failed` with its sentence, and the page stays. Only what the page cannot repair ends the container with exit code 1: a bad form field, and a settings folder that is in use or cannot be written.
- **Without a page** (`WEB_UI=false`, or a WebUI Port that is none) nobody could press Start, so `wanted` is ignored, a refused start ends the container with exit code 1, and a dead server ends it with its own code, 128 plus the number after a signal.

While the server runs, the wrapper reads its status file every 5 seconds and prints a lobby or match line when that changes, and again every 5 minutes. Only changes go into `.warhost-status.log`, so that an idle server lets the disk sleep. A snapshot that changes between two reads, or is larger than 64 KB, is skipped. The server's output goes through a pipe, byte for byte, into the container log. The wrapper reads along for the lines about Eugen's matchmaking, the open lobby, and `Fatal error` (`warhost/output.py`).

`WARHOST_STATUS_POLL`, `WARHOST_STATUS_HEARTBEAT`, `WARHOST_MOD_CHECK`, `WARHOST_EMPTY_FOR`, `WARHOST_STEAM_PATIENCE` (all seconds), `WARHOST_RUN_DIR`, `WARHOST_PORT_TABLE`, and `WARHOST_WEB_IP` are test seams, not form fields.

## Paths and several servers

| Location | Path |
| --- | --- |
| Container settings | `/server/settings` |
| Default Unraid host path | `/mnt/user/appdata/warno/10400/settings` |
| Wrapper entrypoint | `/server/entrypoint-unraid.sh` |
| Upstream entrypoint | `/server/entrypoint2.sh` |

A second server is another container from the same template with its own name, a Game Port one higher than the previous one, a WebUI Port one higher than the previous one, its own server name set in the WebUI, and its own settings folder, for example `/mnt/user/appdata/warno/10401/settings`. The Docker button for that container opens its page after Advanced View WebUI uses that WebUI Port. The wrapper takes an exclusive `flock` on `warhost.lock` in that folder and holds it until the container ends. The game server inherits it. One login and key pair starts at most five servers ([Obtaining access key](https://hub.docker.com/r/eugensystems/warno)). The image is one shared copy, and there is no game-library volume.

## Networking

Eugen recommends host networking. The template uses it with no port mapping. `EXPOSEDIP` and `EXPOSEDPORT` are read on each start. `10400` is this repository's default; Eugen's start example uses a placeholder. Applying a new `EXPOSEDPORT` changes the listen port, and the router forward must use the same number. One server uses one port, forwarded as TCP and UDP ([Starting docker container](https://hub.docker.com/r/eugensystems/warno)). Players join by server name. Eugen's page does not say the port is fixed after the first start.

Before it writes anything, the wrapper reads `tcp`, `tcp6`, `udp`, and `udp6` under `WARHOST_PORT_TABLE` (default `/proc/net`, which host networking shares with the host). It stops if the Game Port is a local TCP socket in state `0A` (LISTEN) or a local UDP socket in any state. TIME_WAIT and other TCP states do not count, so a port left behind after a stop does not force a new folder. The header line is skipped and only the local-address column is compared. `WARHOST_PORT_TABLE` is a test seam. Two containers started in the same moment can both pass this check.

RCON is unset. Eugen documents `-rcon_password` and `-rcon_port` as container arguments. The template leaves `PostArgs` empty, and the wrapper forwards any arguments it receives to the upstream entrypoint.

## Server status

Eugen's [Server status file](https://hub.docker.com/r/eugensystems/warno) section, fetched 2026-11-06 (`last_updated` 2026-11-04), says `-statusfile` makes the dedicated server rewrite a `key=value` file. The documented keys are `Timestamp` (Unix time of the last write), `GameState` (`0` while no match is in progress), and `NbPlayersAndIA` (players and computer players). `GameState` and `NbPlayersAndIA` stay empty until startup finishes. A `Timestamp` older than about 30 seconds means the server is no longer updating the file. No other `GameState` value is documented.

The wrapper passes `-statusfile=/run/warhost/status`, a file inside the container, so that a rewrite every 10 seconds does not keep the owner's disks awake. The file of the run before is removed first, so it is not reported as the current lobby. In a container where `/run` cannot be written it is `.warhost-status` in the settings folder, as before 1.30: there a symlink or a file is removed before start, and a directory skips the flag with a line in the log. A container argument that is already `-statusfile` or `-statusfile=PATH` is left as given, and the wrapper reads that path instead. A relative caller path is read under the settings directory.

The printed lines use `NbMaxPlayer`, `NbMinPlayer`, and `WarmupCountdown` from `variables.ini`. One person is `1 player, including AI`; any other count is `N players, including AI`. `GameState` `0` prints `status: lobby, 1 player, including AI, minimum M, maximum X` until the count reaches the minimum, then `status: lobby, N players, including AI, minimum M reached, maximum X, warmup setting Ws`. The warmup figure is the saved setting, not seconds remaining. Any other `GameState` prints `status: GameState G, N players, including AI, maximum X`, because no other value is documented. Until the two counts are present, the line is `status: dedicated server has not reported yet`. A stale timestamp prints `warning: dedicated server status is stale. It has not updated for more than 30 seconds.` once, and the next fresh timestamp prints a status line again. The line is repeated every 5 minutes in the container log while it stays the same. The wrapper accepts only those three keys, and only an empty value or digits. Other lines in the snapshot are ignored.

`.warhost-status.log` in the same folder receives each line that says something new. The snapshot itself stays the small file the server rewrites. At 1 MB the history is moved to `.warhost-status.log.1`, and the next line starts a new file. A symlink at the history path is not opened; the line still goes to the container log.

## Workshop Version at start

A `ModList` entry without `/` is a bare id. After the port and lock checks, and only when `variables.ini` already exists, the wrapper resolves each followed id in list order and rewrites the line as `id/Version`. An id is followed when it is bare, or when its number is the one in `warhost-workshop-versions.txt` without the mark `pin`. Any other number is a pin: it is left as typed, and Steam is asked only so the log can warn when the pin is behind. One question asks for the update times of all mods. Once Steam does not answer, or one download cannot reach Steam, the rest of that start uses the last known numbers. All waiting that brings no answer is limited to 80 seconds for one start, known and new mods together. A download of a mod without a known number may take 300 seconds as long as it prints something or its folder grows. After 5 seconds of waiting for a mod that was never looked up, the log says so: `Waiting for Steam to answer about Workshop item N.` A save from the page keeps the numbers that are there and adds new mods as bare ids. `WRITE_CONFIG=false` resolves nothing, and there a new mod gets the newest number WARHOST knows. A missing `variables.ini` is seeded with no mods and does not contact Steam.

`warhost-workshop-versions.txt` holds one line per id from the last start: `id time_updated Version`, with ` pin` at the end for a typed number. It is staged and renamed like the other files and is not followed when it is a symlink. A directory at that name is left in place with a warning, and the start continues without saving. The wrapper asks Steam's `GetPublishedFileDetails` (`POST https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/` with `itemcount=2&publishedfileids%5B0%5D=<id>&publishedfileids%5B1%5D=<id>`, no key) for `time_updated`. That response has no `Version`. When `time_updated` equals the saved time, the saved `Version` is written and nothing is downloaded. When Steam gives no time and a line exists, the saved `Version` is written with a warning.

Otherwise the wrapper runs `DepotDownloader -app 1611600 -pubfile <id> -filelist <list> -dir <dir>/item` with no Steam account. The list holds only `Config.ini`. `<dir>` is a new mode-`700` `.warhost-stage.*` directory in the settings folder and is also `HOME`, `TMPDIR`, and the working directory. DepotDownloader gets an environment of its own with only `PATH`, `HOME`, `TMPDIR`, and two .NET settings, so it never receives the Eugen login or key. The wrapper reads the first `Version = <digits>` line, requires `Config.ini` on disk rather than trusting the exit status, and removes `<dir>` before the next id, also after a failure or a stop. `WARHOST_STEAM_PATIENCE` is a test seam for the 80 seconds. When the fetch fails and a line exists, the saved `Version` is written with a warning and the saved time is kept, so the next start tries again. With no line and no number in the image's lists, the start is refused after printing the last 5 lines of DepotDownloader's output and the reason. The `ModList` number is the mod's `Config.ini` `Version`, not `ModGenVersion`.

## Mod updates while the server runs

About every 30 minutes, plus or minus 5 at random, one question asks Steam for the update times of the mods the server runs with. Only a mod whose time has moved, or whose `ModGenVersion` is not known yet, has its `Config.ini` read. What is found goes into `warhost.json` and not into `warhost-workshop-versions.txt`, because there a number that is not in `variables.ini` would turn the old one into a pin.

A followed mod whose Version is not the one the server runs is pending. The server restarts for it once it has been empty for 2 minutes, by the same steps as Save and restart. Never for the same Version of the same mod twice within 24 hours, at most 6 times in 24 hours, and never on a server with computer players. Somebody who comes in while Steam is asked calls it off. The log names the mod and both numbers. A stopped server is not looked after; its next start reads everything. A pin, a number typed in `variables.ini` or chosen on the page, is never pending. A hand edit of `variables.ini` wins over `warhost.json`.

## Eugen settings reference

Eugen's Docker Hub page documents `login.ini`, `variables.ini`, `params_for_ai.json`, and `maps.ini` (map rotation only). It names the `variables.ini` keys but never defines a `Map` key; the base-game table column is "Map Base Id". The wrapper follows the enumerated `GameType` table (`0`). `NbMaxPlayer` is at most 20, which the wrapper enforces. `MaxTeamSize` is one cap for each team and is not tied to the size token in the scenario ID. `CoopVsAI` is `0` off, `1` humans on the first team, `2` humans on the second; `AutoFillAI` cannot be combined with it and is not written. `params_for_ai.json` holds deck name, deck code, and `iaLevel` 1 through 6 for sides `0` and `1`. `ModList` tells joining clients to download and enable a missing mod; the server does not download it.

## External dependencies

- Eugen image and settings reference: <https://hub.docker.com/r/eugensystems/warno>
- Dedicated login and key: email `eugsupport@eugensystems.com` with the EugNet account email; Eugen replies with a login and apikey pair. An existing dedicated key from another Eugen game can be reused. The docs tell users to enter the login from Eugen's reply rather than assuming it equals the email.
- DepotDownloader, GPL-2.0: <https://github.com/SteamRE/DepotDownloader>
- Game: Steam app `1611600`, <https://store.steampowered.com/app/1611600/WARNO/>
- Workshop items named in `README.md`: map packs [3811913066](https://steamcommunity.com/sharedfiles/filedetails/?id=3811913066) (Red Dragon), [3363584349](https://steamcommunity.com/sharedfiles/filedetails/?id=3363584349), [3474588989](https://steamcommunity.com/sharedfiles/filedetails/?id=3474588989), [3705706772](https://steamcommunity.com/sharedfiles/filedetails/?id=3705706772), [3415339374](https://steamcommunity.com/sharedfiles/filedetails/?id=3415339374), [3762638679](https://steamcommunity.com/sharedfiles/filedetails/?id=3762638679); conversions [Galactic Divide](https://steamcommunity.com/sharedfiles/filedetails/?id=3595948209) and [A World in Flames](https://steamcommunity.com/sharedfiles/filedetails/?id=3388575848). The Workshop pages publish neither scenario IDs nor `Version`. Both come from `Config.ini` and the file names in `Scenarios/` under `steamapps/workshop/content/1611600/<id>` on a subscribed PC; `scripts/list_workshop_mods.py` reads them.
- Unraid webgui: [CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php), [DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php), [Helpers.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php)
- License: GitHub detects the MIT `LICENSE` ([licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)), and the GitHub API reports `license.spdx_id` `MIT`. The Docker Hub API for `eugensystems/warno` states no license.
- Community Apps: [submit](https://ca.unraid.net/submit), [help](https://ca.unraid.net/submit/help), [repository XML](https://ca.unraid.net/submit/help/repository-xml), [repository info XML](https://ca.unraid.net/submit/help/repository-info-xml), [XML field reference](https://ca.unraid.net/submit/help/xml-field-reference), [builders](https://ca.unraid.net/submit/help/builders), [starter repository](https://github.com/unraid/unraid-community-apps-starter), [template schema thread](https://forums.unraid.net/topic/38619-docker-template-xml-schema/)
- Map textures: Eugen's map guide names Overview as the lobby texture and Preview as the top-down texture ([complete map modding guide](https://steamcommunity.com/sharedfiles/filedetails/?id=3352892580)).
- Support: <https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/>

## Unverified

Each item has its observations in `docs/EVIDENCE.md` under Observations and open questions.

- The WebUI privilege drop and Save and restart have not run inside the published image on Unraid. That `entrypoint2.sh` stays in the foreground for a whole match was inferred from a container that stayed up while `warno-server` was online, not from the script.
- Whether `warno-server` keeps a loaded match after `variables.ini` is replaced.
- Whether an 8-player lobby opens on a 2v2 scenario, and whether `CoopVsAI` spawns more AI than humans.
- Whether `warno-server` downloads workshop items onto the server, and its RAM use.
- Whether the official server creates `admins.ini` and `banned_clients.ini`, the client error for a sixth server, and the README's statement that the server needs Eugen's master server with no offline LAN play.
- A bare Workshop id has not been resolved on a running WARHOST container, and no container has run the image with DepotDownloader.
- Whether `Upkeep` 5 and 7 and `IncomeRate` 0 through 5 match the WebUI dropdown labels.
- Whether the Overview paragraphs break correctly on an Unraid screen.
- Whether the operator's `params_for_ai.json` log line was the empty deck lists.
- What `GameState` means for any value other than `0`, and whether `NbPlayersAndIA` on a live server matches the humans in the lobby. The warmup line uses `WarmupCountdown` from `variables.ini`. A running server has not shown that the countdown had started.

## Sources

When each source was last read. Re-fetch before relying on a value that may have changed.

- Docker Hub page and registry `full_description` for `eugensystems/warno` (`last_updated` 2026-09-17): 2026-10-09, `variables.ini` keys re-read 2026-10-10. Status file section re-read 2026-11-06 (`last_updated` 2026-11-04). Host-network sentence re-read 2026-11-08 (`last_updated` 2026-11-04).
- `eugensystems/warno:latest` registry config, digest, and layers: 2026-10-09, re-read 2026-11-05. `entrypoint2.sh` re-read 2026-11-06 (digest unchanged, 145 bytes, forwards `"$@"`).
- Unraid webgui `master` `CreateDocker.php` and `DockerClient.php`: 2026-10-09; `getControlURL`, `prepareConfig`, and the host-mode port list re-read 2026-11-08. `Helpers.php` `xmlToCommand`: 2026-10-10, re-read 2026-11-08.
- DepotDownloader 3.4.0 release and source: 2026-10-10.
- Community Apps help pages, the GitHub license API, and the starter repository: 2026-10-09. The linked `Squidly271/community.applications` README URL returned HTTP 404 that day; the Unraid org copy of that plugin has no root README.
- Workshop `Config.ini` and `Scenarios/` in the local Steam library: 2026-10-09 and 2026-10-10. Workshop creator names: 2026-10-11.
- GitHub [packages REST reference](https://docs.github.com/en/rest/packages/packages) and the [container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) page on package visibility: 2026-10-13.
- GitHub [`GITHUB_TOKEN`](https://docs.github.com/en/actions/concepts/security/github_token), [Create a release](https://docs.github.com/en/rest/releases/releases#create-a-release), [fine-grained token permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), [Get the authenticated user](https://docs.github.com/en/rest/users/users#get-the-authenticated-user), and the [noreply email address](https://docs.github.com/en/account-and-profile/reference/email-addresses-reference): 2026-11-10.
