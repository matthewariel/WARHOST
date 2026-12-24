# Project map

A one-page orientation for agents and contributors. Read this first, then `rg` for the term you need. Protected values and working rules are in `CLAUDE.md`. Recent changes are `git log --oneline -15`; each commit subject is a one-sentence summary.

## Start-up flow

```text
Unraid form (templates/warhost.xml)
  -> entrypoint-unraid.sh starts warhost/ in Python, PID 1
       checks the form, locks the settings folder
       opens /run/warhost/control.sock and starts the page (webui/server.py) as warhost-web, when WEB_UI=true
       reads warhost.json: a server the owner stopped stays stopped, and only the page runs
       otherwise a start:
         checks the Game Port, looks up the mods in ModList (DepotDownloader, Config.ini only)
         writes login.ini; seeds variables.ini and params_for_ai.json when missing
         runs /server/entrypoint2.sh (Eugen) in its own session, with -statusfile
       passes the server's output on, reads its status file, prints a lobby line, or the GameState number
       asks Steam about every 30 minutes, and restarts an empty server for a newer mod
  <- the page: state, save, start, stop, restart, mod. docs/CONTROL.md

a visitor -> webui/ of one server -> that server's PID 1, or the page of another server on this machine (127.0.0.1)
```

## Files

| Path | Role |
| --- | --- |
| `templates/warhost.xml` | Unraid template: eight form fields, host networking, `<Repository>` `:latest` on `main` and `:dev` on `dev` |
| `ca_profile.xml`, `icon.png` | Community Apps profile and icon |
| `Dockerfile` | `FROM eugensystems/warno:latest`, installs `python3`, pinned DepotDownloader, copies the start code and `webui/`, keeps Eugen's sample decks, notes the release number |
| `entrypoint-unraid.sh` | A few lines that start `warhost/`. The image and old containers name this file |
| `warhost/` | PID 1, called the wrapper in these docs. Python, standard library only. See the table below |
| `webui/server.py` and the modules beside it | The page's backend. See "The page's backend" below |
| `webui/index.html` | The page of v1.22. It does not fit the backend any more, and the page of 1.30 replaces it |
| `webui/scenarios.json`, `webui/make_catalog.py` | Map and mod catalog, built from the README tables |
| `moved/Dockerfile`, `moved/moved.sh` | One-time image for the old name `ghcr.io/suchamoneypit/warhost:latest`: today's image plus a move notice at the top of the log. Pushed by hand, not by a workflow |
| `docker-compose.yml` | WARHOST on a Linux Docker host without Unraid. Placeholders only |
| `demo/old/` | The page of v1.22 with a pretend server, frozen, for comparing. Not in the image |
| `samples/` | Placeholder shapes of the three settings files |
| `tests/lobby_test.py`, `tests/engine_test.py` | The lobby files, the state machine and its guards, with a clock that is moved by hand. Seconds, not minutes |
| `tests/start_code_test.py`, `tests/entrypoint_test.sh` | PID 1 as a real process against fakes; never start the real server |
| `tests/control_client.py` | Asks PID 1 what the page asks, for the tests and by hand |
| `webui/test_page.sh` | The lists and markup of `webui/index.html` |
| `tests/page_backend_test.py`, `tests/fake_engine.py` | The page's backend against a stand-in for PID 1. The stand-in also starts five example servers with their pages by hand |
| `tests/differential.py`, `tests/start-script-v1.22.sh` | Runs the shell script of v1.22 and `warhost/` on the same cases and compares all they do |
| `scripts/check_repo.sh` | The one check to run: XML, invariants, syntax, both test suites |
| `scripts/lab.sh`, `tests/lab/`, `tests/ui/` | The test lab: one image, the real game server offline, the page in a real browser. `tests/lab/checks/` holds the checks, `tests/lab/page.py` everything that knows the page's addresses, `tests/ui/` still the page of v1.22. See `docs/TESTING.md` |
| `scripts/print_template_fetch.sh` | Prints the Unraid terminal command that downloads the template (`--branch`, `--private`, `--clean`) |
| `scripts/list_workshop_mods.py` | Reads the local Steam Workshop folder and diffs it with the README |
| `scripts/extract_map_previews.py` | Copies map pictures from a local WARNO install into gitignored `webui/previews/` |
| `scripts/pipeline/` | What `rebuild-image.yml` runs: `plan.py` decides, `build.sh` builds, `publish.py` moves the names (`registry.py`) and makes the release (`github.py`), `eugen_issue.py` keeps the one issue. See `docs/RELEASING.md` |
| `tests/pipeline_test.py`, `tests/pipeline/` | Every case of the pipeline, with stand-ins for the registry and GitHub |
| `scripts/upstream_digest.py`, `scripts/next_version.py`, `scripts/release_notes.py`, `scripts/release_scope.py` | Eugen digest, release number, release notes, whether a `main` push tags |
| `scripts/ask_claude.sh` | Cursor's bridge to `claude -p` |
| `.github/workflows/` | `rebuild-image.yml` (every push to `main` and `dev`, and daily: plan, build, lab, names), which calls `check-repo.yml`, `lab.yml`, `release.yml` (tag, release as `matthewariel`, `:latest`) and `pages.yml` (the demo). The first two also run on pull requests |
| `CLAUDE.md`, `.claude/`, `.cursor/` | Agent instructions, subagents, skills, and Cursor-only rules and commands. See `docs/AI-WORKFLOW.md` |

