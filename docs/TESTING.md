# Testing

Two layers. `sh scripts/check_repo.sh` takes a few minutes, needs no Docker, and checks the files, PID 1, and the page against fakes. In it, `tests/engine_test.py` and `tests/lobby_test.py` need less than two seconds and are the ones to run while working: the state machine, the guards for mod updates (24 hours, 6 a day, 2 minutes empty, 3 ends in 10 minutes) with a clock that is moved by hand, and Eugen's two lobby files. The test lab takes a finished image and uses it the way a server owner does: Eugen's real game server, offline, and the page over the network. The checks with a real browser, all named `ui-…`, still know the page of v1.22. Until the page of 1.30 and its `tests/ui` are there, the switch `BROWSER` in `tests/lab/checks/__init__.py` keeps them out of every suite, and each report names them.

## Run the lab

```sh
docker build --build-arg UPSTREAM_DIGEST=local --label org.opencontainers.image.revision="$(git rev-parse HEAD)" -t warhost-lab:local .
sh scripts/lab.sh --image warhost-lab:local --suite release
```

It needs Docker 26 or newer, Python 3, and Node 20 or newer. The first run installs the pinned Playwright into `tests/ui/node_modules`. Playwright's browser is installed once with `npx playwright install --only-shell chromium` in `tests/ui`.

| Suite | What it is for | Time |
| --- | --- | --- |
| `quick` | The main paths, while working | about 5 minutes |
| `release` | Everything a release has to pass, the upgrade from v1.20 and the way back included | 40 minutes on 2026-12-24 beside other work, not measured on a quiet machine |
| `soak` | Starts, restarts, and idle time in a row. `LAB_SOAK_CYCLES` (20) and `LAB_SOAK_MINUTES` (30) set how long | about 1.5 hours |

- `--only NAME` runs one check, or a pattern such as `'ui-*'`. `--list` names all checks and says what each one shows.
- The last line and `build/lab/<time>/report.md` hold the result, with the image digest and the commit. The same folder has `report.json`, the container logs, and the screenshots.
- Exit code 0 is a pass, 1 means that a check failed, 2 means that the lab itself could not work. A check that did not run is never a pass.
- `LAB_PATIENCE=3` triples every time limit on a very busy machine.
- `--part 2/4` runs one of four shares that take about as long as each other. Every check is in exactly one (`tests/lab/parts.py`).
- `.github/workflows/lab.yml` runs `release` in four parts on work branches, on pull requests from forks, and on every image before it becomes `:dev` or `:latest`. A failed check stops the publish. See [RELEASING.md](RELEASING.md).

The lab touches only containers, volumes, and networks with the label `scope=warhost-lab`, limits their CPU and memory, and removes them at the end. Its network is internal: no check can reach the internet, Eugen, Steam, or the home network. Steam is a pair of fake programs, and the login is the placeholder.

## What it covers

- **Start:** the default lobby, the form fields, taken ports, a folder in use, server names that used to stop the server, the owner's own files with Write Config From Form off, a port that comes free, a new named volume, a container that runs as another user.
- **Start and Stop:** the port is free after a stop, stopped survives a restart and an update, a stop once everyone has left, a refused start that keeps the page, a server that dies and comes back twice and not a third time, a crash and a stop on a full disk, people who come in just before "when everyone has left", a save while the old server goes down.
- **PID 1 and the page:** the page dies and comes back, only its user may use the socket, nothing root runs can be replaced, an idle server writes nothing into the settings folder.
- **Save and restart:** the question first, then a new game process with the new settings and nothing left behind. Save alone leaves the match running. Stopping takes less than 10 seconds.
- **Mods:** updates followed at every start and restart and, on an empty server, while it runs, a typed number kept, Steam away, one refused mod, eight known and eight new mods with a Steam that never answers.
- **Upgrade and rollback:** a folder from v1.20 with a mod number that stopped moving, and back to v1.20. A server that was stopped here and has run on the old release since.
- **The page:** answers after dropped connections, runs without rights, never shows the login, the key or the password. Every command works from it. Sign-in, wrong tries, a changed password, foreign names, and changes from other websites.
- **Five servers** side by side on one network, and what an idle server costs. They find each other, one sign-in opens all, and each can be stopped, started and changed from the page of another. One whose container is off, one with an older WARHOST, one with a password of its own.
- **In the browser, when the switch is on:** loading, search and filters, picking a map, a map pack, match settings, Save, Save and restart with its question, an unreadable settings file, the last entry of every list by mouse wheel at four window sizes, accessibility with axe-core, screenshots at 1440 and 390 pixels.

## Known to be broken

This check reports `known`. It turns red when the fault is gone, so the fix has to change the check too.

- `ui-accessibility`: the failures in `tests/ui/known-accessibility.json`. The AI deck fields have no names, and the map lists cannot be used with the keyboard.

## Does it catch real bugs

The released images were run on 2026-12-23, the ones broken on purpose on 2026-12-24 with PID 1 of 1.30. Each line is a check that turned red, and why.

