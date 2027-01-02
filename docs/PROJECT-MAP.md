# Project map

A one-page orientation for agents and contributors. Read this first, then `rg` for the term you need. Protected values and working rules are in `CLAUDE.md`.

## Start-up flow

```text
Unraid form (templates/warhost.xml)
  -> entrypoint-unraid.sh starts warhost/ in Python, PID 1
       checks the form, finds the servers in the Settings Folder (places.py)
       opens /run/warhost/control.sock and starts the page (webui/server.py) as warhost-web, when WEB_UI=true
       for each server (server.py): locks its folder, reads its warhost.json
       makes the example on a new install, which stays off
       starts every server with Auto start:
         checks its game port, looks up the mods in ModList (DepotDownloader, Config.ini only)
         writes login.ini; seeds variables.ini and params_for_ai.json when missing
         runs /server/entrypoint2.sh (Eugen) in its own session and its own /run/warhost/<port>/, with -statusfile
       passes each server's output on, reads its status file, prints a lobby line, or the GameState number
       asks Steam about every 30 minutes, and restarts an empty server for a newer mod
  <- the page: servers, state, create, about, save, start, stop, restart, mod. docs/CONTROL.md

a visitor -> webui/ -> PID 1 -> the server with that game port
```

## Files

| Path | Role |
| --- | --- |
| `templates/warhost.xml` | Unraid template: the form, host networking, `<Repository>` `:latest` on `main` and `:dev` on `dev` |
| `ca_profile.xml`, `icon.png` | Community Apps profile and icon |
| `docs/images/` | The banner of the README, and `page.png` for the README and the release notes |
| `Dockerfile` | `FROM eugensystems/warno:latest`, installs `python3`, pinned DepotDownloader, the start code, and `webui/` |
| `entrypoint-unraid.sh` | A few lines that start `warhost/`. The image and old containers name this file |
| `warhost/` | PID 1, called the wrapper in these docs. Python, standard library only. See the table below |
| `webui/server.py` and the modules beside it | The page's backend. See "The page's backend" below |
| `webui/index.html`, `webui/js/` and the files beside them | The page in the browser. See "The page in the browser" below |
| `webui/scenarios.json`, `webui/make_catalog.py` | Map and mod catalog, built from the README tables |
| `moved/Dockerfile`, `moved/moved.sh` | One-time image for the old name `ghcr.io/suchamoneypit/warhost:latest`: today's image plus a move notice at the top of the log. Pushed by hand |
| `docker-compose.yml` | WARHOST on a Linux Docker host without Unraid. Placeholders only |
| `docker-compose.windows.yml`, `windows/install.ps1` | WARHOST on a Windows PC in Docker Desktop, and the one script that installs, updates, and repairs it |
| `samples/` | Placeholder shapes of the three settings files |
| `scripts/check_repo.sh` | The one check to run. With `scripts/run_together.py` it runs the tests below that need neither Docker nor a browser |
| `tests/lobby_test.py`, `tests/engine_test.py` | The lobby files, and the state machine with its guards |
| `tests/public_ip_test.py` | Which service counts for the public address, and when it is asked again |
| `tests/places_test.py`, `tests/supervisor_test.py` | Which servers a Settings Folder holds, and several servers in one PID 1: a held folder, a full disk, an error in one of them |
| `tests/start_code_test.py`, `tests/entrypoint_test.sh` | PID 1 as a real process against fakes. They never start the real server |
| `tests/side_by_side.py` | Runs the tests of one file in several processes at once |
| `tests/differential.py`, `tests/start-script-v1.22.sh` | Compares `warhost/` with the shell script of v1.22 |
| `tests/page_backend_test.py`, `tests/fake_engine.py` | The page's backend against a stand-in for PID 1. The stand-in also starts example servers by hand |
| `tests/page_files_test.py` | The page's files without a browser: nothing the content policy blocks, nothing from the internet, lists that fit together |
| `tests/pipeline_test.py`, `tests/pipeline/` | Every case of the pipeline, with stand-ins for the registry and GitHub |
| `tests/outside_test.py`, `tests/outside/` | The weekly look, with stand-ins for Steam and Docker |
| `tests/control_client.py` | Asks PID 1 what the page asks, for the tests and by hand |
| `scripts/check_quick.sh` | The short check before a push to `dev`: `check_repo.sh`, the main groups of the page, and its pictures, beside each other |
| `scripts/check_page.sh`, `tests/ui/page_test.mjs` | The page in a real browser against made-up servers, with `browsers.mjs` (Chromium, Firefox, or WebKit), `machine.mjs` (those servers) and `measure.mjs` (contrast and size) |
| `tests/ui/controls.mjs`, `tests/ui/walker.mjs` | Every control in every state, and a clumsy visitor who clicks around at random. `promises.mjs` says what each control does, `press.mjs` finds and uses them |
| `tests/ui/prove.py` | Breaks a copy of the page on purpose, and the page tests have to notice |
| `tests/ui/pictures.mjs`, `tests/ui/approved/` | What the page looks like, against approved pictures. `views.mjs` has the views, `raster.mjs` compares |
| `scripts/lab.sh`, `tests/lab/` | The test lab. `run.py` picks and reports, `rig.py` has the containers, `checks/` the checks, `page.py` the page's addresses, `parts.py` the four shares, `prove.py` the planted bugs, `fakes/` Steam and the game server |
| `tests/install/` | Installs WARHOST as people do. `run.py` picks and reports, `checks.py` the checks, `unraid/` a pretend Unraid without anything about WARHOST in it, `compose.py` reads the README, `approved/` the Docker command, `forms/` the form of 1.22, `prove.py` the planted mistakes |
| `tests/ui/flows.mjs`, `page-object.mjs`, `hands.mjs` | The lab's browser flows, the page's elements, and the wheel, finger, and Tab key |
| `demo/old/`, `demo/new/`, `scripts/build_demo.py` | The page without a server, for GitHub Pages: the page of v1.22, and example servers that answer today's page. The script puts them and `webui/` into one folder. Not in the image |
| `tests/demo_test.py`, `tests/demo_page_test.mjs` | The demo without a browser, and in one |
| `scripts/print_template_fetch.sh` | Prints the Unraid terminal command that downloads the template (`--branch`, `--private`, `--clean`) |
| `tests/windows/install_test.ps1`, `scripts/check_compose.py` | The script for Windows against a made-up PC. The two compose files against each other, and their ports against the firewall rules |
| `tests/windows/vm/` | Installs and restarts WARHOST in a real Windows 11 in a VM. `run.py` has the parts and the report, `windows.py` and `desktop.ps1` drive Windows and Terminal, `ports.py` asks the ports, `run_test.py` tests all that against a made-up PC |
| `tests/clean_test.py` | The clean-up command that script prints, run with a stand-in for Docker: a folder in use stays |
| `scripts/list_workshop_mods.py` | Reads the local Steam Workshop folder and diffs it with the README |
| `scripts/pipeline/` | What `rebuild-image.yml` runs: `plan.py` decides, `build.sh` builds, `publish.py` moves the names (`registry.py`) and makes the release (`github.py`), `eugen_issue.py` keeps the one issue, `shell.py` runs programs |
| `scripts/outside/` | What `outside.yml` runs once a week: `released.py` names the image, `ask.py` asks Steam, npm and GitHub (`inside.py` is the part in the image), `trial.py` runs a long test, `judge.py` decides what matters and writes the words, `issues.py` and `tell.py` keep the issues, `refresh_lists.py` and `pull_request.py` bring the lists up to date, `known.json` has what does not matter |
| `scripts/upstream_digest.py`, `scripts/next_version.py`, `scripts/release_notes.py`, `scripts/release_scope.py` | Eugen digest, release number, release notes, whether a `main` push tags |
| `scripts/ask_claude.sh` | Cursor's bridge to `claude -p` |
| `.github/workflows/` | `rebuild-image.yml` (every push to `main` and `dev`, and daily: plan, build, tests, names), which calls `check-repo.yml`, `quick.yml` (the short tests, for `dev`), `lab.yml` (the full suite), `release.yml` (tag, release as `matthewariel`, `:latest`) and `pages.yml` (the demo). `check-repo.yml` runs on every pull request, `lab.yml` on work branches and on pull requests from forks. `outside.yml` looks at Steam, browsers and tools once a week. `.github/dependabot.yml` brings newer actions and test packages once a month. `windows.yml` tests the script for Windows when its files change |
| `CLAUDE.md`, `.claude/`, `.cursor/` | Agent instructions, subagents, skills, and Cursor-only rules and commands |

