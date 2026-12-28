#!/usr/bin/env python3
"""Print the GitHub Release notes for one WARHOST version.

From the repository root:

  python3 scripts/release_notes.py --tag v1.13
  python3 scripts/release_notes.py --tag v1.13 --to <commit>
  python3 scripts/release_notes.py --apply

The summaries below are what a host would notice in that version. A tag with
no summary is an error, so the release job stops before it pushes a tag.
--to is accepted and ignored; the notes do not list commit subjects. The
compare link is last.

--apply writes those notes onto the existing GitHub releases with `gh`.
--self-test checks the summaries.
"""

import argparse
import os
import subprocess
import sys
import tempfile

import next_version

REPO = "https://github.com/matthewariel/WARHOST"

# What a host would notice. A later tag is added here in the publish that
# creates it. The workflow does not invent notes from commit subjects.
WRITTEN = {
    "v0.90": (
        "- First release of the Unraid template. It writes the login and lobby files, then starts Eugen's WARNO server.\n"
        "- The container uses host networking. Each server has its own settings folder and game port, and a second container will not start if that port or folder is already in use.\n"
        "- The preset server is WARHOST - Red Dragon 4v4 on RDPort_JungleLaw_2v2_CONQ, with workshop mod 3811913066/15."
    ),
    "v0.91": (
        "- Map is on the main Docker form, under Server Name.\n"
        "- Settings are written beside the settings folder and moved into place, so a symlink there cannot redirect the dedicated key."
    ),
    "v1.00": (
        "- A new server's settings folder includes its game port. The default is /mnt/user/appdata/warno/10400/settings, and the next container uses the next port in that path."
    ),
    "v1.01": (
        "- The template, docs, and wrapper are under the MIT license. Eugen's server image keeps its own license."
    ),
    "v1.02": (
        "- A new container uses the base-game map Hesse (_2x2_Hesse_2vs2_CONQ) and no workshop mods.\n"
        "- Clearing Workshop Mod List or Workshop Mod Tags leaves them empty. On a container created from an older template, none still clears those fields."
    ),
    "v1.03": "- No change to the server or the Unraid form.",
    "v1.04": (
        "- A Workshop Mod List entry that is only an id, such as 3811913066, is written as id/Version from that mod's Config.ini on each start.\n"
        "- An entry that already includes a version is left as written.\n"
        "- If that version cannot be read and no earlier version was saved, the server does not start."
    ),
    "v1.05": (
        "- The install instructions include one Unraid paste for the main template and one for the dev template.\n"
        "- The clean-slate reset removes those containers, their template files, and their settings folders."
    ),
    "v1.06": (
        "- Optional Lobby Page, off by default. It saves the lobby without stopping the dedicated server.\n"
        "- The page listens on the game port plus 1000 (11400 when the game port is 10400). The Docker log names that port, including when the page is down."
    ),
    "v1.07": (
        "- The Docker field Lobby Page is renamed to WebUI.\n"
        "- A modded map is listed only when its workshop pack is enabled.\n"
        "- The Community Apps install popup asks for the Eugen login and dedicated key."
    ),
    "v1.10": (
        "- The WebUI is on by default. Server name, map, player counts, combat rule, and workshop mods are edited there, and those fields left the Docker form.\n"
        "- A new server is named WARHOST - default server name until that name is changed.\n"
        "- Workshop mods are split into map packs and other mods.\n"
        "- Saving a listed map keeps that scenario's combat rule.\n"
        "- Save and restart reloads the dedicated server, and asks again when nothing changed.\n"
        "- Player limits stay editable, so a smaller match can run on a larger map."
    ),
    "v1.11": "- No change to the server, the Unraid form, or the WebUI.",
    "v1.12": (
        "- The WebUI can set up a PvP or PvE lobby. A PvE save keeps the AI decks across restarts.\n"
        "- The map list is a short picker.\n"
        "- Map packs are listed under Steam Workshop Maps."
    ),
    "v1.13": "- No change to the server, the Unraid form, or the WebUI.",
    "v1.14": (
        "- Save and restart still shows the lobby after it pins a Workshop id. A page port left in TIME_WAIT does not keep the page from starting.\n"
        "- The Docker log and the Unraid form descriptions are shorter.\n"
        "- Support opens the Unraid forum thread."
    ),
    "v1.15": (
        "- Choosing a map sets minimum players to that map's player count. A 10v10 fills 20, so the countdown does not start at 2. Those counts stay editable.\n"
        "- WebUI Port is on the Docker form under Game Port. The first server stays 11400. Each added container needs the next WebUI Port.\n"
        "- The Docker button stays on 11400 until Advanced View WebUI is changed to that port. The open page names the game port and the WebUI port."
    ),
    "v1.16": (
        "- Eugen's dedicated-server image no longer includes Python.\n"
        "- WARHOST installs Python in its own image, so the lobby page still starts and the container can update onto that Eugen image."
    ),
    "v1.17": (
        "- A new server is named WARHOST - Default Server Name until that name is changed. A server that already has a name keeps it.\n"
        "- The open lobby page lists the game port and the WebUI port. The game port says it must be port forwarded TCP/UDP.\n"
        "- Map settings and player counts are separate sections. Choosing a map still fills those counts, and they stay editable. Opposition shows NATO in blue and PACT in red."
    ),
    "v1.18": (
        "- The Docker log shows who is waiting in the lobby: the player count, including AI, the minimum, and the maximum. When the minimum is reached, the line names the warmup setting saved in the lobby, not a live countdown.\n"
        "- A status file left from the previous run is not reported as the current lobby. If the server stops updating that status for more than 30 seconds, the log says so once."
    ),
    "v1.19": (
        "- The settings folder has .warhost-upstream.pid while the server is running. The container removes that file when it exits.\n"
        "- If the dedicated server stops on its own, the container exits with that server's status."
    ),
    "v1.20": (
        "- The GitHub account rename updated the recorded names. The image is ghcr.io/matthewariel/warhost. A container still set to ghcr.io/suchamoneypit/warhost needs that repository edited.\n"
        "- The Docker log names this server's lobby address, such as WebUI listening on http://10.0.1.50:11400/. That address is not the public WAN IP.\n"
        "- The first server can leave Advanced View WebUI at 11400. Each added container sets that box to its WebUI Port, or the Docker button still opens the first server."
    ),
    "v1.21": (
        "- Workshop mods update again. Earlier versions looked up a mod's version once and then kept that number, so players with a newer mod were refused. Every start now checks Steam. Update the container, and each server corrects itself on that start.\n"
        "- If you typed a mod version into variables.ini yourself, it stays, and the Docker log warns when Steam has a newer one. For a mod in the WebUI's lists, Save and restart removes it.\n"
        "- Save and restart refreshes the mods even when nothing else changed.\n"
        "- A server name with an unusual line-break character no longer locks the WebUI, and a settings file the page cannot read shows an error, not an empty form.\n"
        "- A dropped connection no longer stops the WebUI from saving until the next restart.\n"
        "- The map list has the Tropic Storm maps: 151 base-game scenarios. The Destruction scenarios added on 2026-12-14 come in a later version."
    ),
    "v1.22": (
        "- A server name with [ or ], such as [EU] Friday Night, no longer stops the server. Eugen's server cannot read such a name without quotes, so the container stopped, and the WebUI with it. If yours is stuck that way, updating fixes it on the next start. Two cases need the ServerName line in variables.ini corrected by hand: Write Config From Form is off, or the name also has a double quote.\n"
        "- A name with ; is no longer cut off at that character once you press Save in the WebUI and then restart. A name with = works too.\n"
        "- Switching on a mod from the WebUI's lists while Steam cannot be reached no longer stops the container. It starts on the version the image knows and checks again on the next start.\n"
        "- The list of modded maps can be scrolled on laptop screens."
    ),
    "v1.30": """This is the biggest WARHOST update so far. One container now runs all five of your servers, the page is completely new, and the part behind it that starts and watches the game servers was rewritten too. Your server name, map, mods, rules and ports all stay the way they are, so there is nothing to fill in again after the update.

![The new page with five example servers](https://raw.githubusercontent.com/matthewariel/WARHOST/main/docs/images/page.png)

### One container for all your servers

Before this, every server needed its own container, with the same login and key typed in again, its own folder, two ports, and the WebUI box changed by hand. One Eugen key is good for five servers, so now one container just runs all five and there's one page for all of them.

- Every server has its own Start and Stop. You can keep different setups ready, like a 2v2, a 10v10 and one against the AI, and just start the one you want that evening.
- To add a server, open an empty place on the page and press Set up. Then forward its game port. They use 10400 to 10404, one each.
- Auto start decides which servers come back after an update or a reboot, the same idea as Autostart on Unraid's Docker tab. With it off, a server stays off until you press Start.
- You can change the server name right at the top now, just click the pencil next to it. You can also give each server a nickname, only your page shows that one and players still see the server name.
- On a new install nothing starts by itself anymore. You get an example server that is off. Name it, pick a map and start it. That way WARNO's server list doesn't fill up with default servers nobody plays on.
- You don't have to look up your public IP address anymore. WARHOST finds it by itself, and if your provider gives you a new one, the server restarts with it once nobody is in. For that it asks a page of Amazon, or one of Cloudflare. If you want to type the address in, the field is still there under Show more settings. A container you already have keeps the address from its form, [the install guide](https://github.com/matthewariel/WARHOST/blob/main/docs/INSTALL-UNRAID.md#let-warhost-look-up-the-public-address) shows how to switch.
- One server crashing or having bad settings doesn't touch the others. Restarting or updating the container does stop all of them though, so do that when nobody is playing.

### If you already have WARHOST

If you have one container, update it like always. Your server comes back with Auto start on and keeps running the way it did. If you want the other four places too, edit the container and change Settings Folder from `/mnt/user/appdata/warno/10400/settings` to `/mnt/user/appdata/warno`.

If you have several containers, you can move them into one. Nothing gets copied or moved, the new container just looks one folder higher and finds them all:

1. Update all of them, and let each one start once.
2. Stop all but the first one.
3. Edit the first one, change Settings Folder to `/mnt/user/appdata/warno`, make sure WebUI is `true`, and Apply.
4. Open the page. When all your servers are there, remove the other containers.

The servers keep their ports, so there's nothing to change on the router. You don't have to do this right away, your old containers keep working next to each other like before. If you use the CA Cleanup Appdata plugin, don't let it delete the folders of the containers you removed, your servers still use them. [The install guide](https://github.com/matthewariel/WARHOST/blob/main/docs/INSTALL-UNRAID.md#upgrading-from-an-older-version) has every step, also for folders with other names and for more than one Eugen login.

### The new page

- If people are in, Stop and Restart ask first and tell you how many. Both can also wait until everyone has left. So you can pick the next map during a match, and the server restarts with it once the last player is gone.
- You see who has room, how long a match has been going, and whether the server has reached WARNO's online service. If it hasn't, the page says that nobody can find the server and what to check.
- When two people change the same server at the same time, nothing gets overwritten. The page shows both sides and you pick.
- It works on a phone too.

### Maps you can see

- Every map in the lists is drawn now, 234 setups in total. They're WARHOST's own drawings, not pictures from the game. You can search by name and narrow it down by size, rule and map pack.
- Each one shows its zones and where both sides start. Blue zones are closer to where NATO starts, red ones are closer to PACT, and a double line shows the middle of the map. Click Larger on the map to see what each zone is worth.
- Picking a map from a pack switches the pack on and sets the lobby to the size of the map. You can still change that afterwards.
- 17 more setups: the Destruction ones for the Tropic Storm maps, and nine from the Helbe pack.

### Mods that stay up to date

- WARHOST looks on Steam about every 30 minutes while a server runs. When a mod has a new version, that server restarts by itself once nobody has been in for 2 minutes. It never does that with people in. With AI players in the lobby it can't tell (Eugen's server counts the AI as players), so there you press Restart yourself.
- If you don't want that for a mod, pin it to a version on the page. A number you typed into variables.ini yourself still counts as a pin.
- The page now says when a mod is made for an older WARNO. Red Dragon and Galactic Divide are at the moment, so friends have to switch WARNO to that version in Steam before they can join, and there's a button that copies the steps for them.
- If Steam doesn't answer or a mod can't be looked up, you get a sentence about which mod it is and a button to start without it, instead of a container that just stops.

### Password

- There's a new optional field, WebUI Password. One password for the page and all your servers. A sign-in lasts 30 days and survives restarts and updates.
- Without a password, anybody in your home network can open the page, the same as before. Either way, don't forward the page's port to the internet.
- Unraid doesn't add new fields to a container you already have. [The install guide](https://github.com/matthewariel/WARHOST/blob/main/docs/INSTALL-UNRAID.md#add-the-password-to-an-existing-container) shows how to add it, it takes a minute.

### How it looks

- Five looks to pick from under Appearance, each with a light and a dark version. It starts with Signal in dark, which has the red of PACT. Chart is the blue NATO one, and then there's Olive, Field and Graphite.
- New icon, a Hind in front of a sunset with a stack of servers in it. With the Chart look the page has an Apache instead.

### The servers themselves

- Save and restart checks the new settings first. If they can't start, the running server just goes on and the page tells you why.
- If a game server crashes, it's started again. After three crashes within 10 minutes it stays off until you press Start, so it can't loop forever.
- A lobby against AI now opens with its AI players. One that was saved on the old page opened without them. If you have one like that, change anything on the Match rules tab and press Save and restart once.
- An idle server needs a lot less CPU, 0.4% of one core instead of 6.8% in the test lab. It also doesn't write into the settings folder every few seconds anymore, so the disk can sleep.
- Every new image now has to pass a long list of tests with Eugen's real server before anybody gets it, including the ones that are built when Eugen updates their server.

### Going back

- To go back, edit the container and set Repository to `ghcr.io/matthewariel/warhost:1.22`. If you changed Settings Folder, set it back to `/mnt/user/appdata/warno/10400/settings` in the same step, because 1.22 runs one server per container. It also needs your public IP address in the field Public WAN IP again. Your settings work there too, but that version has no password, no Stop and no Auto start, so its server always runs.
- If something of yours reads the file `.warhost-status` in the settings folder, it's gone from there. It's in the container now, `/run/warhost/status`, or `/run/warhost/10400/status` for each server once they share one container.

### Not tested yet

- I haven't moved several containers into one on a real Unraid server yet, and I haven't had real players on more than one server of the same container.
- WARHOST looking up the public IP is new too. I haven't seen a provider change the address while a server runs yet.
- I haven't seen a player join a Red Dragon or Galactic Divide server with the older WARNO yet. If you try it, let me know in the [forum thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/) how it went.""",
}

