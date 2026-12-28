#!/usr/bin/env python3
"""variables.ini and params_for_ai.json: what is read from them, and what a save makes of them.

No container, no files. The rules of Eugen's server behind this are in docs/EVIDENCE.md.
"""
import json
import pathlib
import random
import sys
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from warhost import catalog, ini, lobby  # noqa: E402
from warhost.log import Refused  # noqa: E402

CATALOG = catalog.load(str(REPO / "webui/scenarios.json"))
HESSE, RAMSTEIN_MAP, RAMSTEIN = "_2x2_Hesse_2vs2_CONQ", "_2x2_Ramstein_Conquest", "3705706772"
# The first lobby of a new install, made a 2v2. Most tests count on its four players.
TWO_ON_TWO = lobby.SEED.replace("NbMaxPlayer = 6\n", "NbMaxPlayer = 4\n").replace("MaxTeamSize = 3\n", "MaxTeamSize = 2\n").replace(lobby.DEFAULT_MAP, HESSE)
SAMPLE = json.dumps({"0": [{"deckContent": "SAMPLE0", "iaLevel": 1}], "1": [{"deckContent": "SAMPLE1", "iaLevel": 2}]})
EMPTY_DECKS = '{"0": [], "1": []}'
DECK = {"name": "Mine", "deckContent": "CODE", "iaLevel": 3}
BY_HAND = f"""\
; my server
ServerName=Test lobby ; do not change
  NbMaxPlayer = 6 ; six
NbMinPlayer = 2
MaxTeamSize = 3
GameType = 0
CombatRule = 2

Map = {RAMSTEIN_MAP}
ModList = {RAMSTEIN}/9
ModTagList = Maps-Scenarios
AutoFillAI = 0
InitMoney = 750
"""


def save(changes, text=TWO_ON_TWO, decks=EMPTY_DECKS, **options):
    return lobby.save(changes, text, decks, CATALOG, options.pop("sample", SAMPLE), **options)


def value(text, key):
    return ini.read(text)[0].get(key)


class Reading(unittest.TestCase):
    def test_every_spelling_eugens_server_takes(self):
        for text in ("NbMaxPlayer=6", "  NbMaxPlayer  =  6  ", "NbMaxPlayer = 6 ; six", "; note\n\nNbMaxPlayer = 6\r", "﻿NbMaxPlayer = 6", 'NbMaxPlayer = "6"'):
            with self.subTest(text):
                self.assertEqual(value(text, "NbMaxPlayer"), "6")
        self.assertEqual(ini.read("a = 1\n[Section]\nNbMaxPlayer = 6\n")[0], {"a": "1"}, "the server does not look below a section")
        self.assertEqual((value('ServerName = "x ; y" ; note', "ServerName"), ini.spelled('ServerName = "x ; y" ; note', "ServerName")), ("x ; y", '"x ; y"'))
        self.assertEqual(ini.broken_lines("a = 1\n# note\nword\n[x\n"), [2, 3, 4])

    def test_missing_lines_have_the_servers_own_defaults(self):
        found = lobby.read(f"ServerName = Short\nMap = {HESSE}\n", None)
        self.assertEqual((found["players"], found["team"], found["minPlayers"], found["initMoney"]), (20, 10, 10, 750))
        text, _, _ = save({"serverName": "Other"}, f"ServerName = Short\nMap = {HESSE}\n")
        self.assertEqual(text, f"ServerName = Other\nMap = {HESSE}\n")

    def test_bytes_that_are_not_utf_8(self):
        text = b"ServerName = Caf\xe9\nMap = _2x2_Hesse_2vs2_CONQ\n".decode("utf-8", "surrogateescape")
        self.assertEqual(lobby.read(text, None)["serverName"], "Café")
        json.dumps(lobby.read(text, None)).encode()
        self.assertEqual(save({"initMoney": 1500}, text)[0].split("\n")[0], "ServerName = Café")

    def test_no_file_and_nonsense(self):
        self.assertEqual(lobby.read(None, None)["serverName"], lobby.DEFAULT_NAME)
        for text in ("", "nonsense", "=\n==\n", "\0\0", "[" * 5000, "ModList = -/-//-x\nNbMaxPlayer = 99999999999999999999\n"):
            json.dumps(lobby.read(text, text))
            lobby.kept_unseen(text, text)

    def test_the_first_lobby_fits_its_map(self):
        """The map can change, and then its places have to change with it. No pack may be needed for it."""
        first = lobby.read(lobby.SEED, None)
        entry = next(entry for group in json.loads((REPO / "webui/scenarios.json").read_text())["groups"] if not group["modList"]
                     for entry in group["scenarios"] if entry["id"] == lobby.DEFAULT_MAP)
        self.assertEqual((first["map"], first["players"], first["team"], first["combatRule"], first["mods"]),
                         (lobby.DEFAULT_MAP, entry["players"], entry["team"], entry["rule"], []))

    def test_what_is_kept_but_not_shown_is_said(self):
        self.assertEqual(lobby.kept_unseen(TWO_ON_TWO, EMPTY_DECKS), "")
        note = lobby.kept_unseen(BY_HAND + "word\nMapRotationType = 1\nInitMoney = 5\n", '{"0": [{"iaLevel": 9}]}')
        for words in ("line 14 cannot be read", "InitMoney is there more than once", "AutoFillAI", "maps.txt", "has decks this page keeps"):
            self.assertIn(words, note)
        self.assertIn("cannot be read", lobby.kept_unseen(TWO_ON_TWO, '{"0": [,]}'))