## The start code, `warhost/`

| Module | Its one job |
| --- | --- |
| `supervisor.py` | PID 1: the signals, the one page, the one socket, and all servers. Hands every event to one main thread |
| `places.py` | Which servers are in the Settings Folder, and folders for new ones |
| `server.py` | One server: its folder and lock, its memory, its engine, its desk |
| `engine.py` | The state machine: stopped, starting, running, stopping, failed. Start reading here |
| `updates.py` | When Steam is asked while the server runs, when it counts as empty, and how often it may restart for a mod |
| `memory.py` | `warhost.json` of one server: Auto start, nickname, game port, pins, what is known of the mods, the restarts of the last day |
| `control.py`, `desk.py` | The socket for the page, and what the page may ask of a server |
| `tile.py` | A server's state in short, for its tile |
| `lobby.py`, `ini.py`, `catalog.py` | The lobby in Eugen's two files, one line of `variables.ini`, the lists in `webui/scenarios.json` |
| `settings.py` | What a start makes of the settings folder: `prepare` reads and looks up, `publish` writes |
| `mods.py`, `steam.py` | Which number each mod gets, and the two questions to Steam behind it |
| `public_ip.py` | The public address of the internet connection, when the form has none |
| `game.py`, `output.py`, `status.py` | Eugen's server as a child, its log lines, its status file |
| `page.py`, `sign_in.py` | The page as a child that is started again when it ends, and the values for its sign-in |
| `form.py`, `folder.py` | The container's variables, checked. A server's folder: lock, private stage, never following a link |
| `ports.py`, `advice.py`, `base_maps.py` | Ports in use, hints that never stop a start, the base game's scenario IDs |
| `clock.py`, `work.py`, `signals.py`, `programs.py`, `log.py`, `version.py` | Time and chance, slow work beside the main thread, waiting that a signal ends, running a program, the container log, the release number |