REQUIRED = {
    "v0.90": "3811913066/15",
    "v0.91": "symlink",
    "v1.00": "/mnt/user/appdata/warno/10400/settings",
    "v1.01": "MIT",
    "v1.02": "_2x2_Hesse_2vs2_CONQ",
    "v1.03": "No change to the server or the Unraid form.",
    "v1.04": "Config.ini",
    "v1.05": "clean-slate",
    "v1.06": "11400",
    "v1.07": "WebUI",
    "v1.10": "Save and restart",
    "v1.11": "No change to the server, the Unraid form, or the WebUI.",
    "v1.12": "PvE",
    "v1.13": "No change to the server, the Unraid form, or the WebUI.",
    "v1.14": "forum thread",
    "v1.15": "WebUI Port",
    "v1.16": "no longer includes Python",
    "v1.17": "Default Server Name",
    "v1.18": "including AI",
    "v1.19": ".warhost-upstream.pid",
    "v1.20": "ghcr.io/matthewariel/warhost",
    "v1.21": "Workshop mods update again",
    "v1.22": "[EU] Friday Night",
    "v1.30": "/mnt/user/appdata/warno",
}


def previous_version_tag(tag, tags):
    target = next_version.parse_version(tag)
    found = []
    for item in tags:
        try:
            version = next_version.parse_version(item)
        except ValueError:
            continue
        if version < target:
            found.append(version)
    if not found:
        return None
    return "v{0}".format(next_version.format_version(max(found)))


