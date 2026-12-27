# Decisions archive

Decisions that something else replaced, and events that happened once. What holds today is in [DECISIONS.md](DECISIONS.md). The entries are shortened to the decision and its reason; git has the full text.

## 2026-10-09 — Form-written settings

Replaced by "WebUI owns the lobby" (2026-10-11): only `login.ini` is still written at every start.

**Decision:** With `WRITE_CONFIG` true, every start rewrites `login.ini`, `variables.ini`, and `params_for_ai.json` from the Unraid form. **Reason:** The form was the one supported way to configure a server.

## 2026-10-09 — Jungle Law preset, RCON unset

Replaced by "Base-game defaults, workshop fields start empty" (2026-10-10). RCON is still not on the form.

**Decision:** The published defaults are `RDPort_JungleLaw_2v2_CONQ` with workshop item `3811913066`. RCON is not on the form. **Reason:** The first template left RCON out, and the map was the one whose ID was known.

## 2026-10-09 — Handoff length

Replaced by "No session handoff paste" (2026-10-11).

**Decision:** `/handoff` prints under 400 words and points at `docs/`. **Reason:** A longer paste would load the old session into the next chat.

## 2026-10-09 — One container per server

Replaced by "One container runs all five servers" (2026-12-27).

**Decision:** Each server is a container of its own, with its own name, game port, and settings folder. They may share one login and key. **Reason:** Eugen allows five servers for one login and key. Unraid's reinstall replaces a container, so a second server is a new one.

## 2026-10-09 — Agent guidance and checks

Replaced by "Shared agent files for Cursor and Claude Code" (2026-10-13).

**Decision:** Always-on rules live in `.cursor/rules/`, reviewers in `.cursor/agents/`, durable notes in `docs/`, and `scripts/check_repo.sh` checks the repository. **Reason:** Template review, upstream research, and verification are different jobs.

## 2026-10-09 — Diff-scoped documentation check

Replaced by "Shared agent files for Cursor and Claude Code" (2026-10-13), which has one `reviewer`.

**Decision:** An agent `docs-consistency` compares each user-facing change with its paired lines in the template, README, and install guide. **Reason:** Checking all docs on every edit costs more than it finds.

## 2026-10-09 — Generic and WARNO-specific guidance kept apart

Replaced by "Shared agent files for Cursor and Claude Code" (2026-10-13): `CLAUDE.md` holds both.

**Decision:** Generic rules, reviewers, and the template guide contain no WARNO facts beyond a marked paragraph. **Reason:** The generic half should move to other game servers without editing.

## 2026-10-09 — Red Dragon ModList version

Replaced by "Red Dragon ModList version 27" and "Workshop Version read at container start" (2026-10-10).

**Decision:** The preset is `3811913066/15`, with a warning for `/0`. **Reason:** `/0` registered with matchmaking and refused the client, and `/15`, the mod's `Version`, let him in.

## 2026-10-09 — Which form fields stay visible

Replaced the same day by "Map on the main form".

**Decision:** Player counts and the combat rule are always visible. The map and the workshop fields are behind Show more settings. **Reason:** Their descriptions held long lists of IDs.

## 2026-10-09 — Map on the main form

Replaced by "WebUI owns the lobby" (2026-10-11).

**Decision:** Map is always visible, under Server Name. **Reason:** The lists had moved to the README, and operators change the map with the server.

## 2026-10-09 — Show the last 4 characters of the dedicated key

Replaced by "Show the dedicated key in clear text" (2026-10-09).

**Decision:** The key is masked, and a second field `EUGEN_KEY_LAST4` must match its end. **Reason:** An operator with two keys has to tell the containers apart.

## 2026-10-09 — Do not claim a 2v2 map accepts eight players

Replaced by "WebUI owns the lobby" (2026-10-11), which took the fields off the form. Whether it works is still open, see [ROADMAP.md](ROADMAP.md).

**Decision:** The form says that eight slots on a 2v2 map are untested. **Reason:** Eugen's page neither ties the sizes to the map nor confirms it.

