# Architecture

WARHOST puts a settings wrapper and a web page around Eugen Systems' official WARNO dedicated-server image, `eugensystems/warno`. This is how version 1.30 behaves.

| Question | Where |
| --- | --- |
| Which file does what | [PROJECT-MAP.md](PROJECT-MAP.md) |
| The commands and fields between the page and PID 1 | [CONTROL.md](CONTROL.md) |
| Pushes, releases, image names, the daily run | [RELEASING.md](RELEASING.md) |
| Tests | [TESTING.md](TESTING.md) |
| Why it is like this, how it was measured, what is still open | [DECISIONS.md](DECISIONS.md), [EVIDENCE.md](EVIDENCE.md), [ROADMAP.md](ROADMAP.md) |

"The wrapper" and "PID 1" are the Python package `warhost/`. "The page" is `webui/`.

## Images and releases

[RELEASING.md](RELEASING.md) has the way from a push to an image. The template on `main` names `ghcr.io/matthewariel/warhost:latest`, the one on `dev` names `:dev`. A push to `main` gets a version number only when `scripts/release_scope.py` prints `release`, which means that something changed that a host runs or sees in Unraid.

The `Dockerfile` builds on `eugensystems/warno:latest` and adds:

- Debian's newest packages for everything that is in Eugen's image, which is as old as his last patch
- Debian's `python3`, and by name `wget`, `ca-certificates`, and `tzdata`, which Eugen's image has today
- [DepotDownloader 3.4.0](https://github.com/SteamRE/DepotDownloader/releases/tag/DepotDownloader_3.4.0) (GPL-2.0), checked by SHA-256, in `/opt/depotdownloader`
- `entrypoint-unraid.sh`, `warhost/`, and `webui/`, writable by root only
- the user `warhost-web` for the page
- Eugen's sample decks as `warhost/sample_decks.json`. His example settings are removed, because Docker would copy them into a new named volume and WARHOST would take them for the owner's
- `/run/warhost`, open to everybody for a container that runs with `--user`. PID 1 closes it when it is root

The labels `org.opencontainers.image.revision`, `.version`, `.created`, and `warno.upstream.digest` say what an image is made of. The license label stays unset, because the MIT `LICENSE` covers the repository files only.

## Template and form

`templates/warhost.xml` uses host networking and has no port mapping. The fields and their descriptions are in the README under Form fields. Two defaults differ from what the wrapper does without the variable:

| Variable | Form | Unset, as in an old saved container |
| --- | --- | --- |
| `WEB_UI` | `true` | off |
| `WEB_PORT` | `11400` | Game Port plus 1000 |

`WEB_PASSWORD` gives the page a password. It is a container variable like the others.

What `warhost/form.py` does with the values:

- It refuses a missing address, port, login, or key, a Game Port outside 1 to 32767 (Eugen's server ends on a higher one), and spaces, quotes, or backslashes in the login and key.
- It refuses a Public WAN IP that is empty, has spaces, or is still the example text `YOUR_...`. Any other text that is no usable public address, such as a name, is a warning: Eugen's server does not use it and opens its lobby.
- A login or key that still is the example text is a warning.
- Lobby fields of old templates (`OLD_LOBBY_FIELDS`) are ignored, and the log says so.

How Unraid treats the template, read in its [webgui](https://github.com/unraid/webgui) source (dates under [Sources](#sources)):

- Each field description is printed under its input. `Display="advanced"` fields are behind Show more settings ([CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php)).
- In the Overview `[` and `]` become tags, `<br>` becomes a newline, tags are stripped, and the basic view turns newlines into line breaks (same file).
- The Docker button opens the address in Advanced View, WebUI. On host networking `[PORT:11400]` stays 11400 ([DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php), `getControlURL`), so a second server needs that box changed by hand.
- On host networking a `Type="Port"` field becomes a variable instead of `-p`, and a blank field gets its `Default` back ([Helpers.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php), `xmlToCommand` and `xmlToVar`).
- Every container gets `HOST_OS=Unraid` and its own name in `HOST_CONTAINERNAME` (same file). Elsewhere the log leaves out Unraid's folders and buttons.

## Start-up

`entrypoint-unraid.sh` replaces itself by `python3 -I warhost/__main__.py`, which stays PID 1. `-I` keeps `PYTHON…` variables and files in the settings folder from changing what it loads. In this order it:

1. installs its signal handlers, so that `docker stop` works at every moment
2. checks the form
3. takes an exclusive lock on `warhost.lock` in the settings folder and holds it until the container ends. A second container on the same folder stops here
4. removes leftover `.warhost-stage.*` folders and reads `warhost.json`
5. opens the control socket and starts the page, when `WEB_UI` is on. A refused start leaves it up
6. starts the game server, unless the owner has stopped it

A start of the game server checks the Game Port, looks up the mods, writes the settings, and runs `/server/entrypoint2.sh` in a session of its own with `-statusfile`. The container's own arguments go on to it. The page never gets the Eugen login, the key, or `WEB_PASSWORD`.

**The Game Port** is taken when `/proc/net` shows a listening TCP socket or any UDP socket on it. Closing TCP connections do not count.

### Files in the settings folder

| File | Written |
| --- | --- |
| `login.ini` | from the form, at every start, mode `600` |
| `variables.ini` | the first lobby when it is missing. After that only by a save on the page, by the Versions of followed mods, and by quotes around a server name that would stop Eugen's server |
| `params_for_ai.json` | two empty deck lists when it is missing, then only by a save |
| `*.bak` | the file before the last save |
| `warhost-workshop-versions.txt` | the mod numbers of the last start, see [Workshop mods](#workshop-mods) |
| `warhost.json` | what WARHOST has to remember: stopped or running, pins, what is known of the mods, restarts of the last day, the other servers. `warhost/memory.py` lists the fields |
| `.warhost-status.log`, `.1` | changes of the lobby line with their local time, up to 1 MB each |

The first lobby is `SEED` in `warhost/lobby.py`, the same as `samples/variables.ini.example`: Hesse 2v2 Conquest, no mods.

- Files are written in a private mode-`700` folder `.warhost-stage.*` and renamed into place. A link at the final name is replaced and never followed. A folder at the name of one of the three Eugen files stops the start.
- With the page on, `variables.ini` and `params_for_ai.json` get mode `644`, for the owner on a network share. The page does not read them.
- A start that changes nothing writes nothing, so it also works on a full disk.
- `WRITE_CONFIG=false` leaves the owner's three files as they are, sets `login.ini` to `600`, looks up no mods, and refuses a start when one of the three is missing.
- A `warhost.json` that cannot be read means "stopped", and its text is kept as `warhost.json.broken`. A missing one means "running". When run files of v1.22 are in the folder, that release has run the server since, so the server starts.

### Hints in the log

None of these stops a start (`warhost/advice.py`): a map that is not from the base game (`warhost/base_maps.py`) without any mod, tags without a mod, the Red Dragon pack on a map of another kind, and a Red Dragon pin that is known to be old. A pin that is behind Steam is named as well.

## Starting and stopping

`warhost/engine.py` is a state machine: `stopped`, `starting`, `running`, `stopping`, `failed`.

- **Stop and Start.** What the owner last chose is kept in `warhost.json` and survives restarts and updates. `docker stop` does not change it.
- **When everyone has left** stops the server after two fresh reports in a row with no match and nobody in. Only reports from after the press count. A restart can wait for the same moment. Both are refused with computer players, whom Eugen's server counts like people.
- **Save and restart** looks up and writes everything while the old server runs, and only then stops it. A refusal leaves the match running and the settings saved.
- **Stopping** is `SIGTERM`, then `SIGKILL` after 2.5 seconds, to everything in the server's session. After `docker stop` the exit code is 143.
- **A server that ends by itself** is named in the log and starts again after 5, 20, and 60 seconds. After three ends within 10 minutes it stays `failed` until Start. After an hour of running the pauses are short again.
- **A refused start** is `failed` with a sentence on the page. A taken game port and a full disk are looked at every 30 seconds, and the server starts once that is over.
- **The container ends by itself** with exit code 1 for a bad form field or a settings folder that is in use or cannot be written.
- **Without a page** nobody could press Start. So the owner's last choice is ignored, a refused start ends the container with 1, and a dead server ends it with its own exit code.

## Server status

Eugen documents a [status file](https://hub.docker.com/r/eugensystems/warno) with `Timestamp`, `GameState` (`0` while no game is in progress), and `NbPlayersAndIA` (players and computer players). No other `GameState` is documented, so WARHOST calls every other number a match.

WARHOST passes `-statusfile=/run/warhost/status`, inside the container, so that the owner's disks can sleep. Where that folder cannot be written the file is `.warhost-status` in the settings folder. An owner's own `-statusfile` argument is kept, and that file is watched.

The wrapper reads it every 5 seconds and prints a line when it changes, and again every 5 minutes. Only changes go into `.warhost-status.log`. A file that has not moved for 30 seconds gives one warning. So does a matchmaking that has not answered for a minute, and the log says when it is back.

The server's output goes into the container log byte for byte. `warhost/output.py` reads along for matchmaking, the open lobby, and `Fatal error`.

## Workshop mods

A joining game compares the number in `ModList` with `Version` in the mod's `Config.ini`. WARHOST keeps that number right.

**Followed or pinned.** An id is followed when it stands alone, or when its number is the one WARHOST wrote down in `warhost-workshop-versions.txt` without the mark `pin`. Any other number was typed by the owner and stays. The page can pin a mod too. A line in that file is `id time_updated Version`, with ` pin` at the end for a pin.

**At every start** one question to Steam's `GetPublishedFileDetails` gives the update times of all mods, without a key. A mod whose time has not moved keeps its number. For the others, `DepotDownloader -app 1611600 -pubfile <id> -filelist <list>` fetches `Config.ini` alone, without a Steam account, into a stage folder that is removed again. It gets an environment of its own without the login and key.

**When Steam does not answer** the last known number is used, then the one in the image's lists. All waiting without an answer is limited to 75 seconds for one start, all mods together. A download for a mod without any known number may take 300 seconds as long as something arrives. A mod with no number at all refuses the start, and the page stays so that it can be turned off.

**While the server runs** Steam is asked about every 30 minutes, plus or minus 5, and also when somebody looks at the mods on the page. The server restarts for a newer Version of a followed mod once nobody has been in for 2 minutes. It never does so with computer players, twice for the same Version within 24 hours, or more than 6 times in 24 hours. What is found is kept in `warhost.json`, not in the other file, where a new number would turn the old one into a pin.

## The page as a process

PID 1 starts `webui/server.py`, which takes its port and then becomes `warhost-web` for good. If it cannot give up root, it does not run. When it ends, it is started again after 1, 2, 5, 10, 20, and then every 30 seconds. The game server is not touched. A taken page port is tried again every 30 seconds.

A `WEB_PORT` that is no port, or the same as the Game Port, means no page, and the game server still starts. The log names the page's address in the home network.

With a password, PID 1 hands over a check value and a cookie key through a pipe (`warhost/sign_in.py`).

## WebUI backend

It only checks who asks and passes the request on, to PID 1's socket or to the page of another server on this machine. It never opens the settings folder.

| Address | Answer |
| --- | --- |
| `GET /api/hello` | `{"warhost", "port", "password"}`, without a sign-in |
| `POST /api/sign-in` `{password}`, `POST /api/sign-out` | `{"ok": true}` and the cookie |
| `GET /api/servers` | `{"ok": true, "servers": [tile, ...]}`, at most five, by port |
| `GET /api/s/<page port>/state`, `POST /api/s/<page port>/<command>` | PID 1's own answer, from this server or from a neighbour |
| `POST /api/forget` `{port}` | `{"ok": true}` |

**A tile** has `port` (the page's), `self`, `game_port`, `container`, `lobby` (what runs, or what is saved when nothing runs), and from the state `state`, `since`, `step`, `restarting`, `problem`, `problem_code`, `starts_again_at`, `players`, `players_known`, `counts_ai`, `stops_when_empty`, and `restarts_when_empty`.

Besides PID 1's states a tile can be `away` (its container is off), `older` (a WARHOST before 1.30), `locked` (another password, or it has one and this server has none), `no_answer`, or `asking` (no answer yet since this page started). Such a tile has only its ports, `container`, and the last known `lobby`. A server that has answered before is shown as `away` or `no_answer` only after 10 seconds.

**A refusal** is `{"ok": false, "error", "error_code"}`:

| Status | `error_code` |
| --- | --- |
| 401 | `sign_in`, `wrong_password` |
| 403 | `needs_password`, `not_from_page`, `locked` |
| 404 | `not_found`, `unknown` |
| 405 | `wrong_method` |
| 409 | `changed_elsewhere`, `older` |
| 400, 408, 413, 415 | `unreadable` |
| 422 | whatever else PID 1 refused, with its sentence |
| 500, 502 | `page_error`, `nonsense` |
| 503 | `no_engine`, `away` |
| 504 | `silent`, `no_answer`. Nobody knows whether the change happened, so read the state before repeating it |

**Who may ask:**

- Without a password the page answers only to IP addresses and to names of a home network (`OWN_ENDINGS` in `webui/auth.py`). Any other name gets one sentence.
- A change needs the header `X-WARHOST-Request: 1` and an `Origin` that matches `Host`. A proxy in front of the page must therefore pass `Host` on unchanged.
- Wrong passwords make the next answer slower, up to 5 seconds, and lock nobody out. The cookie lasts 30 days.
- Servers with the same `WEB_PASSWORD` and Eugen key accept each other's sign-in. A browser sends the cookie to every port of a host name, so two servers with different passwords under one name sign each other out.

**Neighbours** are looked for on `127.0.0.1`, ports 11400 to 11409. PID 1 remembers them for the page in `warhost.json`.

## WebUI

HTML, CSS, and JavaScript modules, without a framework, a build step, or anything from the internet. The content policy forbids scripts and styles in the markup.

- **News.** While the tab is visible it asks every 2 seconds for the tiles and for the open server, and nothing while it is hidden.
- **No contact.** After 6 seconds without any answer, or 4 from one server, the page says so, shows no numbers, and offers nothing that cannot work.
- **Mods.** Before Steam was asked, a mod is shown with the version and the game build of `scenarios.json`. When somebody opens the Mods tab or picks a map of another pack, the page sends `check_mods`.
- **Nothing moves under the finger.** The same place takes no second press for 0.6 seconds after Start or Stop. When notices come or go above the maps, the page corrects its scroll position for somebody who is down among them (`holdStill` in `js/main.js`).
- **Unsaved changes** live in the tab (`sessionStorage`) and survive a reload and a sign-in.
- **Somebody else saved.** The page lists both sides and offers "Take theirs" or "Keep mine". Nothing is overwritten before that.
- **Computer players.** With `counts_ai` nobody knows who is in, so the page shows no "2 of 4" and says why.
- **Values from hand edits** that the page does not offer are shown as one more choice, and a save keeps them.
- **Maps.** `maps/index.json` has the size of each sheet and the zones and starting sides of each map. One file per battlefield has the ground. They are WARHOST's own drawings. A map without a sheet is a sketch made from its name, and says so.
- **Looks.** Five, each light and dark, in `themes.css`.

## Networking and several servers

Eugen recommends the host network and one port, forwarded as TCP and UDP ([Starting docker container](https://hub.docker.com/r/eugensystems/warno)). `10400` is this repository's default, not Eugen's. Players join by server name. RCON is not on the form.

One more server is one more container from the same template, with its own name, settings folder, Game Port, and WebUI Port. One login and key run at most five servers ([Obtaining access key](https://hub.docker.com/r/eugensystems/warno)).

## Test seams

These variables are for tests and are not form fields: `UPSTREAM_ENTRYPOINT`, `WARHOST_STATUS_POLL`, `WARHOST_STATUS_HEARTBEAT`, `WARHOST_MOD_CHECK`, `WARHOST_EMPTY_FOR`, `WARHOST_STEAM_PATIENCE` (seconds), `WARHOST_RUN_DIR`, `WARHOST_PORT_TABLE`, `WARHOST_PAGE_PORTS`, `WARHOST_WEB_IP`.

## Upstream facts

**Eugen's image.** Working directory `/server`, entrypoint `./entrypoint2.sh`, `/bin/sh` is `dash`, no `python3`, `curl`, `unzip`, or ICU library, no `ExposedPorts`. `entrypoint2.sh` enters the settings folder and runs `warno-server` with Eugen's listen, address, and matchmaking arguments and then the container's own. `python3 scripts/upstream_digest.py` prints today's digest. [EVIDENCE.md](EVIDENCE.md#eugens-image) has the reads.

**Settings.** Eugen's [Docker Hub page](https://hub.docker.com/r/eugensystems/warno) documents `login.ini`, `variables.ini`, `params_for_ai.json`, and `maps.ini` (map rotation). It does not define the `Map` key. `NbMaxPlayer` is at most 20. `MaxTeamSize` is one cap for both teams and is not tied to the size in a scenario ID. `ModList` makes joining clients download and enable a mod.

**Where the real server differs from that page**, as measured in [EVIDENCE.md](EVIDENCE.md#computer-players-on-the-real-server): `CoopVsAI` `1` puts the computer on the first side and `2` on the second, both sides need a deck, and the whole lobby fills with computer players. `warhost/lobby.py` follows the measurements.

**Scenario IDs and `Version`** are not on the Workshop pages. `scripts/list_workshop_mods.py` reads them from a subscribed PC.

## Sources

| Source | Last read |
| --- | --- |
| [Docker Hub page of `eugensystems/warno`](https://hub.docker.com/r/eugensystems/warno), also as `full_description` in [its API](https://hub.docker.com/v2/repositories/eugensystems/warno/) | 2026-12-14 |
| Registry entry of `eugensystems/warno:latest` | 2026-12-14 |
| Unraid webgui `CreateDocker.php`, `DockerClient.php` | 2026-11-08 |
| Unraid webgui `Helpers.php` | 2026-12-24 |
| [DepotDownloader 3.4.0](https://github.com/SteamRE/DepotDownloader/releases/tag/DepotDownloader_3.4.0), release and source | 2026-10-10 |
| Community Apps [help](https://ca.unraid.net/submit/help), [starter repository](https://github.com/unraid/unraid-community-apps-starter), [template schema thread](https://forums.unraid.net/topic/38619-docker-template-xml-schema/) | 2026-10-09 |
| [Steam news for WARNO](https://store.steampowered.com/news/app/1611600) | 2026-12-23 |
