"""From an old release to this image, and back again."""
from checks import BOTH, check
from checks.mods import OSLO, loads, lobby
from common import expect, wait_for


@check("upgrade-stuck-mod", "A folder from the old release, whose mod number stopped moving, is followed again after the update", BOTH, needs_old=True)
def upgrade_stuck_mod(rig):
    server = rig.server(image=rig.upgrade_from)
    server.write("variables.ini", lobby(OSLO, "From the old release"))
    server.steam.publish(OSLO, 14, 1000)
    server.start().ready()
    server.steam.publish(OSLO, 17, 2000)
    server.again().ready()
    stuck = server.loaded().get("ModList")
    rig.note(f"the old release loaded {stuck} while Steam had 17")
    before = server.settings()
    server.replace(rig.image)
    server.ready()
    loads(server, f"{OSLO}/17", "after the update")
    after = server.settings()
    expect({**after, "ModList": ""} == {**before, "ModList": ""}, f"the update changed other settings: {before} to {after}")
    expect(server.page.lobby()["name"] == "From the old release", "the page shows another name")


@check("rollback", "The old release still runs on a folder that this image has used, with the same lobby", needs_old=True)
def rollback(rig):
    server = rig.server()
    server.write("variables.ini", lobby(OSLO))
    server.steam.publish(OSLO, 17, 1000)
    server.start().ready()
    reply = server.page.save_and_restart(name="[EU] Going back", money=1500)
    expect(reply.ok, f"the save was refused: {reply.error}")
    server.ready()
    server.replace(rig.upgrade_from)
    server.ready()
    loaded = server.loaded()
    expect(loaded.get("ServerName") == "[EU] Going back" and loaded.get("ModList") == f"{OSLO}/17", f"the old release loaded {loaded}")
    expect(server.page.lobby()["money"] == 1500, "the old page shows other settings")
    reply = server.page.save_and_restart(name="Back again")
    expect(reply.ok, f"the old page could not save: {reply.error}")
    server.ready()
    server.replace(rig.image)
    server.ready()
    expect(server.loaded().get("ServerName") == "Back again", "the way forward again lost the name")


@check("stopped-then-old-release", "A server that was stopped here and has run on the old release since is not switched off by the next update", needs_old=True)
def stopped_then_old(rig):
    server = rig.server().start().ready()
    server.told("stop", when="now")
    server.becomes("stopped")
    server.replace(rig.upgrade_from).ready()
    wait_for(lambda: server.status_text(), 30, "the old release writing its status")
    server.replace(rig.image).ready()
    expect(server.told("state")["state"] == "lobby", "the server is off")