## 2026-10-09 — Several servers on one host

Replaced by "One container runs all five servers" (2026-12-27). A server still locks its folder, and there is still no volume for a game library.

**Decision:** Each added container uses the previous Game Port plus 1, its own settings folder, and a different server name. A shared folder or a taken port stops the start. **Reason:** Players join by server name, and a shared settings folder lets the last start overwrite the others.

## 2026-10-09 — Settings folder path includes the game port

Replaced by "The Settings Folder holds a folder for each server, and old ones run on unchanged" (2026-12-27).

**Decision:** The default host folder is `/mnt/user/appdata/warno/10400/settings`, and each added container uses its own Game Port in that path. **Reason:** With one common path a second container looked like a copy of the first and stopped on its folder.

## 2026-10-09 — Rebuild when Eugen publishes

Replaced by "Nothing gets a name before it is tested" (2026-12-24).

**Decision:** `rebuild-image.yml` publishes `:latest` when Eugen's digest changes, or when the wrapper changes on `main`. **Reason:** A new WARNO patch needs a rebuilt server and should not need an edit here.

## 2026-10-09 — Publish only the warhost image

Replaced by "GitHub account is matthewariel" (2026-11-10), which has the image names of today.

**Decision:** The workflow pushes `warhost` and no longer the older name `warno-unraid`. **Reason:** The only operator already used the new name.

## 2026-10-10 — Red Dragon ModList version 27

Replaced by "Workshop Version read at container start" (2026-10-10).

**Decision:** The example is `3811913066/27`, with a warning for `/0` and `/15`. **Reason:** The author had moved from 15 to 27 within a day.

## 2026-10-10 — Base-game defaults, workshop fields start empty

Replaced by "WebUI owns the lobby" (2026-10-11). The map `_2x2_Hesse_2vs2_CONQ` without mods is still the first lobby.

**Decision:** The form starts with a base-game map and empty workshop fields. **Reason:** Unraid fills a blank field from its `Default`, so a mod list with a default came back after it was cleared.

## 2026-10-10 — Lobby page stays beside the server

Replaced by "PID 1 owns everything and the page only asks" (2026-12-24).

**Decision:** `webui/launch.sh` starts an optional page that edits `variables.ini` and never signals the game. **Reason:** A page that is the parent of the server can take the match down when it fails.

## 2026-10-11 — The docker log says whether the lobby page is listening

Replaced by "The page only passes on" (2026-12-24): a page that cannot give up root does not run.

**Decision:** The log says whether the page is on and listening. When the page cannot give up root, it warns and serves all the same. **Reason:** An image without the page left the Docker button dead, and nothing in the log said so.

## 2026-10-11 — v1.10 publishes the WebUI as the lobby editor

A single release.

**Decision:** `VERSION` is `1.10` for this publish. **Reason:** The latest tag was `v1.07`, so `1.01` would have been ignored.

## 2026-10-11 — The form field is WebUI, and a save does not add a workshop mod

Replaced by "WebUI owns the lobby" (2026-10-11), which lets a save add mods, and by "One page for all servers, drawn by us" (2026-12-24). The field is still called WebUI.

**Decision:** The field and the log lines say WebUI. A save keeps the mod list and refuses a modded map whose pack is not in it. **Reason:** The Docker button is called WebUI too, and a pin written by the page would not be refreshed.

## 2026-10-11 — Placeholder server name

Replaced by "Seed name and lobby page labels" (2026-11-06).

**Decision:** The first name is `WARHOST - default server name`, and the page offers 750 starting points. **Reason:** The old name `WARHOST - Hesse 2v2` read like a server somebody had set up.

## 2026-10-11 — Save and restart re-execs the wrapper

Replaced by "The start code is Python" and "PID 1 owns everything and the page only asks" (2026-12-24). There is still no Docker socket in the container.

**Decision:** The page sends `SIGUSR1`, and PID 1 stops the server and executes itself again. **Reason:** Mods are looked up at a start, and killing PID 1 would stop the container for good.

