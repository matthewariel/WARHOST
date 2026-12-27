# Roadmap

What is open, last updated 2026-12-27 for version 1.30. Take a line out when it is done, and put what was seen into [EVIDENCE.md](EVIDENCE.md).

## To do

- **Command zones for the base game.** 8 of the 159 base-game scenarios have zones and starting sides, the Destruction ones that came with v217301. The others show the ground alone. All scenarios of the map packs have them.
- **Demo on GitHub Pages.** It appears once Pages is switched on, see [RELEASING.md](RELEASING.md#the-demo).
- **The image at the old name** `ghcr.io/suchamoneypit/warhost` had not been pushed on 2026-12-23. See the 2026-12-21 entry in [DECISIONS.md](DECISIONS.md).

## Not seen on a real server yet

- No real player has joined a 1.30 server. The lab is offline, see [TESTING.md](TESTING.md#what-only-a-person-can-check).
- 1.30 on Unraid itself: the update of a container, moving several containers into one, the Docker button, Save and restart, and whether the Overview breaks its paragraphs.
- Five servers in one container with a real key and players on more than one of them.
- A real key and a player from the internet on a Docker host without Unraid.
- Red Dragon with the `compat_201602` beta of WARNO. The pack was made for game build 201602, and comments on its page say that its maps no longer show in the current game.
- Players against AI with a person in the lobby: the side they get, and how the server counts then.
- Eight places on a 2v2 scenario (`NbMaxPlayer` 8, `MaxTeamSize` 4). The page can save that and says that it is more than the map has room for.
- Whether Eugen's server downloads Workshop mods for itself. Its documentation only describes the [clients' download](https://hub.docker.com/r/eugensystems/warno).
- Whether a key needs Tropic Storm to host its maps.
- What `GameState` means besides `0`, and what else than `banned_clients.ini` the server writes into its settings folder once players are in.
- What a sixth server on one key says, and whether there is any play without Eugen's matchmaking.
- Whether the page's labels for income and for command and control are the game's own for every value.
- A Public WAN IP that is IPv6.

## Known limits

- **Computer players count as people** in Eugen's status file. With them there is no "when everyone has left" and no restart by itself for a newer mod.
- **The number of computer players cannot be set.** Eugen's server fills the whole lobby.
- **A restart or an update of the container stops all five servers.** A single one is restarted on the page.
- **One login for a container.** Servers with a second Eugen login need a second container.
- **Other WARHOST containers are found on WebUI ports 11400 to 11409 only,** for the notice that they can be moved into one.
- **Two containers with different passwords** under one host name sign each other out in the browser.
- **A proxy** in front of the page has to pass the `Host` header on unchanged.
- **Steam away and a new mod:** the promised 90 seconds until the lobby opens can be missed on a very busy machine.
- **Two containers started in the same moment** can both find the same Game Port free.
- **The map lists** are those of the game version named on the page. A new WARNO map shows up with a new WARHOST.
- **The Docker button** of a container with another WebUI Port has to be set by hand on Unraid.
