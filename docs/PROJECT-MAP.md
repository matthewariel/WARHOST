# Project map

A one-page orientation for agents and contributors. Read this first, then `rg` for the term you need. Protected values and working rules are in `CLAUDE.md`. Recent changes are `git log --oneline -15`; each commit subject is a one-sentence summary.

## Start-up flow

```text
Unraid form (templates/warhost.xml)
  -> entrypoint-unraid.sh starts warhost/ in Python, PID 1
       checks the form, locks the settings folder and checks the Game Port
       writes login.ini; seeds variables.ini and params_for_ai.json when missing
       resolves bare Workshop ids in ModList to id/Version (DepotDownloader, Config.ini only)
       starts webui/launch.sh when WEB_UI=true (fail-open, page on WEB_PORT, or Game Port + 1000 when unset)
       runs /server/entrypoint2.sh (Eugen) in its own session, with -statusfile
       prints a lobby line, or the GameState number, from .warhost-status into the log and .warhost-status.log
  <- SIGUSR1 from the WebUI's Save and restart: ends the game server and goes through the same start again
```

## Files

| Path | Role |
| --- | --- |
| `templates/warhost.xml` | Unraid template: eight form fields, host networking, `<Repository>` `:latest` on `main` and `:dev` on `dev` |
| `ca_profile.xml`, `icon.png` | Community Apps profile and icon |
| `Dockerfile` | `FROM eugensystems/warno:latest`, installs `python3`, pinned DepotDownloader, copies the start code and `webui/` |
| `entrypoint-unraid.sh` | A few lines that start `warhost/`. The image, containers, and the page's helper name this file |
| `warhost/` | The start code, called the wrapper in these docs. Python, standard library only. See the table below |
| `webui/server.py` and the modules beside it | The page's backend. See "The page's backend" below |
| `webui/lobby.py` | Validates a save and replaces `variables.ini` (and `params_for_ai.json` for PvE). Never reads `login.ini` |
| `webui/index.html` | The page |
| `webui/launch.sh` | Starts the page, drops to `warhost-web`, prints the listening line |
| `webui/scenarios.json`, `webui/make_catalog.py` | Map and mod catalog, built from the README tables |
| `moved/Dockerfile`, `moved/moved.sh` | One-time image for the old name `ghcr.io/suchamoneypit/warhost:latest`: today's image plus a move notice at the top of the log. Pushed by hand, not by a workflow |
| `samples/` | Placeholder shapes of the three settings files |
| `tests/entrypoint_test.sh`, `tests/start_code_test.py`, `webui/test_page.sh` | Start code and page tests against fakes; never start the real server |
| `tests/page_backend_test.py`, `tests/fake_engine.py` | The page's backend against a stand-in for PID 1. The stand-in also starts five example servers with their pages by hand |
| `tests/differential.py`, `tests/start-script-v1.22.sh` | Runs the shell script of v1.22 and `warhost/` on the same cases and compares all they do |
| `scripts/check_repo.sh` | The one check to run: XML, invariants, syntax, both test suites |
| `scripts/lab.sh`, `tests/lab/`, `tests/ui/` | The test lab: one image, the real game server offline, the page in a real browser. `tests/lab/checks/` holds the checks, `tests/lab/page.py` and `tests/ui/page-object.mjs` everything that knows today's page. See `docs/TESTING.md` |
| `scripts/print_template_fetch.sh` | Prints the Unraid terminal command that downloads the template (`--branch`, `--private`, `--clean`) |
| `scripts/list_workshop_mods.py` | Reads the local Steam Workshop folder and diffs it with the README |
| `scripts/extract_map_previews.py` | Copies map pictures from a local WARNO install into gitignored `webui/previews/` |
| `scripts/upstream_digest.py`, `scripts/next_version.py`, `scripts/release_notes.py`, `scripts/release_scope.py` | Eugen digest, release number, release notes, whether a `main` push tags |
| `scripts/ask_claude.sh` | Cursor's bridge to `claude -p` |
| `.github/workflows/` | `check-repo.yml`, `lab.yml` (the test lab on pull requests and work branches), `rebuild-image.yml` (`:latest` from `main`, `:dev` from `dev`), `release.yml` (tags a `main` push that changes the server, the template, the WebUI, or the image, and publishes that release as `matthewariel`) |
| `CLAUDE.md`, `.claude/`, `.cursor/` | Agent instructions, subagents, skills, and Cursor-only rules and commands. See `docs/AI-WORKFLOW.md` |

## The start code, `warhost/`

| Module | Its one job |
| --- | --- |
| `supervisor.py` | The states starting, running, stopping, stopped, and failed, and what a start does in which order. Start reading here |
| `form.py` | The container's variables, checked. `Form` is what the other modules get |
| `folder.py` | The settings folder: lock, private stage, renaming into place, never following a link |
| `settings.py` | Writes `login.ini`, `variables.ini`, `params_for_ai.json`, and the saved mod numbers |
| `lobby_file.py` | `variables.ini` as text: the seed, reading a setting, the two lines a start may rewrite |
| `mods.py`, `steam.py` | Which number each mod gets, and the two questions to Steam behind it |
| `page.py` | The page's port, the lines about it, and running `webui/launch.sh` |
| `game.py`, `status.py` | Eugen's server as a child process, and its status file as log lines |
| `ports.py`, `advice.py`, `base_maps.py` | Ports in use, hints that never stop a start, the base game's scenario IDs |
| `signals.py`, `programs.py`, `log.py` | Waiting that a signal ends at once, running a program, the container log |

| `sign_in.py` | What PID 1 works out from the WebUI password and hands to the page |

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
| Why something is the way it is | `docs/DECISIONS.md` index, then the entry |
| Dated reads, measurements, operator observations | `docs/EVIDENCE.md` |
| The test lab: running it, what it covers, what still needs a person | `docs/TESTING.md` |
| Goals and known issues | `docs/ROADMAP.md` |
| Unraid template conventions, any game | `docs/UNRAID-TEMPLATE-GUIDE.md` |
| Publishing to `main` and version numbers | `.claude/skills/publish/SKILL.md`, `docs/ARCHITECTURE.md` Images and releases |
| Agent setup for Cursor and Claude Code | `docs/AI-WORKFLOW.md` |
