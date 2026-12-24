#!/usr/bin/env python3
"""Page and API cases that broke for real, each against its own webui/server.py.

Runs offline on 127.0.0.1 with a temporary settings folder. No container and no game server.
"""
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOBBY = """ServerName = Test lobby
NbMaxPlayer = 6
NbMinPlayer = 2
MaxTeamSize = 3
GameType = 0
CombatRule = 2
Map = _2x2_Ramstein_Conquest
ModList = {mods}
ModTagList = Maps-Scenarios
InitMoney = 750
TimeLimit = 1200
ScoreLimit = 2000
IncomeRate = 3
Upkeep = 0
"""


class Page:
    def __init__(self, variables, params=None, **extra):
        self.folder = tempfile.TemporaryDirectory()
        self.settings = pathlib.Path(self.folder.name)
        self.file = self.settings / "variables.ini"
        self.file.write_text(variables)
        self.params = self.settings / "params_for_ai.json"
        if params is not None:
            self.params.write_text(params)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        env = dict(os.environ, SETTINGS_DIR=str(self.settings), WARHOST_WEB_PORT=str(self.port), EXPOSEDPORT="10400", **extra)
        self.log = open(self.settings / "page.log", "w")
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "webui/server.py"), "--serve"], env=env, stdout=self.log, stderr=self.log)
        for _ in range(100):
            if (self.settings / ".warhost-webui.ready").is_file():
                return
            time.sleep(0.05)
        self.close()
        raise AssertionError("the page did not start")

    def close(self):
        self.process.send_signal(signal.SIGTERM)
        self.process.wait(10)
        self.log.close()
        self.folder.cleanup()

    def call(self, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/lobby", data=data,
            headers={"X-WARHOST-Request": "1", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as reply:
            with reply:
                return reply.code, json.load(reply)

    def form(self, **changes):
        body = {
            "action": "save", "serverName": "Test lobby", "map": "_2x2_Ramstein_Conquest", "gameType": 0,
            "combatRule": 2, "initMoney": 750, "timeLimit": 1200, "scoreLimit": 2000, "incomeRate": 3, "upkeep": 0,
            "players": 6, "team": 3, "minPlayers": 2, "mods": ["3705706772"], "setup": "pvp"}
        body.update(changes)
        return body

    def mod_list(self):
        return [line for line in self.file.read_text().split("\n") if line.startswith("ModList")]


class Regressions(unittest.TestCase):
    def open(self, variables, params=None, **extra):
        page = Page(variables, params, **extra)
        self.addCleanup(page.close)
        return page

    def test_save_and_restart_refreshes_an_old_mod_version(self):
        page = self.open(LOBBY.format(mods="3705706772/9"))
        status, body = page.call(page.form(action="restart"))
        self.assertEqual((status, body.get("confirmUnchanged")), (409, True))
        self.assertEqual(page.mod_list(), ["ModList = 3705706772/9"], "asking must not change the file")
        status, body = page.call(page.form(action="restart", confirmUnchanged=True))
        self.assertEqual((status, body["changed"]), (200, False))
        self.assertEqual(page.mod_list(), ["ModList = 3705706772"], "the next start would keep the old Version")

    def test_unchanged_restart_touches_only_the_mod_line(self):
        lobby = LOBBY.format(mods="3705706772/9-9999999001/5").replace("Maps-Scenarios", "Gameplay-Maps") + "\nHandMade = keep me\n"
        decks = json.dumps({"0": [], "1": [], "mine": 1}, indent=7)
        page = self.open(lobby, decks)
        form = page.form(action="restart", confirmUnchanged=True, mods=["3705706772", "9999999001"])
        status, body = page.call(form)
        self.assertEqual((status, body["changed"]), (200, False))
        self.assertEqual(page.file.read_text(), lobby.replace("3705706772/9-", "3705706772-"))
        self.assertEqual(page.params.read_text(), decks)

    def test_versions_stay_when_nothing_looks_them_up(self):
        for setting in ("false", "No", "0"):
            page = self.open(LOBBY.format(mods="3705706772/9"), WRITE_CONFIG=setting)
            before = page.file.read_bytes()
            self.assertEqual(page.call(page.form(action="restart", confirmUnchanged=True))[0], 200)
            self.assertEqual(page.file.read_bytes(), before, setting)
            self.assertEqual(page.call(page.form(serverName="New name"))[0], 200)
            self.assertEqual(page.mod_list(), ["ModList = 3705706772/9"], setting)

    def test_names_that_stop_the_server_are_quoted(self):
        page = self.open(LOBBY.format(mods="3705706772/14"))
        for name in ("[EU] Friday Night", "My Server [EU]", "NATO; PACT", "]", "a = b"):
            self.assertEqual(page.call(page.form(serverName=name))[0], 200, name)
            self.assertIn(f'ServerName = "{name}"\n', page.file.read_text())
            self.assertEqual(page.call()[1]["serverName"], name)
            status, body = page.call(page.form(action="restart", serverName=name))
            self.assertEqual((status, body.get("confirmUnchanged")), (409, True), "the quotes counted as a change")
        for name in ("WARHOST - Hesse 2v2 | #1", "it's fine: 24/7", 'The "Best" Server', '5" Guns'):
            self.assertEqual(page.call(page.form(serverName=name))[0], 200, name)
            self.assertIn(f"ServerName = {name}\n", page.file.read_text())

    def test_names_the_server_cannot_hold_are_refused(self):
        page = self.open(LOBBY.format(mods="3705706772/14"))
        before = page.file.read_bytes()
        for name in ('"Best" Server', 'The "Best" [EU]', 'A "b"; c', "   ", ""):
            self.assertEqual(page.call(page.form(serverName=name))[0], 400, name)
        self.assertEqual(page.file.read_bytes(), before)

    def test_a_name_that_already_works_can_be_saved_again(self):
        # v1.21 saved a name that starts with a quote, and the game server runs with it.
        page = self.open(LOBBY.format(mods="3705706772/14").replace("Test lobby", '"Best" Server'))
        name = page.call()[1]["serverName"]
        self.assertEqual(name, '"Best" Server')
        self.assertEqual(page.call(page.form(serverName=name, initMoney=1500))[0], 200)
        self.assertIn('ServerName = "Best" Server\n', page.file.read_text())
        self.assertEqual(page.call(page.form(serverName='"Other" Server'))[0], 400)

    def test_a_tab_in_the_server_name_is_still_fine(self):
        page = self.open(LOBBY.format(mods="3705706772/14"))
        self.assertEqual(page.call(page.form(serverName="a\tb"))[0], 200)

    def test_line_separators_cannot_enter_the_server_name(self):
        page = self.open(LOBBY.format(mods="3705706772/14"))
        before = page.file.read_bytes()
        for char in "  \u0085\x0b\x0c\x1c\x00\n\r":
            status, body = page.call(page.form(serverName=f"a{char}b"))
            self.assertEqual(status, 400, repr(char))
            self.assertIn("Server name", body["error"])
        self.assertEqual(page.file.read_bytes(), before)
        self.assertEqual(page.call(page.form(serverName="Пехота 2v2 | été 🎖"))[0], 200)
        self.assertEqual(page.call()[0], 200)

    def test_a_file_already_locked_by_such_a_name_opens_again(self):
        page = self.open(LOBBY.format(mods="3705706772/14").replace("Test lobby", "a b"))
        status, _ = page.call()
        self.assertEqual(status, 200)
        self.assertEqual(page.call(page.form(serverName="Fixed"))[0], 200)
        self.assertIn("ServerName = Fixed\n", page.file.read_text())

    def test_wrong_types_get_an_answer_and_change_nothing(self):
        page = self.open(LOBBY.format(mods="3705706772/14"))
        before = page.file.read_bytes()
        for change in ({"mods": [{}]}, {"mods": "3705706772"}, {"players": "²"}, {"players": []}, {"map": {}},
                       {"setup": "pve", "decks": []}, {"setup": "pve", "decks": {"0": 1}}, {"gameType": None}):
            status, body = page.call(page.form(**change))
            self.assertEqual(status, 400, change)
            self.assertTrue(body["error"])
        self.assertEqual(page.file.read_bytes(), before)

    def test_an_unreadable_file_is_reported(self):
        page = self.open("this is not a setting\n")
        status, body = page.call()
        self.assertEqual(status, 409)
        self.assertTrue(body["error"])


if __name__ == "__main__":
    unittest.main()
