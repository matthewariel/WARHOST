# WARHOST: WARNO Dedicated Server for Unraid

![WARHOST: your own WARNO server on Unraid](docs/images/banner.png)

WARHOST runs Eugen Systems' official [WARNO](https://store.steampowered.com/app/1611600/WARNO/) dedicated server on Unraid and gives it a page in your browser. One container runs up to five servers. On the page you start and stop each of them and pick its map, mods, and match rules. The same image runs on [any other Linux machine with Docker](#other-docker-hosts). WARHOST is a community project and is not made or endorsed by Eugen.

If you have hosted game servers before, the field descriptions on the Unraid form and a TCP and UDP port forward are likely all you need. Its like other game servers. Setup the server setups, and make sure the game ports are port forwarded to the host. The full walkthrough is [docs/INSTALL-UNRAID.md](docs/INSTALL-UNRAID.md). Workshop mods and scenario IDs are further down this page (but probably unnecessary with the WebUI).

## What you need

- A dedicated-server **login and key** from Eugen. Email `eugsupport@eugensystems.com` with the email address of your EugNet account and ask for a dedicated-server key ([Docker Hub](https://hub.docker.com/r/eugensystems/warno)). A dedicated key from another Eugen game also works. One pair can run up to five servers.
- The game ports forwarded on your router **as both TCP and UDP** to the Unraid server: `10400` for the first server, up to `10404` for the fifth.
- Internet access for the Unraid server. WARNO's server has to reach Eugen's online service, so there is no offline LAN play.

## Install

In the Unraid **Apps** tab, search for **WARHOST**, choose **Install**, fill in the [form](#form-fields), and **Apply**. Then click the container on the **Docker** tab and choose **WebUI**.

Nothing runs yet. The first server on the page is an example, a 3v3 on Airport without mods, and it is off. Give it a name, pick a map, and press **Save and start**. Then turn on **Auto start** if it should come back by itself after an update or a reboot.

You have WARHOST already? [Upgrading](docs/INSTALL-UNRAID.md#upgrading-from-an-older-version) says how your servers get into one container.

To install without Community Applications, or to try the `dev` version, see [the install guide](docs/INSTALL-UNRAID.md#without-community-applications).

### Form fields

| Field | What to enter |
| --- | --- |
| Settings Folder | Where your servers keep their settings. Keep `/mnt/user/appdata/warno`. Each server gets a folder of its own in it. |
| Eugen Login | The login from Eugen's reply, exactly as written. Not your Steam name. |
| Eugen Dedicated Key | The key from the same reply. |
| Game Port | The first of five. With `10400` your servers use `10400` to `10404`. These are the ports to forward, all five or the ones you use. |
| WebUI Port | `11400`, the page for all your servers. Do not forward this one. |
| WebUI Password | Optional, see [Password](#password). |
| Public WAN IP | Under **Show more settings**. Leave it empty, and WARHOST looks up your public address by itself. Fill it in only when that finds the wrong one, for example behind a VPN or with two internet connections. |
| WebUI | Under **Show more settings**. Leave it on `true`. With `false` there is [no page](docs/INSTALL-UNRAID.md#without-the-page). |
| Write Config From Form | Under **Show more settings**. Leave it on `true`, unless you want to look after the [settings files](#settings-files) of all servers yourself. |

To look up the address, WARHOST asks `checkip.amazonaws.com` (Amazon), and `icanhazip.com` (Cloudflare) when the first one does not answer or says a new one. It does that before a server starts and every 10 minutes while one runs. When your address has changed, a server restarts with the new one once nobody has been in for 2 minutes. With AI players in the lobby WARHOST cannot tell whether anybody is in, so there you press **Restart now** yourself. With an address in the field, nobody is asked.

Unraid shows no port mapping for this container, because it uses the network of the host, as Eugen recommends.

### More servers

The page has five places. Open an empty one and press **Set up**. The new server has the settings of the example and stays off until you press Start. Forward its game port too: the page shows which one it is, `10401` for the second.

One login and key is good for five servers, so one container is enough. For more than five, or for a second login, see [the install guide](docs/INSTALL-UNRAID.md#more-than-one-eugen-login).

### Other Docker hosts

You don't need Unraid. On any Linux machine with a 64-bit Intel or AMD processor and Docker Compose:

```sh
curl -O https://raw.githubusercontent.com/matthewariel/WARHOST/main/docker-compose.yml
```

Open the file, fill in the two values marked `CHANGE` (login and key), then:

```sh
docker compose up -d
docker compose logs -f
```

The page is at `http://<address of that machine>:11400/`. Set up your first server there. Forward `10400` to `10404` on your router as TCP and UDP, or the ones you use, and open them in the firewall of the machine if it has one. Settings are kept in `./warhost/`, next to the file, with a folder for each server. The names in the `environment:` list are the same settings as on Unraid's form.

To update: `docker compose pull && docker compose up -d`. This stops all servers and ends every match on them. The ones with Auto start come back.

### Windows

WARHOST is made for Unraid, but it also runs on a Windows 11 PC, in Docker Desktop. Open Terminal, paste this line, and press Enter:

```powershell
irm https://raw.githubusercontent.com/matthewariel/WARHOST/main/windows/install.ps1 | iex
```

It installs what is missing, asks for your login and key, and opens the page. Your servers run only while the PC is on, awake, and you are signed in. [docs/INSTALL-WINDOWS.md](docs/INSTALL-WINDOWS.md) has the steps, updating, and removing it.

## The page

The Docker button opens it, or `http://<your Unraid server>:11400/`.

![The page with five example servers](docs/images/page.png)

- **Start and Stop,** for each server on its own. If people are in, the page asks first and can wait until everyone has left. A restart for the next map can wait, too.
- **Auto start.** With it a server starts together with the container, also after an update or a reboot. Without it the server stays off until you press Start. Start and Stop do not change it.
- **Server name.** What players see in WARNO. The pencil at the top changes it, and so does a double click on the name.
- **Nickname.** Your own name for a server, such as `Friday 2v2`. Only this page shows it.
- **Maps.** The base game and six map packs. The maps are WARHOST's own drawings. Each map shows its zones, in the color of the side that starts closer, and the middle of the map.
- **Mods.** Switch them on and off, and keep each one up to date or pinned to one version.
- **Match rules.** Server name, sides, income, points, limits, and lobby size, for players against each other or against the AI.
- **Save** is for the next start. **Save and restart** uses it now. If the new settings cannot start, the running server goes on and the page says why.

If the game server crashes, WARHOST starts it again. After three crashes within ten minutes it stays off until you press Start.

Players find the server by its name in WARNO's server browser. They do not type an address or a port.

## Password

A password for the page is optional. Without one, anybody in your home network can open the page and change your servers. Put it in **WebUI Password** on the form, or in `WEB_PASSWORD` in the compose file.

One password is for the whole page with all its servers. A sign-in lasts 30 days and survives restarts and updates. A new password signs everybody out.

Do not forward the page's port to the internet, with or without a password. If you open the page under a name from outside your home network, such as a domain of your own, it answers `Set a WebUI password to use this address.` until it has one.

A container from before 1.30 does not get the new field by itself. [Add it by hand](docs/INSTALL-UNRAID.md#add-the-password-to-an-existing-container).

## Maps and mods

A map from a pack switches its pack on, and the page sets the lobby size to fit the map. You can change the size afterwards.

Mods that are kept up to date are looked up on Steam at every start and about every 30 minutes while the server runs. When a mod has a new version, the server restarts for it by itself once nobody has been in for 2 minutes. Until then, players who already have the new version cannot join. With AI players in the lobby WARHOST cannot tell whether anybody is in, so that restart is yours to press. A pinned mod keeps its version, and players are refused once its author has published a newer one.

Everybody who joins needs the same Workshop mods, enabled in WARNO's Mod Center. Eugen's [server page](https://hub.docker.com/r/eugensystems/warno) says that the game offers to download the ones a player is missing.

#### Workshop mods

| Mod | Workshop Mod List | Example pin | Workshop Mod Tags |
| --- | --- | --- | --- |
| [WARNO: Red Dragon - Map Pack](https://steamcommunity.com/sharedfiles/filedetails/?id=3811913066) | `3811913066` | `3811913066/27` | `Maps-Scenarios` |
| [WEST FULDA 1.0](https://steamcommunity.com/sharedfiles/filedetails/?id=3363584349) | `3363584349` | `3363584349/1043` | `Maps-Scenarios` |
| [Highway to Oslo](https://steamcommunity.com/sharedfiles/filedetails/?id=3474588989) | `3474588989` | `3474588989/17` | `Maps-Scenarios` |
| [Ramstein Air Base](https://steamcommunity.com/sharedfiles/filedetails/?id=3705706772) | `3705706772` | `3705706772/14` | `Maps-Scenarios` |
| [Arsenal](https://steamcommunity.com/sharedfiles/filedetails/?id=3415339374) | `3415339374` | `3415339374/23` | `Maps-Scenarios` |
| [Helbe](https://steamcommunity.com/sharedfiles/filedetails/?id=3762638679) | `3762638679` | `3762638679/46` | `Maps-Scenarios` |
| [Galactic Divide](https://steamcommunity.com/sharedfiles/filedetails/?id=3595948209) | `3595948209` | `3595948209/16` | `Gameplay-Interface-Sound-Scenarios-Maps` |
| [A World in Flames](https://steamcommunity.com/sharedfiles/filedetails/?id=3388575848) | `3388575848` | `3388575848/9` | `Gameplay-Interface`, or `Gameplay-Interface-Maps-Scenarios` with a map pack |

The example pin is the version at the time this table was written.

A mod is made for one WARNO version. On 2026-12-23 the Red Dragon map pack and Galactic Divide were still made for v201602, while the game was at v217301. Eugen keeps that older game on Steam: in WARNO's Properties, under Betas, choose `compat_201602`. Everyone in the lobby needs the same choice. This has not been tried against a WARHOST server yet.

Galactic Divide and A World in Flames have no maps of their own. They play on the base-game maps or together with a map pack.

A mod that is not in this table can be added in `variables.ini`. [The install guide](docs/INSTALL-UNRAID.md#a-mod-or-map-that-is-not-in-the-lists) shows how.

#### Scenario IDs

These are the maps on the page, with the IDs Eugen's server uses for them. You need an ID only when you edit `variables.ini` yourself. The `SM_` names under some packs are Army General files and not for a server.

<details>
<summary>Red Dragon map pack (28 scenario IDs)</summary>

Switch the Red Dragon map pack on in the WebUI, or just pick one of its maps. Every map is Conquest, so leave combat rule as the page sets it.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Hell in a Very Small Place | `RDPort_HellInAVerySmallPlace_1v1_CONQ` | 1v1 |
| Mud Fight | `RDPort_MudFight_1v1_CONQ` | 1v1 |
| Paddy Field | `RDPort_PaddyField_1v1_CONQ` | 1v1 |
| Strait to the Point (file name `StraitSmall`) | `RDPort_StraitSmall_1v1_CONQ` | 1v1 |
| Tropic Thunder | `RDPort_TropicThunder_1v1_CONQ` | 1v1 |
| Wonsan Harbour Land & Sea (file name `WonsanLandSea`) | `RDPort_WonsanLandSea_1v1_CONQ` | 1v1 |
| Another D-Day | `RDPort_AnotherDDay_2v2_CONQ` | 2v2 |
| Apocalypse Imminent | `RDPort_ApocalypseImminent_2v2_CONQ` | 2v2 |
| Chosin Reservoir | `RDPort_ChosinReservoir_2v2_CONQ` | 2v2 |
| Gunboat Diplomacy | `RDPort_GunboatDiplomacy_2v2_CONQ` | 2v2 |
| Hop and Glory | `RDPort_HopAndGlory_2v2_CONQ` | 2v2 |
| Jungle Law | `RDPort_JungleLaw_2v2_CONQ` | 2v2 |
| Operation Chromite | `RDPort_OperationChromite_2v2_CONQ` | 2v2 |
| Paddy Field | `RDPort_PaddyField_2v2_CONQ` | 2v2 |
| Strait to the Point Land & Sea (file name `StraitSmallLandSea`) | `RDPort_StraitSmallLandSea_2v2_CONQ` | 2v2 |
| Wonsan Harbour (file name `WonsanNative`) | `RDPort_WonsanNative_2v2_CONQ` | 2v2 |
| 38th Perpendicular | `RDPort_38thPerpendicular_3v3_CONQ` | 3v3 |
| Another D-Day in Paradise Land & Sea | `RDPort_AnotherDDayLandSea_3v3_CONQ` | 3v3 |
| Back to Inchon | `RDPort_BackToInchon_3v3_CONQ` | 3v3 |
| Gunboat Diplomacy Land & Sea | `RDPort_GunboatLandSea_3v3_CONQ` | 3v3 |
| Strait to the Point | `RDPort_StraitToThePoint_3v3_CONQ` | 3v3 |
| 38th Parallel | `RDPort_38thParallel_4v4_CONQ` | 4v4 |
| Battle of Yuchalnok Pass | `RDPort_BattleOfYuchalnokPass_4v4_CONQ` | 4v4 |
| Final Meltdown | `RDPort_FinalMeltdown_4v4_CONQ` | 4v4 |
| Floods | `RDPort_Floods_4v4_CONQ` | 4v4 |
| Strait to the Point Land & Sea (file name `StraitLandSea`) | `RDPort_StraitLandSea_4v4_CONQ` | 4v4 |
| Sun of Juche | `RDPort_SunOfJuche_4v4_CONQ` | 4v4 |
| Asgard | `RDPort_Asgard_10v10_CONQ` | 10v10 |

</details>

<details>
<summary>WEST FULDA 1.0 (16 scenario IDs)</summary>

Workshop Mod List `3363584349`.

| Map | Scenario ID | Size |
| --- | --- | --- |
| West Fulda | `_3x3_WFulda_4v4_CONQ` | 4v4 Conquest |
| West Fulda | `_3x3_WFulda_4v4_DEST` | 4v4 Destruction |
| West Fulda | `_3x3_WFulda_10v10_CONQ` | 10v10 Conquest |
| West Fulda | `_3x3_WFulda_10v10_DEST` | 10v10 Destruction |
| Bimbach | `_3x3_WFuldaBimbach_2v2_CONQ` | 2v2 Conquest |
| Bimbach | `_3x3_WFuldaBimbach_2v2_DEST` | 2v2 Destruction |
| Grossenluder | `_3x3_WFuldaGrossen_1v1_CONQ` | 1v1 Conquest |
| Grossenluder | `_3x3_WFuldaGrossen_2v2_DEST` | 2v2 Destruction |
| Kammerzell | `_3x3_WFuldaKammerzell_1v1_CONQ` | 1v1 Conquest |
| Kammerzell | `_3x3_WFuldaKammerzell_2v2_CONQ` | 2v2 Conquest |
| Kammerzell | `_3x3_WFuldaKammerzell_2v2_DEST` | 2v2 Destruction |
| Malkes | `_3x3_WFuldaMalkes_3v3_CONQ` | 3v3 Conquest |
| Malkes | `_3x3_WFuldaMalkes_3v3_DEST` | 3v3 Destruction |
| Neuenberg | `_3x3_WFuldaNeuen_1v1_CONQ` | 1v1 Conquest |
| Neuenberg | `_3x3_WFuldaNeuen_2v2_CONQ` | 2v2 Conquest |
| Neuenberg | `_3x3_WFuldaNeuen_2v2_DEST` | 2v2 Destruction |

Army General file names:

- `SM_FO_3x3_WestFulda_01`
- `SM_FO_3x3_WestFulda_02`
- `SM_PL_3x3_WestFulda_01`
- `SM_PL_3x3_WestFulda_02`
- `SM_PL_3x3_WestFulda_03`
- `SM_PL_3x3_WestFulda_04`
- `SM_SU_3x3_WestFulda_01`
- `SM_SU_3x3_WestFulda_02`
- `SM_SU_3x3_WestFulda_03`

</details>

<details>
<summary>Highway to Oslo (4 scenario IDs)</summary>

Workshop Mod List `3474588989`. The Workshop page lists these as 1v1.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Highway to Oslo | `_2x2_Oslo_Conquest` | 1v1 Conquest |
| Highway to Oslo | `_2x2_Oslo_Destruction` | 1v1 Destruction |
| Highway to Oslo | `_2x2_Oslo_ConquestNS` | 1v1 Conquest, no sidespawn |
| Highway to Oslo | `_2x2_Oslo_DestructionNS` | 1v1 Destruction, no sidespawn |

</details>

<details>
<summary>Ramstein Air Base (2 scenario IDs)</summary>

Workshop Mod List `3705706772`. The Workshop page lists these as 3v3.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Ramstein Air Base | `_2x2_Ramstein_Conquest` | 3v3 Conquest |
| Ramstein Air Base | `_2x2_Ramstein_Destruction` | 3v3 Destruction |

</details>

<details>
<summary>Arsenal (4 scenario IDs)</summary>

Workshop Mod List `3415339374`. The Workshop page lists 2v2 and 3v3 layouts, each in Conquest and Destruction.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Two Hills | `_2x3_TwoHills_Conquest` | 2v2 Conquest |
| Two Hills | `_2x3_TwoHills_Destruction` | 2v2 Destruction |
| Two Hills | `_2x3_TwoHills_Conquest_6P` | 3v3 Conquest |
| Two Hills | `_2x3_TwoHills_Destruction_6P` | 3v3 Destruction |

</details>

<details>
<summary>Helbe (21 scenario IDs)</summary>

Workshop Mod List `3762638679`. Norden's file is a 2v2. The Workshop page calls that layout 3v3; the WebUI fills the size in this table.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Helbe | `_5x3_Helbe_4v4_CONQ` | 4v4 Conquest |
| Helbe | `_5x3_Helbe_10v10_CONQ` | 10v10 Conquest |
| Hochland | `_5x3_HelbeHochland_2v2_CONQ` | 2v2 Conquest |
| Norden | `_5x3_HelbeNorden_2v2_CONQ` | 2v2 Conquest |
| Stream | `_5x3_HelbeStream_2v2_CONQ` | 2v2 Conquest |
| Stream | `_5x3_HelbeStream_3v3_CONQ` | 3v3 Conquest |
| Stream | `_5x3_HelbeStream_10v10_CONQ` | 10v10 Conquest |
| Suden | `_5x3_HelbeSuden_1v1_CONQ_DUEL` | 1v1 Conquest duel |
| Wide | `_5x3_HelbeWide_4v4_CONQ` | 4v4 Conquest |
| Wide | `_5x3_HelbeWide_10v10_CONQ` | 10v10 Conquest |
| Zentrum | `_5x3_HelbeZentrum_3v3_CONQ` | 3v3 Conquest |
| Zentrum | `_5x3_HelbeZentrum_10v10_CONQ` | 10v10 Conquest |
| Helbe | `_5x3_Helbe_4v4_DEST` | 4v4 Destruction |
| Helbe | `_5x3_Helbe_10v10_DEST` | 10v10 Destruction |
| Hochland | `_5x3_HelbeHochland_2v2_DEST` | 2v2 Destruction |
| Norden | `_5x3_HelbeNorden_2v2_DEST` | 2v2 Destruction |
| Stream | `_5x3_HelbeStream_3v3_DEST` | 3v3 Destruction |
| Wide | `_5x3_HelbeWide_4v4_DEST` | 4v4 Destruction |
| Wide | `_5x3_HelbeWide_10v10_DEST` | 10v10 Destruction |
| Zentrum | `_5x3_HelbeZentrum_3v3_DEST` | 3v3 Destruction |
| Zentrum | `_5x3_HelbeZentrum_10v10_DEST` | 10v10 Destruction |

Army General file names:

- `SM_FO_5x3_Helbe_01`
- `SM_FO_5x3_Helbe_02`
- `SM_FO_5x3_Helbe_03`
- `SM_PL_5x3_Helbe_01`
- `SM_PL_5x3_Helbe_02`
- `SM_PL_5x3_Helbe_03`
- `SM_PL_5x3_Helbe_04`
- `SM_PL_5x3_Helbe_05`

</details>

<details>
<summary>Base game (159 scenario IDs)</summary>

These need no mod. They are the match setups of WARNO v217301 (Nemesis #9). Alquizar, Bahia, Cienfuegos, Delsur, Jatibonico, Soroa, Represa, and Rosario are the Tropic Storm maps.

| Map | Scenario ID | Size |
| --- | --- | --- |
| Airport (duel) | `_3x3_Airport_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Albion Military Base (duel) | `_2x3_Albion_Military_Base_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Alquizar (duel) | `_3x3_Alquizar_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Bahia (duel) | `_3x3_Bahia_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Black Forest Storm (duel) | `_2x3_BlackForestStorm_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Chemical (duel) | `_4x2_Chemical_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Cienfuegos (duel) | `_3x3_Cienfuegos_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Cliff (duel) | `_4x3_Cliff_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Death Row (duel) | `_2x3_Death_Row_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Death Row (training) | `_2x3_Death_Row_1vs1_CONQ_TRAINING` | 1v1 Conquest |
| Delsur (duel) | `_3x3_DelSur_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Factory (duel) | `_3x3_Factory_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Geisa (training) | `_4x3_geisa_1vs1_CONQ_TRAINING` | 1v1 Conquest |
| Hesse (duel) | `_2x2_Hesse_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Isura (duel) | `_4x2_Isura_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Jatibonico (duel) | `_3x3_Jatibonico_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Kreide (duel) | `_3x3_Kreide_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Mount River (duel) | `_3x3_MountRiver_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Mount River (training) | `_3x3_MountRiver_1vs1_CONQ_TRAINING` | 1v1 Conquest |
| Ohmen (duel) | `_2x3_Ohmen_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Represa (duel) | `_4x2_Represa_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Rosario (duel) | `_4x3_Rosario_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Schondra (duel) | `_2x3_Schondra_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Soroa (duel) | `_3x3_Soroa_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Stoneware (duel) | `_3x3_Stoneware_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Surrounded (duel) | `_3x3_Surrounded_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Taler (duel) | `_4x2_Taler_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Two Lakes (duel) | `_2x3_Two_lakes_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Urban Frontlines (duel) | `_3x3_UrbanFrontlines_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Valley (duel) | `_3x3_Valley_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Vertigo (duel) | `_2x3_Vertigo_1vs1_CONQ_DUEL` | 1v1 Conquest |
| Albion Military Base | `_2x3_Albion_Military_Base_2vs2_CONQ` | 2v2 Conquest |
| Bahia | `_3x3_Bahia_2vs2_CONQ` | 2v2 Conquest |
| Black Forest Storm | `_2x3_BlackForestStorm_2vs2_CONQ` | 2v2 Conquest |
| Chemical (training) | `_4x2_Chemical_2vs2_CONQ_TRAINING` | 2v2 Conquest |
| Cienfuegos | `_3x3_Cienfuegos_2vs2_CONQ` | 2v2 Conquest |
| Death Row | `_2x3_Death_Row_2vs2_CONQ` | 2v2 Conquest |
| Eiche | `_3x3_Eiche_2vs2_CONQ` | 2v2 Conquest |
| Hesse | `_2x2_Hesse_2vs2_CONQ` | 2v2 Conquest |
| Loop | `_5x2_Loop_2vs2_CONQ` | 2v2 Conquest |
| Mount River (assault) | `_3x3_MountRiver_2vs2_CONQ_ASSAULT` | 2v2 Conquest |
| Ripple | `_2x3_Ripple_2vs2_CONQ` | 2v2 Conquest |
| Schondra | `_2x3_Schondra_2vs2_CONQ` | 2v2 Conquest |
| Tension | `_2x2_Tension_2vs2_CONQ` | 2v2 Conquest |
| Teufelsmoor | `_2x2_Teufelsmoor_2vs2_CONQ` | 2v2 Conquest |
| Two Lakes | `_2x3_Two_lakes_2vs2_CONQ` | 2v2 Conquest |
| Two Ways | `_2x3_TwoWays_2vs2_CONQ` | 2v2 Conquest |
| Urban Frontlines | `_3x3_UrbanFrontlines_2vs2_CONQ` | 2v2 Conquest |
| Vertigo | `_2x3_Vertigo_2vs2_CONQ` | 2v2 Conquest |
| Albion Military Base | `_2x3_Albion_Military_Base_2vs2_DEST` | 2v2 Destruction |
| Bahia | `_3x3_Bahia_2vs2_DEST` | 2v2 Destruction |
| Cienfuegos | `_3x3_Cienfuegos_2vs2_DEST` | 2v2 Destruction |
| Death Row | `_2x3_Death_Row_2vs2_DEST` | 2v2 Destruction |
| Hesse | `_2x2_Hesse_2vs2_DEST` | 2v2 Destruction |
| Ripple | `_2x3_Ripple_2vs2_DEST` | 2v2 Destruction |
| Tension | `_2x2_Tension_2vs2_DEST` | 2v2 Destruction |
| Teufelsmoor | `_2x2_Teufelsmoor_2vs2_DEST` | 2v2 Destruction |
| Two Lakes | `_2x3_Two_lakes_2vs2_DEST` | 2v2 Destruction |
| Two Ways | `_2x3_TwoWays_2vs2_DEST` | 2v2 Destruction |
| Vertigo | `_2x3_Vertigo_2vs2_DEST` | 2v2 Destruction |
| Airport | `_3x3_Airport_3vs3_CONQ` | 3v3 Conquest |
| Alquizar | `_3x3_Alquizar_3vs3_CONQ` | 3v3 Conquest |
| Cliff | `_4x3_Cliff_3vs3_CONQ` | 3v3 Conquest |
| Cyrus | `_3x3_Cyrus_3vs3_CONQ` | 3v3 Conquest |
| Danger Hills | `_3x3_DangerHills_3vs3_CONQ` | 3v3 Conquest |
| Delsur | `_3x3_DelSur_3vs3_CONQ` | 3v3 Conquest |
| Eiche | `_3x3_Eiche_3vs3_CONQ` | 3v3 Conquest |
| Factory | `_3x3_Factory_3vs3_CONQ` | 3v3 Conquest |
| Isura | `_4x2_Isura_3vs3_CONQ` | 3v3 Conquest |
| Jatibonico | `_3x3_Jatibonico_3vs3_CONQ` | 3v3 Conquest |
| Kreide | `_3x3_Kreide_3vs3_CONQ` | 3v3 Conquest |
| Mount River | `_3x3_MountRiver_3vs3_CONQ` | 3v3 Conquest |
| Railway | `_3x3_Railway_3vs3_CONQ` | 3v3 Conquest |
| Represa | `_4x2_Represa_3vs3_CONQ` | 3v3 Conquest |
| Rift | `_3x3_Rift_3vs3_CONQ` | 3v3 Conquest |
| Rocks | `_3x3_Rocks_3vs3_CONQ` | 3v3 Conquest |
| Rocks (assault) | `_3x3_Rocks_3vs3_CONQ_ASSAULT` | 3v3 Conquest |
| Rosario | `_4x3_Rosario_3vs3_CONQ` | 3v3 Conquest |
| Soroa | `_3x3_Soroa_3vs3_CONQ` | 3v3 Conquest |
| Stoneware | `_3x3_Stoneware_3vs3_CONQ` | 3v3 Conquest |
| Surrounded | `_3x3_Surrounded_3vs3_CONQ` | 3v3 Conquest |
| Taler | `_4x2_Taler_3vs3_CONQ` | 3v3 Conquest |
| Triple Strike | `_3x3_TripleStrike_3vs3_CONQ` | 3v3 Conquest |
| Twin Cities | `_3x3_TwinCities_3vs3_CONQ` | 3v3 Conquest |
| Two Ways | `_2x3_TwoWays_3vs3_CONQ` | 3v3 Conquest |
| Urban Frontlines | `_3x3_UrbanFrontlines_3vs3_CONQ` | 3v3 Conquest |
| Valley | `_3x3_Valley_3vs3_CONQ` | 3v3 Conquest |
| Volcano | `_3x3_Volcano_3vs3_CONQ` | 3v3 Conquest |
| Airport | `_3x3_Airport_3vs3_DEST` | 3v3 Destruction |
| Cliff | `_4x3_Cliff_3vs3_DEST` | 3v3 Destruction |
| Cyrus | `_3x3_Cyrus_3vs3_DEST` | 3v3 Destruction |
| Danger Hills | `_3x3_DangerHills_3vs3_DEST` | 3v3 Destruction |
| Delsur | `_3x3_DelSur_3vs3_DEST` | 3v3 Destruction |
| Eiche | `_3x3_Eiche_3vs3_DEST` | 3v3 Destruction |
| Factory | `_3x3_Factory_3vs3_DEST` | 3v3 Destruction |
| Isura | `_4x2_Isura_3vs3_DEST` | 3v3 Destruction |
| Kreide | `_3x3_Kreide_3vs3_DEST` | 3v3 Destruction |
| Mount River | `_3x3_MountRiver_3vs3_DEST` | 3v3 Destruction |
| Railway | `_3x3_Railway_3vs3_DEST` | 3v3 Destruction |
| Rift | `_3x3_Rift_3vs3_DEST` | 3v3 Destruction |
| Rocks | `_3x3_Rocks_3vs3_DEST` | 3v3 Destruction |
| Soroa | `_3x3_Soroa_3vs3_DEST` | 3v3 Destruction |
| Stoneware | `_3x3_Stoneware_3vs3_DEST` | 3v3 Destruction |
| Surrounded | `_3x3_Surrounded_3vs3_DEST` | 3v3 Destruction |
| Taler | `_4x2_Taler_3vs3_DEST` | 3v3 Destruction |
| Triple Strike | `_3x3_TripleStrike_3vs3_DEST` | 3v3 Destruction |
| Twin Cities | `_3x3_TwinCities_3vs3_DEST` | 3v3 Destruction |
| Urban Frontlines | `_3x3_UrbanFrontlines_3vs3_DEST` | 3v3 Destruction |
| Valley | `_3x3_Valley_3vs3_DEST` | 3v3 Destruction |
| Volcano | `_3x3_Volcano_3vs3_DEST` | 3v3 Destruction |
| Alquizar | `_3x3_Alquizar_4vs4_CONQ` | 4v4 Conquest |
| Chemical | `_4x2_Chemical_4vs4_CONQ` | 4v4 Conquest |
| Dark Stream | `_4x2_DarkStream_4vs4_CONQ` | 4v4 Conquest |
| Jatibonico | `_3x3_Jatibonico_4vs4_CONQ` | 4v4 Conquest |
| Represa | `_4x2_Represa_4vs4_CONQ` | 4v4 Conquest |
| Rosario | `_4x3_Rosario_4vs4_CONQ` | 4v4 Conquest |
| Taler | `_4x2_Taler_4vs4_CONQ` | 4v4 Conquest |
| Alquizar | `_3x3_Alquizar_4vs4_DEST` | 4v4 Destruction |
| Chemical | `_4x2_Chemical_4vs4_DEST` | 4v4 Destruction |
| Represa | `_4x2_Represa_4vs4_DEST` | 4v4 Destruction |
| Airport | `_3x3_Airport_10vs10_CONQ` | 10v10 Conquest |
| Alquizar | `_3x3_Alquizar_10vs10_CONQ` | 10v10 Conquest |
| Cliff | `_4x3_Cliff_10vs10_CONQ` | 10v10 Conquest |
| Crown | `_5x2_crown_10vs10_CONQ` | 10v10 Conquest |
| Cyrus | `_3x3_Cyrus_10vs10_CONQ` | 10v10 Conquest |
| Danger Hills | `_3x3_DangerHills_10vs10_CONQ` | 10v10 Conquest |
| Dark Stream | `_4x2_DarkStream_10vs10_CONQ` | 10v10 Conquest |
| Eiche | `_3x3_Eiche_10vs10_CONQ` | 10v10 Conquest |
| Factory | `_3x3_Factory_10vs10_CONQ` | 10v10 Conquest |
| Geisa | `_4x3_geisa_10vs10_CONQ` | 10v10 Conquest |
| Iron Waters | `_3x3_IronWaters_10vs10_CONQ` | 10v10 Conquest |
| Isura | `_4x2_Isura_10vs10_CONQ` | 10v10 Conquest |
| Kreide | `_3x3_Kreide_10vs10_CONQ` | 10v10 Conquest |
| Loop | `_5x2_Loop_10vs10_CONQ` | 10v10 Conquest |
| Railway | `_3x3_Railway_10vs10_CONQ` | 10v10 Conquest |
| Represa | `_4x2_Represa_10vs10_CONQ` | 10v10 Conquest |
| Rift | `_3x3_Rift_10vs10_CONQ` | 10v10 Conquest |
| Rocks | `_3x3_Rocks_10vs10_CONQ` | 10v10 Conquest |
| Rosario | `_4x3_Rosario_10vs10_CONQ` | 10v10 Conquest |
| Stoneware | `_3x3_Stoneware_10vs10_CONQ` | 10v10 Conquest |
| Surrounded | `_3x3_Surrounded_10vs10_CONQ` | 10v10 Conquest |
| Taler | `_4x2_Taler_10vs10_CONQ` | 10v10 Conquest |
| Triple Strike | `_3x3_TripleStrike_10vs10_CONQ` | 10v10 Conquest |
| Twin Cities | `_3x3_TwinCities_10vs10_CONQ` | 10v10 Conquest |
| Urban Frontlines | `_3x3_UrbanFrontlines_10vs10_CONQ` | 10v10 Conquest |
| Valley | `_3x3_Valley_10vs10_CONQ` | 10v10 Conquest |
| Volcano | `_3x3_Volcano_10vs10_CONQ` | 10v10 Conquest |
| Airport | `_3x3_Airport_10vs10_DEST` | 10v10 Destruction |
| Crown | `_5x2_crown_10vs10_DEST` | 10v10 Destruction |
| Cyrus | `_3x3_Cyrus_10vs10_DEST` | 10v10 Destruction |
| Danger Hills | `_3x3_DangerHills_10vs10_DEST` | 10v10 Destruction |
| Geisa | `_4x3_geisa_10vs10_DEST` | 10v10 Destruction |
| Iron Waters | `_3x3_IronWaters_10vs10_DEST` | 10v10 Destruction |
| Jatibonico | `_3x3_Jatibonico_10vs10_DEST` | 10v10 Destruction |
| Kreide | `_3x3_Kreide_10vs10_DEST` | 10v10 Destruction |
| Loop | `_5x2_Loop_10vs10_DEST` | 10v10 Destruction |
| Rocks | `_3x3_Rocks_10vs10_DEST` | 10v10 Destruction |
| Rosario | `_4x3_Rosario_10vs10_DEST` | 10v10 Destruction |
| Volcano | `_3x3_Volcano_10vs10_DEST` | 10v10 Destruction |

</details>

## Updates

On the **Docker** tab, update the container when Unraid says **update ready**. That restarts the container, so it stops all five servers and ends every match. The ones with **Auto start** come back by themselves. Settings, map, mods, and pins stay.

The same goes for every other restart of the container, for example after a change on its form. To restart one server alone, use the page.

When Eugen publishes a new server, WARHOST is rebuilt on it, usually within a day. Every image is tested with Eugen's real server before you get it. When a test fails, you keep the last good one. A new WARNO patch does not have to wait for that: Eugen's server says in its own help text that it takes any game version, as long as everyone in the lobby has the same one.

**Going back.** Put a fixed name into **Repository** on the container's form, for example `ghcr.io/matthewariel/warhost:1.22`, and Apply. The [package page](https://github.com/matthewariel/WARHOST/pkgs/container/warhost) lists the names. For `1.22` also change **Settings Folder** and fill in **Public WAN IP**, because that version runs one server per container and does not look up the address. The [install guide](docs/INSTALL-UNRAID.md#going-back) has the steps. Put `ghcr.io/matthewariel/warhost:latest` back when you want updates again.

A container still set to `ghcr.io/suchamoneypit/warhost`, the old name, gets no more updates. Change Repository to `ghcr.io/matthewariel/warhost:latest`.

## Settings files

The Settings Folder has a folder for each server, named after its game port, such as `10400/settings/`. They hold small text files and never the game.

| File | What it is |
| --- | --- |
| `variables.ini` | The lobby: name, map, mods, and rules. You can edit it, and the next start uses it. The page keeps your own lines and comments. |
| `params_for_ai.json` | The decks of the AI players. |
| `login.ini` | Your Eugen login and key, written from the form at every start. |
| `warhost.json` | Auto start, the nickname, the game port, your pins, and what is known of the mods. |
| `banned_clients.ini` | Made by Eugen's server. |
| `*.bak` | The file as it was before the last save on the page. |

`warhost-servers.txt` beside the folders tells WARHOST that this is a folder for several servers. Leave it there.

A container from before 1.30 has the files of its one server right in its Settings Folder, and that goes on working.

With **Write Config From Form** on `false`, WARHOST does not write `login.ini` and does not look up mod versions, so `login.ini`, `variables.ini`, and `params_for_ai.json` have to be in a server's folder already, for example in `10400/settings/`. Without them its place on the page stays empty and cannot be set up there. Saving on the page still works.

`samples/` in this repository shows what the files look like.

## Logs

Click the container on the **Docker** tab and choose **Logs**. All servers write into this one log, and each line of a server starts with its game port, such as `[10401]`. A line like `status: lobby, 2 players, including AI, minimum 2 reached, maximum 4, warmup setting 60s` says who is in. It is printed when it changes, and again about every 5 minutes. The history of these lines is in `.warhost-status.log` in the folder of the server.

Eugen's server prints some lines at every start that look like errors and are normal:

- `Couldn't read 'pkey' or 'cert' file.` and the `openssl` lines under it
- `No rcon port or no rcon password specified, rcon won't be available`
- `Error with deck file params_for_ai.json : you have not specified deck for some alliances, ai won't be available`, as long as you do not play against AI

`Failed to connect to match making server` does mean trouble: nobody can find the server while that goes on.

What to do about a warning is in the [troubleshooting table](docs/INSTALL-UNRAID.md#troubleshooting).

## Keys

Your Eugen login and key come from the Unraid form, and WARHOST writes them only into the `login.ini` of each server. The page never shows them. The log shows only the last 4 characters of the key. Leave both out of screenshots, forum posts, and GitHub issues.

## License

Repository files are MIT ([LICENSE](LICENSE)). The image is built from Eugen's `eugensystems/warno`, which states no license, and includes [DepotDownloader 3.4.0](https://github.com/SteamRE/DepotDownloader/releases/tag/DepotDownloader_3.4.0) under GPL-2.0.

## Documentation

| File | Contents |
| --- | --- |
| [docs/INSTALL-UNRAID.md](docs/INSTALL-UNRAID.md) | First install step by step, moving several containers into one, going back, and troubleshooting |
| [docs/INSTALL-WINDOWS.md](docs/INSTALL-WINDOWS.md) | Install, update, and remove on a Windows PC |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the image, the start code, and the page work, with sources |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why things are the way they are |
| [docs/RELEASING.md](docs/RELEASING.md) | How an image is built, tested, and published |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Goals and known issues |
| [docs/UNRAID-TEMPLATE-GUIDE.md](docs/UNRAID-TEMPLATE-GUIDE.md) | Unraid template guidance that also fits other game servers |
| [docs/AI-WORKFLOW.md](docs/AI-WORKFLOW.md) | Working on this repository with Claude Code and Cursor |

## Made with AI tools

This project was built with AI coding assistants (mainly [Claude](https://claude.com/product/claude-code), and some [Cursor](https://cursor.com)). Humans directed the work, reviewed what shipped, and remain responsible for it. Treat the template like any other community Docker or Unraid project: verify on your own server, and post in the support thread if something is wrong. Notes for working on the agent setup in this repository are in [docs/AI-WORKFLOW.md](docs/AI-WORKFLOW.md).

## Support

Questions and problems go to the [Unraid forum thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/). Leave the Eugen key out of the post.