def changelog_line(previous, tag):
    if previous is None:
        url = "{0}/commits/{1}".format(REPO, tag)
    else:
        url = "{0}/compare/{1}...{2}".format(REPO, previous, tag)
    return "**Full Changelog**: {0}".format(url)


def render(tag, previous):
    next_version.parse_version(tag)
    if tag not in WRITTEN:
        raise ValueError(
            "no written summary for {0}. Add what a host would notice to scripts/release_notes.py".format(tag)
        )
    return "{0}\n\n{1}\n".format(WRITTEN[tag].rstrip(), changelog_line(previous, tag))


def git_tags():
    completed = subprocess.run(
        ["git", "tag", "--list"],
        cwd=str(next_version.ROOT),
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise ValueError(detail or "git tag --list failed")
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def notes_for(tag, to=None, tags=None):
    del to
    if tags is None:
        tags = git_tags()
    previous = previous_version_tag(tag, tags)
    return render(tag, previous)


def apply_github():
    tags = list(WRITTEN)
    for tag in tags:
        body = notes_for(tag, tags=tags)
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False)
        try:
            handle.write(body)
            handle.close()
            completed = subprocess.run(
                ["gh", "release", "edit", tag, "--notes-file", handle.name],
                cwd=str(next_version.ROOT),
                check=False,
                capture_output=True,
                text=True,
            )
        finally:
            os.unlink(handle.name)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            raise ValueError("{0}: {1}".format(tag, detail or "gh release edit failed"))
        print(tag)


