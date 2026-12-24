# What the page and PID 1 say to each other

PID 1 (`warhost/`, root) owns the settings folder, the game server and the mods. The page (`webui/`, user `warhost-web`) only serves HTTP and asks PID 1 for everything else. `warhost/control.py` is the socket, `warhost/desk.py` the commands, `warhost/lobby.py` the settings in them.

## The socket

`/run/warhost/control.sock`, a Unix stream socket, mode `0660`, owner `root:warhost-web`. PID 1 also checks the user of whoever connects. One JSON object per line in, one per line out, in order, at most 512 KB each. Several questions may follow each other on one connection. At most 16 connections at once. A connection that says nothing for 60 seconds is closed, and so is a line that takes longer than 10.

Every answer has `ok`. When it is `false`, `error` is a sentence for the owner and `error_code` one word for the page.

| Command | Fields | What happens |
| --- | --- | --- |
| `state` | | nothing |
| `save` | `lobby`, `revision` | writes the settings. The next start uses them |
| `start` | | answers at once with `starting` |
| `stop` | `when`: `now` or `empty` | `empty` waits until everyone has left |
| `keep_running` | | calls that off, and a restart that waits |
| `restart` | `lobby` and `revision` to save first, or neither, and `when`: `now` (without it, too) or `empty` | `empty` answers at once, waits until everyone has left, and looks at the settings then. `now` answers once the new settings are ready and the old server goes down, or with a refusal while it runs on. With new mods that can take minutes. On a stopped server it is a start |
| `mod` | `id`, `mode` (`follow` or `pin`), `version` when pinned | used at the next start |
| `check_mods` | | asks Steam about every mod in `mods`, also while the server is stopped. At most once in 30 minutes, or 5 after a Steam that did not answer. What it says comes with a later state |
| `neighbours` | `servers`, or nothing | keeps the other servers on this machine in `warhost.json` for the page, and answers `{"ok": true, "servers": [...]}`. At most 20, each with `port`, `game_port`, `container`, and `lobby`. Only the page itself asks this, no visitor can |

Any other field is refused.

| `error_code` | Meaning |
| --- | --- |
| `changed_elsewhere` | `revision` is not the current one |
| `mod`, `port`, `settings` | why a start or restart cannot be, in the words of `problem_code` |
| `counts_ai` | "when everyone has left" does not work with computer players |
| `busy` | a restart is already being prepared |
| `called_off` | a stop came while the restart was being prepared. The settings are saved |
| `senseless`, `silent`, `own` | a message PID 1 cannot read, no answer in time, an error in WARHOST |

## The state

```
{
 "ok": true,
 "state": "lobby|match|starting|stopping|stopped|failed",
 "since": 1766555555,              when this state began
 "step": "mods|starting|opening",  while starting
 "restarting": false,
 "problem": "", "problem_code": "ended|mod|settings|eugen|port|restart|",
 "problem_mod": "",                the id, with the code mod
 "starts_again_at": 1766555575 or null,
 "stops_when_empty": false, "restarts_when_empty": false, "restart_asked": false,
 "players": 2, "players_known": true, "counts_ai": false,
 "matchmaking": "connected|connecting|failing|unknown",
 "running": a lobby or null, "saved": a lobby, "revision": "...", "unsaved_note": "",
 "mods": [...], "last_mod_check": 1766555000 or null,
 "versions": {"warhost": "1.30", "game": 217301, "game_name": "Nemesis #9"},
 "ports": {"game": 10400, "page": 11400}, "address": "10.0.1.50", "host": "unraid|docker",
 "container": "WARHOST-2" or ""
}
```

- `failed` with a time in `starts_again_at` goes on by itself: after a crash, and every 30 seconds while the game port is taken or the disk is full. Without a time it waits for `start`.
- `restarting` is true from the wish for a restart until the old server is down. With `state` `lobby` or `match` the new settings are being looked at, and the server goes on if they would not start.
- `restarts_when_empty` is true for a newer mod and for a `restart` with `empty`. `restart_asked` only for the second. When the settings would not start, that restart is given up, the server goes on, and `problem` says why until the next save, with the code `mod` or `restart`. `eugen` and `settings` come before it.
- `container` is the name Unraid gave the container (`HOST_CONTAINERNAME`), empty elsewhere.
- `problem` can be set in every state. `eugen` while the server runs and could not reach Eugen's matchmaking for a minute. `settings` in any state while `warhost.json` cannot be written, so that a stop may be forgotten at a reboot, and with `stopped` when that file could not be read at the start.
- `players` is what Eugen's server counts. With `counts_ai` computer players are in that number, so `players_known` is false. A lobby set against AI with a deck on one side only has none, because Eugen's server turns the AI off. Then `running.ai` is 0 and `unsaved_note` says so.
- `versions.game` and `game_name` are the update the map lists were checked against, from `webui/scenarios.json`. Eugen's server does not say its own.
- `revision` changes with everything an owner can change. A start that only fills in the Version of a followed mod does not change it.

Each mod: `id`, `name`, `author`, `kind` (`maps` or `mod`), `on` in the saved settings, `mode`, `pinned` (the pinned number or null), `running` and `latest` (numbers or null), `built_for` (the game build in its `Config.ini`, or null), `pending` (a newer Version waits for a restart), `checked` (time or null), `note` (a sentence or empty). The list has every mod of the image and every other one that is on.

## A lobby

| Field | In Eugen's files |
| --- | --- |
| `serverName`, `map` | `ServerName`, `Map` |
| `gameType` 0 to 3, `combatRule` 1 or 2, `initMoney`, `timeLimit`, `scoreLimit`, `incomeRate`, `upkeep` | the keys of the same name. A value the page does not offer is taken only when the file has it already |
| `players`, `team`, `minPlayers` | `NbMaxPlayer`, `MaxTeamSize`, `NbMinPlayer`. The minimum is never more than two full teams or the lobby |
| `mods` | the ids of `ModList`, in order. PID 1 adds the numbers |
| `setup` | `pvp`, or `pve` for `CoopVsAI` 1 or 2. Another value there is shown as `pvp`, named in `unsaved_note`, and kept until the setup changes |
| `humanSide` | 1 when people play the first side of `gameType`, 2 for the second. The computer has the other |
| `decks` | `params_for_ai.json`: `{"0": [{"name", "deckContent", "iaLevel"}], "1": []}`. Side `0` is the first side. A name may be empty, and `iaLevel` is 0 to 6 |
| `ai` | only from PID 1: how many computer players such a lobby opens with. That is `players`, or 19 of 20, or 0 when a side has no deck |
| `other` | only from PID 1: `{players, team, minPlayers}` of the setup that is not in use, or null |

A field that is not sent stays as it is, and so does one that comes back unchanged: its line keeps its spelling, quotes included. `mods`, `setup`, `humanSide` and `decks` keep what the page cannot show as long as they do not change, and `ModTagList` changes only together with `mods`. The one exception is a lobby against AI with decks on one side only, which every save repairs. Numbers may be sent as text. There is no field for the number of people against AI, because Eugen's server has none: it fills the whole lobby with computer players.

`webui/server.py` says what the page gets from its environment, and `warhost/page.py` gives it.