class Saving(unittest.TestCase):
    def refused(self, words, changes, *args, **options):
        with self.assertRaises(Refused) as caught:
            save(changes, *args, **options)
        self.assertIn(words, str(caught.exception))

    def test_a_save_without_a_change_changes_nothing(self):
        for text in (TWO_ON_TWO, BY_HAND, BY_HAND.replace("\n", "\r\n"), "ServerName = \"NATO; PACT\"\n"):
            self.assertEqual(save(lobby.read(text, EMPTY_DECKS), text)[:2], (text, None))

    def test_only_the_changed_value_is_touched(self):
        text, decks, _ = save({"serverName": "New name", "players": 4, "initMoney": "1500", "timeLimit": 2400}, BY_HAND)
        self.assertEqual(text, BY_HAND.replace("Test lobby ;", "New name ;").replace("= 6 ; six", "= 4 ; six").replace("InitMoney = 750", "InitMoney = 1500")
                         + "TimeLimit = 2400\n")
        self.assertIsNone(decks)

    def test_a_new_line_goes_above_a_section(self):
        self.assertEqual(save({"timeLimit": 2400}, f"Map = {HESSE}\nServerName = x\n\n[Mine]\nkey = 1\n")[0],
                         f"Map = {HESSE}\nServerName = x\nTimeLimit = 2400\n\n[Mine]\nkey = 1\n")

    def test_lines_that_stop_the_server_become_comments(self):
        text = save({"serverName": "New"}, f"ServerName = Old\n# note\nMap = {HESSE}\nNbMinPlayer = 2\nNbMaxPlayer = 4\nNbMaxPlayer = 6\n")[0]
        self.assertEqual(text, f"ServerName = New\n; # note\nMap = {HESSE}\nNbMinPlayer = 2\n; NbMaxPlayer = 4\nNbMaxPlayer = 6\n")

    def test_names(self):
        for name in ("[EU] Friday Night", "My Server [EU]", "NATO; PACT", "]", "a = b"):
            text = save({"serverName": name})[0]
            self.assertIn(f'ServerName = "{name}"\n', text)
            self.assertEqual(lobby.read(text, None)["serverName"], name)
            self.assertEqual(save(lobby.read(text, EMPTY_DECKS), text)[0], text)
        for name in ("WARHOST - Hesse 2v2 | #1", "it's fine: 24/7", 'The "Best" Server', '5" Guns', "a\tb", "Пехота 2v2 | été 🎖"):
            self.assertIn(f"ServerName = {name}\n", save({"serverName": name})[0])
        for name in ('"Best" Server', 'The "Best" [EU]', 'A "b"; c', "   ", "", None, 5, "x" * 65, *(f"a{char}b" for char in "  \u0085\x0b\x0c\x1c\x00\n\r\ud800")):
            self.refused("name", {"serverName": name})
        # v1.21 saved a name that starts with a quote, and the game server runs with it.
        text = TWO_ON_TWO.replace(lobby.DEFAULT_NAME, '"Best" Server')
        self.assertIn('ServerName = "Best" Server\n', save({**lobby.read(text, EMPTY_DECKS), "initMoney": 1500}, text)[0])

    def test_values(self):
        for changes, words in (({"initMoney": 751}, "InitMoney"), ({"gameType": 4}, "GameType"), ({"combatRule": 1}, "Conquest only"), ({"map": "Nowhere"}, "from the list"),
                               ({"map": "x y", "mods": ["1"]}, "from the list"), ({"map": RAMSTEIN_MAP}, "needs the mod Ramstein Air Base"), ({"setup": "both"}, "Setup"),
                               ({"players": 21}, "from 1 to 20"), ({"team": 5}, "from 1 to 4"), ({"players": "²"}, "whole number"), ({"players": True}, "whole number"),
                               ({"mods": "5"}, "mods cannot be read"), ({"mods": ["5", "5"]}, "twice"), ({"mods": ["5/6"]}, "mods cannot be read"), ({"decks": []}, "decks"),
                               ({"decks": {"0": [{**DECK, "deckContent": "two words"}]}}, "one word"), ({"decks": {"0": [{**DECK, "iaLevel": 7}]}}, "from 0 to 6")):
            with self.subTest(changes):
                self.refused(words, changes)
        self.assertEqual(value(save({"gameType": 3})[0], "GameType"), "3")
        odd = TWO_ON_TWO.replace("InitMoney = 750", "InitMoney = 751")
        self.assertEqual(value(save({"serverName": "x"}, odd)[0], "InitMoney"), "751", "a value from the file stays saveable")

    def test_the_minimum_is_never_more_than_the_lobby_holds(self):
        self.refused("two teams of 1", {"team": 1, "minPlayers": 4})
        self.refused("holds only 4", {"minPlayers": 5})
        self.assertEqual(value(save({"team": 1, "minPlayers": 2})[0], "NbMinPlayer"), "2")

    def test_mods(self):
        text = save({"map": RAMSTEIN_MAP, "mods": [RAMSTEIN, "3999999998"]})[0]
        self.assertEqual((value(text, "ModList"), value(text, "ModTagList")), (f"{RAMSTEIN}-3999999998", "Maps-Scenarios"))
        text = save({"map": HESSE, "mods": []}, text)[0]
        self.assertNotIn("Mod", text)
        self.assertEqual(value(save({"mods": [RAMSTEIN, "5"]}, BY_HAND, pins={"5": "7"})[0], "ModList"), f"{RAMSTEIN}/9-5/7")

    def test_tags_of_the_owners_stay_until_the_mods_change(self):
        for tags in ("", "ModTagList = My-Own\n"):
            text = BY_HAND.replace("ModTagList = Maps-Scenarios\n", tags)
            self.assertEqual(save({"serverName": "New"}, text)[0], text.replace("Test lobby", "New"))
            self.assertEqual(value(save({"mods": [RAMSTEIN, "5"]}, text)[0], "ModTagList"), "Maps-Scenarios")

    def test_without_write_config_a_new_mod_brings_its_number(self):
        known = {"5": "11"}
        options = {"looked_up": False, "known_version": lambda mod: known.get(mod, "")}
        self.assertEqual(value(save({"serverName": "x"}, BY_HAND, **options)[0], "ModList"), f"{RAMSTEIN}/9")
        self.assertEqual(value(save({"mods": [RAMSTEIN, "5"]}, BY_HAND, **options)[0], "ModList"), f"{RAMSTEIN}/9-5/11")
        self.refused("no start looks it up", {"mods": [RAMSTEIN, "6"]}, BY_HAND, **options)

    def test_without_write_config_a_mod_that_is_on_stays_as_it_is(self):
        for listed in ("3999999998", RAMSTEIN, f"{RAMSTEIN}-3999999998/4"):
            text = f"ServerName = x\nMap = {HESSE}\nModList = {listed}\n"
            new = save({"serverName": "y"}, text, looked_up=False, known_version=lambda mod: "9" if mod == RAMSTEIN else "")[0]
            self.assertEqual(value(new, "ModList"), listed)
        new = save({"mods": ["3999999998", RAMSTEIN]}, f"ServerName = x\nMap = {HESSE}\nModList = 3999999998\n", looked_up=False, known_version=lambda mod: "9" if mod == RAMSTEIN else "")[0]
        self.assertEqual(value(new, "ModList"), f"3999999998-{RAMSTEIN}/9")

    def test_values_in_quotes(self):
        """Eugen's server reads them, so the page shows them, and a save of the name alone leaves them as they are."""
        plain = {**ini.read(BY_HAND)[0], "InitMoney": "2000", "CoopVsAI": "1"}
        text = "".join(f'{key} = "{found}"\n' for key, found in plain.items())
        decks = json.dumps({"0": [DECK], "1": [DECK]})
        found = lobby.read(text, decks)
        self.assertEqual((found["players"], found["initMoney"], found["map"], found["mods"], found["setup"], found["humanSide"]), (6, 2000, RAMSTEIN_MAP, [RAMSTEIN], "pve", 2))
        self.assertEqual(save({"serverName": "New"}, text, decks)[:2], (text.replace('"Test lobby"', "New"), None))
        self.assertEqual(save({"initMoney": 1500}, text, decks)[0], text.replace('"2000"', "1500"))

    def test_a_mod_list_that_cannot_be_read_stays_until_the_mods_change(self):
        for listed, shown in ((f"{RAMSTEIN}/14 - 5/27", [RAMSTEIN, "5"]), ("5/14-6/27,7/1", ["5"]), ("5/14 6/27", []), ('"5/14"', ["5"])):
            text = f"ServerName = x\nMap = {HESSE}\nModList = {listed}\n"
            self.assertEqual(lobby.read(text, None)["mods"], shown)
            self.assertIn(f"ModList = {listed}\n", save({"serverName": "y"}, text)[0])
            self.assertEqual("ModList in variables.ini has a part" in lobby.kept_unseen(text, None), listed.startswith("5"))
            self.assertEqual(value(save({"mods": ["5", "8"]}, text)[0], "ModList").split("-")[1], "8")
        self.assertEqual(value(lobby.with_mod("ModList = 5/14 - 6,7\n", "5", "3"), "ModList"), "5/3-6,7")

    def test_a_map_of_a_mod_this_image_does_not_know(self):
        self.assertEqual(value(save({"map": "_9x9_Mine_CONQ", "mods": ["3999999998"]})[0], "Map"), "_9x9_Mine_CONQ")

    def test_whatever_comes_in_is_an_answer_or_a_sentence(self):
        pick = random.Random(130)
        odd = (None, 0, -1, 1.5, True, "", "x", "2", "\n", [], [1], {}, {"0": 1}, {"0": [{}], "1": []}, [["1"]], "9" * 5000, 10 ** 400, "\ud800")
        fields = [*lobby.read(TWO_ON_TWO, None), "unknown"]
        for _ in range(3000):
            changes = {pick.choice(fields): pick.choice(odd) for _ in range(pick.randint(1, 3))}
            text = pick.choice((TWO_ON_TWO, BY_HAND, "", "nonsense\n", "a\n=\n[x]\n"))
            try:
                new, decks, _ = save(changes, text, pick.choice((EMPTY_DECKS, "", "[]", '{"0": 5}', SAMPLE)))
            except Refused as problem:
                self.assertTrue(str(problem))
            else:
                self.assertEqual((ini.broken_lines(new), ini.read(new)[1]), ([], set()))
                new.encode()
                json.loads(decks or "{}")
        for whole in (None, [], "x", 5):
            self.refused("cannot be read", whole)


