// The example data: five prepared servers, and what each of them is doing on four evenings. All names are made up.
import { newServer } from "./server.js";

const RED_DRAGON = "3811913066", RAMSTEIN = "3705706772";
const COMMON = { gameType: 0, combatRule: 2, initMoney: 1000, timeLimit: 2400, scoreLimit: 2000, incomeRate: 3, upkeep: 0, players: 4, team: 2, minPlayers: 2,
  mods: [], setup: "pvp", humanSide: 1, decks: { 0: [], 1: [] }, other: null };

const SETUPS = [
  { serverName: "Friday 3v3 and Pizza", map: "_2x2_Ramstein_Conquest", mods: [RAMSTEIN], initMoney: 1500, upkeep: 5, players: 6, team: 3 },
  { serverName: "Quick 2v2, Slow Tanks", map: "RDPort_JungleLaw_2v2_CONQ", mods: [RED_DRAGON], scoreLimit: 1000, upkeep: 5 },
  { serverName: "Bring a Friend 10v10", map: "RDPort_Asgard_10v10_CONQ", mods: [RED_DRAGON], initMoney: 2000, timeLimit: 3600, scoreLimit: 4000, upkeep: 7, players: 20, team: 10 },
  { serverName: "One Last Match 2v2", map: "RDPort_PaddyField_2v2_CONQ", mods: [RED_DRAGON], initMoney: 3000, timeLimit: 0, scoreLimit: 4000, upkeep: 7 },
  { serverName: "Be Nice to the AI", map: "_2x2_Hesse_2vs2_CONQ", timeLimit: 3600, minPlayers: 1, setup: "pve",
    decks: { 0: [], 1: [{ name: "PACT starter armour", deckContent: "FBKxYRAHgqTQxNpEXicHUD", iaLevel: 2 }] } },
];

// What is known of the mods beyond scenarios.json: the game each was built for, and how many versions newer than in the lists its latest one is.
export const MODS = {
  [RED_DRAGON]: { builtFor: 201602 }, 3363584349: { builtFor: 217301 }, 3474588989: { builtFor: 217301 }, [RAMSTEIN]: { builtFor: 217301, newer: 1 },
  3415339374: { builtFor: 217301 }, 3762638679: { builtFor: 217301 }, 3595948209: { builtFor: 201602 }, 3388575848: { builtFor: 217301 },
};

// One entry per server that is not simply stopped. `minutes` is how long it has been like that, and `behind` how old its mods are.
export const EVENINGS = [
  { key: "usual", label: "Usual evening", now: { 0: { state: "lobby", players: 2, minutes: 12, behind: 1 } } },
  { key: "stopped", label: "All stopped", now: {} },
  { key: "busy", label: "Busy night", now: { 0: { state: "lobby", players: 4, minutes: 6 }, 1: { state: "match", players: 4, minutes: 23 },
    2: { state: "lobby", players: 20, minutes: 9 }, 4: { state: "starting" } } },
  { key: "wrong", label: "Something is wrong", now: { 0: { state: "failed", minutes: 18, code: "ended",
    problem: "The game server ended by itself 3 times within 10 minutes, the last time with signal 11. Press Start to try again." },
  1: { state: "away" }, 2: { state: "lobby", players: 0, minutes: 4, code: "eugen", problem: "The server cannot reach Eugen's matchmaking, so nobody can find it." } } },
];

export const evening = (key) => EVENINGS.find((one) => one.key === key) || EVENINGS[0];

export const serversOf = ({ now }, time) => SETUPS.map((setup, number) => newServer(number, structuredClone({ ...COMMON, ...setup }), now[number], time));
