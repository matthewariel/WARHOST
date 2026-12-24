# Testing

Three layers. `sh scripts/check_repo.sh` takes about a minute and a half, needs neither Docker nor a browser, and checks the files, PID 1, and the page against fakes. In it, `tests/engine_test.py` and `tests/lobby_test.py` need less than two seconds and are the ones to run while working: the state machine, the guards for mod updates (24 hours, 6 a day, 2 minutes empty, 3 ends in 10 minutes) with a clock that is moved by hand, and Eugen's two lobby files. `sh scripts/check_page.sh` takes about two minutes and drives the page in a real browser, without Docker, against made-up servers. The test lab takes a finished image and uses it the way a server owner does: Eugen's real game server, offline, and the page over the network. `node tests/demo_page_test.mjs` clicks through the demo for GitHub Pages the same way, in about 3 minutes.

## Run the lab

```sh
docker build --build-arg UPSTREAM_DIGEST=local --label org.opencontainers.image.revision="$(git rev-parse HEAD)" -t warhost-lab:local .
sh scripts/lab.sh --image warhost-lab:local --suite release
```

It needs Docker 26 or newer, Python 3, and Node 20 or newer. The first run installs the pinned Playwright into `tests/ui/node_modules`. Playwright's browser is installed once with `npx playwright install --only-shell chromium` in `tests/ui`.

| Suite | What it is for | Time |
| --- | --- | --- |
| `quick` | The main paths, while working | about 5 minutes |
| `release` | Everything a release has to pass, the upgrade from v1.20 and the way back included | about 35 minutes on a busy machine |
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
- **In the browser, on the real image:** the checks called `ui-*`, listed below.

## What the lab does in the browser

| An owner | Check |
| --- | --- |
| opens the page of the only server, and finds a map by search, size and rule | `ui-load`, `ui-find-map` |
| changes map and match rules and saves, while the match goes on | `ui-save`, `ui-map-pack` |
| saves and restarts, with nobody in and with people in | `ui-restart`, `ui-cancel` |
| starts and stops a server | `ui-stop-start` |
| stops with people in, and gives each of the three answers. Waiting ends the server once the last one has left | `ui-stop-with-people` |
| gives a stopped server another map and starts it in one press | `ui-prepared` |
| sets up players against AI with a deck, and the real game server fills the lobby with computer players | `ui-against-ai` |
| signs in once for five servers, stops and starts them on their tiles without opening them, and changes another | `ui-five-servers` |
| changes a server that somebody else is changing too | `ui-two-owners` |
| sees a mod update that waits for people to leave, and brings it with Restart now | `ui-mod-update` |
| reads why a server could not start, repairs it, and sees one that ended by itself come back | `ui-failed-start`, `ui-broken-file` |
| has a server whose container is off | `ui-switched-off` |
| reloads with unsaved changes, and loses WARHOST or its engine for a while | `ui-gone-and-back` |
| reaches and uses the last entry of every list by wheel (four window sizes), by finger (a phone, upright and lying) and by keyboard | `ui-lists` |
| chooses each of the ten looks | `ui-looks` |

`ui-accessibility` and `ui-looks` run axe-core. There is no list of known failures. `ui-pictures` takes screenshots at 1440 and 390 pixels and fails when something is wider than the screen.

A flow in `tests/ui/flows.mjs` can ask the lab for something that no owner does on a page, such as `lab("everyone leaves")`. The function with that name stands in the check in `tests/lab/checks/browser.py`.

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
| broken on purpose | The page does not scroll | `ui-lists` |
| broken on purpose | The page forgets to send the picked map with a save | `ui-save` |
| broken on purpose | Without an answer the page goes on showing old player numbers and a Stop button | `ui-gone-and-back` |
| broken on purpose | Unsaved changes are gone after a reload | `ui-gone-and-back` |
| broken on purpose | The page saves over what somebody else saved, in silence | `ui-two-owners` |
| broken on purpose | Stop when everyone has left stops at once | `ui-stop-with-people` |
| broken on purpose | A server that cannot start does not say why | `ui-failed-start` |
| broken on purpose | The decks for the computer go to the side people play | `ui-against-ai` |
| broken on purpose | The page cannot be scrolled with a finger, only with the wheel and the keyboard | `ui-lists` |
| broken on purpose | The smaller words of one look are too faint | `ui-looks` |

`python3 tests/lab/prove.py --image REF` breaks copies of the image in those ways again and fails when the lab misses one. Run it after changing a check, without `LAB_PATIENCE`: a doubled limit hides the start that waits twice.

## The page's backend

`python3 tests/page_backend_test.py` runs it against a stand-in for PID 1 in about a minute, and with `--measure` prints speed, memory, and start-up time with five servers. Whether it gives up its root rights can only be seen in the image:

```sh
docker run --rm --network none --init -v "$PWD:/repo:ro" --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py InTheImage
docker run --rm --network none --init -v "$PWD:/repo:ro" --user warhost-web --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py
```

## The page in the browser

```sh
sh scripts/check_page.sh             # everything but the looks, about two minutes
sh scripts/check_page.sh save,rules  # some groups
sh scripts/check_page.sh all         # the ten looks too, about seven minutes more on a busy machine
```

This runs `tests/ui/page_test.mjs`. The first run installs the pinned Playwright and its browser. It starts one to five made-up servers with their real pages and drives them while it looks: every state, answers that are slow, wrong, or never come, a page server that goes away, two people who save at once, sign-in, keyboard, Back, double taps, five screen sizes, what has to fit on the first screen, the last entry of every list by wheel, finger and keyboard, and the longest task while scrolling past all maps. The looks add contrast (text 4.5 to 1, edges, symbols, and zones 3 to 1) and axe-core in many more views than the lab has. There is no list of known failures.

Four groups run at the same time in one browser, each on ports of its own. `PAGE_JOBS=1` runs them one after the other, for a machine that is too busy. Do not run it beside the lab: each network that Docker makes or removes cuts what the browser is loading (`ERR_NETWORK_CHANGED`). It is not a part of `check_repo.sh`, because that has to work without a browser.

To look at the page yourself: `python3 tests/fake_engine.py --servers 5 --password secret --states lobby,match,failed`. Its head lists the states, and it takes changes on its standard input.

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
- Only `tests/lab/page.py` knows the page's addresses and fields, and only `tests/ui/page-object.mjs` its elements and labels. `tests/ui/hands.mjs` has the wheel, the finger and the Tab key. A redesign changes those two files and leaves the flows alone. `page.py` keeps `OldPage` for the release that the upgrade checks start from.
- Pages look for each other only on ports 11400 to 11409. `rig.neighbourhood()` gives servers there, every other server of the lab has a higher port.
- Eugen's real server stops and starts again within a tenth of a second when it is offline, so a flow in the browser may never see `Starting`. Wait for what comes after it.
- If WARHOST asks Steam in another way than `wget` and `DepotDownloader`, teach `tests/lab/fakes/` and the class `Steam` in `tests/lab/rig.py`.
- `tests/lab/fakes/game_stub.py` stands in for the game server where a check needs players. `stub-matches-real` fails when Eugen changes the status file.
- After a rewrite, write the bugs in `tests/lab/prove.py` again for the new code.