class PlayersAgainstAI(unittest.TestCase):
    def test_the_computer_gets_the_side_the_measurement_says(self):
        for side, computer, people, number in ((1, "1", "0", "2"), (2, "0", "1", "1")):
            text, decks, _ = save({"setup": "pve", "humanSide": side, "decks": {computer: [DECK]}})
            self.assertEqual((value(text, "CoopVsAI"), value(text, "DeltaMaxTeamSize")), (number, "4"))
            decks = json.loads(decks)
            self.assertEqual(decks[computer], [DECK])
            self.assertEqual(decks[people], [{"name": "Eugen's sample deck", "deckContent": f"SAMPLE{people}", "iaLevel": int(people) + 1}])
            found = lobby.read(text, json.dumps(decks))
            self.assertEqual((found["setup"], found["humanSide"], found["ai"]), ("pve", side, 4))
            self.assertEqual(save(found, text, json.dumps(decks))[:2], (text, None))

    def test_a_deck_of_the_owners_on_the_other_side_stays(self):
        decks = json.dumps({"0": [DECK], "1": [DECK]})
        self.assertIsNone(save({"setup": "pve", "humanSide": 1}, decks=decks)[1])

    def test_without_decks_it_is_a_sentence(self):
        with self.assertRaisesRegex(Refused, "needs a deck for the computer"):
            save({"setup": "pve"})
        with self.assertRaisesRegex(Refused, "wants a deck on both sides"):
            save({"setup": "pve", "decks": {"1": [DECK]}}, sample="")

    def test_twenty_places_give_nineteen_computer_players(self):
        self.assertEqual(lobby.read(TWO_ON_TWO.replace("NbMaxPlayer = 4", "NbMaxPlayer = 20"), None)["ai"], 19)

    def test_there_and_back_loses_nothing(self):
        text, decks, remembered = save({"players": 4, "team": 2, "minPlayers": 4})
        ai, ai_decks, remembered = save({"setup": "pve", "humanSide": 2, "players": 6, "team": 3, "minPlayers": 1, "decks": {"0": [DECK]}}, text, EMPTY_DECKS, remembered=remembered)
        self.assertEqual(lobby.read(ai, ai_decks, remembered)["other"], {"players": 4, "team": 2, "minPlayers": 4})
        back, back_decks, remembered = save({"setup": "pvp", "players": 4, "team": 2, "minPlayers": 4}, ai, ai_decks, remembered=remembered)
        self.assertIsNone(back_decks)
        self.assertEqual((value(back, "CoopVsAI"), value(back, "DeltaMaxTeamSize")), ("0", "0"))
        found = lobby.read(back, ai_decks, remembered)
        self.assertEqual((found["other"], found["humanSide"], found["decks"]["0"]), ({"players": 6, "team": 3, "minPlayers": 1}, 2, [DECK]))

    def test_decks_the_page_cannot_show_stay(self):
        odd = {"deckContent": "ODD", "iaLevel": 9}
        extra = {**DECK, "mine": True}
        there = json.dumps({"0": [odd, extra], "1": [], "note": "mine"})
        self.assertEqual(lobby.read(TWO_ON_TWO, there)["decks"]["0"], [DECK])
        new = json.loads(save({"decks": {"0": [{**DECK, "name": "New"}, DECK], "1": []}}, decks=there)[1])
        self.assertEqual(new, {"0": [odd, {**DECK, "name": "New"}, extra], "1": [], "note": "mine"}, "what the page does not show keeps its place")

    def test_more_decks_than_the_page_shows(self):
        many = json.dumps({"0": [{**DECK, "name": f"Deck {number}"} for number in range(60)], "1": []})
        self.assertEqual(len(lobby.read(TWO_ON_TWO, many)["decks"]["0"]), 50)
        self.assertIn("decks this page keeps but does not show", lobby.kept_unseen(TWO_ON_TWO, many))
        self.assertIsNone(save({"serverName": "x"}, decks=many)[1])
        first = lobby.read(TWO_ON_TWO, many)["decks"]
        new = json.loads(save({"decks": {**first, "0": first["0"][1:]}}, decks=many)[1])
        self.assertEqual([deck["name"] for deck in new["0"]][-10:], [f"Deck {number}" for number in range(50, 60)])
        self.assertEqual(len(new["0"]), 59)

    def test_decks_the_page_cannot_show_count_for_the_server(self):
        """Measured on Eugen's server: all of these play."""
        for odd in ({"deckContent": "ODD", "iaLevel": 0}, {"name": "x" * 90, "deckContent": "ODD", "iaLevel": 1}, {"name": 5, "deckContent": "ODD", "iaLevel": 1},
                    {"deckContent": " ODD ", "iaLevel": 1}):
            for sides in ({"0": [odd], "1": [DECK]}, {"0": [odd], "1": [odd]}):
                text, decks = TWO_ON_TWO + "CoopVsAI = 1\n", json.dumps(sides)
                self.assertEqual((lobby.read(text, decks)["humanSide"], lobby.read(text, decks)["ai"]), (2, 4))
                new = save({"serverName": "New"}, text, decks)
                self.assertEqual(new[:2], (text.replace(lobby.DEFAULT_NAME, "New"), None))

    def test_a_save_of_something_else_leaves_the_ai_alone(self):
        for number, decks in (("1", "// mine\n" + json.dumps({"0": [DECK], "1": [DECK]})), ("3", json.dumps({"0": [DECK], "1": [DECK]})), ("2", EMPTY_DECKS)):
            with self.subTest(number):
                text = TWO_ON_TWO.replace("DeltaMaxTeamSize = 0", "DeltaMaxTeamSize = 7") + f"CoopVsAI = {number}\n"
                self.assertEqual(save({"serverName": "New"}, text, decks)[:2], (text.replace(lobby.DEFAULT_NAME, "New"), None))
        text = TWO_ON_TWO + "CoopVsAI = 3\n"
        self.assertIn("CoopVsAI is 3, which this page cannot show. It stays until you change the setup.", lobby.kept_unseen(text, EMPTY_DECKS))
        self.assertEqual(value(save({"setup": "pve", "humanSide": 1, "decks": {"1": [DECK]}}, text)[0], "CoopVsAI"), "2")
        self.assertEqual(value(save({"players": 6}, TWO_ON_TWO + "CoopVsAI = 2\n", json.dumps({"0": [DECK], "1": [DECK]}))[0], "DeltaMaxTeamSize"), "6")

    def test_an_ai_without_decks_on_both_sides_is_off(self):
        text = TWO_ON_TWO + "CoopVsAI = 1\n"
        for sides, words in (({"0": [], "1": [DECK]}, "The next save in the WebUI repairs it."), ({}, "Add a deck for the computer"),
                             ({"0": [{**DECK, "iaLevel": 7}], "1": [DECK]}, "The next save in the WebUI")):
            decks = json.dumps(sides)
            self.assertEqual((lobby.read(text, decks)["ai"], lobby.counts_ai(ini.read(text)[0], decks)), (0, False))
            self.assertIn(words, lobby.kept_unseen(text, decks))
        self.assertIn("in params_for_ai.json.", lobby.why_no_ai(text, None, page=False))
        # Eugen's server reads comments and this page does not, so nobody here can say that the AI is off.
        self.assertTrue(lobby.counts_ai(ini.read(text)[0], "// mine\n{}"))

    def test_a_file_nobody_can_read_is_only_replaced_when_there_are_new_decks(self):
        self.assertIsNone(save({"serverName": "x"}, decks='{"0": [,]}')[1])
        self.assertIsNotNone(save({"decks": {"0": [DECK]}}, decks='{"0": [,]}')[1])

    def test_a_lobby_the_old_page_saved_means_what_the_owner_chose_there(self):
        """v1.22 wrote CoopVsAI = 1 for people on the first side, and decks only for the other one."""
        text, decks = TWO_ON_TWO + "CoopVsAI = 1\n", json.dumps({"0": [], "1": [DECK]})
        found = lobby.read(text, decks)
        self.assertEqual(found["humanSide"], 1)
        new, new_decks, _ = save(found, text, decks)
        self.assertEqual((value(new, "CoopVsAI"), json.loads(new_decks)["1"]), ("2", [DECK]))


if __name__ == "__main__":
    unittest.main()