## 2026-10-11 — Player limits stay editable

Replaced by "Choosing a map fills a full minimum" (2026-10-31), which keeps the three numbers editable.

**Decision:** Choosing a map fills Max players, Team size, and a minimum of 2, and all three can be changed. **Reason:** Hosts run larger and smaller lobbies than the map's name says, and Eugen's page does not tie the numbers to the map.

## 2026-10-11 — WebUI credits the workshop author on the checklist

Replaced by "One page for all servers, drawn by us" (2026-12-24).

**Decision:** Each mod shows its author, taken from the Workshop page and stored in `webui/scenarios.json`. **Reason:** The list named the mod and not the person, and the page should not call Steam.

## 2026-10-11 — Map packs and other workshop mods are separate checklists

Replaced by "One page for all servers, drawn by us" (2026-12-24).

**Decision:** Map packs are one checklist, all other mods a second one. **Reason:** Map packs are the common case.

## 2026-10-12 — Map pictures stay out of the published image

Replaced by "One page for all servers, drawn by us" (2026-12-24), which also removed the script. Game pictures still never enter the repository.

**Decision:** Pictures from the game never enter the repository or the image. A script copies them from a local install into an ignored folder. **Reason:** Publishing them would redistribute Eugen's art.

## 2026-10-12 — PvP and PvE setup

Replaced by "One page for all servers, drawn by us" (2026-12-24). A start still keeps an existing `params_for_ai.json`.

**Decision:** The page has a PvE setup with a number of humans and of computer players. A start writes `params_for_ai.json` only when it is missing. **Reason:** Eugen's page documents one team size for both sides, and rewriting the file emptied the decks at every start.

## 2026-10-12 — The map checklist is Workshop Maps

Replaced by "One page for all servers, drawn by us" (2026-12-24).

**Decision:** The left checklist is headed Workshop Maps. **Reason:** It lists only map packs.

## 2026-10-13 — Save and restart leaves the lobby readable

Replaced by "PID 1 owns everything and the page only asks" (2026-12-24): the page no longer reads the files. Mode `644` stays for the owner's network share.

**Decision:** Every start sets `variables.ini` and `params_for_ai.json` to `644`, and a closing connection does not count as a page port in use. **Reason:** After a restart the page could not read a file with mode `600`, and all its fields were empty.

## 2026-10-31 — Each server has a WebUI Port

Replaced by "One container runs all five servers" (2026-12-27). What an unset or wrong value does is under "The Docker button stays a separate edit" (2026-11-08).

**Decision:** WebUI Port (`WEB_PORT`) is under Game Port, default `11400`, and each added container takes the next number. **Reason:** Unraid's Docker button does not follow a variable on host networking, so the port has to be something the operator can see and set.

## 2026-12-24 — A stopped server stays stopped

Parts of "PID 1 owns everything and the page only asks", "What passes by itself needs nobody, and what is unclear stays off", and "The page only passes on", replaced by "Auto start alone decides what starts with the container" and "One container runs all five servers" (2026-12-27).

**Decision:** A server comes back after a restart or an update as its owner left it, running or stopped. The page finds the other WARHOST containers of the machine, shows them, and passes requests on to them, and PID 1 remembers them. **Reason:** The owner keeps up to five prepared servers and runs one or two, and each one was a container of its own.

## 2026-11-06 — Seed name and lobby page labels

Replaced by "One page for all servers, drawn by us" (2026-12-24). The name of the first lobby stays, see "WebUI owns the lobby".

**Decision:** The first name is `WARHOST - Default Server Name`. The page shows both ports under its heading and groups the settings. **Reason:** Several open pages looked the same.

## 2026-11-07 — Follow the dedicated server when setsid forks

Replaced by "The start code is Python" (2026-12-24).

**Decision:** The server writes its own process number into a file, and the shell script watches that one. **Reason:** `setsid` can fork, and then the script watched a parent that had already ended.
