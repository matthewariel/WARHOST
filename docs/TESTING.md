# Testing

| Command | What it uses | Time |
| --- | --- | --- |
| `sh scripts/check_quick.sh` | the first of these, and the main paths and the pictures of the second, beside each other | 2 minutes |
| `sh scripts/check_repo.sh` | the files, PID 1, the page's backend, the pipeline, and the weekly look against fakes. No Docker, no browser | 1.5 minutes, about 3 on a busy machine |
| `sh scripts/check_page.sh` | the page in a real browser against made-up servers, and what it looks like. No Docker, except for WebKit on some machines | 6 minutes, with `all` about 7 more |
| `node tests/demo_page_test.mjs` | the demo for GitHub Pages, in a real browser | 3 minutes |
| `sh scripts/lab.sh --image REF` | a finished image with Eugen's real game server, offline, and the page in a real browser | 5 to 35 minutes |
| `python3 tests/install/run.py --image REF` | the form on a pretend Unraid, and the README's steps for plain Docker | 2 minutes, the first time about 2 more |
| `tests/windows/install_test.ps1` | the script for Windows against a made-up PC, see [below](#the-script-for-windows) | half a minute |
| `python3 tests/windows/vm/run.py` | the same script, Docker Desktop, and five servers in a real Windows 11 in a VM, see [below](#a-real-windows-in-a-vm) | about 35 minutes |


While working on the start code, run `python3 tests/engine_test.py`, `python3 tests/lobby_test.py`, `python3 tests/places_test.py` and `python3 tests/supervisor_test.py`. Each takes a second or two. `python3 tests/side_by_side.py 6 tests/start_code_test.py` runs PID 1 as a real process and takes about half a minute.

**Before a push to `dev`** run `check_quick.sh`, look at what has changed, and push. For a change that only touches some groups of the page, name them: `sh scripts/check_quick.sh mods,later`. GitHub then runs the short tests (`.github/workflows/quick.yml`): the same, and the suite `quick` of the lab.

**The full suite** comes before a push to `main`, once for everything together, and whenever somebody asks for it. So do the planted faults and a review. On `dev`: `gh workflow run lab.yml --ref dev`. `.github/workflows/lab.yml` holds four of the table: the page, the demo, the lab, and `tests/install/run.py`. It also runs before every release, for a new image of Eugen, on work branches, and on pull requests from forks. See [RELEASING.md](RELEASING.md).

## Run the lab

```sh
docker build --build-arg UPSTREAM_DIGEST=local --label org.opencontainers.image.revision="$(git rev-parse HEAD)" -t warhost-lab:local .
sh scripts/lab.sh --image warhost-lab:local --suite release
```

It needs Docker 26 or newer, Python 3, and Node 20 or newer. The first run installs the pinned Playwright into `tests/ui/node_modules`. The browser comes with `npx playwright install --only-shell chromium` in `tests/ui`.

| Suite | What it is for | Time |
| --- | --- | --- |
| `quick` | The main paths, while working | about 5 minutes |
| `release` | Everything a release has to pass, the upgrades from v1.20 and v1.22 and the way back included | about 35 minutes on a busy machine |
| `soak` | Starts, restarts, and idle time in a row. `LAB_SOAK_CYCLES` (20) and `LAB_SOAK_MINUTES` (30) set how long | about 1.5 hours |

- `python3 tests/lab/run.py --list` names every check, its suites, and what an owner gets from it. It needs no Docker.
- `--only NAME` runs one check, or a pattern such as `'ui-*'`. `--part 2/4` runs one of four shares of about the same length. One run does its checks one after another. Two or three parts can run at the same time on one machine, each has its own network and files.
- `--layout one` gives every container the Settings Folder of a single server, as an update from v1.22 leaves it. Without it a container has the folder for five servers, except where a check is about the difference. GitHub runs the suite with both.
- `--upgrade-from REF` and `--last-single REF` name the old releases for the checks about updates. `--last-single` is v1.22, the last one with a container for each server, and `several-become-one`, `old-one-still-runs`, and `there-and-back` start it for real.
- The last line and `build/lab/<time>/report.md` hold the result, with the image digest and the commit. Logs and screenshots are beside it.
- Exit code 0 is a pass, 1 means that a check failed, 2 means that the lab itself could not work. A check that did not run is never a pass.
- `LAB_PATIENCE=3` triples every time limit on a very busy machine.

The lab touches only containers, volumes, and networks with the label `scope=warhost-lab`, limits their CPU and memory, and removes them at the end. Its network is internal: no check can reach the internet, Eugen, Steam, or the home network. Steam is a pair of fake programs, and the login is the placeholder.

The checks are about starting (`starting.py`), Start, Stop, and mod updates (`switching.py`), restarts and saves (`restarting.py`), mods (`mods.py`), players and computer players (`players.py`), upgrade, rollback, and several old containers that become one (`upgrading.py`), what the page's backend serves and to whom (`serving.py`), several servers in one container (`several.py`), the browser (`browser.py`), and long runs (`long_runs.py`), all in `tests/lab/checks/`.

## Does it catch real bugs

`python3 tests/lab/prove.py --image REF` breaks copies of the image on purpose and fails when the lab misses one. The list `BUGS` in that file has each planted bug with the checks that must turn red. Run it after changing a check, without `LAB_PATIENCE`: a longer limit hides a start that waits twice. `--part 1/3` runs one of three shares, so that several can go beside each other. With `--fits` it only names the entries whose text is no longer in the code, which takes seconds.

The lab also found the bugs of released images, on 2026-12-23:

| Image | What is wrong with it | Caught by |
| --- | --- | --- |
| v1.20 | Mods updated once and never again | `mods-follow-steam`, `one-refused-mod` |
| v1.20 and v1.21 | A name such as `[EU] Friday Night` ends the game server | `server-names`, `stuck-name` |
| v1.21 | The mod's map list is cut off on laptop screens | `ui-lists` |

## The page's backend

`python3 tests/page_backend_test.py` runs it against a stand-in for PID 1 in about a minute. `--measure` prints speed, memory, and start-up time with five servers. Whether it gives up its root rights can only be seen in the image:

```sh
docker run --rm --network none --init -v "$PWD:/repo:ro" --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py InTheImage
docker run --rm --network none --init -v "$PWD:/repo:ro" --user warhost-web --entrypoint python3 warhost-lab:local -B /repo/tests/page_backend_test.py
```

## The page in the browser

```sh
sh scripts/check_page.sh             # everything but the looks
sh scripts/check_page.sh save,rules  # some groups
sh scripts/check_page.sh all         # the ten looks too
sh scripts/check_page.sh pictures    # only the pictures, see below
```

This runs `tests/ui/page_test.mjs`. The first run installs the pinned Playwright and the browser. It drives a container with one to five made-up servers through every state, with empty slots, nicknames, Auto start, slow and wrong answers, two people who save at once, sign-in, keyboard, five screen sizes, and the last entry of every list. The looks add contrast (text 4.5 to 1, edges, symbols, and zones 3 to 1) and axe-core. There is no list of known failures.

Four groups run at the same time. `PAGE_JOBS=1` runs them one after the other, for a busy machine. Where Linux lets anybody make a network, each run has one of its own (`unshare`), so several can go at once, also beside the lab. Elsewhere, and for a browser in a container, a second run waits for the first one. Do not run those beside the lab: each network that Docker makes or removes cuts what the browser is loading (`ERR_NETWORK_CHANGED`).

### Firefox, Safari, and newer or older browsers

```sh
PAGE_BROWSER=firefox sh scripts/check_page.sh
PAGE_BROWSER=webkit sh scripts/check_page.sh
PAGE_BROWSER=webkit PAGE_NEWEST=1 sh scripts/check_page.sh   # what people use in half a year
PAGE_BROWSER=firefox PAGE_VERSION=1.41.0 sh scripts/check_page.sh   # an old one
```

- WebKit is the engine of Safari and of every browser on an iPhone. Here it pretends to be an iPhone 13 and an iPad. Playwright's WebKit runs on Debian, Ubuntu, and macOS. On any other Linux the script runs it in Playwright's own container with 4 CPUs and the host's network, and removes the container afterwards.
- `PAGE_NEWEST=1` takes the newest Playwright and its browsers, `PAGE_VERSION` any other from 1.41 on, whose browser always runs in the container. Both go into `build/`. The pinned version stays as it is.
- The full suite on GitHub has all three. Only Chromium has the ten looks, the pictures, and the two long groups `controls` and `walker` there. The weekly look runs these two in the newest version of all three browsers: `flows,controls,walker`.
- Only Chromium can swipe, measure the CPU time of scrolling, and pretend to have a camera in its screen, so these three are not checked in the others. WebKit asks for the two lists of maps a second time whatever `index.html` says, so there the test lets it. `tests/ui/browsers.mjs` holds what else differs.
- The tests open the page at this machine's own address and not at `127.0.0.1`. Over plain http in a home network a browser keeps some functions from a page, such as the clipboard, and on `127.0.0.1` it does not.
- What no test shows: a real iPhone. Its zoom into small fields, its links on numbers, and its way to mark text are checked by the rules they follow, not by seeing them.

The page needs Safari 16.2 (iOS 16.2), Firefox 121, Chrome 111, Edge 111, or a newer one, for `color-mix()` and `:has()` in its stylesheet. `webui/look.js` asks for these two, and an older browser gets a sentence at the top of the page. On 2026-12-24 the tests passed in Chrome 111, Firefox 121, and WebKit 16.4, except for the few that use something from younger browsers themselves. Nobody tried 16.2. Whoever adds something younger to the page changes the check, the sentence in `index.html`, this line, and the one in [INSTALL-UNRAID.md](INSTALL-UNRAID.md#the-page-does-not-open).

### Every control works

The group `controls` brings the page into every state it can be in, with a mouse, with a finger on a phone, and with the keyboard. There it uses each control and looks whether that does what it says: the right request to the right server, a change on the page, words for a screen reader. A control that is covered, that does nothing, or that asks something else fails.

- `tests/ui/promises.mjs` says what each control does, and the scenes in `tests/ui/controls.mjs` are the states. The words on a button count: whatever says `Stop now` has to stop that server now.
- A new button turns the group red until it has a promise and a scene in which it is on the page. This also holds for one without an id.
- `CONTROLS_ONLY="a match" sh scripts/check_page.sh controls` plays only the scenes with these words, and says how long each took. The settings on the three tabs take turns, so not every scene has all of them.

### Would they notice?

`python3 tests/ui/prove.py` breaks a copy of the page in 88 ways that happen in ordinary changes, three at a time (`--jobs`), and expects red. `--only "save bar"` takes those with these words in their name. Run it after a rewrite of the page or of its tests. `--fits` only says which of them no longer fit the code, and `scripts/check_repo.sh` does that every time.

### A clumsy visitor

The group `walker` clicks around at random: double taps, odd words, Back, reloads, other window sizes, a second window that saves in between, servers that change, and answers that come late, wrong, or not at all. After every step nothing may be lost, stuck, too wide, or sent to a server without a press that is meant for it. The normal run has a few fixed walks. New ones, for as long as you like:

```sh
node tests/ui/walker.mjs --minutes 20
```

A walk that fails prints its seed and the steps, as few as still fail, and the command that does them again. A step has ports as `@0`, `@1`, and so on. When the same steps go well the second time, the fault depends on the moment: read the message, it has the place in the script.

### Look at it yourself

`python3 tests/fake_engine.py --servers 5 --password secret --states lobby,match,failed`. Its head lists the states, and it takes changes on its standard input.

## What the page looks like

The groups above press buttons. They do not notice a lost stylesheet rule or a text over another one. So `tests/ui/pictures.mjs` photographs the views in `tests/ui/views.mjs`, on a desktop and on a phone, and compares them with the approved pictures in `tests/ui/approved/`. All ten looks are in there. Without a group, `check_page.sh` does this at the end.

- When a view differs, `build/pictures/` has one picture of it: approved, new, and in colour what is different. The output names the view and the places.
- When it is meant to look like that, approve it, look at the same pictures once more, and commit `tests/ui/approved/`:

```sh
sh scripts/check_page.sh pictures --approve                  # everything that has changed
sh scripts/check_page.sh pictures --approve "lobby,search"   # only these views
```

- Then it opens every view 360 to 2560 px wide, and once more with letters of double size as somebody can set them in the browser, and fails when words or controls lie on others, when words are cut off without three dots, or when something is out of reach. `misplaced()` in `tests/ui/measure.mjs` does that.
- After a new Playwright, new maps, or a new look of the maps, approve everything anew in one go.
- A view with a new state or part of the page is one entry in `VIEWS`. Give it the look that the others have least of. Only views with `wall` show the maps on the wall, so that new map drawings change few pictures.
- The clock, the time zone, the servers, and the fonts are fixed, and the browser draws without the graphics card and without the font settings of the machine. Here and in Playwright's container for Ubuntu 24.04 the pictures are the same to the last pixel. Without the flags in `views.mjs` letters differ by up to 40 of 255.
- `LIMIT` is 5 of 255, as the mean of a block of 16 x 16 pixels. Small text one pixel to the side comes to 13 or more, a hairline that is gone to 10, a button two pixels lower to 24, and a ground that is 6 steps lighter to 7. A smaller change of a colour is not seen, nor what moved up or down by one pixel, because Chromium does that by itself now and then.

## Compare with v1.22

`tests/differential.py` runs the shell script of v1.22 and `warhost/` on the same settings folders, forms, and fake Steams, and compares exit codes, logs, files, downloads, and what Eugen's `entrypoint2.sh` is given. What is meant to differ everywhere stands in `INTENDED`. Its head says what it does not compare. `check_repo.sh` runs it with `--fast`. The whole of it, in the image, where `/bin/sh` is `dash` and everything runs as root:

```sh
docker run --rm --init --network none -v "$PWD:/repo:ro" --entrypoint python3 warhost-lab:local -B /repo/tests/differential.py
```

## Install it as people do

The lab starts its containers with commands of its own. `tests/install/` uses what people use: the form in `templates/warhost.xml` through the code of Unraid's Docker page, and the commands out of the README for plain Docker.

```sh
python3 tests/install/run.py --image ghcr.io/matthewariel/warhost:dev
```

| Check | What an owner gets |
| --- | --- |
| `form` | The form keeps the rules of Community Apps that are public. It needs no Docker and is a part of `check_repo.sh` |
| `unraid-install` | A new install runs the approved command, WebUI opens the page, no game server starts by itself, and settings survive Edit, Apply, Stop, and Start |
| `unraid-update` | A container of 1.22 with the form of then gets the update, moves to five places, and goes back |
| `compose` | The steps of the README, typed as they stand there, with an update, a `down`, and an `up` |

- Each check has a box of its own: a container with a Docker inside, and no way to the internet. `tests/install/unraid/README.md` says what in it is real. It runs privileged, because a Docker in a container needs that.
- The Docker command that Unraid makes of the form stands in `tests/install/approved/unraid.txt`. After a change of the form, run it with `--approve` and look at the difference in git.
- `python3 tests/install/prove.py --image REF` plants mistakes in the form, the README, the compose file, and the image. Each has to turn its check red. A test that could not work does not count.
- `--newest` takes the newest Unraid. The weekly look does that.
- A new step in the README's section "Other Docker hosts" needs a change in the check `compose`, which then says so.

## The script for Windows

`tests/windows/install_test.ps1` loads `windows/install.ps1`, replaces everything that asks Windows, Docker, or the user with stand-ins, and runs the script from start to end: each stop, each warning, a second run, a run after the restart. It needs no Windows:

```sh
docker run --rm -v "$PWD:/w" -w /w mcr.microsoft.com/powershell pwsh -NoProfile -File tests/windows/install_test.ps1
```

`.github/workflows/windows.yml` runs it on GitHub's Windows in Windows PowerShell 5.1 and in PowerShell 7 when one of its files changes. There it also tries the real firewall and the real second window.

`python3 scripts/check_compose.py`, a part of `check_repo.sh`, holds `docker-compose.windows.yml` against `docker-compose.yml`, and its ports against the firewall rules in the script.

### A real Windows in a VM

Before a release that changes the files for Windows, `tests/windows/vm/run.py` does what a person would do: it pastes the install line into Terminal, makes a few typing mistakes, restarts, and sets up five servers. Then it restarts the container, Docker Desktop, and Windows, pulls the plug right after a save, and follows the commands of [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md), up to deleting all settings and putting the copy back.

```sh
python3 tests/windows/vm/run.py --pc HOST --ssh NAME --switch NAME --branch dev --image ghcr.io/matthewariel/warhost:dev
```

`--restarts 20` restarts more often, `--hours 8` adds a night in which all ports have to stay open, and `--only restarts,guide` goes on with a VM that an earlier run has set up. `--help` has the rest.

It needs a VM with Windows 11 in which WSL works, and two ssh names:

- `--ssh` opens PowerShell in the VM as administrator. It has to sign in as the user whose desktop Windows opens by itself after a start.
- `--switch` takes one word and ends with code 0 when it is done: `status` says `shut off` when the VM is off and lists the saved states, each at the start of a line. `start`, `stop` (shut down), and `off` (pull the plug) do what they say, and `back NAME` goes back to a saved state.
- The saved state `clean`, or the one named with `--clean`, is a Windows that never had WSL, Docker, or WARHOST. **`install` goes back to it and throws away everything newer in the VM.** It refuses while the VM is on. Before you save that state, let Windows precompile its .NET files (`ngen.exe executeQueuedItems` in both `C:\Windows\Microsoft.NET\Framework*\v4.0.30319` folders). A fresh Windows does this only when it has been idle for long, and until then each start of PowerShell takes 3 seconds instead of 1.

No game server reaches Eugen or Steam: a firewall rule keeps the containers off the internet, and the run stops before the first server when that rule does not hold. Only the home network and GitHub's image stay open.

Windows' question whether PowerShell may make changes cannot be clicked from a script, so the VM is set not to ask. After a change to that part, try it by hand.

`tests/windows/vm/run_test.py`, a part of `check_repo.sh`, runs all of this against a made-up PC.

## The weekly look at the outside world

Things break without any change of ours. Every Monday `.github/workflows/outside.yml` looks for that with `scripts/outside/`:

| Question | How | What comes of it |
| --- | --- | --- |
| Can WARHOST still read every mod's version, and the WARNO it is made for? | `ask.py` runs WARHOST's own code in the released image against the real Steam | an issue |
| Do our lists have the maps that the packs have? Is a mod hidden or renamed? | DepotDownloader lists the files of each pack without a download | an issue, and a pull request with the new lists (`refresh_lists.py`, `pull_request.py`) |
| Is there a new WARNO? | the titles of Eugen's patch notes in Steam's news feed, such as `v217301: Patch Notes`, and the builds the mods are made for | an issue that names the mods that are behind |
| Is a tool old? | a newer DepotDownloader at once, any other tool when there is a newer one and ours is over 120 days old | an issue |
| Does the page work in the newest Chromium, Firefox, and WebKit? | `check_page.sh flows` with `PAGE_NEWEST=1`. Only a check that fails in two tries counts | an issue for each browser |
| Does a walk with random presses break the page? | `check_page.sh walker --minutes 20` | an issue that you close yourself |
| Does WARHOST install on the newest Unraid? | `tests/install/run.py --newest` with the released image, tried twice | an issue |
| Does the released image stay healthy for an hour? | the lab's suite `soak`, tried twice as well | an issue |

- Nothing is written when all is well. An issue sends a mail only when something new happens, and closes by itself when it is over.
- A question without an answer is asked three times within an hour. Only when it has none in two weekly runs in a row, one issue says so. The same goes for a mod that nobody got to because Steam went away, and for a test that could not work.
- What is known and does not matter stands in `scripts/outside/known.json`, with a reason: `subject` is the word in the last line of the issue's source, `what` a pattern for its facts.
- A red run means that the look itself is broken, and GitHub sends a mail about it. A test that fails gives a yellow warning in the run, and an issue.
- The game server cannot start there. Its program and the script with Eugen's address are empty files in that container.

`python3 -B tests/outside_test.py` runs all of it with stand-ins for Steam, Docker, and GitHub, and is a part of `check_repo.sh`. To ask the real Steam yourself, which takes about three minutes and writes nothing but the file:

```sh
IMAGE=ghcr.io/matthewariel/warhost:latest OUTSIDE_WAITS="" python3 scripts/outside/ask.py build/facts.json
python3 scripts/outside/refresh_lists.py build/facts.json   # changes the lists in this folder
```

## What only a person can check

The lab proves none of these: that Eugen accepts a key, that a real player can join, how the server counts computer players once a person is in, and what the form looks like on Unraid. Before a release that touches them:

1. Update a real container in Unraid. The log says `Connection to match making server validated`.
2. The Docker button opens the page, and Save and restart works there.
3. Find the server by name in WARNO from another network and join it, once without mods and once with a map pack.
4. After a change to players against AI: join such a lobby, and see which side you are on and how many computer players there are.
5. After a template change: add the container from the template on Unraid and look at the form.

## Change a check

- Each check says in one sentence what an owner gets. Describe what WARHOST does, not how, so that the check survives a rewrite.
- Checks about starting, stopping, and mods ask PID 1 with `server.ask()`, as the page's user and over the page's socket. `python3 - state < tests/control_client.py` inside a container does the same by hand.
- Only `tests/lab/page.py` knows the page's addresses and fields, and only `tests/ui/page-object.mjs` its elements and labels. A redesign changes those two and leaves the flows in `tests/ui/flows.mjs` alone. `page.py` keeps `OldPage` for the release that the upgrade checks start from.
- A flow can ask the lab for something that no owner does on a page, such as `lab("everyone leaves")`. The function with that name stands in `tests/lab/checks/browser.py`.
- `rig.server()` is one container with up to five servers. What is about one of them, such as `read()`, `settings()`, `ask()`, `becomes()`, `loaded()`, `game()`, or `play()`, takes its game port, and means the first one without it.
- `logs(port)` has the lines of one server without the `[10401]` in front, `log()` the whole log of the container. Look for Eugen's lines in the first.
- `start()` switches Auto start on for the first server, because a new one waits for a press on Start. `start(fresh=True)` prepares nothing: that is for new installs and for moving over. A container of an old release never gets it.
- `everything()` lists the whole host folder and fails when it does not see a file that has to be there, and `prints()` gives the hash, owner, and time of each file. Use them for "nothing is left behind" and "nothing was changed", so that a check cannot pass because it looked at the wrong place.
- Pages look for other containers only on ports 11400 to 11409. `rig.at_home()` gives a container there, every other one of the lab has a higher port.
- Eugen's real server stops and starts again within a tenth of a second when it is offline, so a flow in the browser may never see `Starting`. Wait for what comes after it.
- If WARHOST asks Steam in another way than `wget` and `DepotDownloader`, teach `tests/lab/fakes/` and the class `Steam` in `tests/lab/rig.py`.
- `tests/lab/fakes/game_stub.py` stands in for the game server where a check needs players. `stub-matches-real` fails when Eugen changes the status file.
- After a rewrite, write the bugs in `tests/lab/prove.py` again for the new code.
