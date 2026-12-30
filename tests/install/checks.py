"""What has to work after WARHOST was installed, on Unraid and with plain Docker. run.py runs these.

A check gets `rig`: rig.box(...) gives a pretend Unraid, rig.image is the image to test, rig.another the same one as a newer build, rig.old the last release with one server for a container.
"""
import json
import pathlib
import re
import sys
import xml.etree.ElementTree

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(HERE), str(REPO / "tests/lab")]

import compose  # noqa: E402
from common import expect, wait_for  # noqa: E402
from page import OldPage, Page  # noqa: E402

FORM, OLD_FORM = REPO / "templates/warhost.xml", HERE / "forms/warhost-1.22.xml"
LATEST, DEV = "ghcr.io/matthewariel/warhost:latest", "ghcr.io/matthewariel/warhost:dev"
LOGIN = {"Eugen Login": "YOUR_EUGEN_LOGIN_HERE", "Eugen Dedicated Key": "YOUR_EUGEN_DEDICATED_KEY_HERE"}
# An address for documentation. Without one a server does not start here, because nobody can be asked for it.
PUBLIC_IP = {"Public WAN IP": "203.0.113.10"}
APPDATA = "/mnt/user/appdata/warno"
LOBBY = "Entering in matchmaking state"  # Eugen's server says this once its lobby is open
ALL = {}


def check(name, promise, unraid=True):
    """`promise` is what an owner gets from it. `unraid` says whether the version of Unraid makes a difference."""
    def add(function):
        ALL[name] = (function, promise, unraid)
        return function
    return add


def page_of(box, kind=Page):
    page = kind(f"http://{box.ip}:11400", 10400)
    wait_for(page.answers, 60, "an answer from the page")
    return page


def in_state(page, state, port=10400, seconds=90):
    wait_for(lambda: page.servers()[port]["state"] == state, seconds, f"the server on port {port} being in the state {state}")


@check("form", "The form keeps the rules of Community Apps, as far as they can be read without signing in there", unraid=False)
def form(rig):
    # https://ca.unraid.net/submit/help/xml-field-reference, read 2026-12-30. Validate and Scan there check more.
    root = xml.etree.ElementTree.parse(FORM).getroot()
    text = {item.tag: (item.text or "").strip() for item in root}
    expect(root.tag == "Container" and root.get("version") == "2", "it is no form of version 2")
    for tag in ("Name", "Repository", "Overview", "Support", "Project", "Category", "Icon", "TemplateURL"):
        expect(text.get(tag), f"{tag} is empty")
        expect(sum(item.tag == tag for item in root) == 1, f"there is more than one {tag}")
    expect(sum(item.tag == "Requires" for item in root) == 1, "there must be one Requires")
    expect(not re.search(r"<[a-z/]", text["Overview"]), "the Overview has HTML")
    expect(re.match(r"https://(raw\.githubusercontent\.com|cdn\.jsdelivr\.net)/", text["Icon"]), f"pictures from {text['Icon']} are refused")
    expect(not re.search(r"[;&|`]|\$\(", text.get("PostArgs", "")), "PostArgs has shell signs, and such an app is blocked")
    for item in root.iter("Config"):
        what = f"the field {item.get('Name')}"
        expect(item.get("Type") in ("Path", "Port", "Variable", "Label", "Device"), f"{what} has the type {item.get('Type')}")
        expect(item.get("Display") in ("always", "advanced", "always-hide", "advanced-hide"), f"{what} is shown {item.get('Display')}")
        expect({item.get("Required"), item.get("Mask")} <= {"true", "false"}, f"{what} needs true or false for Required and Mask")
        expect(item.get("Name") and item.get("Target") and item.get("Description"), f"{what} lacks a name, a target or a description")


@check("unraid-install", "A new install from the form: Unraid runs the approved command, WebUI in the menu opens the page, and no game server starts by itself")
def unraid_install(rig):
    with rig.box({LATEST: rig.image, DEV: rig.image}) as box:
        command = box.apply(FORM, LOGIN)
        seen = "\n".join([*command[:-1], re.sub(r":(dev|latest)$", ":TAG", command[-1])]) + "\n"
        approved = HERE / "approved/unraid.txt"
        if rig.approve:
            approved.write_text(seen)
        expect(seen == approved.read_text(), f"Unraid {box.version} runs another command than approved/unraid.txt has. If that is meant: run.py --approve. It runs:\n{seen}")
        page = page_of(box)
        address = box.web_address("WARHOST")
        expect(address == f"http://{box.ip}:11400/", f"WebUI in the menu leads to {address!r}, and the page is on {box.ip}")
        tiles = page.servers()
        expect({port: tile["state"] for port, tile in tiles.items()} == {10400: "stopped", **dict.fromkeys(range(10401, 10405), "empty")}, f"the page has {tiles}")
        expect("warno-server" not in box.sh("ps -o args"), "a game server runs")
        expect(box.sh(f"stat -c %u:%g {APPDATA}").strip() == "99:100", "the settings folder does not belong to Unraid's own user")

        # The owner names it, fills in the address, and starts it.
        box.edit("WARHOST", PUBLIC_IP)
        page = page_of(box)
        expect(page.save(name="Installed by hand", map="_2x2_Hesse_2vs2_CONQ").ok, "the page did not save")
        expect(page.do("start").ok, "Start was refused")
        in_state(page, "lobby")
        expect(page.do("about", auto_start=True).ok, "Auto start was refused")

        code = box.stop("WARHOST")
        expect(code != 137, "Unraid's Stop had to kill the container after its 10 seconds")
        box.start("WARHOST")
        in_state(page_of(box), "lobby")
        # A password, typed into the form later.
        box.edit("WARHOST", {"WebUI Password": "open sesame"})
        page = page_of(box)
        expect(page.get("/api/servers").status == 401 and page.sign_in("open sesame").ok, "the password on the form does not count")
        lobby = page.lobby()
        expect((lobby["name"], lobby["map"]) == ("Installed by hand", "_2x2_Hesse_2vs2_CONQ"), f"after Edit and Apply the server is {lobby['name']} on {lobby['map']}")