def self_test():
    tags = list(WRITTEN)
    if list(REQUIRED) != tags:
        print("self-test required phrases do not match the written tags", file=sys.stderr)
        return 1
    if previous_version_tag("v1.10", tags) != "v1.07":
        print("self-test previous tag for v1.10", file=sys.stderr)
        return 1
    if previous_version_tag("v1.13", tags) != "v1.12":
        print("self-test previous tag for v1.13", file=sys.stderr)
        return 1
    if previous_version_tag("v1.14", tags) != "v1.13":
        print("self-test previous tag for v1.14", file=sys.stderr)
        return 1
    if previous_version_tag("v0.90", tags) is not None:
        print("self-test v0.90 should be the first tag", file=sys.stderr)
        return 1
    for tag in tags:
        previous = previous_version_tag(tag, tags)
        body = render(tag, previous)
        if REQUIRED[tag] not in body:
            print("self-test {0} missing {1!r}".format(tag, REQUIRED[tag]), file=sys.stderr)
            return 1
        line = changelog_line(previous, tag)
        if body.count(line) != 1 or not body.endswith(line + "\n"):
            print("self-test {0} changelog link".format(tag), file=sys.stderr)
            return 1
    try:
        render("v9.99", "v9.98")
    except ValueError as exc:
        if "v9.99" not in str(exc):
            print("self-test missing-summary error {0}".format(exc), file=sys.stderr)
            return 1
    else:
        print("self-test accepted a tag with no summary", file=sys.stderr)
        return 1
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="Print GitHub Release notes for a WARHOST version.")
    parser.add_argument("--tag", help="Version tag, such as v1.13.")
    parser.add_argument(
        "--to",
        help="Accepted for the release workflow. The notes do not list commits through this revision.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the written summaries onto the GitHub releases with gh.",
    )
    parser.add_argument("--self-test", action="store_true", help="Check the summaries and exit.")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            return self_test()
        if args.apply:
            apply_github()
            return 0
        if not args.tag:
            print("release_notes.py: --tag is required", file=sys.stderr)
            return 1
        sys.stdout.write(notes_for(args.tag, args.to))
    except ValueError as exc:
        print("release_notes.py: {0}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