## The start code, `warhost/`

| Module | Its one job |
| --- | --- |
| `supervisor.py` | PID 1: puts the parts together and hands every event to one main thread |
| `engine.py` | The state machine: stopped, starting, running, stopping, failed. Start reading here |
| `updates.py` | When Steam is asked while the server runs, when it counts as empty, and how often it may restart for a mod |
| `memory.py` | `warhost.json`: wanted state, pins, what is known of the mods, the restarts of the last day, the other servers on the machine |
| `control.py`, `desk.py` | The socket for the page, and what the page may ask |
| `lobby.py`, `ini.py`, `catalog.py` | The lobby in Eugen's two files, one line of `variables.ini`, the lists in `webui/scenarios.json` |
| `settings.py` | What a start makes of the settings folder: `prepare` reads and looks up, `publish` writes |
| `mods.py`, `steam.py` | Which number each mod gets, and the two questions to Steam behind it |
| `game.py`, `output.py`, `status.py` | Eugen's server as a child, its log lines, its status file |
| `page.py`, `sign_in.py` | The page as a child that is started again when it ends, and the values for its sign-in |
| `form.py`, `folder.py` | The container's variables, checked. The settings folder: lock, private stage, never following a link |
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
| `neighbours.py` | Finds the other WARHOST servers on the machine, and passes requests on to them |
| `files.py`, `answers.py` | The page's files, and the shape of every answer |
| `wire.py`, `log.py` | Reading with one limit for the whole time, and the few lines for the container log |

## Where each topic is documented

| Topic | Where |
| --- | --- |
| Install steps, form fields, troubleshooting | `docs/INSTALL-UNRAID.md`, `README.md` Install |
| Scenario IDs and workshop mods | `README.md` tables (also the WebUI catalog source) |
| How a start, the WebUI, networking, and Workshop versions behave | `docs/ARCHITECTURE.md` |
| What the page may ask PID 1, and the fields of a lobby | `docs/CONTROL.md` |
| Why something is the way it is | `docs/DECISIONS.md` index, then the entry |
| Dated reads, measurements, operator observations | `docs/EVIDENCE.md` |
| The test lab: running it, what it covers, what still needs a person | `docs/TESTING.md` |
| Goals and known issues | `docs/ROADMAP.md` |
| Unraid template conventions, any game | `docs/UNRAID-TEMPLATE-GUIDE.md` |
| What a push, a release, and the daily run do; the names of an image; going back | `docs/RELEASING.md` |
| Publishing to `main` and version numbers | `.claude/skills/publish/SKILL.md`, `docs/ARCHITECTURE.md` Images and releases |
| Agent setup for Cursor and Claude Code | `docs/AI-WORKFLOW.md` |
