// The example data: five prepared servers, and what each of them is doing on four evenings. A fifth one is a new install.
// All names are made up.
import { newServer } from "./server.js";

const RED_DRAGON = "3811913066", RAMSTEIN = "3705706772";
const COMMON = { gameType: 0, combatRule: 2, initMoney: 1000, timeLimit: 2400, scoreLimit: 2000, incomeRate: 3, upkeep: 0, players: 4, team: 2, minPlayers: 2,
  mods: [], setup: "pvp", humanSide: 1, decks: { 0: [], 1: [] }, other: null };

const SETUPS = [
  { serverName: "Friday 3v3 and Pizza", map: "_2x2_Ramstein_Conquest", mods: [RAMSTEIN], initMoney: 1500, upkeep: 5, players: 6, team: 3 },
  { serverName: "Quick 2v2, Slow Tanks", map: "RDPort_JungleLaw_2v2_CONQ", mods: [RED_DRAGON], scoreLimit: 1000, upkeep: 5 },
  { serverName: "Bring a Friend 10v10", map: "RDPort_Asgard_10v10_CONQ", mods: [RED_DRAGON], initMoney: 2000, timeLimit: 3600, scoreLimit: 4000, upkeep: 7, players: 20, team: 10,
    nickname: "Saturday, everybody" },
  { serverName: "One Last Match 2v2", map: "RDPort_PaddyField_2v2_CONQ", mods: [RED_DRAGON], initMoney: 3000, timeLimit: 0, scoreLimit: 4000, upkeep: 7 },
  { serverName: "Be Nice to the AI", nickname: "Practice", map: "_2x2_Hesse_2vs2_CONQ", timeLimit: 3600, minPlayers: 1, setup: "pve",
    decks: { 0: [], 1: [{ name: "PACT starter armour", deckContent: "FBKxYRAHgqTQxNpEXicHUD", iaLevel: 2 }] } },
];

// The server a new install begins with, and what Set up puts into an empty slot.
export const EXAMPLE = { ...COMMON, serverName: "WARHOST - Default Server Name", map: "_3x3_Airport_3vs3_CONQ", players: 6, team: 3, initMoney: 750, timeLimit: 1200 };

// How many versions newer than in the lists a mod is, so that an update waits.
export const NEWER = { [RAMSTEIN]: 1 };

// One entry per server that is not simply stopped. `minutes` is how long it has been like that, and `behind` how old its mods are.
const EMPTY = { state: "empty" };
export const EVENINGS = [
  { key: "usual", label: "Usual evening", now: { 0: { state: "lobby", players: 2, minutes: 12, behind: 1 } } },
  { key: "stopped", label: "All stopped", now: {} },
  { key: "busy", label: "Busy night", now: { 0: { state: "lobby", players: 4, minutes: 6 }, 1: { state: "match", players: 4, minutes: 23 },
    2: { state: "lobby", players: 20, minutes: 9 }, 4: { state: "starting" } } },
  { key: "wrong", label: "Something is wrong", now: { 0: { state: "failed", minutes: 18, code: "ended",
    problem: "The game server ended by itself 3 times within 10 minutes, the last time with signal 11. Press Start to try again." },
  1: { state: "closed", code: "held", problem: "Another container runs this server. WARHOST looks every 30 seconds whether it is free." },
  2: { state: "lobby", players: 0, minutes: 4, code: "eugen", problem: "The server cannot reach Eugen's matchmaking, so nobody can find it." },
  4: { state: "empty", code: "port", problem: "Game port 10404 is in use by another container or program." } } },
  { key: "new", label: "New install", now: { 0: { state: "stopped", example: true }, 1: EMPTY, 2: EMPTY, 3: EMPTY, 4: EMPTY } },
];

export const evening = (key) => EVENINGS.find((one) => one.key === key) || EVENINGS[0];

export const serversOf = ({ now }, time) => SETUPS.map(({ nickname = "", ...setup }, number) => {
  const isExample = Boolean(now[number]?.example);
  return newServer(number, structuredClone(isExample ? EXAMPLE : { ...COMMON, ...setup }), now[number], time, isExample ? "" : nickname);
});
