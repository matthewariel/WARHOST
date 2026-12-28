#!/usr/bin/env python3
"""What one server must not do to the others: PID 1's main loop inside this process, turn by turn.

The game servers are small scripts, the page is never started, and nobody waits 30 seconds for the next look at a folder.
tests/start_code_test.py has the same code as a real process.
"""
import fcntl
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "tests")]

from differential import free_port, lobby  # noqa: E402
from warhost import control, form as unraid, log, supervisor  # noqa: E402

STAYS = "#!/bin/sh\necho Entering in matchmaking state\nexec sleep 1000\n"


class Signals:
    stop = False

    def wake(self):
        pass

    def sleep(self, seconds):
        time.sleep(min(seconds, 0.01))


class Loop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-loop-")
        self.addCleanup(folder.cleanup)
        self.work = pathlib.Path(folder.name)
        self.mount = self.work / "server/settings"
        self.mount.mkdir(parents=True)
        (self.work / "ports").mkdir()
        script = self.work / "server/entrypoint2.sh"
        script.write_text(STAYS)
        script.chmod(0o755)
        self.said = []
        for name in ("say", "complain"):
            for module in [module for path, module in sys.modules.items() if path.startswith("warhost") and hasattr(module, name)]:
                self.addCleanup(setattr, module, name, getattr(module, name))
                setattr(module, name, lambda line, *_: self.said.append(log.prefix.get() + line))

    def put(self, folder, **remembered):
        place = self.mount / f"{folder}/settings"
        place.mkdir(parents=True)
        (place / "variables.ini").write_text(lobby(name=f"Server {folder}"))
        (place / "warhost.json").write_text(json.dumps(remembered))
        return place

    def start(self, **env):
        env = {"UPSTREAM_ENTRYPOINT": str(self.work / "server/entrypoint2.sh"), "EUGEN_LOGIN": "YOUR_EUGEN_LOGIN_HERE", "PATH": os.environ["PATH"],
               "EUGEN_DEDICATED_KEY": "YOUR_EUGEN_DEDICATED_KEY_HERE", "EXPOSEDIP": "203.0.113.10", "EXPOSEDPORT": "10400", "WEB_UI": "true",
               "WEB_PORT": str(free_port()), "WARHOST_PORT_TABLE": str(self.work / "ports"), "WARHOST_RUN_DIR": str(self.work / "run"), **env}
        self.boss = supervisor.Supervisor(unraid.read(env), [], env, Signals(), str(REPO))
        self.addCleanup(self.clean_up)
        if self.boss.page:
            self.boss.page.tick = lambda: None
        for port, server in self.boss.servers.items():
            self.boss.for_one(server, lambda: server.engine.boot(always=port == self.boss.first()))
        self.boss.look_at = self.boss.clock.steady() + 30

    def clean_up(self):
        for server in self.boss.servers.values():
            process = server.engine.game.process
            if process and process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            for reader in server.engine.game.readers:
                reader.join(2)
            os.close(server.lock)
        if self.boss.page:
            self.boss.control.socket.close()

    def until(self, look, seconds=10):
        end = time.monotonic() + seconds
        while not look():
            if time.monotonic() > end:
                self.fail(f"nothing happened: {self.ask('servers')}\n" + "\n".join(self.said))
            self.boss.turn()

    def ask(self, command, **fields):
        request = control.Request(*control.check({"command": command, **({} if command == "servers" else {"server": 10400}), **fields}))
        self.boss.asked(request)
        return request._answer

    def states(self):
        return {tile["port"]: tile["state"] for tile in self.ask("servers")["servers"]}

    def test_a_new_public_address_reaches_every_server_that_runs(self):
        for port in (10400, 10401, 10402):
            self.put(port, auto_start=port != 10402)
        wget = self.work / "bin/wget"
        wget.parent.mkdir()
        wget.write_text(f"#!/bin/sh\ncat {self.work}/address\n")
        wget.chmod(0o755)
        (self.work / "address").write_text("203.0.113.20\n")
        self.start(EXPOSEDIP="", PATH=f"{wget.parent}:{os.environ['PATH']}", WARHOST_ADDRESS_CHECK="1")
        self.until(lambda: list(self.states().values())[:2] == ["lobby", "lobby"])
        self.assertFalse(self.ask("state", server=10401)["address_changed"])
        (self.work / "address").write_text("203.0.113.30\n")
        self.until(lambda: self.ask("state", server=10400)["address_changed"] and self.ask("state", server=10401)["address_changed"])
        self.assertFalse(self.ask("state", server=10402)["address_changed"], "it is off")
        self.until(lambda: sum("internet connection has changed" in line for line in self.said) == 2)

    def test_a_server_that_still_runs_in_another_container_is_left_alone_and_taken_over_later(self):
        self.put(10400, auto_start=True)
        for port, auto_start in ((10401, True), (10402, False)):
            self.put(port, auto_start=auto_start, nickname=f"Old {port}")
        held = [open(self.mount / f"{port}/settings/warhost.lock", "w") for port in (10401, 10402)]
        for file in held:
            self.addCleanup(file.close)
            fcntl.flock(file, fcntl.LOCK_EX)
        self.start()
        self.until(lambda: self.states()[10400] == "lobby")
        state = self.ask("state", server=10401)
        self.assertEqual((state["state"], state["problem_code"], state["saved"]), ("closed", "held", None))
        self.assertIn("Another container runs the server on game port 10401 with this same settings folder. Stop that container.", state["problem"])
        self.assertEqual(self.ask("start", server=10401)["error_code"], "not_set_up")
        handles = len(os.listdir("/proc/self/fd"))
        for _ in range(5):
            self.boss.look_at_closed()
        self.assertEqual(len(os.listdir("/proc/self/fd")), handles, "every look left a file open")
        self.assertEqual(sum("10401 cannot run now" in line for line in self.said), 1, "once is enough")
        # The other container writes its last word, and ends.
        (self.mount / "10401/settings/variables.ini").write_text(lobby(name="Its last name"))
        for file in held:
            file.close()
        self.until(lambda: self.boss.clock.steady() < self.boss.look_at)
        self.assertEqual(self.states()[10401], "closed", "not before it is time")
        self.boss.look_at = 0
        self.until(lambda: self.states()[10401] == "lobby")
        self.assertEqual((self.ask("state", server=10401)["running"]["serverName"], self.states()[10402]), ("Its last name", "stopped"))
        self.assertEqual(self.ask("state", server=10402)["nickname"], "Old 10402")

    def test_a_folder_that_is_put_in_order_or_taken_away_frees_its_slot(self):
        self.put(10400)
        for port in (10401, 10402):
            self.put(port, auto_start=False)
            # Both are named after the port, so nobody can tell which one it is.
            (self.mount / f"{port}/variables.ini").write_text(lobby(name="Twin"))
        self.start()
        self.assertEqual([self.states()[port] for port in (10401, 10402)], ["closed", "closed"])
        (self.mount / "10401/variables.ini").unlink()
        (self.mount / "10402").rename(self.work / "away")
        self.boss.look_at_closed()
        self.assertEqual([self.states()[port] for port in (10401, 10402)], ["stopped", "empty"])

    def test_a_copy_of_a_server_s_folder_is_never_written_over(self):
        self.put(10400, port=10400)
        copy = self.put(10401, port=10400, nickname="Copy")
        self.put(10402, port=12000)
        before = {path: path.read_bytes() for path in self.mount.rglob("*.*") if path.is_file()}
        self.start()
        self.assertEqual(self.states(), {10400: "stopped", 10403: "empty", 10404: "empty", 10405: "empty", 12000: "stopped"})
        self.assertIn("warning: There is a server in 10401/settings that is not used, because it says that it is the server on a game port that another folder has already.", "\n".join(self.said))
        for port in (10401, 10402):
            self.assertEqual(self.ask("create", server=port)["error_code"], "unknown_server")
        self.assertEqual({path: path.read_bytes() for path in before if path.parent == copy}, {path: text for path, text in before.items() if path.parent == copy})
        # And one that is copied while the container runs.
        later = self.mount / "10403/settings"
        later.mkdir(parents=True)
        (later / "variables.ini").write_text(lobby(name="Mine"))
        (later / "warhost.json").write_text('{"port": 12000}')
        self.assertEqual(self.ask("create", server=10403)["error_code"], "unknown_server")
        self.assertIn("Mine", (later / "variables.ini").read_text())

    def test_an_error_of_warhost_s_own_in_one_server_stays_there(self):
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        self.start()
        self.until(lambda: self.states()[10400] == self.states()[10401] == "lobby")
        broken = self.boss.servers[10400].engine

        def fails(*_):
            raise ValueError("a mistake")
        broken._look = fails
        broken.look_at = 0
        for _ in range(5):
            self.boss.turn()
        self.assertEqual(sum("[10400] warning: WARHOST had a problem of its own and goes on: ValueError: a mistake" in line for line in self.said), 1)
        os.killpg(self.boss.servers[10401].engine.game.process.pid, signal.SIGKILL)
        self.until(lambda: self.states()[10401] == "failed")
        self.boss.servers[10401].desk.picture = fails
        self.assertEqual(self.states(), {10400: "lobby", 10401: "closed", 10402: "empty", 10403: "empty", 10404: "empty"})
        self.assertEqual(self.ask("state", server=10401)["error_code"], "own")

    def test_an_error_while_the_container_ends_does_not_keep_it_up(self):
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        self.start()
        self.until(lambda: self.states()[10400] == self.states()[10401] == "lobby")

        def fails(*_):
            raise ValueError("a mistake")
        self.boss.servers[10400].engine._stopping = fails
        self.boss.signals.stop = True
        self.until(lambda: self.boss.exit_code() is not None)
        self.assertEqual((self.boss.exit_code(), [server.engine.game.alive() for server in self.boss.servers.values()]), (1, [False, False]))
        self.assertEqual(self.ask("state")["error_code"], "called_off")

    def test_a_folder_that_becomes_a_link_is_not_followed(self):
        place = self.put(10400)
        self.start()
        revision = self.ask("state")["revision"]
        place.rename(self.work / "elsewhere")
        place.symlink_to(self.work / "elsewhere")
        before = {path.name: path.read_bytes() for path in (self.work / "elsewhere").iterdir()}
        for command, fields in (("save", {"lobby": {"serverName": "New"}, "revision": revision}), ("about", {"auto_start": True, "nickname": "New"}),
                                ("mod", {"id": "3811913066", "mode": "pin", "version": "27"})):
            answer = self.ask(command, **fields)
            self.assertEqual((answer["ok"], answer["error_code"]), (False, "folder"), command)
        self.ask("start")
        self.until(lambda: self.ask("state")["state"] == "failed")
        self.assertIn("is not a folder of its own but a link", self.ask("state")["problem"])
        self.assertEqual({path.name: path.read_bytes() for path in (self.work / "elsewhere").iterdir()}, before)

    def test_a_disk_that_is_full_makes_no_half_server(self):
        self.put(10400)
        self.start()
        writes, write_new = [], supervisor.folder.write_new

        def full(path, text, mode=0o600):
            writes.append(path)
            if len(writes) >= self.room:
                raise OSError(28, "No space left on device")
            write_new(path, text, mode)
        supervisor.folder.write_new = full
        self.addCleanup(setattr, supervisor.folder, "write_new", write_new)
        for self.room in (1, 2):
            writes.clear()
            answer = self.ask("create", server=10401)
            self.assertFalse(answer["ok"], answer)
        supervisor.folder.write_new = write_new
        layout = supervisor.places.look(str(self.mount), 10400)
        self.assertFalse(any(one.auto_start for one in layout.servers))
        state = self.ask("create", server=10401)
        self.assertEqual((state["state"], state["auto_start"], state["saved"]["serverName"]), ("stopped", False, "WARHOST - Default Server Name"))

    def test_a_disk_that_was_full_when_the_container_started_needs_no_restart(self):
        self.put(10400, auto_start=True)
        mark = supervisor.places.mark
        self.addCleanup(setattr, supervisor.places, "mark", mark)

        def full(_):
            raise log.Refused("Could not write into the Settings Folder: No space left on device.", "folder")
        supervisor.places.mark = full
        self.start()
        self.assertEqual(self.states(), {10400: "starting", **dict.fromkeys(range(10401, 10405), "empty")})
        self.assertEqual((self.ask("state", server=10401)["problem_code"], self.ask("create", server=10401)["error_code"]), ("folder", "folder"))
        self.assertLessEqual(self.boss.wait(), 30, "it has to look again by itself")
        supervisor.places.mark = mark
        self.boss.look_at = 0
        self.boss.turn()
        self.assertEqual(self.ask("state", server=10401)["problem_code"], "")
        self.assertEqual(self.ask("create", server=10401)["state"], "stopped")
        self.assertTrue((self.mount / supervisor.places.MARKER).exists())

    def test_an_error_that_belongs_to_no_server_ends_no_match(self):
        """For example no free file handle, just when the page is started again."""
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        self.start()
        turns = []

        def fails():
            turns.append(self.states())
            self.boss.signals.stop = len(turns) == 40
            raise OSError(24, "Too many open files")
        self.boss.page.tick, self.boss.page.end = fails, lambda: None
        self.assertEqual(self.boss.run(), 143, "only docker stop ends it")
        self.assertEqual(list(turns[-1].values())[:2], ["lobby", "lobby"])
        self.assertEqual(sum("WARHOST had a problem of its own and goes on: OSError: [Errno 24] Too many open files" in line for line in self.said), 1)

    def test_an_error_while_a_folder_is_taken_closes_only_that_server(self):
        for port in (10400, 10401):
            self.put(port, auto_start=True)
        make = supervisor.Server
        self.addCleanup(setattr, supervisor, "Server", make)

        def fails(shared, place, *rest):
            if place.port == 10401:
                raise MemoryError("a mistake")
            return make(shared, place, *rest)
        supervisor.Server = fails
        self.start()
        self.until(lambda: self.states()[10400] == "lobby")
        state = self.ask("state", server=10401)
        self.assertEqual((state["state"], state["problem_code"]), ("closed", "folder"))
        self.assertIn("WARHOST ran into an error of its own (MemoryError: a mistake", state["problem"])
        # The folder is fine by now, but its server has a mistake of its own at the start.
        supervisor.Server = make
        boot = supervisor.Server._open

        def opens(server, *rest):
            boot(server, *rest)
            server.engine.boot = fails_too

        def fails_too(always):
            raise RuntimeError("another one")
        supervisor.Server._open = opens
        self.addCleanup(setattr, supervisor.Server, "_open", boot)
        self.boss.look_at_closed()
        self.assertEqual({port: self.states()[port] for port in (10400, 10401)}, {10400: "lobby", 10401: "stopped"})

    def test_without_a_page_a_first_server_that_is_held_elsewhere_is_not_replaced_by_another(self):
        for port in (10400, 10401):
            self.put(port, auto_start=False)
        with open(self.mount / "10400/settings/warhost.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.start(WEB_UI="false")
            self.assertEqual(self.states(), {10400: "closed", 10401: "stopped", **dict.fromkeys((10402, 10403, 10404), "empty")})
            self.assertIsNone(self.boss.exit_code())
        self.boss.look_at = 0
        self.until(lambda: self.states()[10400] == "lobby")
        self.assertEqual(self.states()[10401], "stopped")

    def test_a_first_game_port_that_two_folders_claim_is_not_pushed_out_by_five_others(self):
        for port in range(10400, 10406):
            self.put(port, auto_start=False)
        for port in (10400, 10405):
            (self.mount / f"{port}/variables.ini").write_text(lobby(name="Twin"))
        self.put(10406, auto_start=False)
        self.start()
        self.assertEqual(self.states(), {10400: "closed", **dict.fromkeys(range(10401, 10405), "stopped")})
        self.assertIn("warning: The server on game port 10405 is not used. Two folders say that they are the server on game port 10405: ", "\n".join(self.said))
        self.assertEqual([one["port"] for one in self.ask("servers")["left_out"]], [10406])

    def test_what_a_server_leaves_behind_holds_the_container_up_for_a_second_at_most(self):
        """Five servers with a child that keeps their log open would otherwise need longer than Docker waits."""
        waited = []

        class Reader:
            def join(self, seconds):
                waited.append(seconds)
                time.sleep(seconds)
        from warhost.game import Game
        game = Game.__new__(Game)
        game.process = subprocess.Popen(["true"], start_new_session=True)
        game.process.wait()
        game.readers = [Reader(), Reader()]
        self.assertFalse(game.alive())
        self.assertLess(sum(waited), 1.1)


if __name__ == "__main__":
    unittest.main()