@check("unraid-update", "A container of 1.22 with the form of then gets the update: its server comes back with its name, map and sizes, "
       "and with the Settings Folder one step up there are five places")
def unraid_update(rig):
    # Without mods: they need Steam, and the lab has a stand-in for that (several-become-one, upgrade-stuck-mod).
    with rig.box({LATEST: rig.old}) as box:
        box.write(f"{APPDATA}/10400/settings/variables.ini", 'ServerName = "[EU] Friday Night"\nMap = _2x2_Hesse_2vs2_CONQ\nNbMaxPlayer = 4\nMaxTeamSize = 2\nNbMinPlayer = 2\n')
        box.apply(OLD_FORM, {**LOGIN, **PUBLIC_IP})
        wait_for(lambda: LOBBY in box.log("WARHOST"), 120, "the old release opening its lobby")
        before = page_of(box, OldPage).lobby()
        box.offer({LATEST: rig.image})
        box.update("WARHOST")
        page = page_of(box)
        in_state(page, "lobby")

        def same(when):
            now = page.lobby()
            wrong = {key: (before[key], now[key]) for key in ("name", "map", "players", "team", "minimum") if before[key] != now[key]}
            expect(not wrong and now["name"] == "[EU] Friday Night", f"{when} this is different: {wrong or now['name']}")
        same("after the update")
        expect(page.servers()[10400]["auto_start"], "the server would not come back after the next restart")

        # The guide: change Settings Folder to the folder above.
        box.edit("WARHOST", {"Settings Folder": APPDATA})
        page = page_of(box)
        in_state(page, "lobby")
        same("with the new Settings Folder")
        expect(sorted(page.servers()) == list(range(10400, 10405)), f"the places are {sorted(page.servers())}")

        # And back, as "Going back" in the guide has it.
        box.edit("WARHOST", {"Settings Folder": f"{APPDATA}/10400/settings"})
        in_state(page_of(box), "lobby")


@check("compose", "The steps of the README for Docker without Unraid, typed as they stand there: the page is up, and after an update, a down and an up everything is still there", unraid=False)
def with_compose(rig):
    steps = compose.section((REPO / "README.md").read_text(), "Other Docker hosts")
    lines, update = compose.commands(steps)
    expect(len(lines) == 3 and lines[0].startswith("curl -O ") and lines[1] == "docker compose up -d" and update, f"the README has other steps than this check knows: {lines}, {update}")
    with rig.box({LATEST: rig.image}, mounts=(f"{REPO}:/repo:ro",)) as box:
        box.write("/usr/local/bin/curl", compose.CURL.replace("@PROJECT@", "matthewariel/WARHOST"))
        box.sh("chmod +x /usr/local/bin/curl && mkdir -p /home/warhost")

        def types(line):
            return box.types(line, "/home/warhost")
        types(lines[0])
        # The two values marked CHANGE stay as they are: they are the placeholders. The address is filled in as for any test.
        types("""sed -i 's/EXPOSEDIP: ""/EXPOSEDIP: "203.0.113.10"/' docker-compose.yml && grep -q 203.0.113.10 docker-compose.yml""")
        types(lines[1])
        page = page_of(box)
        expect("WebUI listening" in types(f"timeout 5 {lines[2]} || [ $? = 124 ]"), "the log on the screen does not say where the page is")
        expect(page.servers()[10400]["state"] == "stopped", "a server started by itself")
        expect(page.save(name="Without Unraid").ok and page.do("start").ok, "the page did not save and start")
        in_state(page, "lobby")
        expect(page.do("about", auto_start=True).ok, "Auto start was refused")
        box.offer({LATEST: rig.another})
        first = box.docker("inspect", "-f", "{{.Image}}", "warhost")
        for line in (update, "docker compose down", "docker compose up -d", "docker compose restart"):
            types(line)
            if line == update:
                expect(box.docker("inspect", "-f", "{{.Image}}", "warhost") != first, "the container still has the old image after the update")
            if line.endswith("down"):
                expect(not box.docker("ps", "-aq").strip(), "down left a container")
                continue
            page = page_of(box)
            in_state(page, "lobby")
            expect(page.lobby()["name"] == "Without Unraid", f"after {line!r} the server is called {page.lobby()['name']}")
        expect("10400" in box.sh("ls /home/warhost/warhost"), "the settings are not in ./warhost beside the file")
        ports = json.loads(box.docker("inspect", "-f", "{{json .HostConfig.NetworkMode}}", "warhost"))
        expect(ports == "host", f"the container is on the network {ports}")
