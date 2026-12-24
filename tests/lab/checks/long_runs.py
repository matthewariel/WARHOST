"""The soak suite: the same things for hours. Not part of a release run."""
import os
import time

from checks import check
from checks.mods import LISTED, lobby
from checks.restarting import leftovers, one_of_each
from common import PATIENCE, expect, wait_for

CYCLES = int(os.environ.get("LAB_SOAK_CYCLES", "20"))
MINUTES = float(os.environ.get("LAB_SOAK_MINUTES", "30"))


@check("soak-start-stop", f"{CYCLES} starts and stops in a row, each clean (LAB_SOAK_CYCLES)", ("soak",), limit=60 * CYCLES)
def soak_start_stop(rig):
    server = rig.server().start()
    slowest = 0
    for cycle in range(CYCLES):
        begin = time.monotonic()
        server.ready()
        slowest = max(slowest, time.monotonic() - begin)
        one_of_each(server, f"cycle {cycle + 1}: ")
        server.stopped_cleanly()
        expect(not leftovers(server), f"cycle {cycle + 1}: {leftovers(server)}")
        server.start_again()
    server.ready()
    rig.number("slowest start", slowest, "s")


@check("soak-restarts", f"{3 * CYCLES} times Save and restart in one container without a leak", ("soak",), limit=120 * CYCLES)
def soak_restarts(rig):
    server = rig.server().start().ready()
    first = server.memory_mib()
    count = len(server.processes())
    for turn in range(3 * CYCLES):
        name = f"Turn {turn}"
        reply = server.page.save_and_restart(name=name)
        expect(reply.ok and reply.data.get("restarted"), f"turn {turn + 1}: {reply.status} {reply.text[:200]}")
        server.ready()
        expect(server.loaded().get("ServerName") == name, f"turn {turn + 1}: loaded {server.loaded().get('ServerName')}")
    one_of_each(server)
    last = server.memory_mib()
    rig.number("memory before", first, "MiB")
    rig.number("memory after", last, "MiB")
    expect(len(server.processes()) <= count + 1, f"{count} processes became {len(server.processes())}")
    expect(last < first + 50, f"memory grew from {first:.0f} to {last:.0f} MiB")


@check("soak-idle", f"{MINUTES:g} idle minutes: the page always answers, the status stays fresh, nothing grows (LAB_SOAK_MINUTES)", ("soak",),
       limit=int(60 * MINUTES + 300))
def soak_idle(rig):
    server = rig.server().start().ready()
    wait_for(server.status, 30, "the first status file")
    pid, memory, cpu, begin = server.game()["pid"], server.memory_mib(), server.cpu_seconds(), time.monotonic()
    while time.monotonic() < begin + 60 * MINUTES:
        expect(server.page.answers(), f"the page stopped answering after {time.monotonic() - begin:.0f} s")
        age = time.time() - int(server.status().get("Timestamp", 0))
        expect(age < 40 * PATIENCE, f"the status file is {age:.0f} s old")
        time.sleep(5)
    expect(server.game()["pid"] == pid, "the game process changed on its own")
    rig.number("idle CPU", 100 * (server.cpu_seconds() - cpu) / (time.monotonic() - begin), "% of one core")
    rig.number("memory growth", server.memory_mib() - memory, "MiB")
    rig.number("settings folder", int(rig.sh(f"du -sk /lab/{server.key}/settings").split()[0]), "KiB")
    expect(server.memory_mib() < memory + 50, "memory grew by more than 50 MiB")


@check("soak-new-mods-steam-hangs", "Eight mods that were never looked up and a Steam that never answers: the server still starts, within 7 minutes",
       ("soak",), limit=600)
def soak_new_mods_steam_hangs(rig):
    server = rig.server()
    server.write("variables.ini", lobby("-".join(LISTED)))
    server.steam.hang()
    begin = time.monotonic()
    server.start().lobby(420)
    rig.number("first start with a hanging Steam", time.monotonic() - begin, "s")
    got = [part.split("/")[0] for part in server.loaded().get("ModList", "").split("-")]
    expect(got == list(LISTED), f"the game server loaded {got}")
