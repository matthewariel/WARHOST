# Architecture

WARHOST puts a settings wrapper and a web page around Eugen Systems' official WARNO dedicated-server image, `eugensystems/warno`. One container runs up to five servers. This is how version 1.30 behaves.

| Question | Where |
| --- | --- |
| Which file does what | [PROJECT-MAP.md](PROJECT-MAP.md) |
| The commands and fields between the page and PID 1 | [CONTROL.md](CONTROL.md) |
| Pushes, releases, image names, the daily run | [RELEASING.md](RELEASING.md) |
| Tests | [TESTING.md](TESTING.md) |
| Why it is like this, how it was measured, what is still open | [DECISIONS.md](DECISIONS.md), [EVIDENCE.md](EVIDENCE.md), [ROADMAP.md](ROADMAP.md) |

"The wrapper" and "PID 1" are the Python package `warhost/`. "The page" is `webui/`.

## One container, five servers

- `warhost/places.py` finds the servers in the Settings Folder and makes folders for new ones.
- `warhost/server.py` is one server with everything of its own: its folder and lock, its memory (`warhost.json`), its engine, and its desk, which answers the page.
- `warhost/supervisor.py` has what there is once: the signals, the page, the socket, and the list of servers. Every event goes through it to the server it is about, and an error in one server ends there.

**A slot** is one of the five places on the page and is known by its game port. The slots are the servers that were found, filled up with the free ports from `EXPOSEDPORT` on. The page's own port is skipped.

**Two layouts** of the Settings Folder:

| | Many | One |
| --- | --- | --- |
| The folder holds | a folder for each server, `10400/settings/` (WARHOST makes these) or `10400/`, and the file `warhost-servers.txt` | the files of one server, as in every container before 1.30 |
| Slots | five | one, on the form's Game Port |
| Eugen's server runs in | `/run/warhost/10400/` | `/server` |
| Status file | `/run/warhost/10400/status` | `/run/warhost/status` |
| Lines in the log | start with `[10400] `, except those about the container or the page | as they are |

`warhost-servers.txt` is what tells them apart when an old release has left files at the top of a folder for many. Without it, files at the top that still have the default server name do not count when the server on the form's Game Port is in a folder below. That is what 1.22 leaves when its owner changes the Settings Folder first and updates afterwards.

**Which folder is which server.** The `port` in its `warhost.json` counts first, then the name of the folder. `settings/` right below the Settings Folder is the first game port. A folder with another name and no port, a link, and a folder with several servers of its own are not used, and the page names them. When two folders have one port, the one that is named after it is the server, and the other one is taken for a copy and named on the page. When neither is, or both are (`10400/` and `10400/settings/`), both are left alone. Of more than five servers the ones used are the one on the first game port, then those with Auto start, then those in the form's range, then by number.

**The run folder.** Eugen's script goes into `settings` and starts `../warno-server`, and the server reads its files from where it stands. So `/run/warhost/10400/` has a link to the program, and its `settings/` has links to the files in the server's own folder. WARHOST's own files and the `.bak` copies are not linked. `banned_clients.ini` always is, because the server makes it ([EVIDENCE.md](EVIDENCE.md#five-servers-in-one-container-2026-12-27)). The links are made new at every start. Nothing is copied, so nothing has to be copied back.

**The container's arguments** go to every server. An own `-statusfile` counts for the first one only.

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

`EXPOSEDPORT` is the first of the five game ports. A server that exists keeps its port when that changes. All fields count for every server.

`WEB_PASSWORD` gives the page a password. It is a container variable like the others.

What `warhost/form.py` does with the values:

