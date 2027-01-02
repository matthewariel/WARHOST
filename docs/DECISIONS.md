# Decisions

What was decided for this repository and still holds, with the reason. Read the index, then only the entry you need. An entry says what binds today. Where a later one changed a part, it names that one. Replaced decisions and one-time events are in [DECISIONS-ARCHIVE.md](DECISIONS-ARCHIVE.md).

A new decision gets an entry at the end and a line in the index. When it replaces an older one, that one moves to the archive with a line that names the new one.

## Index

- 2026-10-09 Wrap Eugen's image: the wrapper writes the settings and runs Eugen's entrypoint; his launch arguments are not copied.
- 2026-10-09 Host networking: no published port; the game port (default `10400`) is forwarded as TCP and UDP.
- 2026-10-09 Keys stay out of git: keys live in Unraid's container settings; samples use placeholders.
- 2026-10-09 Install route for Unraid 7: a template that is not in the Apps tab is copied to the flash drive.
- 2026-10-09 Template icon: `icon.png` is art made for WARHOST, not Eugen's.
- 2026-10-09 Day-to-day commits stay on dev: `main` changes only on an explicit request to publish.
- 2026-10-09 Brand the project WARHOST: the product and container are `WARHOST`; WARNO stays in search terms and text.
- 2026-10-09 Keep scenario and mod catalogs in the README: form descriptions stay short, under 240 characters.
- 2026-10-09 Show the dedicated key in clear text: `Mask="false"`; the log has only its last 4 characters.
- 2026-10-09 Keep the Eugen login in clear text on the form: `Mask="false"` too; the credential review runs only when it is needed.
- 2026-10-09 Stage settings in a private directory: files are written in a mode-`700` folder and renamed; links are not followed.
- 2026-10-09 MIT covers the repository, not the container image: the image has no license label.
- 2026-10-09 Number each publish to main: a release is tagged `vX.YY`; a higher `VERSION` sets the number.
- 2026-10-10 Slop review is a command in a new chat: `/slop-review` reports on what ships and changes nothing.
- 2026-10-10 Empty mod list only fits a base-game map: anything else warns and still starts.
- 2026-10-10 Workshop Version read at container start: DepotDownloader reads `Config.ini` alone; a mod with no known number stops the start.
- 2026-10-10 A stale VERSION does not stop the release: a `VERSION` below the latest tag is ignored.
- 2026-10-10 Branch templates keep separate flash names: `--branch` saves `my-<Name>-<branch>.xml`; `--clean` removes only what belongs to those containers.
- 2026-10-11 No session handoff paste: a new chat starts from the rules, `docs/`, and git.
- 2026-10-11 WebUI is on by default: the form says `true`, under Show more settings; without the variable it is off.
- 2026-10-11 WebUI owns the lobby: name, map, sizes, rule, and mods are not on the Docker form.
- 2026-10-11 The dev template installs a dev image: `dev` names `:dev`; a publish sets `:latest`.
- 2026-10-11 A catalog map keeps its combat rule: a save with the other rule is refused.
- 2026-10-12 Release notes say what changed: written by hand in `scripts/release_notes.py`; no words, no release.
- 2026-10-13 Community Applications is the main install route: Apps, search WARHOST, Install; the flash copy is for `dev`.
- 2026-10-13 Shared agent files for Cursor and Claude Code: one set of rules, subagents, and commands for both tools.
- 2026-10-13 Claude handoff effort is set per task: routine calls use `medium`, `/slop-review` uses `high`.
- 2026-10-13 The image workflow does not set package visibility: `warhost` is set to Public by hand, once.
- 2026-10-14 The publish writes the next release summary before merging: `/publish` does not merge while the text for the next number is missing.
- 2026-10-31 Choosing a map fills a full minimum: Max players, Team size and Minimum players come from the map, and stay editable.
- 2026-11-05 The image installs python3: Eugen's image no longer has it.
- 2026-11-06 Dedicated server status in the log: `-statusfile` gives the log its lobby line.
- 2026-11-08 A README edit does not cut a release: only a change to the server, the form, or the image does.
- 2026-11-08 The Docker button stays a separate edit: host networking stays; Advanced View, WebUI is changed by hand for another WebUI Port.
- 2026-11-10 GitHub account is matthewariel: the image is `ghcr.io/matthewariel/warhost`.
- 2026-11-10 Releases are published as matthewariel: with the secret `RELEASE_TOKEN`.
- 2026-12-21 One moved image at the old name: a single hand-pushed image tells old containers about the new name.
- 2026-12-23 A looked-up mod version is not a pin: every start checks each mod again; only a number WARHOST did not write is kept.
- 2026-12-23 The test lab runs the real server offline: checks say what an owner gets, not how the code does it.
- 2026-12-24 Unraid first, any Linux Docker host too: `docker-compose.yml` and a README section; the image is the same.
- 2026-12-24 The old page stays as a demo: `demo/old/` is the page of v1.22 with a pretend server, and is frozen.
- 2026-12-24 The start code is Python: `warhost/` replaces the shell script and is compared with it case by case.
- 2026-12-24 PID 1 owns everything and the page only asks: Start and Stop, restarts that check first, mod updates on an empty server, one checked socket.
- 2026-12-24 The page only passes on: no rights and no rules of its own; one sign-in covers all servers.
- 2026-12-24 What passes by itself needs nobody, and what is unclear stays off: a taken port and a full disk are waited out; an unreadable `warhost.json` means that Auto start is off.
- 2026-12-24 Nothing gets a name before it is tested: build once, run the lab on that image, then move `:dev` or `:latest`.
- 2026-12-24 The guides say what a host does, and nothing else: the flash-drive commands are only in the install guide; the page's password is an optional, masked field.
- 2026-12-24 One page for all servers, drawn by us: up to five servers, our own map drawings, five looks, and nothing saved over somebody else's changes.
- 2026-12-24 What can wait for the last player does, and every mod is looked up when somebody looks: a restart can wait for an empty server; the lists carry the game build of each mod.
- 2026-12-24 Icon and banner: our own drawings, a Hind over a sunset with server drawers, and an Apache for the NATO look.
- 2026-12-24 Zones have the colour of the side that starts closer, and a front line shows the middle of the map.
- 2026-12-24 What changes outside is looked for every week: issues and a pull request say so, nothing is written when all is well, and the image is built again every 30 days.
- 2026-12-24 The page works in the browsers of the last three years: tested in Chromium, Firefox, and WebKit; an older one gets a sentence.
- 2026-12-27 One container runs all five servers: one form, one page, one port to remember; a second container is only for a second Eugen login.
- 2026-12-27 The Settings Folder holds a folder for each server, and old ones run on unchanged: `/mnt/user/appdata/warno`; moving over changes one field and copies nothing.
- 2026-12-27 Auto start alone decides what starts with the container: off for a new server, on for one from before 1.30; Start and Stop do not change it.
- 2026-12-27 The example never starts by itself: a new install shows one server to set up, and it is off.
- 2026-12-27 The first lobby is Airport 3v3: a map of the game itself that many know; 6 players, teams of 3, and still 2 to start.
- 2026-12-27 The page starts in dark: Signal in dark on a first visit, whatever the device prefers; light and "Same as my device" stay one click away.
- 2026-12-28 `dev` gets the short tests, `main` the full suite: `:dev` moves a few minutes after a push; the full suite runs once before a release.
- 2026-12-28 The server name is changed at the top: a pencil or a double click, and a check mark that saves the name alone.
- 2026-12-28 WARHOST looks up the public address: Public WAN IP is empty and under Show more settings; Amazon and Cloudflare are asked; a new address restarts an empty server.
- 2026-12-27 Nicknames are private: only the page shows them, never Eugen's server, the log, or the text people copy to join.
- 2026-12-27 Each server runs in a folder of links: `/run/warhost/<port>/` leads to the program and to the owner's files; nothing is copied.
- 2026-12-27 The clean-up counts every folder in use: a container with the folder above uses all servers in it.
- 2026-12-30 Installs are tested with Unraid's own code: fetched at a fixed version, never in this repository; the general part has no repository of its own.
- 2027-01-02 Saved means on the disk: the page answers when a power cut can no longer take the change back.
- 2027-01-02 WARHOST on Windows: Docker Desktop with published ports, settings in a volume, and one script for install, update, and repair.

