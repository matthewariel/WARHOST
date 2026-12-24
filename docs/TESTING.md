# Testing

Two layers. `sh scripts/check_repo.sh` takes a minute, needs no Docker, and checks the files, the wrapper, and the page against fakes. The test lab takes a finished image and uses it the way a server owner does: Eugen's real game server, offline, and the page in a real browser.

## Run the lab

```sh
docker build --build-arg UPSTREAM_DIGEST=local --label org.opencontainers.image.revision="$(git rev-parse HEAD)" -t warhost-lab:local .
sh scripts/lab.sh --image warhost-lab:local --suite release
```

It needs Docker 26 or newer, Python 3, and Node 20 or newer. The first run installs the pinned Playwright into `tests/ui/node_modules`. Playwright's browser is installed once with `npx playwright install --only-shell chromium` in `tests/ui`.

| Suite | What it is for | Time |
| --- | --- | --- |
| `quick` | The main paths, while working | about 5 minutes |
| `release` | Everything a release has to pass, the upgrade from v1.20 and the way back included | 9 to 11 minutes on a busy machine |
| `soak` | Starts, restarts, and idle time in a row. `LAB_SOAK_CYCLES` (20) and `LAB_SOAK_MINUTES` (30) set how long | about 1.5 hours |

- `--only NAME` runs one check, or a pattern such as `'ui-*'`. `--list` names all checks and says what each one shows.
- The last line and `build/lab/<time>/report.md` hold the result, with the image digest and the commit. The same folder has `report.json`, the container logs, and the screenshots.
- Exit code 0 is a pass, 1 means that a check failed, 2 means that the lab itself could not work. A check that did not run is never a pass.
- `LAB_PATIENCE=3` triples every time limit on a very busy machine.
- `.github/workflows/lab.yml` runs `release` on pull requests and on pushes to every branch but `main`. It does not block a publish yet.

The lab touches only containers, volumes, and networks with the label `scope=warhost-lab`, limits their CPU and memory, and removes them at the end. Its network is internal: no check can reach the internet, Eugen, Steam, or the home network. Steam is a pair of fake programs, and the login is the placeholder.

## What it covers

- **Start:** the default lobby, the form fields, taken ports, a folder in use, server names that used to stop the server, the owner's own files with Write Config From Form off.
- **Save and restart:** the question first, then a new game process with the new settings and nothing left behind. Save alone leaves the match running. Stopping takes less than 10 seconds.
- **Mods:** updates followed at every start and restart, a typed number kept, Steam away, one refused mod, eight mods with a Steam that never answers.
- **Upgrade and rollback:** a folder from v1.20 with a mod number that stopped moving, and back to v1.20.
- **The page:** answers after dropped connections, runs without rights, never shows the login or the key.
- **Five servers** side by side on one network, and what an idle server costs.
- **In the browser:** loading, search and filters, picking a map, a map pack, match settings, Save, Save and restart with its question, an unreadable settings file, the last entry of every list by mouse wheel at four window sizes, accessibility with axe-core, screenshots at 1440 and 390 pixels.

## Known to be broken

These checks report `known`. They turn red when the fault is gone, so the fix has to change the check too.

- `players-vs-ai`: a lobby against AI saved from the page opens without computer players. Eugen's server wants decks on both sides and the page asks for one (`docs/EVIDENCE.md`, 2026-12-23).
- `stop-while-steam-hangs`: a start that waits for Steam ignores `docker stop`, so Docker kills it after 10 seconds. The settings are not harmed. To see it: list a mod, let `wget` hang, start, and stop within 40 seconds.
- `ui-accessibility`: the failures in `tests/ui/known-accessibility.json`. The AI deck fields have no names, and the map lists cannot be used with the keyboard.

Two more faults showed up while the lab was built. No check fails on them yet:

- With mods that were never looked up and a Steam that never answers, the first start took 353 seconds. All that time there is no page and not one line in the log. `soak-new-mods-steam-hangs` measures it and allows 7 minutes.
- When the game process dies, the container ends with an error, and the log still ends on `status: lobby`. To see it: `kill -9` the `warno-server` process in a running container and read the log.

## Does it catch real bugs

Run on 2026-12-23. Each line is a check that turned red, and why.

| Image | What is wrong with it | Caught by |
| --- | --- | --- |
| v1.20, as released | Mods updated once and never again | `mods-follow-steam`: the game server loaded `3474588989/14`, not `/17`. `one-refused-mod` too |
| v1.20 and v1.21, as released | A name such as `[EU] Friday Night` ends the game server | `server-names`, `stuck-name`: `Fatal error: Line 1: .INI parsing error` |
| v1.21, as released | The mod's map list is cut off on laptop screens | `ui-lists`: out of reach at 1366x650, 1280x600, and 844x390 |
| broken on purpose | Save and restart says restarted and leaves the old game process | `save-and-restart`, `ui-restart` |
| broken on purpose | The page keeps its root rights and writes the settings itself | `page-has-no-rights` |
| broken on purpose | The page tries to write the settings without its helper | `save-keeps-match`, `ui-save` |
| broken on purpose | The start line shows the whole dedicated key | `secrets` |
| broken on purpose | A stop is not passed on to the game server | `stop`: killed after 10 seconds |
| broken on purpose | The map lists do not scroll | `ui-lists` |

`python3 tests/lab/prove.py --image REF` breaks copies of the image in those six ways again and fails when the lab misses one. Run it after changing a check.

## What only a person can check

The lab proves none of these: that Eugen accepts a key, that a real player can join, how the server counts computer players once a person is in, and anything about Unraid itself. Before a release that touches them:

1. Update a real container in Unraid. The log says `Connection to match making server validated`.
2. The Docker button opens the page, and Save and restart works there.
3. Find the server by name in WARNO from another network and join it, once without mods and once with a map pack.
4. After a change to players against AI: join such a lobby, and see which side you are on and how many computer players there are.
5. After a template change: add the container from the template on Unraid and look at the form.

## Change a check

- Checks live in `tests/lab/checks/`. Each says in one sentence what an owner gets. Describe what WARHOST does, not how, so that the check survives a rewrite.
- Only `tests/lab/page.py` knows the page's addresses and fields, and only `tests/ui/page-object.mjs` its elements and labels. A redesign changes those two files and leaves the flows alone. `page.py` keeps `OldPage` for the release that the upgrade checks start from.
- If WARHOST asks Steam in another way than `wget` and `DepotDownloader`, teach `tests/lab/fakes/` and the class `Steam` in `tests/lab/rig.py`.
- `tests/lab/fakes/game_stub.py` stands in for the game server where a check needs players. `stub-matches-real` fails when Eugen changes the status file.
- After a rewrite, write the bugs in `tests/lab/prove.py` again for the new code.