- It refuses a missing port, login, or key, a Game Port outside 1 to 32767 (Eugen's server ends on a higher one), and spaces, quotes, or backslashes in the login and key.
- An empty Public WAN IP is looked up, see [Public address](#public-address). The example text `YOUR_...` counts as empty. One with spaces is refused. Any other text that is no usable public address, such as a name, is a warning: Eugen's server does not use it and opens its lobby.
- A login or key that still is the example text is a warning.
- Lobby fields of old templates (`OLD_LOBBY_FIELDS`) are ignored, and the log says so.

How Unraid treats the template, read in its [webgui](https://github.com/unraid/webgui) source (dates under [Sources](#sources)):

- Each field description is printed under its input. `Display="advanced"` fields are behind Show more settings ([CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php)).
- In the Overview `[` and `]` become tags, `<br>` becomes a newline, tags are stripped, and the basic view turns newlines into line breaks (same file).
- The Docker button opens the address in Advanced View, WebUI. On host networking `[PORT:11400]` stays 11400 ([DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php), `getControlURL`), so a container with another WebUI Port needs that box changed by hand.
- On host networking a `Type="Port"` field becomes a variable instead of `-p`, and a blank field gets its `Default` back ([Helpers.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/Helpers.php), `xmlToCommand` and `xmlToVar`).
- Every container gets `HOST_OS=Unraid` and its own name in `HOST_CONTAINERNAME` (same file). Elsewhere the log leaves out Unraid's folders and buttons.

## Start-up

`entrypoint-unraid.sh` replaces itself by `python3 -I warhost/__main__.py`, which stays PID 1. `-I` keeps `PYTHON…` variables and files in the settings folder from changing what it loads. In this order it:

1. installs its signal handlers, so that `docker stop` works at every moment
2. checks the form
3. looks into the Settings Folder
4. opens the control socket, when `WEB_UI` is on, and leaves `warhost-servers.txt` in a folder for many servers
5. opens each server: takes an exclusive lock on `warhost.lock` in its folder and holds it until the container ends, removes leftover `.warhost-stage.*` folders, reads `warhost.json`, and writes down what is new in it
6. makes the example when there is no server at all
7. starts the page, then the servers with Auto start

A folder that cannot be used closes only its own slot. In a folder for many it is looked at every 30 seconds, so a server whose old container is stopped comes in by itself.

**Auto start** in `warhost.json` alone decides whether a server starts with the container. Start and Stop do not change it. When it is missing, the server of a folder for one gets it on, because it ran with its container before 1.30. One in a folder for many gets it off, because nobody can tell whether its container was running. Whatever is decided is written down at once. So an update in the old containers brings each server's Auto start along.

**The example** is the first lobby on a new install, with `example` in its `warhost.json`. It never starts by itself. The first save or start, or a change of `variables.ini` by hand, makes it an ordinary server.

A start of the game server checks the Game Port, looks up the mods, writes the settings, and runs `/server/entrypoint2.sh` in a session of its own with `-statusfile`. The container's own arguments go on to it. The page never gets the Eugen login, the key, or `WEB_PASSWORD`.

**A game port** is taken when `/proc/net` shows a listening TCP socket or any UDP socket on it. Closing TCP connections do not count.

### Files in a server's folder

| File | Written |
| --- | --- |
| `login.ini` | from the form, at every start, mode `600` |
| `variables.ini` | the first lobby when it is missing. After that only by a save on the page, by the Versions of followed mods, and by quotes around a server name that would stop Eugen's server |
| `params_for_ai.json` | two empty deck lists when it is missing, then only by a save |
| `*.bak` | the file before the last save |
| `warhost-workshop-versions.txt` | the mod numbers of the last start, see [Workshop mods](#workshop-mods) |
| `warhost.json` | what WARHOST has to remember: Auto start, the nickname, whether it is the example, the game port, pins, what is known of the mods, restarts of the last day, the public address it has looked up. `warhost/memory.py` lists the fields |
| `banned_clients.ini` | by Eugen's server |
| `.warhost-status.log`, `.1` | changes of the lobby line with their local time, up to 1 MB each |

The first lobby is `SEED` in `warhost/lobby.py`, the same as `samples/variables.ini.example`: Airport 3v3 Conquest, 6 players in teams of 3, no mods.

- Files are written in a private mode-`700` folder `.warhost-stage.*` and renamed into place. A link at the final name is replaced and never followed. A folder at the name of one of the three Eugen files stops the start.
- With the page on, `variables.ini` and `params_for_ai.json` get mode `644`, for the owner on a network share. The page does not read them.
- A start that changes nothing writes nothing, so it also works on a full disk.
- `WRITE_CONFIG=false` leaves the owner's three files as they are, sets `login.ini` to `600`, looks up no mods, and refuses a start when one of the three is missing. New servers cannot be set up on the page then, and there is no example.
- A `warhost.json` that cannot be read means that Auto start is off, and its text is kept as `warhost.json.broken`.

### Public address

Eugen's server gets the address players connect to as `-ip`, and has no way to change it while it runs. With an empty Public WAN IP `warhost/public_ip.py` looks it up with `wget`: `checkip.amazonaws.com`, and `ipv4.icanhazip.com` when that does not answer or says a new one.

- Before a start one answer is enough. Servers that start together ask once. Without an answer the server gets the address of its last start, `address` in `warhost.json`. When there is none either, the start is refused, and with the page on it is tried again every 30 seconds.
- While a server runs it is looked up every 10 minutes. A new address counts when the second service does not see the old one. That spares needless restarts with two internet connections, but not all of them when the router spreads connections at random, so such an owner fills in the field. After a change a server restarts like for a newer mod: nobody in for 2 minutes, at most six restarts in 24 hours, and never by itself with computer players.
- An answer that is not one public IPv4 address, such as the sign-in page of a hotel, is none.
- WARHOST's log never names an address it looked up, because people post their logs. Only the warning about a field with something wrong in it repeats what it says.

### Hints in the log

None of these stops a start (`warhost/advice.py`): a map that is not from the base game (`warhost/base_maps.py`) without any mod, tags without a mod, the Red Dragon pack on a map of another kind, and a Red Dragon pin that is known to be old. A pin that is behind Steam is named as well.

## Starting and stopping

`warhost/engine.py` is a state machine: `stopped`, `starting`, `running`, `stopping`, `failed`.

- **Stop and Start** are for now. What happens at the next start of the container is up to Auto start.
- **`docker stop`** and every restart or update of the container stop all servers at the same time.
- **When everyone has left** stops the server after two fresh reports in a row with no match and nobody in. Only reports from after the press count. A restart can wait for the same moment. Both are refused with computer players, whom Eugen's server counts like people.
- **Save and restart** looks up and writes everything while the old server runs, and only then stops it. A refusal leaves the match running and the settings saved.
- **Stopping** is `SIGTERM`, then `SIGKILL` after 2.5 seconds, to everything in the server's session. After `docker stop` the exit code is 143.
- **A server that ends by itself** is named in the log and starts again after 5, 20, and 60 seconds. After three ends within 10 minutes it stays `failed` until Start. After an hour of running the pauses are short again.
- **A refused start** is `failed` with a sentence on the page. A taken game port and a full disk are looked at every 30 seconds, and the server starts once that is over.
- **The container ends by itself** with exit code 1 for a bad form field, and without a page also when no server's folder can be used.
- **Without a page** nobody could press Start. So the server on the first game port, or the one with the lowest port when there is none on it, always starts, and the others when they have Auto start. The example does not. A server that ends or is refused stays off, and when none is left the container ends, with 1 or the server's own exit code.

## Server status

Eugen documents a [status file](https://hub.docker.com/r/eugensystems/warno) with `Timestamp`, `GameState` (`0` while no game is in progress), and `NbPlayersAndIA` (players and computer players). No other `GameState` is documented, so WARHOST calls every other number a match.

WARHOST passes `-statusfile` with a file under `/run/warhost`, inside the container, so that the owner's disks can sleep. Where that folder cannot be written, a container with a folder for one uses `.warhost-status` in it, and one with a folder for many does not start. An owner's own `-statusfile` argument is kept, and that file is watched.

The wrapper reads it every 5 seconds and prints a line when it changes, and again every 5 minutes. Only changes go into `.warhost-status.log`. A file that has not moved for 30 seconds gives one warning. So does a matchmaking that has not answered for a minute, and the log says when it is back.

The server's output goes into the container log byte for byte, with the game port in front of each line when there are several. `warhost/output.py` reads along for matchmaking, the open lobby, and `Fatal error`.

## Workshop mods

A joining game compares the number in `ModList` with `Version` in the mod's `Config.ini`. WARHOST keeps that number right.

**Followed or pinned.** An id is followed when it stands alone, or when its number is the one WARHOST wrote down in `warhost-workshop-versions.txt` without the mark `pin`. Any other number was typed by the owner and stays. The page can pin a mod too. A line in that file is `id time_updated Version`, with ` pin` at the end for a pin.

**At every start** one question to Steam's `GetPublishedFileDetails` gives the update times of all mods, without a key. A mod whose time has not moved keeps its number. For the others, `DepotDownloader -app 1611600 -pubfile <id> -filelist <list>` fetches `Config.ini` alone, without a Steam account, into a stage folder that is removed again. It gets an environment of its own without the login and key.

**When Steam does not answer** the last known number is used, then the one in the image's lists. All waiting without an answer is limited to 75 seconds for one start, all mods together. A download for a mod without any known number may take 300 seconds as long as something arrives. A mod with no number at all refuses the start, and the page stays so that it can be turned off.

**While the server runs** Steam is asked about every 30 minutes, plus or minus 5, and also when somebody looks at the mods on the page. The server restarts for a newer Version of a followed mod once nobody has been in for 2 minutes. It never does so with computer players, twice for the same Version within 24 hours, or more than 6 times in 24 hours. What is found is kept in `warhost.json`, not in the other file, where a new number would turn the old one into a pin.

## The page as a process

PID 1 starts `webui/server.py`, which takes its port and then becomes `warhost-web` for good. If it cannot give up root, it does not run. When it ends, it is started again after 1, 2, 5, 10, 20, and then every 30 seconds. The game servers are not touched. A taken page port is tried again every 30 seconds.

A `WEB_PORT` that is no port, or the same as the Game Port, means no page, and the game servers still start. The log names the page's address in the home network.

With a password, PID 1 hands over a check value and a cookie key through a pipe (`warhost/sign_in.py`).

## WebUI backend

It only checks who asks and passes the request on, to PID 1's socket. It never opens the settings folder.

| Address | Answer |
| --- | --- |
| `GET /api/hello` | `{"warhost", "port", "password"}`, without a sign-in |
| `POST /api/sign-in` `{password}`, `POST /api/sign-out` | `{"ok": true}` and the cookie |
| `GET /api/servers` | PID 1's answer to `servers`, see [CONTROL.md](CONTROL.md#the-state), and `others`: `[{"page_port": 11401, "older": false}]` |
| `GET /api/s/<game port>/state`, `POST /api/s/<game port>/<command>` | PID 1's own answer. The commands are `save`, `start`, `stop`, `keep_running`, `restart`, `mod`, `check_mods`, `create`, and `about` |

While PID 1 does not answer, `/api/servers` is the last answer with `no_answer` as the state of every server. `empty` and `closed` stay. Without a last answer it is a 503, never an empty list.

**A refusal** is `{"ok": false, "error", "error_code"}`:

| Status | `error_code` |
| --- | --- |
| 401 | `sign_in`, `wrong_password` |
| 403 | `needs_password`, `not_from_page` |
| 404 | `not_found`, `unknown_server` |
| 405 | `wrong_method` |
| 409 | `changed_elsewhere` |
| 400, 408, 413, 415 | `unreadable` |
| 422 | whatever else PID 1 refused, with its sentence |
| 500, 502 | `page_error`, `nonsense` |
| 503 | `no_engine` |
| 504 | `silent`. Nobody knows whether the change happened, so read the state before repeating it |

**Who may ask:**

- Without a password the page answers only to IP addresses and to names of a home network (`OWN_ENDINGS` in `webui/auth.py`). Any other name gets one sentence.
- A change needs the header `X-WARHOST-Request: 1` and an `Origin` that matches `Host`. A proxy in front of the page must therefore pass `Host` on unchanged.
- Wrong passwords make the next answer slower, up to 5 seconds, and lock nobody out. The cookie lasts 30 days.
- One sign-in is for all servers of the container. Two containers with the same `WEB_PASSWORD` and Eugen key accept each other's. A browser sends the cookie to every port of a host name, so two containers with different passwords under one name sign each other out.

**Other containers.** Every 60 seconds the page asks `/api/hello` on `127.0.0.1`, ports 11400 to 11409, without a cookie. What answers is in `others`, and the page says how to bring them into this container. `older` is a WARHOST up to 1.22. Nothing is passed on to them.

## WebUI

HTML, CSS, and JavaScript modules, without a framework, a build step, or anything from the internet. The content policy forbids scripts and styles in the markup.

- **News.** While the tab is visible it asks every 2 seconds for the tiles and for the open server, and nothing while it is hidden.
- **No contact.** After 6 seconds without any answer, or 4 from one server, the page says so, shows no numbers, and offers nothing that cannot work. When PID 1 is silent, that is one notice for all servers. None of them leaves the page, and neither do its unsaved changes.
- **Slots.** An empty slot offers Set up, and opening it changes nothing. On a phone all empty slots share one row. A slot whose port is taken and a server that WARHOST leaves alone say why and offer nothing. Counts such as "2 of 3 running" are about servers that are set up, and there is none for a single one.
- **A first visit** opens the first server that runs, else the first one that is set up.
- **The server name** can be changed in the strip (`js/naming.js`): by the pencil, or by a double click there or on the name in a tile. What is typed is an unsaved change like any other. The check mark saves the name alone, on top of the saved settings, and everything else that is not saved stays a change. The cross brings back the name from before. While a server runs under its old name, the strip shows the one that waits. With a nickname the strip has both on a wide screen.
- **The example.** Its first Start leads to the name field. A second one starts it as it is.
- **Mods.** Before Steam was asked, a mod is shown with the version and the game build of `scenarios.json`. When somebody opens the Mods tab or picks a map of another pack, the page sends `check_mods`.
- **Nothing moves under the finger.** The same place takes no second press for 0.6 seconds after Start or Stop. A press that leaves a field draws the page again before the button is let go, so the large buttons and those of the save bar are only replaced when they change themselves. When notices come or go above the maps, the page corrects its scroll position for somebody who is down among them (`holdStill` in `js/main.js`).
- **Nickname and Auto start** are saved at once through `about`, outside the unsaved changes. The page shows what the owner wants until the answer is there, and the last of several quick changes counts. After a lost answer it reads the state again, and says so when the change did not arrive. A nickname is only for the page. What people need to find the server always has the server name.
- **Notices about the container** (`js/container.js`), such as how to get five servers, can be closed for good in this browser. They come back when they have something else to say.
- **Unsaved changes** live in the tab (`sessionStorage`) and survive a reload and a sign-in.
- **Somebody else saved.** The page lists both sides and offers "Take theirs" or "Keep mine". Nothing is overwritten before that.
- **Computer players.** With `counts_ai` nobody knows who is in, so the page shows no "2 of 4" and says why.
- **Values from hand edits** that the page does not offer are shown as one more choice, and a save keeps them.
- **Maps.** `maps/index.json` has the size of each sheet and the zones and start areas of each map. One file per battlefield has the ground. They are WARHOST's own drawings. A map without a sheet is a sketch made from its name, and says so.
- **Looks.** Five, each light and dark, in `themes.css`. A first visit gets Signal in dark, whatever the device prefers.

## Networking and several servers

Eugen recommends the host network and one port, forwarded as TCP and UDP ([Starting docker container](https://hub.docker.com/r/eugensystems/warno)). `10400` is this repository's default, not Eugen's. Players join by server name. RCON is not on the form.

All servers of a container share its network, each on its own port. One login and key run at most five servers ([Obtaining access key](https://hub.docker.com/r/eugensystems/warno)), so a second container is only for a second login. Its Settings Folder has to be outside the first one, because every server of a container gets the login of its form.

## Test seams

These variables are for tests and are not form fields: `UPSTREAM_ENTRYPOINT`, `WARHOST_STATUS_POLL`, `WARHOST_STATUS_HEARTBEAT`, `WARHOST_MOD_CHECK`, `WARHOST_ADDRESS_CHECK`, `WARHOST_EMPTY_FOR`, `WARHOST_STEAM_PATIENCE` (seconds), `WARHOST_RUN_DIR`, `WARHOST_PORT_TABLE`, `WARHOST_PAGE_PORTS`.

`WARHOST_WEB_IP` is not on the form either. It is the address of the page that the log names. The tests set it, and `docker-compose.windows.yml` sets it to `127.0.0.1`, because in Docker Desktop WARHOST only sees an address inside Docker.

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
