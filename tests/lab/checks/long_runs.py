"""The soak suite: the same things for hours. Not part of a release run."""
import os
import time

from checks import check
from checks.restarting import leftovers, one_of_each
from checks.several import expect_same, fill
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
        expect(reply.restarted, f"turn {turn + 1}: {reply.status} {reply.text[:200]}")
        server.ready()
        expect(server.loaded().get("ServerName") == name, f"turn {turn + 1}: loaded {server.loaded().get('ServerName')}")
    one_of_each(server)
    last = server.memory_mib()
    rig.number("memory before", first, "MiB")
    rig.number("memory after", last, "MiB")
    expect(len(server.processes()) <= count + 1, f"{count} processes became {len(server.processes())}")
    expect(last < first + 50, f"memory grew from {first:.0f} to {last:.0f} MiB")


@check("soak-idle", f"{MINUTES:g} idle minutes with five servers: the page always answers, every status stays fresh, nothing grows (LAB_SOAK_MINUTES)", ("soak",),
       limit=int(60 * MINUTES + 300))
def soak_idle(rig):
    server = rig.server(layout="many")
    ports = fill(server, 5)
    server.start()
    for port in ports:
        server.lobby(90, port)
        wait_for(lambda: server.status(port), 30, f"the first status file of port {port}")
    server.answering()
    games, memory, cpu, begin = server.games(), server.memory_mib(), server.cpu_seconds(), time.monotonic()
    while time.monotonic() < begin + 60 * MINUTES:
        expect(server.page.answers(), f"the page stopped answering after {time.monotonic() - begin:.0f} s")
        for port in ports:
            age = time.time() - int(server.status(port).get("Timestamp", 0))
            expect(age < 40 * PATIENCE, f"the status file of port {port} is {age:.0f} s old")
        time.sleep(5)
    expect_same(server, games, ports, "while nobody did anything")
    # The questions above run in the container and count too. Left alone it needs less than a tenth of this, see docs/EVIDENCE.md.
    rig.number("CPU with the lab's questions", 100 * (server.cpu_seconds() - cpu) / (time.monotonic() - begin), "% of one core")
    rig.number("memory growth", server.memory_mib() - memory, "MiB")
    rig.number("settings folder", int(rig.sh(f"du -sk {server.host}").split()[0]), "KiB")
    expect(server.memory_mib() < memory + 50, "memory grew by more than 50 MiB")