## 2026-10-09 — Wrap Eugen's image

**Decision:** WARHOST writes the settings and then runs `/server/entrypoint2.sh` from Eugen's image. This repository does not copy his launch arguments. It adds one, `-statusfile`.

**Reason:** Game updates should come from `eugensystems/warno` and need no edit here.

## 2026-10-09 — Host networking

**Decision:** The template uses `<Network>host</Network>` and publishes no Docker port. Operators forward `EXPOSEDPORT` as TCP and UDP. The default is `10400`.

**Reason:** [Eugen recommends host networking](https://hub.docker.com/r/eugensystems/warno) and needs both protocols. `10400` is this template's choice, not Eugen's.

## 2026-10-09 — Keys stay out of git

**Decision:** Dedicated keys belong in the container settings on the server. `.gitignore` has `login.ini` and `/settings/`. Samples keep placeholders.

**Reason:** A key committed once stays in the history after it is deleted.

## 2026-10-09 — Install route for Unraid 7

**Decision:** The template XML goes to `/boot/config/plugins/dockerMan/templates-user/my-<Name>.xml` and is picked under Add Container, Template, User templates. The Community Applications `private/` folder is the alternative. Since 2026-10-13 this is the route for `dev` only.

**Reason:** Unraid 6.10 [removed the Template Repositories field](https://forums.unraid.net/topic/112170-allow-template-repositories-to-be-hosted-from-other-sources/), so a URL cannot be pasted any more. The dropdown shows the file name without `my-`, and Unraid itself saves `my-<Name>.xml`.

## 2026-10-09 — Template icon

**Decision:** `icon.png` is the icon in Unraid and Community Applications, loaded from its raw URL on `main`. Since 1.30 it is the drawing described under "Icon and banner".

**Reason:** Eugen's [Terms of Use](https://eugensystems.com/terms-of-use/) grant no trademark license, and no free logo kit was found.

## 2026-10-09 — Day-to-day commits stay on dev

**Decision:** Commits go to `dev`. `main` changes only when the maintainer explicitly asks to publish. Community Apps reads the template, icon, and `ca_profile.xml` from `main`, and `:latest` is built from `main` only.

**Reason:** `main` is what strangers install, and Unraid offers its image as an update.

## 2026-10-09 — Brand the project WARHOST

**Decision:** The product, the Unraid `<Name>`, the repository, and `templates/warhost.xml` are called WARHOST. WARNO stays in the overview, `<ExtraSearchTerms>`, the README title, and the text.

**Reason:** `<Name>` is also the container name and allows no spaces. Community Applications searches `<ExtraSearchTerms>` too, so people who look for WARNO still find it.

## 2026-10-09 — Keep scenario and mod catalogs in the README

**Decision:** Scenario IDs and the named mods live in `README.md`. Field descriptions are one or two sentences. `scripts/check_repo.sh` refuses more than 240 characters or a `br` tag.

**Reason:** Unraid prints each description under its field, where a list of IDs was a wall of text.

## 2026-10-09 — Show the dedicated key in clear text

**Decision:** `EUGEN_DEDICATED_KEY` uses `Mask="false"`. There is no Key last 4 field. The key never enters git, and the start line names only its last 4 characters.

**Reason:** `Mask="true"` hides the whole value ([CreateDocker.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/CreateDocker.php), read 2026-10-09), and the edit page is how an operator tells servers apart. A second field had to be typed by hand and could stop a start.

## 2026-10-09 — Keep the Eugen login in clear text on the form

**Decision:** `EUGEN_LOGIN` uses `Mask="false"` like the key. Clear text on those two fields is accepted, because the Docker edit page is an admin screen. Login and key never enter git, samples, issues, or chat. `credential-reviewer` runs only for `/credential-review`, or when a change writes, logs, templates, or documents the login, the key, or `login.ini`.

**Reason:** Masking the login would hide it on the screen that already shows the key. A review at every change would audit unrelated edits.

## 2026-10-09 — Stage settings in a private directory

**Decision:** Settings are written in a mode-`700` folder `.warhost-stage.*` in the settings folder and renamed into place. A link at `login.ini`, `variables.ini`, or `params_for_ai.json` is replaced and not followed, and a directory there stops the start. After `SIGKILL`, a crash, or a power loss such a folder can stay until the next start that holds the lock. That leftover is accepted. `WRITE_CONFIG=false` rewrites nothing and still sets `login.ini` to `600`.

**Reason:** A fixed temporary name can be a planted link. Clearing leftovers without the lock could delete another container's folder.

## 2026-10-09 — MIT covers the repository, not the container image

**Decision:** `LICENSE` is the standard MIT license for the files of this repository. The template's `<License>` and `<ReadMe>` are the raw files on `main`. The image leaves `org.opencontainers.image.licenses` unset.

**Reason:** Community Apps [requires an OSI license](https://ca.unraid.net/submit/help) for the repository and treats image licenses as separate. Docker Hub states no license for `eugensystems/warno` (read 2026-10-09), so an MIT label would claim something about Eugen's part.

## 2026-10-09 — Number each publish to main

**Decision:** A publish gets a git tag and a GitHub release, starting at `v0.90` and adding one to the two-digit minor part (`v0.99`, then `v1.00`). A higher `VERSION` file sets the number (`1.0` is `v1.00`). A commit that has a version tag keeps its lowest one. A rebuild for a new image of Eugen keeps the number. "A README edit does not cut a release" says which pushes count, and "Nothing gets a name before it is tested" how the image gets the number.

**Reason:** Publishes are occasional snapshots of `dev`, and the number tells them apart.

## 2026-10-10 — Slop review is a command in a new chat

**Decision:** `/slop-review` reads what the repository ships as a moderator, a first-time installer, a security-minded homelabber, a WARNO host, and an editor would. It runs in a new chat on the model the maintainer picks, starts none of this repository's subagents before its report is written, and stops there. It applies only the findings the maintainer names.

**Reason:** The question is whether the text reads like reviewed work. The chats that wrote it, and the subagents, share its assumptions. The report is long, and the apply step needs it in the same chat.

## 2026-10-10 — Empty mod list only fits a base-game map

**Decision:** With an empty `ModList` the wrapper warns when Map is not a base-game scenario ID from the README, and starts. Tags without a mod get a note and are still written.

**Reason:** Only base-game maps run for players without a mod. Some Workshop IDs start with `_` as well, so the list decides and not the name. Tags are labels in the server browser and load nothing.

## 2026-10-10 — Workshop Version read at container start

**Decision:** Before the server starts, every bare Workshop id becomes `id/Version`. Steam's `time_updated` decides whether `Config.ini` is read again. DepotDownloader 3.4.0, pinned by SHA-256 and without a Steam account, fetches that file alone. When Steam cannot be reached the last known number is used with a warning, and without any the server does not start. A number typed by the operator is a pin. "A looked-up mod version is not a pin" (2026-12-23) says how the two are told apart.

**Reason:** A client joins only when the number equals the mod's `Version`, and the server logs nothing about the ones it refuses. Red Dragon went from 15 to 27 within a day. Steam's public details have no `Version`. `steamcmd` has no file filter and would fetch 9 GB to read one line. A folder from a gaming PC was rejected, because the server stands alone. `ModGenVersion` is not the number clients compare.

## 2026-10-10 — A stale VERSION does not stop the release

**Decision:** A `VERSION` file below the latest tag is ignored, and the latest tag gets one step more. The workflow never pushes a commit.

**Reason:** The workflow reads the file and does not write it, so it falls behind after each publish without a number. That stopped [a release on 2026-10-10](https://github.com/matthewariel/WARHOST/actions/runs/38097617043).

## 2026-10-10 — Branch templates keep separate flash names

**Decision:** `scripts/print_template_fetch.sh --branch` saves the branch of `<TemplateURL>` as `my-<Name>.xml` and any other as `my-<Name>-<branch>.xml`, each as its own paste. `--clean` removes the containers `<Name>` and `<Name>-dev`, their autostart lines, their template files, and their settings folders under `/mnt/user/appdata/warno/<port>/settings`. It removes the image only when no container uses it, and leaves a folder that another container uses, see "The clean-up counts every folder in use" (2026-12-27).

**Reason:** One combined paste installed every branch while one was being tested. The settings folder holds the login and key, so a clean slate removes it.

## 2026-10-11 — No session handoff paste

**Decision:** There is no `/handoff`. A new chat starts with the task. An unfinished goal is written to `docs/ROADMAP.md` during the work.

**Reason:** Git and the docs already hold the state, and a pasted check result is stale.

## 2026-10-11 — WebUI is on by default

**Decision:** `WEB_UI` is `true` on the form. Since 2026-12-27 it is under Show more settings. Without the variable the wrapper leaves the page off.

**Reason:** A new container should serve the page. One that does not name the variable should not gain a listener. Since one container runs five servers, nobody can set them up without the page, so the switch is out of the way of a new owner.

## 2026-10-11 — WebUI owns the lobby

**Decision:** The Docker form holds the settings folder, login, key, public address, ports, WebUI, and Write Config From Form. Server name, map, player counts, combat rule, and mods are edited on the page. A missing `variables.ini` is written once: `WARHOST - Default Server Name`, `_3x3_Airport_3vs3_CONQ`, 6 players, minimum 2, teams of 3, Conquest, no mods. An existing one is kept. Lobby variables of an old container are ignored, and the log says so. There is no button that resets to the form.

**Reason:** The page cannot write the Unraid template, so the form and the page cannot update each other. A name set on the form was ignored after the first start.

## 2026-10-11 — The dev template installs a dev image

**Decision:** `dev` publishes `ghcr.io/matthewariel/warhost:dev`, and the template on `dev` names it. A publish to `main` sets `<Repository>` to `:latest` before the merge. `scripts/check_repo.sh` checks the tag for the current branch.

**Reason:** The dev template and the released image did not fit together, so testing the form needs the image of the same branch.

## 2026-10-11 — A catalog map keeps its combat rule

**Decision:** A scenario of the lists can only be saved with its own combat rule. A map that is not in the lists takes either.

**Reason:** Each scenario ID is one mode.

## 2026-10-12 — Release notes say what changed

**Decision:** Each GitHub release says what a host would notice, with the compare link at the end. The texts are in `scripts/release_notes.py`. A version without a text is not published.

**Reason:** GitHub's generated notes were only the link, and commit subjects name test files and agent setup.

## 2026-10-13 — Community Applications is the main install route

**Decision:** README and install guide start with the Apps tab. The commands of `scripts/print_template_fetch.sh` stay for the `dev` template and for a template change the Apps tab does not have yet. `scripts/check_repo.sh` requires them in both documents.

**Reason:** The listing is published (maintainer, 2026-10-13), and that is the route a first-time installer expects.

## 2026-10-13 — Shared agent files for Cursor and Claude Code

**Decision:** `CLAUDE.md` is the one always-on file. Subagents live in `.claude/agents/`, commands in `.claude/skills/`. `.cursor/commands/` has only what needs Cursor. One `reviewer` runs once per batch. Cursor hands work to Claude through `scripts/ask_claude.sh`, as often as `.cursor/rules/cursor-to-claude.mdc` says. Claude Code never commits, and `.claude/settings.json` denies it.

**Reason:** Cursor loads [these files too](https://cursor.com/docs/rules.md), so nothing exists twice. Three reviewers read the same diff three times.

## 2026-10-13 — Claude handoff effort is set per task

**Decision:** Each task in `cursor-to-claude.mdc` has an `effort` from `low` to `max`, which `scripts/ask_claude.sh` passes on. Routine tasks use `medium`, `/slop-review` uses `high`.

**Reason:** The model name does not say how long it thinks, and Max can use 3.5 times as much as Medium or more.

## 2026-10-13 — The image workflow does not set package visibility

**Decision:** Package visibility is set in GitHub's package settings and not by the workflow.

**Reason:** GitHub's [REST API](https://docs.github.com/en/rest/packages/packages) has no call for it (read 2026-10-13), and Unraid pulls without signing in.

## 2026-10-14 — The publish writes the next release summary before merging

**Decision:** When a push will be a release, its text is in `scripts/release_notes.py` before the merge. `/publish` checks that with `release_scope.py`, `next_version.py`, and `release_notes.py --tag`.

**Reason:** A [release failed on 2026-10-14](https://github.com/matthewariel/WARHOST/actions/runs/38515026308) because nobody had been asked for the text.

## 2026-10-31 — Choosing a map fills a full minimum

**Decision:** Choosing a map sets Max players, Team size, and Minimum players to the scenario's own numbers. All three stay editable. The first lobby keeps its minimum of 2.

**Reason:** The minimum starts the countdown. It had stayed at 2 for every map, also for a 10v10.

## 2026-11-05 — The image installs python3

**Decision:** The Dockerfile installs Debian's `python3`. Since 1.30 it also names `wget`, the certificates, and the time zones, which Eugen's image has today.

**Reason:** Eugen's image of 2026-11-04 came without `python3` and [broke the build](https://github.com/matthewariel/WARHOST/actions/runs/42047508017).

## 2026-11-06 — Dedicated server status in the log

**Decision:** The wrapper adds `-statusfile`, reads `Timestamp`, `GameState`, and `NbPlayersAndIA`, and prints a line when it changes and again every 5 minutes. An operator's own `-statusfile` stays. `GameState` `0` is the lobby, any other number is printed as it is. `.warhost-status.log` keeps the lines, up to 1 MB and one older file. An old status file is removed before a start. RCON stays off. Since 1.30 the status file itself is inside the container.

**Reason:** Eugen's [status file](https://hub.docker.com/r/eugensystems/warno) is the documented way to see whether a match is going on.

## 2026-11-08 — A README edit does not cut a release

**Decision:** A push to `main` gets a number only when something differs from the latest version tag that a host runs or sees in Unraid. `scripts/release_scope.py` holds the list and prints `release` or `skip`. Docs, tests, scripts, samples, and agent files alone give no release. `/publish` runs it with `--publish` after the template names `:latest`.

**Reason:** Two edits of the README on GitHub each started a release that failed for want of a text.

## 2026-11-08 — The Docker button stays a separate edit

**Decision:** Host networking stays, and `<WebUI>` stays `http://[IP]:[PORT:11400]/`. A container with another WebUI Port than `11400` needs the same number in the Advanced View WebUI box, and the form says so. The log names the page's address in the home network, never `EXPOSEDIP`. Unset, `WEB_PORT` is the Game Port plus 1000. A value that is no port, or equals the Game Port, means no page, and the servers still start.

**Reason:** Unraid rewrites `[PORT:n]` only for a port mapping ([DockerClient.php](https://github.com/unraid/webgui/blob/master/emhttp/plugins/dynamix.docker.manager/include/DockerClient.php), read 2026-11-08). With a bridge every server would need equal numbers on both sides for TCP and UDP, and the check for a used port would not see the host. The container cannot read what the button says.

## 2026-11-10 — GitHub account is matthewariel

**Decision:** The image is `ghcr.io/matthewariel/warhost`, `:latest` from `main` and `:dev` from `dev`. The workflow takes the owner from the repository. A container that still names `ghcr.io/suchamoneypit/warhost` has to be edited.

**Reason:** The account was renamed, and the container registry does not redirect the old name.

## 2026-11-10 — Releases are published as matthewariel

**Decision:** The GitHub release is created with the `RELEASE_TOKEN` secret, a token of `matthewariel` for this repository with Contents and Workflows read and write. A token of another account stops the release. The tag carries that account's noreply address and is pushed with the workflow's own credential. A release that is already public is left as it is. Since 1.30 a missing secret no longer stops the release: it is published as `github-actions` with a warning.

**Reason:** GitHub names the [author of a release](https://docs.github.com/en/rest/releases/releases#create-a-release) after the token. A push with the workflow's credential starts no other workflow.

## 2026-12-21 — One moved image at the old name

**Decision:** `moved/` builds today's image with a notice at the top of the log that names the new image and the steps in Unraid. It is pushed by hand, once, as `ghcr.io/suchamoneypit/warhost:latest`, from an account of that name that the operator holds. No workflow publishes it. On 2026-12-23 it had not been pushed yet.

**Reason:** A container on the old name shows no update. Whoever holds the free name could publish an image that such containers pull. Keeping the old name updated would need a second account's token for good.

## 2026-12-23 — A looked-up mod version is not a pin

**Decision:** A number in `variables.ini` is followed when `warhost-workshop-versions.txt` holds the same one without the word `pin`. Any other number is the operator's pin. It stays, and its current Version is looked up only to warn.

**Reason:** Every start took the number written by the last one for a pin, so a mod was looked up once and never again. A live server still had Ramstein 9 while Steam had 14. The file already knew who wrote the number, and v1.20 can still read it.

## 2026-12-23 — The test lab runs the real server offline

**Decision:** `scripts/lab.sh --image REF` runs an image with Eugen's real server, the placeholder login, and a fake Steam, on a network without a way out, and drives the page in a real browser. What knows the page sits in `tests/lab/page.py` and `tests/ui/page-object.mjs`. A check that WARHOST fails today can be marked `known_broken`, which turns red when it starts to pass. Since 2026-12-24 the release suite has to pass before a publish.

**Reason:** The other tests never start the game server, so they missed mods that stopped updating and names that end it. Checks that do not know the code can judge an old and a new version alike.

## 2026-12-24 — Unraid first, any Linux Docker host too

**Decision:** The repository ships `docker-compose.yml` for Docker without Unraid, with the same image, host networking, and ports. One service runs all five servers, with their folders in `./warhost`. Unraid stays the platform WARHOST is made for and tested on.

**Reason:** Nothing in the image needs Unraid. The file was started on a Linux machine with a closed network and the placeholder login on 2026-12-24.

## 2026-12-24 — The old page stays as a demo

**Decision:** `demo/old/` holds the page of v1.22 as plain files that run without a server. It is not maintained and not part of the image, and nothing links to it. The demo of today's page is beside it in `demo/new/` and follows each release. Both are for GitHub Pages.

**Reason:** 1.30 replaces the whole page, and two demos show the change better than a description.

## 2026-12-24 — The start code is Python

**Decision:** `entrypoint-unraid.sh` keeps its name and only starts the package `warhost/`, standard library only, as PID 1. For the same form and folder it does what v1.22 did, and `tests/differential.py` compares the two. The differences that are meant: a stop works at every moment, a dead game server is named in the log, a Steam that hangs costs one start at most 75 seconds, a save during the mod lookup is kept, and port numbers with a leading zero are decimal.

**Reason:** Start and Stop, mod checks while the server runs, and a page with sign-in need a parent that outlives the game server and can wait for several things at once. The shell script was deaf to `docker stop` while it waited. An idle server cost 6.8 % of a core with v1.22 and 0.4 % with this code on the same machine.

## 2026-12-24 — PID 1 owns everything and the page only asks

**Decision:** `warhost/` starts and stops Eugen's server any number of times, and the page is its child. They talk over one socket with a fixed list of commands ([CONTROL.md](CONTROL.md)). "Stopped" is a normal state. Whether a server is stopped after a restart of the container is up to "Auto start alone decides" (2026-12-27). A refused start or a crash never takes the page away. Save and restart looks up and writes everything before the old server goes down. While the server runs, Steam is asked about every 30 minutes, and an empty server restarts for a newer mod: not twice for one Version within 24 hours, at most 6 times in 24 hours, never with somebody in it, and never with computer players. Follow or pin is an explicit choice on the page.

**Reason:** The owner keeps up to five prepared servers and runs one or two. A mod that could not be looked up used to stop the container and with it the page that could switch it off. The page faces the network, so it can only send words that PID 1 checks. A server on an old mod number refuses every player in silence. Eugen's status file counts computer players like people, so WARHOST does not guess there.

## 2026-12-24 — The page only passes on

**Decision:** The page's backend runs as `warhost-web` or not at all. It checks who asks and passes the request to PID 1. With `WEB_PASSWORD` it gets a check value and a cookie key through a pipe. The key comes from the password and the Eugen key, so containers that share both accept each other's cookie, and no sign-in is stored. Without a password it answers only to names of a home network. A request without an answer is reported as unknown, never as failed. Since "One container runs all five servers" (2026-12-27) nothing is passed on to other containers.

**Reason:** The page is the only part strangers can reach. Without a password any website the owner visits could reach it through a name that points to his address. The page may write nowhere, and `/run` is lost with every update.

## 2026-12-24 — What passes by itself needs nobody, and what is unclear stays off

**Decision:**

- A taken game port and a full disk are looked at every 30 seconds, and the server starts once that is over.
- "When everyone has left" counts only reports from after the press.
- A `warhost.json` that cannot be read means that Auto start is off, and a copy is kept. "Auto start alone decides" (2026-12-27) says what a missing one means.
- A save writes only what the owner changed. Quotes, decks and mods the page cannot show, and other values of `CoopVsAI` stay. One exception: every save repairs a lobby against AI with decks on one side only.
- A pin set on the page is marked in `warhost-workshop-versions.txt` at once, so that one place says what a pin is.
- A name as Public WAN IP is a warning, because an update must not stop a server that ran. Leading zeros in an address are taken as the plain number.

**Reason:** After a reboot at night nobody presses Start. A stopped server that starts by itself takes one of the five places of the key and surprises its owner, while one that stays off says why on its page. The page shows less than Eugen's server reads, and writing back what it shows had turned 6 players into 20 and removed mod lists.

## 2026-12-24 — Nothing gets a name before it is tested

**Decision:** `rebuild-image.yml` pushes an image by digest only, runs the tests on it, and then moves `:dev` or `:latest`. Which tests: see "`dev` gets the short tests, `main` the full suite", 2026-12-28. A release is a draft until its image has the number, and `:latest` moves last. The daily run builds the released commit on Eugen's new image and keeps the number. Each image that reaches `:latest` also gets a name with the day that never moves. A red daily run keeps one issue up to date. `scripts/pipeline/plan.py` alone decides whether there is anything to do. [RELEASING.md](RELEASING.md) has all cases.

**Reason:** Every push and every new image of Eugen used to reach all servers without the game server having been started once. The commit and build time in the labels decide what is newer, so that an old job started again takes nothing back. GitHub would by default cancel waiting runs, a release among them, so the workflow uses `queue: max`.

## 2026-12-24 — One page for all servers, drawn by us

**Decision:** The page shows all five servers of its container ("One container runs all five servers", 2026-12-27), each with its own Start or Stop, and one of them in full. Maps are sheets drawn by us from the game's map data, with zones, their values, and both starting sides. A map without a sheet is a sketch that says so. No picture from the game is in the page, the repository, or the image. It is standard HTML, CSS, and JavaScript modules, without a framework, a build step, or anything from the internet. When somebody else has saved meanwhile, the page shows both sides and the owner chooses. Players against AI has no number for people or computer players.

**Reason:** The owner mostly has all servers stopped and starts one of a few prepared ones. He knows a map by its look and wants its zones. The home network may have no internet, and somebody else must be able to take the page over. Eugen's server has no number of computer players and fills the whole lobby, and the page of v1.22 offered numbers that did not do what they said ([EVIDENCE.md](EVIDENCE.md#computer-players-on-the-real-server)).

## 2026-12-24 — The guides say what a host does, and nothing else

**Decision:** `README.md` and `docs/INSTALL-UNRAID.md` are for people who run a server. They say each fact once and leave out internals and what older versions did. The flash-drive commands are only in the install guide. The form has **WebUI Password** (`WEB_PASSWORD`) right after WebUI Port: optional, empty, and masked.

**Reason:** The same port rules stood in the form, the README, and the guide several times. The password is masked although the Eugen key is not, because nobody has to compare it between servers. A default would be the same on every new server.

## 2026-12-24 — What can wait for the last player does, and every mod is looked up when somebody looks

**Decision:** A restart, with or without a save, can wait until everyone has left, like a stop. PID 1 looks at the settings only then, and a restart that cannot be made leaves the server running and says why. PID 1 also asks Steam about all mods of the lists when the page needs them, at most once in 30 minutes, also for a stopped server. `scenarios.json` has the game build of each mod (`BUILT_FOR` in `webui/make_catalog.py`), so the page can say at once that a pack needs an older WARNO.

**Reason:** Without it an owner had to come back and catch the empty moment to change the map. A pack for an older WARNO was only named after the server had started with it, when friends were already failing to join, and seven of eight mods said "Not known yet". A stopped server still asks nobody by itself.

## 2026-12-24 — Icon and banner

**Decision:** The icon is a Mi-24 in front of a sunset whose lower half is a stack of servers: `icon.png` for Unraid and `webui/icons/default.svg` for the page. The page's Chart look has the same picture with an AH-64 (`webui/icons/chart.svg`). The README has a banner, `docs/images/banner.png`. All are WARHOST's own drawings, made from code. Nothing in them comes from the game.

**Reason:** The maintainer picked them from several rounds of drafts. Unraid shows an icon at about 48 pixels, so the helicopters are simple shapes with a few strong details.

## 2026-12-24 — Zones have the colour of the side that starts closer

**Decision:** On the map drawings a zone is blue when at least 90 % of it is closer to a start of NATO, red when it is closer to one of PACT, and black in between. A double line, blue and red, runs where both sides are equally far. `webui/js/sheet.js` works this out from the start areas in `webui/maps/index.json`. Since 2026-12-27 it measures to the nearest edge of an area, not to its middle.

**Reason:** The maintainer wants to see at a glance where the middle is and who has which half. The game's files say where each side starts, but not whose half a zone is in. The distance is as the crow flies, so a river or a lake can still make a zone harder to reach than it looks. A start is often a strip along a whole edge of the map, and troops set out from anywhere in it. Measured from the middle of the strip, 97 of 2,230 zones on 54 setups had another colour, and 9 of them that of the enemy.

## 2026-12-24 — What changes outside is looked for every week

**Decision:** A weekly run asks Steam with the released image's own code, compares the map packs with our lists, and looks for a new WARNO, old tools, and faults of the page in the newest browsers. Each subject has one issue, assigned to the maintainer, that closes by itself. A change of our lists comes as one pull request into `dev`. The daily run builds the released code again when its image is 30 days old, and the `Dockerfile` upgrades Debian's packages in Eugen's image. How it works is in [TESTING.md](TESTING.md#the-weekly-look-at-the-outside-world) and [RELEASING.md](RELEASING.md#while-you-are-away).

**Reason:** The maintainer plays WARNO in phases and may be away for months. Until now only a new image of Eugen was noticed. The version of WARNO comes from the titles of Eugen's patch notes, because Steam's public version check (`UpToDateCheck`) does not know WARNO, asked on 2026-12-24. A tool that is the newest there is counts as good however old it is: DepotDownloader 3.4.0 is from May 2025 and has no successor yet. Without the upgrade a monthly build changes next to nothing: on 2026-12-24 the `:dev` image of the same day had 21 packages with a newer version in Debian 13, OpenSSL and the C library with security fixes among them, all from Eugen's image.

## 2026-12-24 — The page works in the browsers of the last three years

**Decision:** The page needs Safari 16.2, Firefox 121, Chrome 111, Edge 111, or a newer one. An older browser gets a sentence at the top of the page and no other help. Every push runs the page test in Chromium, Firefox, and WebKit, over plain http and not on `127.0.0.1` ([TESTING.md](TESTING.md#firefox-safari-and-newer-or-older-browsers)).

**Reason:** `color-mix()` and `:has()` set these versions, and rewriting the stylesheet without them would help almost nobody. Most phones that open the page are iPhones or Android, and until now only Chromium was tested, on an address where a browser allows more than in a home network.

## 2026-12-27 — One container runs all five servers

**Decision:** One container runs up to five of Eugen's servers, each with its own game port, folder, lock, and engine. There is one form, one page on one WebUI Port, one password, and one log, in which each line has the game port of its server. The game ports are `EXPOSEDPORT` and the four after it. A server that exists keeps its own. What goes wrong in one server ends there. A second container is only for a second Eugen login. There is no volume for a game library. This replaces "One container per server", "Several servers on one host", and "Each server has a WebUI Port".

**Reason:** One login and key never give more than five servers, so a limit of five per container costs nobody anything. Five containers meant five times the same login, key, and address, five numbers to keep apart, and five updates. The page showed all of them as one already. The price is that a restart or an update of the container stops all five.

## 2026-12-27 — The Settings Folder holds a folder for each server, and old ones run on unchanged

**Decision:** The template's folder is `/mnt/user/appdata/warno`, still at `/server/settings`. Servers are in `<port>/settings/` below it, and `<port>/` works, too. A folder that holds the files of one server itself, as before 1.30, runs that one server as it did, and the page says which field to change for five. Several containers become one by changing that one field and stopping the others. WARHOST copies and moves nothing. The port in `warhost.json` counts more than the name of the folder. When two folders have the same one, the folder named after it is the server and the other one is a copy, so a backup beside a server never keeps it from starting. `warhost-servers.txt` marks a folder for many. This replaces "Settings folder path includes the game port".

**Reason:** The old path had the port in it, so the folder above already has every server in the right shape. An update must not change what runs, and Unraid keeps the old form anyway. Without the marker, the files that 1.22 leaves when somebody goes back and forgets the field would hide five servers. The other way round, somebody changes the field before the update, and 1.22 makes a server with the default name at the top. That one is not used either when the container's own server is in a folder below, or the owner would find a stranger online and none of his own.

## 2026-12-27 — Auto start alone decides what starts with the container

**Decision:** Each server has Auto start, off for a new one. It is the only thing that decides whether the server starts with the container. Start and Stop never change it. A server from before 1.30 gets it on at its first start with 1.30, and that is written down at once. A server in a folder for many without the mark gets it off, and so does one whose `warhost.json` cannot be read. Without a page the server on the first game port always runs.

**Reason:** It works like Unraid's own Autostart, which every owner knows. Before, a server came back as it was left. So one that was stopped for an evening stayed off for good, and one that was started for a test came back after every update.

## 2026-12-27 — The example never starts by itself

**Decision:** A new install shows one server with the first lobby and the mark `example`. It is off after every start of the container, until the owner saves or starts it. The other four places are empty. A new server in one of them starts out as the same example.

**Reason:** WARNO's server list would fill with servers called `WARHOST - Default Server Name` that nobody plays on, and each would take one of the five places of a key. An example shows more than an empty page.

## 2026-12-27 — The first lobby is Airport 3v3

**Decision:** The example on a new install, and a new server in an empty place, start with `_3x3_Airport_3vs3_CONQ`: 6 players, teams of 3, a minimum of 2, no mods. Before it was `_2x2_Hesse_2vs2_CONQ` with 4 players. Settings that are there already stay as they are.

**Reason:** The maintainer wanted a map that players know, and none from a mod. Eugen counts Airport among the [popular maps](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1783872411973721) (2024-11-21). The maps of the Tropic Storm expansion are not for a default, because only its owners can host them.

## 2026-12-27 — The page starts in dark

**Decision:** A first visit shows Signal in dark, whatever the device prefers. Light and "Same as my device" are under Appearance, and a choice is remembered in that browser.

**Reason:** The maintainer wants dark as the default, because that is what most players choose. Before, the page followed the device.

## 2026-12-28 — `dev` gets the short tests, `main` the full suite

**Decision:** A push to `dev` runs the repository check, the main groups of the page in Chromium, its pictures, and the lab's suite `quick` on the new image. Then `:dev` moves. The full suite, the planted faults, and a review come before a push to `main`, once for everything together, or when somebody asks. The way to `:latest` is unchanged, and new images of Eugen always go through the full suite.

**Reason:** Three small changes to the page took 40 minutes on 2026-12-28, 30 of them waiting for tests. Then `:dev` waited for another 15. The owner tries `:dev` himself, and its faults reach nobody else.

## 2026-12-28 — The server name is changed at the top

**Decision:** The bar at the top has a pencil beside the server name, and a double click works too. A check mark saves the name alone, and a cross keeps the old one. "Name it" on the example opens the same field. The box for the nickname says that players do not see it, and what the server is called for them.

**Reason:** The nickname was the large field under the map, and the server name one of twelve match rules, so it was easy to type the name for the players into the wrong field. The field on the Match rules tab stays, because the name belongs to the settings that are saved together.

## 2026-12-28 — WARHOST looks up the public address

**Decision:** Public WAN IP is optional, empty, and under Show more settings. WARHOST asks `checkip.amazonaws.com`, and `ipv4.icanhazip.com` when that does not answer or says a new address, before a start and every 10 minutes while a server runs. After a change an empty server restarts by itself. An address on the form counts as it is, and then nobody is asked, so containers from before 1.30 go on as they were.

**Reason:** Everybody had to look the address up on another page, and most home connections get a new one now and then. Then nobody could join until the owner had changed the form. The image has all it needs for this. Two services of large companies mean that one can be away: Amazon runs the first, and Cloudflare the second [since 2021](https://major.io/p/a-new-future-for-icanhazip). Both learn no more than any website does. The field stays for a VPN, for two internet connections, and for networks that block both.

## 2026-12-27 — Nicknames are private

**Decision:** An owner can give each server a nickname of up to 40 characters. Only the page shows it. It never gets to Eugen's server, the log, `/api/hello`, the text people copy to join, or the drafts in the browser. Marks that turn the direction of writing are refused.

**Reason:** Owners want to tell their servers apart in words of their own, and the server name is for players. The page for signing in is open to everybody at home and reads the drafts, and logs get posted in the forum.

## 2026-12-27 — Each server runs in a folder of links

**Decision:** With several servers each one runs in `/run/warhost/<port>/`, with a link to the program and links to the files in its own settings folder, made new at every start. A link for `banned_clients.ini` is always there. WARHOST's own files are left out. The only server of an old folder still runs in `/server`.

**Reason:** Eugen's script goes into `settings` below the folder it runs in, and there is only one `/server/settings`. Copies would have to be written back, and a crash in between would lose something. His script stays as it is. It was tried with the real server ([EVIDENCE.md](EVIDENCE.md#five-servers-in-one-container-2026-12-27)).

## 2026-12-27 — The clean-up counts every folder in use

**Decision:** `scripts/print_template_fetch.sh --clean` leaves a server's folder when another WARHOST container has that folder, one above it, or one in it, also under another name of the same share such as `/mnt/cache`. For a container with `/mnt/user/appdata/warno` itself it removes the `<port>/settings` folders in it that nobody else uses, never the folder. What is behind a link stays. `tests/clean_test.py` runs the printed command with a stand-in for Docker.

**Reason:** It only looked for exactly the same path. With the new Settings Folder it would have deleted servers of a running container.

## 2026-12-30 — Installs are tested with Unraid's own code

**Decision:** `tests/install/` puts the code of Unraid's Docker page into a container with a Docker of its own, and presses Apply, Edit, Update, Stop, and Start there. The code is fetched at a fixed version with a checksum and is never in this repository. It runs with the full suite. The folder `unraid/` has nothing about WARHOST in it and gets no repository or name of its own: another project takes a copy.

**Reason:** The lab writes its Docker commands itself, so nobody noticed what Unraid makes of the form. [Unraid's web page](https://github.com/unraid/webgui) is public under the GPL-2.0, which is not the license of this repository. A real Unraid in a virtual machine needs a license and a USB stick for each. The shared part is small, and what has to work after an install is different for each game.

## 2027-01-02 — Saved means on the disk

**Decision:** A file of the Settings Folder is flushed to the disk before it gets its name, and the folder after it, so the new name is on the disk too. Only then does the page say that it is saved. A share that cannot flush a folder is left alone. A disk that answers with an error or is full is not: then the page says that it could not save.

**Reason:** In the trial on Windows a server name saved three seconds before a power cut was gone. The old file was whole, but Linux writes a rename to the disk only some seconds later. That is the same on Unraid. On some file systems the new file could even have been empty, because its text was not flushed when the page saved several files together. `test_what_the_page_calls_saved_outlives_a_power_cut` checks the order.

## 2027-01-02 — WARHOST on Windows runs in Docker Desktop

**Decision:** Windows gets the same image in Docker Desktop, with a compose file of its own. It publishes the ports instead of using the network of the host, keeps the settings in a named volume, and sets `WARHOST_WEB_IP` to `127.0.0.1`, because the address WARHOST finds by itself is one inside Docker. One script, `windows/install.ps1`, installs, goes on after the restart, updates, and repairs. It asks Windows for an administrator once at most, and changes no power settings.

**Reason:** In a trial with Docker Desktop 4.103.0 on Windows 11, five servers started, and every TCP and UDP packet of the test got through the published ports. By hand it took too many steps that are easy to miss. winget installs Docker Desktop without WSL. Windows makes rules that block Docker until somebody chooses Allow, and a block wins over every rule that allows. Docker does not start at sign-in by itself. A volume is a Linux disk, as on Unraid, and all 20 restarts and the power cuts of the trial ran on it. A folder of Windows works too, with locks and renames, but a save takes about three times as long there.

The script asks for the login and the key before it installs anything. In the first run on a clean Windows they came last, and Docker's welcome window covered the question. Somebody without a key now also finds out before Docker is on the PC. Whether it is a first install shows in `docker-compose.yml`, which is saved after Docker is set up, so a run that broke off in between still lets Docker start at sign-in the next time. Docker starts by itself after the first restart and lets a question wait until it is ready. So with WSL there, nobody asks it before the plan. The firewall rules are read through Windows' older interface: `Get-NetFirewallRule` took 53 seconds for them on a new PC.

The script leaves alone what it has not made: a `docker-compose.yml` in the folder `WARHOST` from somewhere else, and a container named `warhost` that keeps its settings elsewhere. It stops and says so, because ours would take their place without the old servers and the password. It always talks to Docker Desktop on this PC (`--context desktop-linux`), also when `DOCKER_HOST` names another machine.

The page is open for the whole network the PC is in, in every kind of network. Only private networks would be tighter, but Windows calls many a home network a public one, and nobody at home could open the page then. The guide asks for a password on a laptop.

The part for the administrator goes through a temporary file, because Windows cuts off [the command of an elevated program at about 2000 characters](https://devblogs.microsoft.com/oldnewthing/20031210-00/?p=41553). Another program could swap that file, so its checksum is in the command, and a file that does not match is not run.

What stays different: the servers end when the PC sleeps or the user signs out, every visitor has the same address for WARHOST, and Docker Desktop can [lose a UDP port](https://github.com/docker/desktop-feedback/issues/579) until the container restarts.