| Image | What is wrong with it | Caught by |
| --- | --- | --- |
| v1.20, as released | Mods updated once and never again | `mods-follow-steam`: the game server loaded `3474588989/14`, not `/17`. `one-refused-mod` too |
| v1.20 and v1.21, as released | A name such as `[EU] Friday Night` ends the game server | `server-names`, `stuck-name`: `Fatal error: Line 1: .INI parsing error` |
| v1.21, as released | The mod's map list is cut off on laptop screens | `ui-lists`: out of reach at 1366x650, 1280x600, and 844x390 |
| broken on purpose | Save and restart says restarted and leaves the old game process | `save-and-restart`, `ui-restart` |
| broken on purpose | Save and restart ends the match before it knows whether the new settings can start | `restart-checks-first` |
| broken on purpose | A server the owner stopped runs again after an update | `stopped-stays-stopped` |
| broken on purpose | A server that cannot run is started again without an end | `game-dies` |
| broken on purpose | Players in the lobby do not count, so a server with people in it restarts for a mod | `mod-update-while-running` |
| broken on purpose | A page that died is not started again | `page-comes-back` |
| broken on purpose | The status file is written into the settings folder | `disks-can-sleep` |
| broken on purpose | People and the computer change sides in a lobby against AI, as in v1.22 | `players-vs-ai` |
| broken on purpose | The page keeps its root rights | `page-has-no-rights` |
| broken on purpose | The start line shows the whole dedicated key | `secrets` |
| broken on purpose | The page is given the WebUI password itself | `secrets` |
| broken on purpose | A sign-in is good for one server only | `one-sign-in`, `sign-in` |
| broken on purpose | Without a password the page answers to a name on the internet | `host-rule` |
| broken on purpose | An update forgets the servers whose container is off | `neighbour-off` |
| broken on purpose | A stop is not passed on to the game server | `stop`: killed after 10 seconds |
| broken on purpose | Every number in `ModList` counts as typed, as in v1.20 | `mods-follow-steam` |
| broken on purpose | The time spent waiting for a Steam that hangs is not counted, so one start waits for it twice | `new-mods-steam-hangs` |
| broken on purpose | The log says nothing about a game process that died | `game-dies-no-page` |
| broken on purpose | A mod saved while the old server goes down runs without its number | `save-during-restart` |
| broken on purpose | A port that is taken for some seconds leaves the server off | `port-comes-free` |
| broken on purpose | A stop on a full disk is never saved | `full-disk` |
| broken on purpose | The map lists do not scroll | `ui-lists`, with the page of v1.22. Left out until the browser checks are back |

`python3 tests/lab/prove.py --image REF` breaks copies of the image in those twenty-two ways again and fails when the lab misses one. Run it after changing a check, without `LAB_PATIENCE`: a doubled limit hides the start that waits twice.

## The page's backend

`python3 tests/page_backend_test.py` runs it against a stand-in for PID 1 in about a minute, and with `--measure` prints speed, memory, and start-up time with five servers. Whether it gives up its root rights can only be seen in the image:

```sh
docker run --rm --network none --init -v "$PWD:/repo:ro" --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py InTheImage
docker run --rm --network none --init -v "$PWD:/repo:ro" --user warhost-web --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py
```

To look at the page with five made-up servers: `python3 tests/fake_engine.py --servers 5 --password secret --states lobby,match,failed`.

## Compare with v1.22

`tests/differential.py` runs the shell script of v1.22 (`tests/start-script-v1.22.sh`) and `warhost/` on the same settings folders, forms, and fake Steams, for everything 1.30 was meant to leave as it was. It compares exit codes, log lines, every file with its mode and owner, the mods Steam is asked about, the downloads, and what Eugen's `entrypoint2.sh` is given. What is meant to differ everywhere stands in one list, `INTENDED`. Its first lines name what it does not compare and which test does: when a new line is said, the page, waiting for a slow or silent Steam, and a crash with the page on. `scripts/check_repo.sh` runs it with `--fast`. The whole of it, in the image, where `/bin/sh` is `dash` and everything runs as root:

```sh
docker run --rm --init --network none -v "$PWD:/repo:ro" --entrypoint python3 warhost-lab:local -B /repo/tests/differential.py
```

A single case where today's code is meant to differ says so and checks the new result instead.

## What only a person can check

The lab proves none of these: that Eugen accepts a key, that a real player can join, how the server counts computer players once a person is in, and anything about Unraid itself. Before a release that touches them:

1. Update a real container in Unraid. The log says `Connection to match making server validated`.
2. The Docker button opens the page, and Save and restart works there.
3. Find the server by name in WARNO from another network and join it, once without mods and once with a map pack.
4. After a change to players against AI: join such a lobby, and see which side you are on and how many computer players there are.
5. After a template change: add the container from the template on Unraid and look at the form.

## Change a check

- Checks live in `tests/lab/checks/`. Each says in one sentence what an owner gets. Describe what WARHOST does, not how, so that the check survives a rewrite.
- Checks about starting, stopping, and mods ask PID 1 with `server.ask()`, as the page's user and over the page's socket, so they do not depend on the page. `python3 - state < tests/control_client.py` inside a container does the same by hand.
- Only `tests/lab/page.py` knows the page's addresses and fields, and only `tests/ui/page-object.mjs` its elements and labels. A redesign changes those two files and leaves the flows alone. After it, set `BROWSER` to `True`. Naming a check with `--only` runs it whatever the switch says. `page.py` keeps `OldPage` for the release that the upgrade checks start from.
- Pages look for each other only on ports 11400 to 11409. `rig.neighbourhood()` gives servers there, every other server of the lab has a higher port.
- If WARHOST asks Steam in another way than `wget` and `DepotDownloader`, teach `tests/lab/fakes/` and the class `Steam` in `tests/lab/rig.py`.
- `tests/lab/fakes/game_stub.py` stands in for the game server where a check needs players. `stub-matches-real` fails when Eugen changes the status file.
- After a rewrite, write the bugs in `tests/lab/prove.py` again for the new code.
