#!/usr/bin/env python3
"""The state machine, its guards and what the page may ask, with a clock that is moved by hand.

No game server, no Steam, no network, no waiting. The files are real, in a temporary folder.
"""
import errno
import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "tests")]

import fake_engine  # noqa: E402
from warhost import catalog, control, desk, engine as machine, form as unraid, log, memory as memory_module, mods, server, settings, steam  # noqa: E402
from warhost.log import Refused  # noqa: E402
from warhost.memory import Memory  # noqa: E402
from warhost.status import Report  # noqa: E402
from warhost.steam import About, Config  # noqa: E402

OSLO, RAMSTEIN, UNLISTED = "3474588989", "3705706772", "3999999998"
CATALOG = catalog.load(str(REPO / "webui/scenarios.json"))
HOUR, DAY = 3600, 24 * 3600
START = 1_800_000_000


class Clock:
    def __init__(self):
        self.time, self.up_time, self.chance = float(START), 1000.0, 0.0

    def now(self):
        return self.time

    def steady(self):
        return self.up_time

    def spread(self, middle, reach):
        return middle + self.chance * reach

    def pass_(self, seconds):
        self.time += seconds
        self.up_time += seconds


class Game:
    """Runs until it is told otherwise. `stubborn` is how many seconds it takes to end."""

    def __init__(self):
        self.lives, self.runs, self.stubborn, self.asked, self.fatal, self.address = False, 0, 0, [], "", None

    def start(self, arguments, address):
        self.lives, self.asked, self.address = True, [], address
        self.runs += 1

    def alive(self):
        return self.lives

    def end(self, seconds):
        self.asked.append(seconds)
        if seconds >= self.stubborn:
            self.lives = False

    def die(self):
        self.lives = False

    def exit_status(self):
        return 7

    def last_words(self):
        return "with exit code 7"


class Reporter:
    def __init__(self, world):
        self.world = world

    def look(self):
        return self.world.report


class Steam:
    """What Steam says, by mod: (time, version). None stands for no answer."""

    left, no_downloads = 80, False

    def __init__(self):
        self.mods, self.away, self.broken, self.asked, self.downloads = {}, False, set(), 0, 0

    def can_download(self):
        return True

    def updated(self, wanted, waits=False):
        self.asked += 1
        return None if self.away else {mod: About(str(self.mods[mod][0]), f"Title {mod}") for mod in wanted if mod in self.mods}

    def config(self, mod, waits=False):
        self.downloads += 1
        if self.away or mod in self.broken or mod not in self.mods:
            return Config(problem="Steam sent no Config.ini for it.")
        return Config(str(self.mods[mod][1]), "217301")


class Public:
    """What public_ip.PublicIP is for one server. tests/public_ip_test.py has the real one."""

    def __init__(self):
        self.typed, self.found, self.answers, self.looks = "203.0.113.10", "", "", 0

    def find(self, called_off):
        self.found = self.answers or self.found
        return self.typed or self.found

    def turned_up(self):
        self.looks += 1
        return bool(self.find(None))


class Job:
    """Slow work that ends when the test says so."""

    def __init__(self, function, done):
        self.function, self.done, self.off, self.result, self.problem = function, done, False, None, None

    def call_off(self):
        self.off = True

    def finish(self):
        if self.off:
            return
        try:
            self.result = self.function()
        except Refused as problem:
            self.problem = problem
        self.done(self)


class World(server.Parts):
    """The real files, with a Steam, a port and a status file the test holds."""

    def __init__(self, folder, clock, memory, page):
        (folder / "settings").mkdir(exist_ok=True)
        self.form = unraid.Form(upstream="/x", server_root=str(folder), settings=str(folder / "settings"), port=10400, web_port="", port_table="",
                                write_config=True, web_ui=page, login="YOUR_EUGEN_LOGIN_HERE", key="YOUR_EUGEN_DEDICATED_KEY_HERE")
        super().__init__(self.form, [], {}, clock, memory, CATALOG, None, lambda kind, job: getattr(self.engine, kind)(job), Public())
        self.on_steam, self.taken, self.report, self.jobs, self.engine = Steam(), False, None, [], None

    def port_taken(self):
        return self.taken

    def arrange(self):
        return [], Reporter(self)

    def steam(self, called_off):
        return self.on_steam

    def job(self, function, kind):
        self.jobs.append(Job(lambda: function(None), lambda job: self.put(kind, job)))
        return self.jobs[-1]