## The page's backend, `webui/`

| Module | Its one job |
| --- | --- |
| `server.py` | Takes the port, gives up root, puts the parts together. How PID 1 starts it is written at the top |
| `handler.py` | One visitor's connection: limits on time, size, and number |
| `routes.py` | Which address does what, and every check before it |
| `auth.py` | Password, cookie, the names the page answers to, where a change may come from |
| `control.py` | Asks PID 1 over its socket |
| `others.py` | Looks for other WARHOST containers on the machine, for the notice how to move them into this one |
| `files.py`, `answers.py` | The page's files, and the shape of every answer |
| `wire.py`, `log.py` | Reading with one limit for the whole time, and the few lines for the container log |

## The page in the browser, `webui/`

`index.html` has the frame and the symbols, `app.css` the layout, `themes.css` the colours, `look.js` sets the chosen look before the first paint. `fonts/` has two fonts with their licences, `icons/` the page's own icon (`default.svg`, and `chart.svg` for the Sea chart look), `maps/` our drawn sheets, cut from one file by a script that is not in the repository. A new module also needs its line in `index.html`; `tests/page_files_test.py` says when it is missing.

| Module in `js/` | Its one job |
| --- | --- |
| `main.js` | Puts the page together and draws again when there is news. Start reading here |
| `servers.js` | What the page knows of each server, the polling, the commands, and unsaved changes. No drawing |
| `settings.js` | A server's settings as plain values: what changed in words, checks, picking a map, putting two people's changes together |
| `words.js` | The words, the symbol, and the button for every state |
| `actions.js` | What a press on a button does: what is asked and said first |
| `tiles.js`, `strip.js`, `question.js` | The servers along the top, the bar that never leaves, the question before people are sent out |
| `notices.js`, `plate.js`, `savebar.js` | The slips above the maps, the server's own sheet or what an empty slot says instead of it, the violet bar |
| `naming.js` | The server name in the bar at the top, and the field to change it there |
| `about.js` | Nickname and Auto start under the map, which are saved at once |
| `container.js` | The slips about the whole container: room for five servers, other containers, folders that are not used |
| `wall.js`, `large.js`, `mods.js`, `rules.js` | The wall of maps with its filters, the large map, the Mods tab, the Match rules tab |
| `sheet.js`, `sketch.js` | Draws a map with its zones, and the sketch for a map without real ground |
| `catalog.js`, `api.js`, `drafts.js` | The lists of maps and mods, the questions to the backend, unsaved changes over a reload |
| `appearance.js`, `signin.js`, `address.js`, `dom.js` | The Appearance panel, the sign-in page, Back and reload, making elements |

## Where each topic is documented

| Topic | Where |
| --- | --- |
| Install steps, form fields, troubleshooting | `docs/INSTALL-UNRAID.md`, `README.md` Install |
| Windows: install, update, remove, troubleshooting | `docs/INSTALL-WINDOWS.md` |
| Scenario IDs and workshop mods | `README.md` tables (also the WebUI catalog source) |
| How a start, the WebUI, networking, and Workshop versions behave | `docs/ARCHITECTURE.md` |
| What the page may ask PID 1, the state, and the fields of a lobby | `docs/CONTROL.md` |
| Why something is the way it is | `docs/DECISIONS.md` index, then the entry. Replaced ones are in `docs/DECISIONS-ARCHIVE.md` |
| Dated reads and measurements behind the above | `docs/EVIDENCE.md` |
| The test lab: running it, what it covers, what still needs a person | `docs/TESTING.md` |
| What is open, not seen on a real server, and known limits | `docs/ROADMAP.md` |
| Unraid template conventions, any game | `docs/UNRAID-TEMPLATE-GUIDE.md` |
| What a push, a release, and the daily run do; the names of an image; going back | `docs/RELEASING.md` |
| What is watched while nobody plays, and the issues it opens | `docs/TESTING.md`, `docs/RELEASING.md` While you are away |
| Publishing to `main` and version numbers | `.claude/skills/publish/SKILL.md` |
| Agent setup for Cursor and Claude Code | `docs/AI-WORKFLOW.md` |
