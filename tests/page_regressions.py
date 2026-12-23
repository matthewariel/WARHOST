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
    def __init__(self, variables):
        self.folder = tempfile.TemporaryDirectory()
        self.settings = pathlib.Path(self.folder.name)
        self.file = self.settings / "variables.ini"
        self.file.write_text(variables)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        env = dict(os.environ, SETTINGS_DIR=str(self.settings), WARHOST_WEB_PORT=str(self.port), EXPOSEDPORT="10400")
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
    def open(self, variables):
        page = Page(variables)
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