class Test(unittest.TestCase):
    has_page = True

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-engine-")
        self.addCleanup(folder.cleanup)
        self.folder, self.clock, self.game, self.said = pathlib.Path(folder.name), Clock(), Game(), []
        for module in (machine, settings, mods, desk, memory_module, server, server.advice, server.unraid):
            for name in ("say", "complain"):
                if hasattr(module, name):
                    self.patch(module, name, self.said.append)
        self.steam = None
        self.new_container()

    def patch(self, module, name, value):
        before = getattr(module, name)
        setattr(module, name, value)
        self.addCleanup(setattr, module, name, before)

    def new_container(self):
        """A container on the same folder. The game server of the one before is gone."""
        self.game.lives = False
        (self.folder / "settings").mkdir(exist_ok=True)
        self.memory = Memory(str(self.folder / "settings"), 10400)
        self.memory.save()
        self.world = World(self.folder, self.clock, self.memory, self.has_page)
        self.steam = self.world.on_steam = self.steam or self.world.on_steam
        self.engine = self.world.engine = machine.Engine(self.clock, self.memory, self.game, self.world, self.has_page)
        self.desk = desk.Desk(self.world.form, self.engine, self.memory, self.clock, CATALOG, None,
                              desk.about_all(self.world.form, None, "1.30", CATALOG), SAMPLE)

    @property
    def file(self):
        return self.folder / "settings/variables.ini"

    @property
    def decks(self):
        return self.folder / "settings/params_for_ai.json"

    def full_disk(self):
        """No file can be written until the returned function is called."""
        there = settings.folder.write_new

        def full(*_):
            raise OSError(28, "No space left on device")
        self.patch(settings.folder, "write_new", full)
        return lambda: setattr(settings.folder, "write_new", there)

    def lobby(self, mods_on="", **more):
        lines = {"ServerName": "Test", "NbMaxPlayer": 4, "NbMinPlayer": 2, "MaxTeamSize": 2, "Map": "_2x2_Hesse_2vs2_CONQ", **({"ModList": mods_on} if mods_on else {}), **more}
        self.file.write_text("".join(f"{key} = {value}\n" for key, value in lines.items()))

    def work(self):
        """Lets every job end that has not been called off."""
        while self.world.jobs:
            self.world.jobs.pop(0).finish()
            self.engine.tick()

    def opened(self):
        self.engine.server_said(self.game.runs, "open", "")

    def boot(self):
        self.engine.boot()
        self.work()
        self.opened()
        return self

    def go(self, seconds, step=5, report=None):
        """Time passes. `report` is (players, playing), and Eugen's server repeats it every 10 seconds."""
        end = self.clock.steady() + seconds
        while self.clock.steady() < end:
            self.clock.pass_(min(step, end - self.clock.steady()))
            if report is not None:
                self.world.report = Report(int(self.clock.now()) // 10 * 10, report[1], report[0], True)
            self.engine.tick()

    def ask(self, command, **fields):
        request = control.Request(*control.check({"command": command, "server": 10400, **fields}))
        self.desk.handle(request)
        return request

    def answer(self, command, **fields):
        request = self.ask(command, **fields)
        self.assertTrue(request._answered.is_set(), "no answer yet")
        return request._answer

    def log(self):
        return "\n".join(self.said)

    def saved(self):
        return json.loads((self.folder / "settings/warhost.json").read_text())


SAMPLE = json.dumps({"0": [{"deckContent": "NATODECK", "iaLevel": 1}], "1": [{"deckContent": "PACTDECK", "iaLevel": 2}]})
EMPTY, TWO_IN, MATCH = (0, False), (2, False), (4, True)


class StartAndStop(Test):
    def test_a_start_goes_through_its_steps(self):
        self.engine.boot()
        self.assertEqual((self.engine.state, self.engine.step), ("starting", "mods"))
        self.work()
        self.assertEqual((self.engine.state, self.engine.step, self.game.lives), ("starting", "opening", True))
        self.clock.pass_(3)
        self.opened()
        self.assertEqual((self.engine.phase(), self.engine.since), ("lobby", START + 3))

    def test_a_server_that_never_says_it_is_open_counts_as_open_after_a_while(self):
        self.engine.boot()
        self.work()
        self.go(29)
        self.assertEqual(self.engine.state, "starting")
        self.go(2)
        self.assertEqual(self.engine.state, "running")

    def test_stop_and_start(self):
        self.boot()
        self.assertEqual(self.answer("stop", when="now")["state"], "stopping")
        self.engine.tick()
        self.assertEqual((self.engine.state, self.game.lives), ("stopped", False))
        self.go(DAY, step=600)
        self.assertEqual((self.engine.state, self.game.runs, self.steam.asked), ("stopped", 1, 0))
        self.assertEqual(self.answer("start")["state"], "starting")
        self.work()
        self.opened()
        self.assertEqual((self.engine.state, self.game.runs), ("running", 2))

    def test_auto_start_alone_decides_what_a_new_container_starts(self):
        for auto_start, state, words in ((True, "running", "It starts again with the container, because Auto start is on."),
                                         (False, "stopped", "It stays off until you press Start.")):
            for stopped in (True, False):
                with self.subTest(auto_start=auto_start, stopped=stopped):
                    runs = self.game.runs
                    self.boot()
                    if self.engine.state == "stopped":
                        self.answer("start")
                        self.work()
                        self.opened()
                    self.assertEqual(self.answer("about", auto_start=auto_start)["state"], "lobby", "the mark changed something about the server that runs")
                    self.assertEqual((self.game.runs, self.saved()["auto_start"]), (runs + 1, auto_start))
                    if stopped:
                        self.answer("stop", when="now")
                        self.engine.tick()
                        self.assertIn(f"The dedicated server is stopped. {words}", self.said)
                    self.engine.shut_down()
                    self.engine.tick()
                    self.assertEqual(self.engine.exit_code, 143)
                    self.new_container()
                    self.boot()
                    self.assertEqual((self.engine.state, self.game.lives), (state, auto_start))
        self.assertIn("Auto start is off, so it stays off until you press Start on its page.", self.log())

    def test_a_stop_while_the_mods_are_looked_up_calls_the_start_off(self):
        self.engine.boot()
        self.assertEqual(self.answer("stop", when="now")["state"], "stopped")
        self.work()
        self.assertEqual((self.engine.state, self.game.runs), ("stopped", 0))

    def test_a_start_during_a_stop_comes_after_it(self):
        self.boot()
        self.game.stubborn = 2
        self.answer("stop", when="now")
        self.answer("start")
        self.assertEqual(self.engine.state, "stopping")
        self.go(3, step=0.25)
        self.work()
        self.opened()
        self.assertEqual((self.engine.state, self.game.runs), ("running", 2))

    def test_a_server_that_does_not_end_is_said_so_and_no_second_one_is_started(self):
        self.boot()
        self.game.stubborn = 100
        self.answer("stop", when="now")
        self.answer("start")
        self.go(10, step=0.25)
        self.assertEqual((self.engine.state, self.game.runs), ("stopping", 1))
        self.assertIn("does not end", self.answer("state")["problem"])
        self.go(100, step=1)
        self.work()
        self.assertEqual(self.game.runs, 2)

    def test_start_twice_is_one_start(self):
        self.engine.boot()
        self.answer("start")
        self.work()
        self.opened()
        self.answer("start")
        self.work()
        self.assertEqual((self.game.runs, self.engine.state), (1, "running"))


class WhenEveryoneHasLeft(Test):
    def test_it_waits_for_the_last_player_and_the_end_of_the_match(self):
        self.boot()
        self.go(60, report=TWO_IN)
        self.assertTrue(self.answer("stop", when="empty")["stops_when_empty"])
        self.go(600, report=MATCH)
        self.go(60, report=(0, True))
        self.assertEqual(self.engine.state, "running")
        self.go(5, report=EMPTY)
        self.assertEqual(self.engine.state, "running", "one report is not enough")
        self.go(15, report=EMPTY)
        self.engine.tick()
        self.assertEqual(self.engine.state, "stopped")
        self.assertFalse(self.answer("state")["stops_when_empty"])

    def test_one_empty_report_between_two_players_does_not_stop_it(self):
        self.boot()
        self.answer("stop", when="empty")
        for _ in range(20):
            self.go(5, report=EMPTY)
            self.go(10, report=TWO_IN)
        self.assertEqual(self.engine.state, "running")

    def test_a_silent_status_file_is_not_an_empty_server(self):
        self.boot()
        self.go(8, report=EMPTY)
        self.answer("stop", when="empty")
        self.clock.pass_(40)
        self.go(600)
        self.assertEqual(self.engine.state, "running")

    def test_people_who_came_in_since_the_last_look_are_not_thrown_out(self):
        """The press comes between two looks, and up to 10 seconds after Eugen's server wrote its file."""
        for written in (1, -9):
            with self.subTest(written):
                self.boot()
                self.go(60, report=EMPTY)
                self.clock.pass_(1)
                if written > 0:
                    self.world.report = Report(int(self.clock.now()), True, 4, True)
                self.answer("stop", when="empty")
                self.engine.tick()
                self.go(60, report=MATCH)
                self.assertEqual((self.engine.phase(), self.game.lives), ("match", True))
                self.go(20, report=EMPTY)
                self.assertEqual(self.engine.state, "stopped")
                self.answer("start")

    def test_it_can_be_called_off(self):
        self.boot()
        self.answer("stop", when="empty")
        self.assertFalse(self.answer("keep_running")["stops_when_empty"])
        self.go(600, report=EMPTY)
        self.assertEqual(self.engine.state, "running")

    def test_a_reboot_in_between_forgets_it(self):
        self.boot()
        self.go(60, report=TWO_IN)
        self.answer("stop", when="empty")
        self.engine.shut_down()
        self.new_container()
        self.boot()
        self.assertEqual((self.engine.state, self.answer("state")["stops_when_empty"]), ("running", False), "Auto start is on")

    def test_with_computer_players_nobody_knows(self):
        self.lobby(CoopVsAI=1)
        self.decks.write_text(SAMPLE)
        self.boot()
        self.go(60, report=EMPTY)
        answer = self.answer("stop", when="empty")
        self.assertFalse(answer["ok"])
        self.assertIn("cannot tell when everyone has left", answer["error"])
        state = self.answer("state")
        self.assertEqual((state["counts_ai"], state["players_known"], state["stops_when_empty"]), (True, False, False))

    def test_a_crash_while_it_waits_leaves_it_stopped(self):
        self.boot()
        self.go(20, report=TWO_IN)
        self.answer("stop", when="empty")
        self.game.die()
        self.go(120)
        self.assertEqual((self.engine.state, self.game.runs), ("stopped", 1))


    def test_a_restart_that_is_refused_does_not_call_it_off(self):
        self.boot()
        self.go(20, report=TWO_IN)
        self.answer("stop", when="empty")
        self.steam.away = True
        state = self.answer("state")
        request = self.ask("restart", lobby={**state["saved"], "mods": [UNLISTED]}, revision=state["revision"])
        self.go(60, report=EMPTY)
        self.assertEqual(self.engine.state, "running", "somebody waits for the restart, so that is decided first")
        # Somebody comes in between the last look and the refusal.
        self.world.report = Report(int(self.clock.now()), False, 1, True)
        self.work()
        self.assertFalse(request._answer["ok"])
        self.assertTrue(self.answer("state")["stops_when_empty"])
        self.go(60, report=TWO_IN)
        self.assertEqual(self.engine.state, "running")
        self.go(20, report=EMPTY)
        self.assertEqual(self.engine.state, "stopped")

    def test_a_restart_that_is_made_calls_it_off(self):
        for dies in (False, True):
            with self.subTest(dies=dies):
                self.boot()
                self.go(20, report=TWO_IN)
                self.answer("stop", when="empty")
                self.ask("restart")
                if dies:
                    self.game.die()
                    self.engine.tick()
                self.work()
                self.engine.tick()
                self.opened()
                self.go(60, report=EMPTY)
                self.assertEqual((self.engine.state, self.answer("state")["stops_when_empty"]), ("running", False))


class RestartWhenEveryoneHasLeft(Test):
    """The next map waits for the last player, and nobody has to watch for that moment."""

    def asked(self, **new):
        state = self.answer("state")
        return self.answer("restart", when="empty", lobby={**state["saved"], **new}, revision=state["revision"])

    def test_it_waits_for_the_last_player_and_comes_back_with_the_new_settings(self):
        self.lobby()
        self.boot()
        self.go(60, report=MATCH)
        state = self.asked(serverName="Next")
        self.assertEqual((state["state"], state["restart_asked"], state["restarts_when_empty"], state["saved"]["serverName"], state["running"]["serverName"]),
                         ("match", True, True, "Next", "Test"))
        self.go(3600, report=MATCH)
        self.go(5, report=EMPTY)
        self.assertEqual(self.game.runs, 1, "one report is not enough")
        self.go(15, report=EMPTY)
        self.work()
        self.opened()
        state = self.answer("state")
        self.assertEqual((self.game.runs, state["running"]["serverName"], state["restart_asked"], state["restarts_when_empty"]), (2, "Next", False, False))
        self.go(600, report=EMPTY)
        self.assertEqual(self.game.runs, 2, "once is enough")

    def test_somebody_who_comes_in_while_the_mods_are_looked_up_keeps_playing(self):
        self.boot()
        self.asked(serverName="Next")
        while not self.engine.job:
            self.go(5, report=EMPTY)
        self.world.report = Report(int(self.clock.now()), False, 1, True)
        self.work()
        self.assertEqual((self.game.runs, self.answer("state")["restart_asked"]), (1, True))
        self.go(60, report=EMPTY)
        self.work()
        self.assertEqual(self.game.runs, 2)

    def test_it_can_be_called_off_also_while_the_mods_are_looked_up(self):
        self.boot()
        self.asked(serverName="Next")
        self.assertFalse(self.answer("keep_running")["restarts_when_empty"])
        self.go(60, report=EMPTY)
        self.assertEqual((self.engine.job, self.game.runs), (None, 1))
        self.answer("restart", when="empty")
        while not self.engine.job:
            self.go(5, report=EMPTY)
        self.answer("keep_running")
        self.work()
        self.go(60, report=EMPTY)
        self.assertEqual((self.engine.job, self.game.runs, self.engine.state), (None, 1, "running"))

    def test_stop_and_restart_when_empty_replace_each_other(self):
        self.boot()
        self.go(10, report=TWO_IN)
        self.answer("stop", when="empty")
        state = self.answer("restart", when="empty")
        self.assertEqual((state["stops_when_empty"], state["restart_asked"]), (False, True))
        state = self.answer("stop", when="empty")
        self.assertEqual((state["stops_when_empty"], state["restart_asked"]), (True, False))
        self.go(60, report=EMPTY)
        self.assertEqual((self.engine.state, self.game.runs), ("stopped", 1))

    def test_with_computer_players_the_refusal_says_what_was_kept(self):
        self.lobby(CoopVsAI=1)
        self.decks.write_text(SAMPLE)
        self.boot()
        answer = self.asked(serverName="Next")
        self.assertEqual((answer["ok"], answer["error_code"]), (False, "counts_ai"))
        self.assertTrue(answer["error"].startswith("Your settings are saved. With computer players"), answer["error"])
        state = self.answer("state")
        self.assertEqual((state["saved"]["serverName"], state["restart_asked"]), ("Next", False))

    def test_a_restart_now_does_not_wait_and_is_the_only_one(self):
        self.boot()
        self.answer("restart", when="empty")
        self.ask("restart", when="now")
        self.work()
        self.opened()
        self.go(600, report=EMPTY)
        self.work()
        self.assertEqual((self.game.runs, self.answer("state")["restart_asked"]), (2, False))

    def test_settings_that_would_not_start_are_said_and_the_server_goes_on(self):
        self.boot()
        self.asked(mods=[UNLISTED])
        self.go(60, report=EMPTY)
        self.work()
        state = self.answer("state")
        self.assertEqual((self.game.runs, state["state"], state["problem_code"], state["problem_mod"], state["restart_asked"]), (1, "lobby", "mod", UNLISTED, False))
        self.assertIn("goes on as it is", state["problem"])
        self.assertEqual(self.answer("save", lobby={**state["saved"], "mods": []}, revision=state["revision"])["problem"], "", "a save may have repaired it")

    def test_with_computer_players_it_is_refused_and_on_a_stopped_server_it_is_a_start(self):
        self.lobby(CoopVsAI=1)
        (self.folder / "settings/params_for_ai.json").write_text(SAMPLE)
        self.boot()
        refused = self.answer("restart", when="empty")
        self.assertEqual((refused["ok"], refused["error_code"]), (False, "counts_ai"))
        self.answer("stop", when="now")
        self.go(5)
        self.assertEqual(self.answer("restart", when="empty")["state"], "starting")

    def test_a_refused_restart_does_not_hide_that_nobody_can_find_the_server(self):
        self.boot()
        self.asked(serverName="Next")
        self.file.write_text(self.file.read_text() + "ModList = what is this\n")
        self.go(60, report=EMPTY)
        self.work()
        state = self.answer("state")
        self.assertEqual((state["problem_code"], state["restart_asked"]), ("restart", False), "not a trouble with the settings folder")
        self.assertIn("The restart was not made", state["problem"])
        self.engine.server_said(self.game.runs, "matchmaking", "failing")
        self.go(machine.FAILING_FOR + 5, report=EMPTY)
        self.assertEqual(self.answer("state")["problem_code"], "eugen")
        self.engine.server_said(self.game.runs, "matchmaking", "connected")
        self.assertEqual(self.answer("state")["problem_code"], "restart", "it is still to be repaired")
        self.memory.unsaved = True
        self.assertEqual(self.answer("state")["problem_code"], "settings")


class WhatIsKnownOfMods(Test):
    """The page shows every mod of the lists, also on a server that never had it."""

    def look(self):
        answer = self.answer("check_mods")
        self.work()
        return answer

    def mods(self):
        return {mod["id"]: mod for mod in self.answer("state")["mods"]}

    def test_a_stopped_server_learns_the_newest_versions_when_the_page_asks(self):
        self.lobby()
        self.memory.auto_start = False
        self.engine.boot()
        for number, mod in enumerate(CATALOG.mods):
            self.steam.mods[mod] = (1000 + number, 50 + number)
        self.assertEqual(self.mods()[OSLO]["latest"], None)
        self.assertEqual(self.look()["state"], "stopped")
        self.assertEqual([(mod["latest"], mod["built_for"]) for mod in self.mods().values()], [(50 + number, 217301) for number in range(len(CATALOG.mods))])
        self.assertEqual((self.steam.asked, self.engine.state), (1, "stopped"))

    def test_once_in_half_an_hour_is_enough_and_what_has_not_changed_is_not_downloaded_again(self):
        self.boot()
        for mod in CATALOG.mods:
            self.steam.mods[mod] = (1000, 50)
        self.look()
        asked, downloads = self.steam.asked, self.steam.downloads
        self.look()
        self.assertEqual(self.steam.asked, asked)
        self.clock.pass_(1801)
        self.look()
        self.assertEqual((self.steam.asked, self.steam.downloads), (asked + 1, downloads))

    def test_a_running_mod_that_is_newer_waits_for_a_restart_as_with_the_usual_check(self):
        self.lobby(OSLO)
        self.steam.mods[OSLO] = (1000, 14)
        self.boot()
        self.steam.mods[OSLO] = (2000, 17)
        self.go(5, report=TWO_IN)
        self.look()
        self.assertEqual((self.mods()[OSLO]["pending"], self.answer("state")["restarts_when_empty"]), (True, True))

    def test_steam_away_changes_nothing_and_a_stop_of_the_container_ends_the_look(self):
        self.boot()
        self.steam.away = True
        self.look()
        self.assertEqual((self.mods()[OSLO]["checked"], self.steam.asked), (None, 1))
        self.clock.pass_(301)
        self.answer("check_mods")
        self.engine.shut_down()
        self.assertTrue(self.world.jobs[-1].off)

    def test_a_refused_start_names_the_mod(self):
        self.lobby(UNLISTED)
        self.engine.boot()
        self.work()
        state = self.answer("state")
        self.assertEqual((state["state"], state["problem_code"], state["problem_mod"]), ("failed", "mod", UNLISTED))
        self.answer("stop", when="now")
        self.assertEqual(self.answer("state")["problem_mod"], "")


class Failures(Test):
    def test_a_server_that_ends_is_started_again_after_5_and_20_seconds_and_then_not(self):
        self.boot()
        self.game.die()
        self.engine.tick()
        self.assertEqual(self.engine.state, "failed")
        self.assertIn("ended by itself with exit code 7", self.answer("state")["problem"])
        self.assertEqual(self.answer("state")["starts_again_at"], int(self.clock.now()) + 5)
        self.go(4, step=1)
        self.assertEqual(self.game.runs, 1)
        for pause in (1, 20):
            self.go(pause, step=1)
            self.work()
            self.opened()
            self.go(10, step=1)
            self.game.die()
            self.engine.tick()
        self.assertEqual((self.engine.state, self.game.runs), ("failed", 3))
        self.assertIn("3 times within 10 minutes", self.answer("state")["problem"])
        self.assertEqual((self.answer("state")["problem_code"], self.answer("state")["starts_again_at"]), ("ended", None))
        self.go(DAY, step=60)
        self.assertEqual(self.game.runs, 3)
        self.answer("start")
        self.work()
        self.opened()
        self.game.die()
        self.go(6, step=1)
        self.work()
        self.assertEqual(self.game.runs, 5, "after Start the counting begins again")

    def test_three_ends_spread_over_more_than_ten_minutes_wait_60_seconds(self):
        self.boot()
        for pause in (5, 20, 60):
            self.go(301)
            self.game.die()
            self.engine.tick()
            self.go(pause - 1, step=1)
            self.assertEqual(self.engine.state, "failed")
            self.go(1.5, step=0.5)
            self.assertEqual(self.engine.state, "starting", f"after {pause} seconds")
            self.work()
            self.opened()

    def test_what_the_server_said_last_is_in_the_sentence(self):
        self.boot()
        self.game.fatal = "Fatal error: Line 1: .INI parsing error"
        self.game.die()
        self.engine.tick()
        self.assertIn("It said: Fatal error: Line 1: .INI parsing error.", self.answer("state")["problem"])

    def test_a_refused_start_keeps_the_page_and_can_be_repaired_there(self):
        self.lobby(UNLISTED)
        self.steam.away = True
        self.engine.boot()
        self.work()
        state = self.answer("state")
        self.assertEqual((state["state"], state["problem_code"], self.engine.exit_code), ("failed", "mod", None))
        self.assertIn(UNLISTED, state["problem"])
        self.answer("save", lobby={**state["saved"], "mods": []}, revision=state["revision"])
        self.answer("start")
        self.work()
        self.opened()
        self.assertEqual(self.engine.state, "running")

    def test_a_taken_port_keeps_the_page(self):
        self.world.taken = True
        self.engine.boot()
        self.assertEqual((self.engine.state, self.engine.problem_code, self.engine.exit_code), ("failed", "port", None))
        self.world.taken = False
        self.answer("start")
        self.work()
        self.assertEqual(self.game.runs, 1)

    def test_a_full_disk_is_a_sentence(self):
        self.patch(settings.folder, "write_new", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        self.engine.boot()
        self.work()
        self.assertEqual(self.engine.problem_code, "settings")
        self.assertIn("No space left on device", self.engine.problem)
        self.patch(settings.folder, "write_new", lambda *_: None)

    def test_a_port_that_is_free_again_needs_nobody(self):
        """v1.22 ended, and Docker started it again until the port was free."""
        self.world.taken = True
        self.engine.boot()
        self.assertEqual(self.answer("state")["starts_again_at"], START + machine.AGAIN)
        lines = len(self.said)
        self.go(HOUR)
        self.assertEqual((self.engine.state, self.game.runs, len(self.said), self.steam.asked, self.answer("state")["since"]), ("failed", 0, lines, 0, START))
        self.assertGreater(self.answer("state")["starts_again_at"], START + HOUR - 1)
        self.world.taken = False
        self.go(31)
        self.work()
        self.assertEqual(self.game.runs, 1)

    def test_a_stop_ends_the_wait_for_a_port(self):
        self.world.taken = True
        self.engine.boot()
        self.answer("stop", when="now")
        self.world.taken = False
        self.go(HOUR)
        self.assertEqual((self.engine.state, self.game.runs), ("stopped", 0))

    def test_a_crash_on_a_full_disk_is_no_problem_when_nothing_has_to_be_written(self):
        self.lobby(OSLO)
        self.steam.mods[OSLO] = (1, 14)
        self.boot()
        self.new_container()
        self.boot()
        self.full_disk()
        self.game.die()
        self.engine.tick()
        self.go(6, step=1)
        self.work()
        self.assertEqual((self.engine.state, self.game.runs), ("starting", 3))

    def test_a_crash_on_a_full_disk_comes_back_once_there_is_room(self):
        self.lobby(OSLO)
        self.steam.mods[OSLO] = (1, 14)
        self.boot()
        room = self.full_disk()
        self.steam.mods[OSLO] = (2, 15)
        self.game.die()
        self.engine.tick()
        self.go(6, step=1)
        self.work()
        state = self.answer("state")
        self.assertEqual((state["state"], state["problem_code"], state["starts_again_at"]), ("failed", "settings", int(self.clock.now()) + machine.AGAIN))
        asked = self.steam.asked
        self.go(HOUR)
        self.assertEqual((self.engine.state, self.steam.asked), ("failed", asked), "Steam is left alone while the disk is full")
        room()
        self.go(31)
        self.work()
        self.assertEqual((self.engine.state, self.game.runs, self.engine.running.versions), ("starting", 2, {OSLO: "15"}))

    def test_a_stop_on_a_full_disk_is_remembered_once_there_is_room(self):
        self.boot()
        room = self.full_disk()
        self.answer("stop", when="now")
        self.engine.tick()
        state = self.answer("about", auto_start=False, nickname="Friday")
        self.assertEqual((state["state"], state["problem_code"]), ("stopped", "settings"))
        self.assertIn("Auto start and the nickname may be forgotten", state["problem"])
        self.go(HOUR)
        self.assertEqual(self.log().count("Could not save warhost.json"), 1)
        room()
        self.go(31)
        self.assertEqual((self.answer("state")["problem"], self.saved()["auto_start"], self.saved()["nickname"]), ("", False, "Friday"))
        self.new_container()
        self.boot()
        self.assertEqual(self.engine.state, "stopped")

    def test_a_file_that_cannot_be_made_readable_does_not_matter(self):
        """variables.ini as a mount of its own, read-only."""
        def refused(*_):
            raise OSError(30, "Read-only file system")
        self.lobby()
        self.patch(settings.folder.os, "fchmod", refused)
        self.boot()
        self.assertEqual(self.engine.state, "running")

    def test_an_error_nobody_thought_of_is_a_sentence(self):
        def broken(*_):
            raise ValueError("nobody thought of this")
        there = settings.folder.make_readable
        self.boot()
        settings.folder.make_readable = broken
        self.addCleanup(setattr, settings.folder, "make_readable", there)
        request = self.ask("restart")
        self.work()
        self.assertIn("nobody thought of this", request._answer["error"])
        self.assertEqual((self.engine.state, self.game.runs), ("running", 1))
        self.game.die()
        self.engine.tick()
        self.go(6, step=1)
        self.work()
        self.assertEqual((self.engine.state, self.answer("state")["starts_again_at"]), ("failed", None))
        self.assertIn("an error of its own (ValueError: nobody thought of this, engine_test.py, line", self.answer("state")["problem"])

    def test_a_state_that_cannot_be_built_is_an_answer_too(self):
        def broken(*_):
            raise ValueError("nobody thought of this")
        self.boot()
        self.patch(desk.lobby, "kept_unseen", broken)
        for ask in (lambda: self.ask("state"), lambda: self.ask("start")):
            request = control.Request("state", 10400, {})
            with self.assertRaises(ValueError):
                self.desk.handle(request)
            self.assertEqual(request._answer["error_code"], "own")
        request = control.Request("restart", 10400, {})
        self.desk.handle(request)
        with self.assertRaises(ValueError):
            self.work()
        self.assertEqual((request._answer["error_code"], self.engine.state), ("own", "stopping"))

    def test_matchmaking_that_keeps_failing_is_a_problem_of_a_running_server(self):
        self.boot()
        for word in ("connecting", "failing", "connecting"):
            self.engine.server_said(self.game.runs, "matchmaking", word)
        self.assertEqual((self.answer("state")["matchmaking"], self.answer("state")["problem"]), ("failing", ""))
        self.go(61)
        self.assertEqual((self.answer("state")["state"], self.answer("state")["problem_code"]), ("lobby", "eugen"))
        self.go(600)
        self.assertEqual(self.log().count("warning: The server cannot reach Eugen's matchmaking"), 1, "once is enough")
        self.engine.server_said(self.game.runs, "matchmaking", "connected")
        self.assertEqual((self.answer("state")["matchmaking"], self.answer("state")["problem"]), ("connected", ""))
        self.assertIn("The server reaches Eugen's matchmaking again.", self.log())
        self.engine.server_said(self.game.runs - 1, "matchmaking", "failing")
        self.assertEqual(self.engine.matchmaking, "connected", "an old server's last words count for nothing")


class WithoutPage(Test):
    has_page = False

    def test_auto_start_does_not_count_for_the_first_server_and_an_example_never_starts(self):
        for example, always, auto_start, state in ((False, True, False, "running"), (False, False, False, "stopped"), (False, False, True, "running"),
                                                   (True, True, False, "stopped"), (True, True, True, "stopped")):
            with self.subTest(example=example, always=always, auto_start=auto_start):
                self.memory.auto_start, self.memory.example = auto_start, example
                self.memory.save()
                self.new_container()
                self.engine.boot(always=always)
                self.work()
                self.opened()
                self.go(600, report=EMPTY)
                self.assertEqual((self.engine.state, self.engine.exit_code), (state, None))

    def test_a_dead_server_ends_the_container_with_its_exit_code(self):
        self.boot()
        self.game.die()
        self.engine.tick()
        self.assertEqual(self.engine.exit_code, 7)
        self.assertIn("The dedicated server ended by itself with exit code 7, so this container stops too.", self.log())

    def test_where_others_run_on_the_log_does_not_say_that_the_container_stops(self):
        self.boot()
        self.world.form = self.world.form._replace(many=True)
        self.game.die()
        self.engine.tick()
        self.assertIn("The dedicated server ended by itself with exit code 7. Without the WebUI it stays off until the container restarts.", self.log())

    def test_a_refused_start_ends_the_container(self):
        self.lobby("none")
        self.engine.boot()
        self.work()
        self.assertEqual(self.engine.exit_code, 1)


class SaveAndRestart(Test):
    def restart(self, **changes):
        state = self.answer("state")
        return self.ask("restart", lobby={**state["saved"], **changes}, revision=state["revision"])

    def test_the_old_server_runs_until_everything_is_ready(self):
        self.boot()
        self.steam.mods[OSLO] = (1, 14)
        request = self.restart(serverName="New", mods=[OSLO])
        self.assertFalse(request._answered.is_set())
        self.assertEqual((self.engine.state, self.game.runs, self.game.lives), ("running", 1, True))
        self.assertTrue(self.answer("state")["restarting"], "the page must see that a restart is being prepared")
        self.work()
        self.assertEqual((request._answer["state"], request._answer["restarting"]), ("stopping", True))
        self.engine.tick()
        self.assertFalse(self.answer("state")["restarting"])
        self.engine.tick()
        self.opened()
        state = self.answer("state")
        self.assertEqual((self.game.runs, state["running"]["serverName"], state["running"]["mods"]), (2, "New", [OSLO]))
        self.assertIn(f"ModList = {OSLO}/14", self.file.read_text())

    def test_settings_that_would_not_start_leave_the_old_server_alone(self):
        self.boot()
        self.steam.away = True
        request = self.restart(mods=[UNLISTED])
        self.work()
        self.assertFalse(request._answer["ok"])
        self.assertIn("Your settings are saved. The restart was not made, and the server goes on as it is.", request._answer["error"])
        self.assertEqual(request._answer["error_code"], "mod")
        self.assertEqual((self.engine.state, self.game.runs), ("running", 1))
        state = self.answer("state")
        self.assertEqual((state["running"]["mods"], state["saved"]["mods"], state["problem"], state["restarting"]), ([], [UNLISTED], "", False))

    def test_a_save_that_comes_in_between_is_the_one_that_counts(self):
        self.boot()
        self.restart(serverName="First")
        state = self.answer("state")
        self.answer("save", lobby={"serverName": "Second"}, revision=state["revision"])
        self.work()
        self.engine.tick()
        self.assertEqual(self.engine.running.lobby["serverName"], "Second")

    def test_a_save_while_the_old_server_goes_down_is_looked_at_too(self):
        """Without that the new server would run a mod without a number, and nobody could join."""
        self.steam.mods[OSLO] = (1, 14)
        self.boot()
        self.game.stubborn = 2
        self.ask("restart")
        self.work()
        self.assertEqual(self.engine.state, "stopping")
        state = self.answer("state")
        self.assertTrue(self.answer("save", lobby={**state["saved"], "mods": [OSLO]}, revision=state["revision"])["ok"])
        self.go(4, step=0.25)
        self.work()
        self.opened()
        self.assertEqual((self.engine.state, self.game.runs, self.engine.running.versions), ("running", 2, {OSLO: "14"}))

    def test_a_second_restart_is_refused_and_a_stop_calls_the_first_off(self):
        self.boot()
        first = self.restart(serverName="First")
        self.assertEqual(self.restart(serverName="Second")._answer["error_code"], "busy")
        self.answer("stop", when="now")
        self.assertEqual((first._answer["error_code"], first._answer["error"]),
                         ("called_off", "Your settings are saved. The restart was called off, because the server was stopped."))
        self.engine.tick()
        self.work()
        self.assertEqual((self.engine.state, self.game.runs), ("stopped", 1))

    def test_a_server_that_dies_meanwhile_comes_back_with_the_new_settings(self):
        self.boot()
        request = self.restart(serverName="New")
        self.game.die()
        self.engine.tick()
        self.assertEqual((self.engine.state, request._answer["state"]), ("starting", "starting"))
        self.work()
        self.assertEqual((self.game.runs, self.engine.running.lobby["serverName"]), (2, "New"))

    def test_on_a_stopped_server_it_is_save_and_start(self):
        self.boot()
        self.answer("stop", when="now")
        self.engine.tick()
        self.assertEqual(self.restart(serverName="New")._answer["state"], "starting")
        self.work()
        self.assertEqual(self.game.runs, 2)

    def test_an_old_tab_changes_nothing(self):
        self.boot()
        old = self.answer("state")
        self.answer("save", lobby={**old["saved"], "initMoney": 1500}, revision=old["revision"])
        answer = self.answer("save", lobby={**old["saved"], "timeLimit": 2400}, revision=old["revision"])
        self.assertEqual((answer["ok"], answer["error_code"]), (False, "changed_elsewhere"))
        self.assertIn("InitMoney = 1500", self.file.read_text())
        self.assertNotIn("TimeLimit = 2400", self.file.read_text())

    def test_a_start_that_fills_in_a_version_does_not_make_the_page_old(self):
        self.lobby(OSLO)
        self.steam.mods[OSLO] = (1, 14)
        before = self.answer("state")["revision"]
        self.boot()
        self.assertIn(f"ModList = {OSLO}/14", self.file.read_text())
        self.assertEqual(self.answer("state")["revision"], before)

    def test_a_save_alone_keeps_the_server(self):
        self.boot()
        state = self.answer("state")
        after = self.answer("save", lobby={**state["saved"], "serverName": "Later"}, revision=state["revision"])
        self.assertEqual((after["saved"]["serverName"], after["running"]["serverName"], self.game.runs), ("Later", "WARHOST - Default Server Name", 1))


class NewAddress(Test):
    """The field Public WAN IP is empty."""

    def new_container(self):
        super().new_container()
        self.world.public.typed, self.world.public.answers = "", "203.0.113.20"

    def moves(self):
        self.world.public.found = self.world.public.answers = "203.0.113.30"

    def test_the_server_gets_the_address_that_was_looked_up(self):
        self.boot()
        self.assertEqual((self.game.address, self.saved()["address"]), ("203.0.113.20", "203.0.113.20"))
        self.assertFalse(self.answer("state")["address_changed"])
        self.assertNotIn("203.0.113", self.log(), "people post their logs")

    def test_a_typed_address_counts_and_nothing_else(self):
        self.boot()
        self.engine.stop()
        self.engine.tick()
        self.world.public.typed, self.world.public.found = "203.0.113.99", ""
        self.engine.start()
        self.work()
        self.opened()
        self.go(HOUR, report=EMPTY)
        self.assertEqual((self.game.address, self.game.runs, self.saved()["address"]), ("203.0.113.99", 2, "203.0.113.20"))

    def test_without_an_answer_the_address_of_the_last_start_has_to_do(self):
        self.boot()
        self.new_container()
        self.world.public.answers = ""
        self.boot()
        self.assertEqual((self.game.address, self.engine.state), ("203.0.113.20", "running"))
        self.assertIn("so the server gets the one of its last start", self.log())
        self.assertNotIn("203.0.113", self.log())

    def test_a_first_start_without_an_answer_waits_until_there_is_one(self):
        self.world.public.answers = ""
        self.engine.boot()
        self.work()
        state = self.answer("state")
        self.assertEqual((state["state"], state["problem_code"], self.game.runs), ("failed", "address", 0))
        self.assertIn("fill in Public WAN IP", state["problem"])
        self.assertIsNotNone(state["starts_again_at"])
        self.go(5 * 60)
        self.assertEqual((self.game.runs, self.world.public.looks, self.log().count("could not look up")), (0, 10, 1), "one line, however long it takes")
        self.world.public.answers = "203.0.113.20"
        self.go(30)
        self.work()
        self.assertEqual((self.game.runs, self.game.address), (1, "203.0.113.20"))

    def test_a_new_address_restarts_an_empty_server_after_two_minutes(self):
        self.boot()
        self.go(60, report=EMPTY)
        self.moves()
        self.go(5, report=EMPTY)
        state = self.answer("state")
        self.assertEqual((state["address_changed"], state["restarts_when_empty"], self.game.runs), (True, True, 1))
        self.assertIn("New players cannot get in before this server restarts. It restarts by itself", self.log())
        self.assertNotIn("203.0.113", self.log())
        self.go(70, report=EMPTY)
        self.work()
        self.opened()
        self.assertEqual((self.game.runs, self.game.address, self.answer("state")["address_changed"]), (2, "203.0.113.30", False))
        self.go(HOUR, report=EMPTY)
        self.assertEqual(self.game.runs, 2)

    def test_a_match_is_never_interrupted_for_it(self):
        self.boot()
        self.moves()
        self.go(3 * HOUR, report=MATCH)
        self.assertEqual((self.game.runs, self.world.jobs), (1, []))
        self.assertEqual(self.log().count("internet connection has changed"), 1)

    def test_somebody_who_comes_in_during_the_look_keeps_the_server(self):
        self.boot()
        self.moves()
        self.go(130, report=EMPTY)
        self.assertEqual(len(self.world.jobs), 1)
        self.go(10, report=TWO_IN)
        self.work()
        self.assertEqual((self.game.runs, self.engine.state), (1, "running"))

    def test_an_address_that_is_the_old_one_again_restarts_nothing(self):
        self.boot()
        self.moves()
        self.go(130, report=EMPTY)
        self.world.public.answers = "203.0.113.20"
        self.work()
        self.go(HOUR, report=EMPTY)
        self.assertEqual((self.game.runs, self.answer("state")["address_changed"]), (1, False))

    def test_with_computer_players_the_owner_has_to_do_it(self):
        self.lobby(CoopVsAI=1)
        self.decks.write_text(SAMPLE)
        self.boot()
        self.moves()
        self.go(HOUR, report=EMPTY)
        state = self.answer("state")
        self.assertEqual((self.world.jobs, state["counts_ai"], state["address_changed"], state["restarts_when_empty"]), ([], True, True, False))
        self.assertIn("Restart it when nobody is in.", self.log())

    def test_a_line_that_changes_all_day_restarts_it_six_times_at_most(self):
        self.boot()
        for number in range(40, 60):
            self.world.public.found = self.world.public.answers = f"203.0.113.{number}"
            self.go(HOUR, report=EMPTY)
            self.work()
            self.opened()
        self.assertEqual(self.game.runs, 1 + 6)
        self.assertIn("Restart it when nobody is in.", self.log().splitlines()[-1], "it does not promise what it will not do")

    def test_a_restart_that_waits_for_the_owner_brings_the_new_address_too(self):
        self.boot()
        self.moves()
        self.engine.restart()
        self.work()
        self.opened()
        self.assertEqual((self.game.runs, self.game.address), (2, "203.0.113.30"))

    def test_nonsense_in_the_file_is_no_address(self):
        for address in (5, "x", "203.0.113.20 -port=1", "::1", None):
            (self.folder / "settings/warhost.json").write_text(json.dumps({"auto_start": True, "address": address}))
            self.assertEqual(Memory(str(self.folder / "settings"), 10400).address, "")


class ModUpdates(Test):
    def running_with(self, *wanted, version=14):
        self.lobby("-".join(wanted))
        for mod in wanted:
            self.steam.mods[mod] = (1000, version)
        self.boot()

    def mod(self, wanted=OSLO):
        return next(entry for entry in self.answer("state")["mods"] if entry["id"] == wanted)

    def comes_out(self, version, mod=OSLO):
        """The author publishes, and the next check sees it."""
        self.steam.mods[mod] = (version * 1000, version)
        self.engine.updates.next_check = self.clock.steady()

    def test_without_write_config_a_look_at_the_mods_promises_no_restart(self):
        self.lobby(f"{OSLO}/16")
        for name in ("login.ini", settings.DECKS):
            (self.folder / "settings" / name).write_text("{}")
        self.steam.mods[OSLO] = (17000, 17)
        self.world.form = self.desk.form = self.world.form._replace(write_config=False)
        self.world.follows_mods = False
        self.engine = self.world.engine = self.desk.engine = machine.Engine(self.clock, self.memory, self.game, self.world, True)
        self.boot()
        self.answer("check_mods")
        self.go(4 * HOUR, report=EMPTY)
        self.work()
        state = self.answer("state")
        self.assertEqual((state["restarts_when_empty"], self.game.runs, self.mod()["latest"], self.mod()["pending"]), (False, 1, 17, False))
        self.assertNotIn("restarts by itself", self.log())
        self.assertEqual(self.steam.asked, 1, "nobody asked again")

    def test_one_question_every_30_minutes_give_or_take_5(self):
        self.running_with(OSLO, RAMSTEIN)
        for chance, wait in ((1, 35 * 60), (-1, 25 * 60), (0, 30 * 60)):
            asked = self.steam.asked
            self.clock.chance = chance
            self.engine.updates.looked()
            self.go(wait - 1, step=wait - 1, report=TWO_IN)
            self.assertEqual(self.steam.asked, asked)
            self.clock.pass_(2)
            self.engine.tick()
            self.work()
            self.assertEqual(self.steam.asked, asked + 1, "one question for both mods")

    def test_an_empty_server_restarts_for_a_newer_version_after_two_minutes(self):
        self.running_with(OSLO)
        self.go(300, report=EMPTY)
        self.comes_out(17)
        self.go(5, report=TWO_IN)
        self.work()
        self.assertEqual((self.mod()["pending"], self.mod()["latest"], self.mod()["running"], self.mod()["built_for"]), (True, 17, 14, 217301))
        self.assertTrue(self.answer("state")["restarts_when_empty"])
        self.go(3600, report=MATCH)
        self.assertEqual(self.game.runs, 1)
        self.go(110, report=EMPTY)
        self.assertEqual((self.engine.job, self.game.runs), (None, 1))
        self.go(30, report=EMPTY)
        self.work()
        self.opened()
        self.assertEqual((self.game.runs, self.mod()["running"], self.mod()["pending"]), (2, 17, False))
        self.assertIn(f"Highway to Oslo ({OSLO}) went from Version 14 to 17 on Steam. Nobody is in, so the dedicated server restarts for it.", self.log())
        self.assertIn(f"ModList = {OSLO}/17", self.file.read_text())

    def test_somebody_who_comes_in_while_steam_is_asked_is_not_thrown_out(self):
        self.running_with(OSLO)
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        while not self.engine.job:
            self.go(5, report=EMPTY)
        self.world.report = Report(int(self.clock.now()), False, 1, True)
        self.work()
        self.assertEqual((self.game.runs, self.mod()["pending"]), (1, True))
        self.go(200, report=EMPTY)
        self.work()
        self.assertEqual(self.game.runs, 2)

    def test_never_twice_for_the_same_version_within_24_hours(self):
        self.running_with(OSLO)
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        # The start could not read 17 after all, so the new server runs 14 again. This must not become a loop.
        self.engine.updates.restarted({OSLO: "17"})
        self.go(DAY - 60, step=60, report=EMPTY)
        self.work()
        self.assertEqual((self.game.runs, self.mod()["pending"], self.answer("state")["restarts_when_empty"]), (1, True, False))
        self.go(120, report=EMPTY)
        self.work()
        self.assertEqual(self.game.runs, 2)

    def test_a_newer_one_may_follow_at_once_but_only_six_a_day(self):
        self.running_with(OSLO)
        for version in range(15, 23):
            self.comes_out(version)
            self.go(5, report=EMPTY)
            self.work()
            self.go(200, report=EMPTY)
            self.work()
            self.opened()
        self.assertEqual((self.game.runs, self.mod()["running"], self.mod()["latest"]), (7, 20, 22))
        self.new_container()
        self.boot()
        self.assertEqual(self.mod()["running"], 22, "a start always takes the newest one")
        self.comes_out(23)
        self.go(5, report=EMPTY)
        self.work()
        self.go(200, report=EMPTY)
        self.work()
        self.assertEqual(self.game.runs, 8, "a new container does not forget the six")
        self.go(DAY, step=60, report=EMPTY)
        self.work()
        self.assertEqual(self.game.runs, 9)

    def test_with_computer_players_there_is_no_restart(self):
        self.lobby(OSLO, CoopVsAI=2)
        self.decks.write_text(SAMPLE)
        self.steam.mods[OSLO] = (1000, 14)
        self.boot()
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        self.go(3600, report=EMPTY)
        self.assertEqual((self.game.runs, self.mod()["pending"], self.answer("state")["restarts_when_empty"]), (1, True, False))

    def test_a_pin_stays_and_is_not_pending(self):
        self.running_with(OSLO)
        self.answer("mod", id=OSLO, mode="pin", version=14)
        self.assertIn(f"ModList = {OSLO}/14", self.file.read_text())
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        self.go(600, report=EMPTY)
        self.assertEqual((self.game.runs, self.mod()["mode"], self.mod()["pinned"], self.mod()["latest"], self.mod()["pending"]), (1, "pin", 14, 17, False))
        self.new_container()
        self.boot()
        self.assertEqual((self.mod()["running"], self.mod()["mode"]), (14, "pin"))
        self.answer("mod", id=OSLO, mode="follow")
        self.assertEqual(self.mod()["mode"], "follow")
        self.go(200, report=EMPTY)
        self.work()
        self.assertEqual(self.mod()["running"], 17)

    def test_a_pin_and_its_end_hold_when_they_come_during_a_look(self):
        """Pinning to the number that stands in variables.ini already changes no line of that file."""
        self.running_with(OSLO)
        for mode in ("pin", "follow"):
            self.ask("restart")
            self.assertTrue(self.answer("mod", id=OSLO, mode=mode, **({"version": 14} if mode == "pin" else {}))["ok"])
            self.work()
            self.engine.tick()
            self.work()
            self.opened()
            self.assertEqual((self.mod()["mode"], self.mod()["running"]), (mode, 14))
            self.assertEqual(self.memory.pins(), {OSLO: "14"} if mode == "pin" else {})

    def test_a_pin_during_the_look_for_an_update_keeps_the_server(self):
        self.running_with(OSLO)
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        while not self.engine.job:
            self.go(5, report=EMPTY)
        self.answer("mod", id=OSLO, mode="pin", version=14)
        self.work()
        self.go(HOUR, report=EMPTY)
        self.work()
        self.assertEqual((self.game.runs, self.mod()["mode"], self.mod()["running"]), (1, "pin", 14))

    def test_a_pin_that_v1_22_has_taken_off_does_not_come_back(self):
        self.running_with(OSLO)
        self.answer("mod", id=OSLO, mode="pin", version=14)
        versions = self.folder / "settings" / mods.SAVED_FILE
        self.assertEqual(versions.read_text(), f"{OSLO} 1000 14 pin\n", "the mark v1.22 knows stands there at once")
        # What a save and a start of v1.22 leave behind when the mod follows again.
        versions.write_text(f"{OSLO} 1000 14\n")
        self.new_container()
        self.boot()
        self.assertEqual((self.mod()["mode"], self.memory.pins()), ("follow", {}))

    def test_a_pin_that_cannot_be_written_is_refused(self):
        self.running_with(OSLO)
        self.full_disk()
        self.assertFalse(self.answer("mod", id=OSLO, mode="pin", version=14)["ok"])
        self.assertEqual((self.mod()["mode"], self.memory.pins()), ("follow", {}))

    def test_a_mod_list_nobody_can_read_keeps_the_page(self):
        for listed in (f"{OSLO}/14,{RAMSTEIN}/27", f"{OSLO}/14 {RAMSTEIN}/27", f"{OSLO}/x", "/-/", f'"{OSLO}/14,5"'):
            with self.subTest(listed):
                self.lobby(listed)
                self.new_container()
                self.boot()
                state = self.answer("state")
                self.assertEqual((state["state"], state["problem_code"], state["saved"]["mods"]), ("failed", "settings", []))
                self.assertIn("ModList in variables.ini has a part that cannot be read", state["unsaved_note"])
                self.assertIn("Workshop mod list must be", state["problem"])
                self.answer("save", lobby={**state["saved"], "serverName": "Same mods"}, revision=state["revision"])
                self.assertIn(f"ModList = {listed}\n", self.file.read_text())
                state = self.answer("state")
                self.answer("restart", lobby={**state["saved"], "mods": [OSLO]}, revision=state["revision"])
                self.steam.mods[OSLO] = (1, 14)
                self.work()
                self.assertEqual(self.engine.running.versions, {OSLO: "14"})

    def test_a_mod_list_in_quotes_or_with_spaces_is_a_mod_list(self):
        self.steam.mods.update({OSLO: (1, 14), RAMSTEIN: (1, 9)})
        for listed in (f'"{OSLO}-{RAMSTEIN}"', f"{OSLO} - {RAMSTEIN}"):
            with self.subTest(listed):
                self.lobby(listed)
                self.new_container()
                self.boot()
                self.assertEqual(self.engine.running.versions, {OSLO: "14", RAMSTEIN: "9"})
                self.assertIn(f"ModList = {OSLO}/14-{RAMSTEIN}/9\n", self.file.read_text())

    def test_a_pin_of_a_mod_that_is_off_is_used_once_it_is_on(self):
        self.boot()
        self.answer("mod", id=OSLO, mode="pin", version="9")
        state = self.answer("state")
        self.answer("save", lobby={**state["saved"], "mods": [OSLO]}, revision=state["revision"])
        self.assertIn(f"ModList = {OSLO}/9\n", self.file.read_text())
        self.assertEqual((self.mod()["mode"], self.mod()["pinned"]), ("pin", 9))

    def test_a_hand_edit_wins_over_what_the_page_was_told(self):
        self.running_with(OSLO)
        self.answer("mod", id=OSLO, mode="pin", version=12)
        self.lobby(OSLO)
        self.new_container()
        self.boot()
        self.assertEqual((self.mod()["mode"], self.mod()["running"], self.memory.pins()), ("follow", 14, {}))
        self.lobby(f"{OSLO}/11")
        self.new_container()
        self.boot()
        self.assertEqual((self.mod()["mode"], self.mod()["running"], self.memory.pins()), ("pin", 11, {OSLO: "11"}))

    def switched_off_and_only_saved(self, left):
        """The restart that was promised still has to come, or friends stay locked out."""
        self.running_with(OSLO)
        state = self.answer("state")
        self.answer("save", lobby={**state["saved"], "mods": left}, revision=state["revision"])
        self.comes_out(17)
        self.go(5, report=TWO_IN)
        self.work()
        self.assertTrue(self.answer("state")["restarts_when_empty"])
        self.go(150, report=EMPTY)
        self.work()
        self.opened()
        self.assertEqual((self.engine.state, self.game.runs, list(self.engine.running.versions)), ("running", 2, left))
        self.assertFalse(self.answer("state")["restarts_when_empty"])

    def test_an_update_of_a_mod_that_is_already_switched_off(self):
        self.switched_off_and_only_saved([])

    def test_an_update_of_a_mod_while_another_one_waits_for_the_next_start(self):
        self.steam.mods[RAMSTEIN] = (1000, 14)
        self.switched_off_and_only_saved([RAMSTEIN])

    def test_a_check_without_news_leaves_the_disk_alone(self):
        self.running_with(OSLO)
        files = []
        for _ in range(3):
            self.engine.updates.next_check = self.clock.steady()
            self.go(5, report=EMPTY)
            self.work()
            # Every write makes a new file.
            files.append((self.folder / "settings/warhost.json").stat().st_ino)
        self.assertEqual(files[1:], files[:-1])
        self.assertAlmostEqual(self.answer("state")["last_mod_check"], self.clock.now(), delta=10, msg="the page still says when")

    def test_the_only_mod_was_taken_off_the_workshop(self):
        self.running_with(OSLO)
        del self.steam.mods[OSLO]
        self.engine.updates.next_check = self.clock.steady()
        self.go(5, report=EMPTY)
        self.work()
        self.assertEqual(self.mod()["note"], "Steam does not show this mod.")
        self.assertNotIn("Steam did not answer", self.log())

    def test_what_steam_says_and_what_is_no_answer(self):
        shown, hidden = {"publishedfileid": "5", "time_updated": 7, "title": "A"}, {"publishedfileid": "6", "result": 9}
        for details, wanted in (([shown, hidden], {"5": ("7", "A")}), ([hidden], {}), ([], {})):
            self.assertEqual(steam.read_details(json.dumps({"response": {"publishedfiledetails": details}})), wanted)
        for reply in ("", "<html>", "[]", "{}", '{"response": {}}'):
            self.assertIsNone(steam.read_details(reply), reply)

    def test_steam_away_at_a_check_changes_nothing(self):
        self.running_with(OSLO)
        self.steam.away = True
        for _ in range(3):
            self.engine.updates.next_check = self.clock.steady()
            self.go(5, report=EMPTY)
            self.work()
        self.assertEqual(self.log().count("Steam did not answer the look for newer mods"), 1)
        self.assertEqual((self.engine.state, self.mod()["latest"]), ("running", 14))

    def test_a_check_that_found_more_than_the_start_can_get_still_counts(self):
        self.running_with(OSLO)
        self.comes_out(17)
        self.go(5, report=TWO_IN)
        self.work()
        self.steam.away = True
        self.new_container()
        self.boot()
        self.assertEqual(self.mod()["running"], 17)
        self.assertIn(f"{OSLO} 17000 17", (self.folder / "settings" / mods.SAVED_FILE).read_text())

    def test_an_update_whose_version_cannot_be_read_is_noted_and_tried_again(self):
        self.running_with(OSLO)
        self.steam.broken.add(OSLO)
        self.comes_out(17)
        self.go(5, report=TWO_IN)
        self.work()
        self.assertIn("could not be read yet", self.mod()["note"])
        self.steam.broken.clear()
        self.engine.updates.next_check = self.clock.steady()
        self.go(5, report=TWO_IN)
        self.work()
        self.assertEqual((self.mod()["note"], self.mod()["latest"]), ("", 17))

    def test_a_restart_that_cannot_be_prepared_waits_for_the_next_check(self):
        self.running_with(OSLO)
        self.comes_out(17)
        self.go(5, report=EMPTY)
        self.work()
        self.file.write_text(self.file.read_text() + "ModList = 5\n")
        self.go(1200, report=EMPTY)
        while self.world.jobs:
            self.work()
            self.go(600, report=EMPTY)
        self.assertEqual((self.engine.state, self.game.runs), ("running", 1))
        self.assertLessEqual(self.log().count("The restart for a newer mod was not made"), 2)


class Files(Test):
    def test_all_files_are_staged_out_of_sight_before_the_first_one_is_replaced(self):
        self.lobby()
        seen, publish = [], settings.folder.publish

        def watched(staged, final):
            stage = pathlib.Path(staged).parent
            seen.append((oct(stage.stat().st_mode & 0o777), oct((stage / "login.ini").stat().st_mode & 0o777) if not seen else "", sorted(path.name for path in stage.iterdir())))
            publish(staged, final)
        self.patch(settings.folder, "publish", watched)
        self.engine.boot()
        self.work()
        self.assertEqual(seen[0], ("0o700", "0o600", ["login.ini", "params_for_ai.json"]))
        self.nothing_staged()

    def test_what_the_page_calls_saved_outlives_a_power_cut(self):
        """Seen on 2027-01-02: a name saved three seconds before the plug was pulled was gone. The order makes it safe: first the text of each file
        is on the disk, then it gets its name, and then the folder's names are on the disk too, all before the page gets its answer."""
        self.boot()
        folder, steps, state = self.folder / "settings", [], self.answer("state")
        fsync, replace = os.fsync, os.replace

        def flushed(handle):
            steps.append(("on the disk", os.fstat(handle).st_ino))
            fsync(handle)

        def renamed(staged, final):
            steps.append(("named", os.stat(staged).st_ino, pathlib.Path(final).name))
            replace(staged, final)
        self.patch(os, "fsync", flushed)
        self.patch(os, "replace", renamed)
        for what, work, files in (("a save", lambda: self.answer("save", lobby={**state["saved"], "serverName": "Kept"}, revision=state["revision"]), {"variables.ini", "variables.ini.bak"}),
                                  ("a nickname", lambda: self.answer("about", nickname="Kept"), {"warhost.json"})):
            steps.clear()
            self.assertTrue(work()["ok"], what)
            named = [step for step in steps if step[0] == "named"]
            self.assertLessEqual(files, {step[2] for step in named}, what)
            for step in named:
                self.assertIn(("on the disk", step[1]), steps[:steps.index(step)], f"{what}: {step[2]} got its name before its text was on the disk")
            self.assertIn(("on the disk", folder.stat().st_ino), steps[steps.index(named[-1]):], f"{what}: a power cut brings the old names back")

    def test_a_broken_disk_is_no_save_and_a_share_without_the_flush_is(self):
        self.boot()
        fsync = os.fsync
        for number, fine in ((errno.EINVAL, True), (errno.EOPNOTSUPP, True), (errno.EIO, False), (errno.ENOSPC, False)):
            def flushed(handle, number=number):
                if stat.S_ISDIR(os.fstat(handle).st_mode):
                    raise OSError(number, os.strerror(number))
                fsync(handle)
            self.patch(os, "fsync", flushed)
            state = self.answer("state")
            answer = self.answer("save", lobby={**state["saved"], "serverName": f"Try {number}"}, revision=state["revision"])
            self.assertEqual(answer["ok"], fine, answer)
            if not fine:
                self.assertIn(os.strerror(number), answer["error"])

    def test_a_disk_that_fills_up_half_way_leaves_the_old_files_whole(self):
        self.boot()
        before = {path.name: path.read_bytes() for path in (self.folder / "settings").iterdir()}
        write_new, count = settings.folder.write_new, []

        def full(path, text, mode=0o600):
            count.append(path)
            if len(count) > 1:
                raise OSError(28, "No space left on device")
            write_new(path, text, mode)
        self.patch(settings.folder, "write_new", full)
        state = self.answer("state")
        answer = self.answer("save", lobby={**state["saved"], "serverName": "New", "decks": {"0": [{"name": "x", "deckContent": "y", "iaLevel": 1}], "1": []}},
                             revision=state["revision"])
        self.assertIn("No space left on device", answer["error"])
        self.assertEqual({path.name: path.read_bytes() for path in (self.folder / "settings").iterdir()}, before)

    def test_what_auto_start_is_where_nobody_has_set_it(self):
        """The first start of 1.30 decides, writes it down, and nothing changes it afterwards but the owner."""
        path, left = self.folder / "settings/warhost.json", self.folder / "settings/.warhost-status"
        stopped, running = '{"wanted": "stopped"}', '{"wanted": "running"}'
        for text, files_of_1_22, one, many in (
                (None, False, True, False), (None, True, True, False), (running, False, True, False), (stopped, False, False, False), (stopped, True, True, False),
                ("{", False, False, False), ("{", True, True, False), ('{"auto_start": 1}', False, True, False),
                ('{"auto_start": true}', False, True, True), ('{"auto_start": false}', False, False, False), ('{"auto_start": false}', True, False, False)):
            for alone, wanted in ((True, one), (False, many)):
                with self.subTest(text=text, files_of_1_22=files_of_1_22, alone=alone):
                    path.unlink(missing_ok=True)
                    if text:
                        path.write_text(text)
                    if files_of_1_22:
                        left.write_text("GameState=0\n")
                    memory = Memory(str(self.folder / "settings"), 10400, ran_before=alone)
                    memory.clear_older_release(server.LEFT_OVER)
                    memory.save()
                    self.assertEqual((memory.auto_start, self.saved()["auto_start"], self.saved()["port"]), (wanted, wanted, 10400))
                    self.assertFalse(left.exists())
                    left.write_text("GameState=0\n")
                    memory = Memory(str(self.folder / "settings"), 10400, ran_before=True)
                    memory.clear_older_release(server.LEFT_OVER)
                    self.assertIs(memory.auto_start, wanted, "decided once and for all")

    def test_a_new_server_has_its_auto_start_on_the_disk_before_anything_else(self):
        """Memory takes what it reads for saved. A new server without a file would then never get one, and look like an old one at the next start."""
        memory = Memory(str(self.folder / "settings"), 10401, new=True, ran_before=True)
        memory.save()
        self.assertEqual({name: self.saved()[name] for name in ("auto_start", "example", "port")}, {"auto_start": False, "example": True, "port": 10401})
        again = Memory(str(self.folder / "settings"), 10401, ran_before=True)
        self.assertEqual((again.auto_start, again.example), (False, True))
        before = (self.folder / "settings/warhost.json").stat().st_mtime_ns
        again.save()
        self.assertEqual((self.folder / "settings/warhost.json").stat().st_mtime_ns, before, "a start that changes nothing writes nothing")

    def test_a_lobby_against_ai_of_v1_22_is_known_as_one_without(self):
        """Its page saved decks for one side only, and then Eugen's server opens a lobby for people."""
        self.lobby(OSLO, CoopVsAI=1)
        self.steam.mods[OSLO] = (1, 14)
        self.decks.write_text(json.dumps({"0": [], "1": json.loads(SAMPLE)["1"]}))
        self.boot()
        self.go(20, report=EMPTY)
        state = self.answer("state")
        self.assertEqual((state["counts_ai"], state["players_known"], state["running"]["ai"], state["running"]["setup"]), (False, True, 0, "pve"))
        for place in (state["unsaved_note"], self.log()):
            self.assertIn("turns the AI off, because one side has no deck. The next save in the WebUI repairs it.", place)
        self.ask("restart", lobby=state["saved"], revision=state["revision"])
        self.work()
        self.engine.tick()
        self.opened()
        state = self.answer("state")
        self.assertEqual((state["counts_ai"], state["running"]["ai"], state["running"]["humanSide"], state["unsaved_note"]), (True, 4, 1, ""))
        self.assertIn("CoopVsAI = 2\n", self.file.read_text())

    def test_a_save_keeps_a_copy_of_what_was_there(self):
        self.boot()
        before, state = self.file.read_text(), self.answer("state")
        self.answer("save", lobby={"serverName": "New"}, revision=state["revision"])
        self.assertEqual((self.folder / "settings/variables.ini.bak").read_text(), before)
        self.nothing_staged()

    def test_nickname_and_auto_start_count_at_once_and_touch_nothing_else(self):
        self.boot()
        before = self.answer("state")
        for fields in ({"nickname": "  PvE nights \U0001f1e9\U0001f1ea "}, {"auto_start": False}, {"nickname": "", "auto_start": True}, {"nickname": "\u540d" * 40}):
            state = self.answer("about", **fields)
            for name, value in fields.items():
                self.assertEqual((state[name], self.saved()[name]), (value.strip() if name == "nickname" else value,) * 2)
            self.assertEqual({**state, "nickname": "", "auto_start": True}, before)
        self.assertEqual(self.game.runs, 1)
        self.new_container()
        self.assertEqual(self.answer("state")["nickname"], "\u540d" * 40)
        self.assertNotIn("PvE nights", self.log() + self.file.read_text(), "a nickname is for the page alone")
        for bad in ("x" * 41, "a\nb", "a\u202eb", "\u2066a", "a\x00", "\ud800", "\ufeffx"):
            answer = self.answer("about", nickname=bad, auto_start=False)
            self.assertEqual((answer["ok"], answer["error_code"]), (False, "settings"), ascii(bad))
        self.assertEqual((self.saved()["nickname"], self.saved()["auto_start"]), ("\u540d" * 40, True), "a refused message changes nothing at all")
        for bad in ({}, {"nickname": 5}, {"auto_start": 1}, {"auto_start": "true"}, {"auto_start": None}, {"auto_start": True, "port": 5}):
            with self.assertRaises(control.Senseless, msg=str(bad)):
                control.check({"command": "about", "server": 10400, **bad})

    def test_every_message_says_for_which_server_it_is(self):
        for command in set(control.COMMANDS) - {"servers"}:
            for bad in ({}, {"server": "10400"}, {"server": True}, {"server": None}, {"server": 10400.0}):
                with self.assertRaises(control.Senseless, msg=f"{command} {bad}"):
                    control.check({"command": command, "nickname": "x", **bad})
        self.assertEqual(control.check({"command": "servers"}), ("servers", None, {}))
        with self.assertRaises(control.Senseless):
            control.check({"command": "servers", "server": 10400})

    def test_an_example_is_one_until_somebody_saves_or_starts_it(self):
        def example():
            self.memory.example = True
            self.memory.save()
            self.new_container()
            self.memory.auto_start = False
            self.engine.boot()
            self.assertTrue(self.answer("state")["example"])
        example()
        self.assertEqual(self.engine.state, "stopped")
        self.assertIn("This is the example server, so it stays off until you press Start on its page.", self.said)
        self.answer("about", nickname="Mine")
        self.assertTrue(self.answer("state")["example"])
        # Set up in advance: it counts from the first save or start on, and until then nobody floods WARNO's list.
        self.assertTrue(self.answer("about", auto_start=True)["example"])
        self.new_container()
        self.engine.boot()
        self.assertEqual((self.engine.state, self.memory.auto_start, self.memory.example), ("stopped", True, True))
        self.assertFalse(self.answer("save", lobby={"serverName": "Mine"}, revision=self.answer("state")["revision"])["example"])
        self.assertFalse(self.saved()["example"])
        example()
        self.assertFalse(self.answer("start")["example"])
        self.assertFalse(self.saved()["example"])

    def test_the_stand_in_of_the_page_s_tests_answers_like_this_one(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = fake_engine.Engine(f"{folder}/sock")
            self.addCleanup(fake.close)
            self.lobby("3811913066")
            self.steam.mods["3811913066"] = (1000, 27)
            self.boot()
            ours, theirs = self.answer("state"), fake.snapshot()
            for name in ("saved", "running", "versions", "ports"):
                self.assertEqual(set(ours[name]), set(theirs[name]), name)
            self.assertEqual(set(ours), set(theirs))
            self.assertEqual(set(ours["mods"][0]), set(theirs["mods"][0]))

    def test_a_warhost_json_nobody_can_read(self):
        path = self.folder / "settings/warhost.json"
        for text in ("", "{", "[]", "[" * 5000, '{"mods": {}, "wanted": "sto'):
            path.write_text(text)
            self.new_container()
            self.boot()
            state = self.answer("state")
            self.assertEqual((state["state"], self.game.lives, self.saved()["auto_start"]), ("stopped", False, False), text[:30])
            self.assertIn("does not know whether this server starts by itself", state["problem"])
            self.assertEqual((self.folder / "settings/warhost.json.broken").read_text(), text)
        self.new_container()
        self.boot()
        self.assertEqual((self.engine.state, self.answer("state")["problem"]), ("stopped", ""), "from now on it is a stopped server like any other")
        self.assertEqual(self.answer("start")["problem"], "")

    def test_a_warhost_json_with_senseless_fields(self):
        """json.loads takes NaN and numbers without an end, and a hand edit can hold anything."""
        path = self.folder / "settings/warhost.json"
        for text in ('{"wanted": 5, "mods": {"x": 1, "5": {"pin": "a", "checked": "b"}}, "restarts": [1, {"time": "x"}], "other_setup": [], "nickname": ["x"], "example": 5}',
                     '{"mods": {"%s": {"checked": NaN}}, "restarts": [{"time": NaN, "mod": "5", "version": "1"}]}' % OSLO,
                     '{"mods": {"%s": {"checked": 1e999, "version": "%s"}}, "restarts": [{"time": -1, "mod": "5", "version": "1"}]}' % (OSLO, "9" * 3000)):
            path.write_text(text)
            self.new_container()
            self.boot()
            self.assertEqual((self.memory.auto_start, self.memory.pins(), self.memory.restarts, self.memory.nickname, self.memory.example), (True, {}, [], "", False))
            self.assertTrue(self.answer("state")["ok"])

    def nothing_staged(self):
        self.assertEqual([path.name for path in (self.folder / "settings").iterdir() if "stage" in path.name], [])


class Sleeping(Test):
    def test_it_never_asks_to_be_called_again_at_once_for_ever(self):
        """A wait of 0 seconds in a state that does not move would use a whole core."""
        self.lobby(OSLO)
        self.steam.mods[OSLO] = (1000, 14)
        self.boot()
        self.comes = 0
        for ask in (None, {"command": "stop", "when": "empty"}, {"command": "keep_running"}, {"command": "stop", "when": "now"}):
            if ask:
                self.answer(ask.pop("command"), **ask)
            idle = 0
            for _ in range(3000):
                wait = self.engine.wait()
                idle = idle + 1 if wait <= 0 else 0
                self.assertLess(idle, 3)
                self.clock.pass_(wait)
                self.world.report = Report(int(self.clock.now()), False, 1, True)
                self.engine.tick()
                self.work()
        self.assertEqual((self.engine.state, self.engine.wait()), ("stopped", 3600))


if __name__ == "__main__":
    log.prepare()
    unittest.main()
