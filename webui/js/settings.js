// The settings of one server as plain values: reading them, saying in words what changed, checking them. Nothing here touches the page.
//
// Settings are a lobby of docs/CONTROL.md without `ai` and `other`, plus `pins`: { mod id: the Version it stays on }.
import { MAPS, MODS, mapOf, modName, placeNames, ruleName } from "./catalog.js";

const FIELDS = ["serverName", "map", "gameType", "combatRule", "initMoney", "timeLimit", "scoreLimit", "incomeRate", "upkeep",
  "players", "team", "minPlayers", "mods", "setup", "humanSide", "decks"];
const DEFAULTS = { serverName: "", map: "", gameType: 0, combatRule: 2, initMoney: 750, timeLimit: 1200, scoreLimit: 2000, incomeRate: 3, upkeep: 0,
  players: 4, team: 2, minPlayers: 2, mods: [], setup: "pvp", humanSide: 1, decks: { 0: [], 1: [] } };
export const MONEY = [500, 750, 1000, 1500, 2000, 2500, 3000];
export const NAME_LIMIT = 64;

// What the page offers. A value that is in the file by hand joins the list, see choicesOf.
export const RULES = {
  gameType: { label: "Sides", choices: [[0, "NATO vs PACT"], [1, "NATO vs NATO"], [2, "PACT vs PACT"]], other: (value) => value === 3 ? "PACT vs NATO" : String(value) },
  incomeRate: { label: "Income", choices: [[0, "None"], [1, "x0.5"], [2, "x0.75"], [3, "x1"], [4, "x1.5"], [5, "x2"]], other: String },
  scoreLimit: { label: "Score limit", choices: [[1000, "1000"], [2000, "2000"], [4000, "4000"]], other: String },
  timeLimit: { label: "Time limit", hint: "Minutes", choices: [[1200, "20"], [1800, "30"], [2400, "40"], [3600, "60"], [0, "None"]], other: (value) => String(Math.round(value / 6) / 10) },
  upkeep: { label: "Command and control", choices: [[0, "0%"], [5, "5%"], [7, "7%"]], other: (value) => value + "%" },
};
export const SETUPS = { pvp: "Players vs players", pve: "Players vs AI" };

const clone = (value) => JSON.parse(JSON.stringify(value));

export function choicesOf(rule, ...values) {
  const known = RULES[rule].choices, more = [...new Set(values)].filter((value) => !known.some(([one]) => one === value));
  return [...known, ...more.map((value) => [value, RULES[rule].other(value)])];
}
export const choiceName = (rule, value) => choicesOf(rule, value).find(([one]) => one === value)[1] + (rule === "timeLimit" && value ? " min" : "");

// ---------- reading ----------

let nextDeck = 1; // rows of decks are told apart by a number that never leaves the page
const numbered = (decks) => Object.fromEntries(["0", "1"].map((side) => [side, (decks && decks[side] || []).map((deck) => ({ ...deck, id: nextDeck++ }))]));

export function settingsFrom(lobby, mods = []) {
  const found = { ...DEFAULTS };
  for (const field of FIELDS) if (lobby && lobby[field] != null) found[field] = clone(lobby[field]);
  found.decks = numbered(found.decks);
  found.mods = [...found.mods];
  found.pins = Object.fromEntries(mods.filter((mod) => mod.mode === "pin" && mod.pinned != null).map((mod) => [mod.id, mod.pinned]));
  return found;
}

const deckValues = (decks) => ["0", "1"].map((side) => decks[side].map(({ name, deckContent, iaLevel }) => ({ name: (name || "").trim(), deckContent: deckContent.trim(), iaLevel })));

// What a save sends. A row that was added and left empty is not a deck.
export function lobbyFrom(settings) {
  const lobby = Object.fromEntries(FIELDS.map((field) => [field, settings[field]]));
  const [first, second] = deckValues(settings.decks).map((decks) => decks.filter((deck) => deck.deckContent));
  return clone({ ...lobby, serverName: settings.serverName.trim(), decks: { 0: first, 1: second } });
}

export const copyOf = clone;
export const sameLobby = (a, b) => JSON.stringify(lobbyFrom(a)) === JSON.stringify(lobbyFrom(b));
export const same = (a, b) => differences(a, b).length === 0;
export const isOn = (settings, mod) => settings.mods.includes(mod);

// ---------- players against AI ----------

export const againstAi = (settings) => settings.setup === "pve";
// The computer has the side people do not play.
export const computerSide = (settings) => settings.humanSide === 1 ? "1" : "0";
// Eugen's server fills the whole lobby with computer players and keeps one place of 20 free.
export const aiPlayers = (settings) => Math.min(settings.players, 19);

// [side of the first team, side of the second], as nato or pact.
export const sidesOf = (gameType) => ({ 0: ["nato", "pact"], 1: ["nato", "nato"], 2: ["pact", "pact"], 3: ["pact", "nato"] })[gameType] || ["nato", "pact"];
export function sideName(gameType, humanSide) {
  const sides = sidesOf(gameType), name = sides[humanSide - 1].toUpperCase();
  return sides[0] !== sides[1] ? name : name + (humanSide === 1 ? ", first side" : ", second side");
}

export const sizeWords = (settings) => againstAi(settings) ? "vs " + aiPlayers(settings) + " AI" : "up to " + settings.players + " players";

// The most that "Min players" can be, or a match would never start.
export const mostToStart = (settings) => againstAi(settings) ? settings.players : Math.min(settings.players, 2 * settings.team);

// ---------- what changed, in words ----------

function mapWords(a, b) {
  const x = mapOf(a.map, a.combatRule), y = mapOf(b.map, b.combatRule), alike = x.name === y.name;
  const words = (map) => map.name + (alike && x.size !== y.size ? " " + map.size : "") + (alike && x.rule !== y.rule ? " " + map.rule : "")
    + (alike && x.variant !== y.variant && map.variant ? " " + map.variant : "");
  return words(x) + " to " + words(y);
}

const bothIn = (a, b) => a.mods.filter((id) => isOn(b, id)); // in the order of `a`

// [{ key, tab, text }], one for every setting that differs. `key` is what merged() can take over one by one.
export function differences(a, b) {
  const found = [], add = (key, tab, text) => found.push({ key, tab, text });
  if (a.map !== b.map) add("map", "maps", "Map: " + mapWords(a, b));
  else if (a.combatRule !== b.combatRule) add("combatRule", "rules", "Combat rule: " + ruleName(a.combatRule) + " to " + ruleName(b.combatRule));
  for (const id of new Set([...MODS.keys(), ...a.mods, ...b.mods])) {
    const [was, is] = [isOn(a, id), isOn(b, id)], pin = b.pins[id] || null;
    if (was !== is) add("mod-" + id, "mods", modName(id) + ": " + (is ? "on" + (pin ? ", stays on version " + pin : "") : "off"));
    else if (is && (a.pins[id] || null) !== pin) add("mod-" + id, "mods", modName(id) + ": " + (pin ? "stays on version " + pin : "kept up to date"));
  }
  if (bothIn(a, b).join() !== bothIn(b, a).join()) add("modOrder", "mods", "Order of the mods changed");
  if (a.serverName !== b.serverName) add("serverName", "rules", "Server name: " + (b.serverName.trim() || "empty"));
  if (a.setup !== b.setup) add("setup", "rules", "Who plays: " + SETUPS[b.setup]);
  for (const rule of Object.keys(RULES)) {
    if (a[rule] !== b[rule]) add(rule, "rules", RULES[rule].label + ": " + choiceName(rule, a[rule]) + " to " + choiceName(rule, b[rule]));
  }
  for (const [field, label] of [["initMoney", "Starting points"], ["players", "Max players"], ["team", "Team size"], ["minPlayers", "Min players"]]) {
    if (a[field] !== b[field]) add(field, "rules", label + ": " + a[field] + " to " + b[field]);
  }
  if (a.humanSide !== b.humanSide && (againstAi(a) || againstAi(b))) add("humanSide", "rules", "People play: " + sideName(b.gameType, b.humanSide));
  if (JSON.stringify(deckValues(a.decks)) !== JSON.stringify(deckValues(b.decks))) {
    const count = (settings) => settings.decks[0].length + settings.decks[1].length, more = count(b) - count(a);
    add("decks", "rules", "AI decks: " + (more > 0 ? more + " added" : more < 0 ? -more + " removed" : "changed"));
  }
  return found;
}

// `theirs` with everything on top that went from `base` to `mine`. Where both changed the same setting, mine wins.
export function merged(base, mine, theirs) {
  const result = clone(theirs), changes = differences(base, mine);
  // New ones in the order they were switched on.
  result.mods.push(...mine.mods.filter((id) => !isOn(result, id) && changes.some(({ key }) => key === "mod-" + id)));
  for (const { key } of changes) {
    if (key.startsWith("mod-")) {
      const id = key.slice(4);
      if (!isOn(mine, id)) result.mods = result.mods.filter((mod) => mod !== id);
      if (mine.pins[id]) result.pins[id] = mine.pins[id];
      else delete result.pins[id];
    } else if (key === "modOrder") {
      const wanted = bothIn(mine, result);
      result.mods = result.mods.map((id) => isOn(mine, id) ? wanted.shift() : id);
    } else if (key !== "combatRule" || result.map === mine.map) {
      result[key] = clone(mine[key]);
      if (key === "map") result.combatRule = mine.combatRule;
    }
  }
  // What the page remembers for as long as the changes are not saved: which packs are only on for the picked map, the map that went with
  // a pack, and the sizes of the other setup. After a save those would come back on a map that is too small for them.
  if (mine.auto) result.auto = mine.auto.filter((id) => !isOn(theirs, id));
  if (mine.lost && result.map !== theirs.map) result.lost = clone(mine.lost);
  if (mine.sizes && result.setup !== theirs.setup) result.sizes = clone(mine.sizes);
  return result;
}

// Whether `found` has everything that was changed from `base` to `sent`: then that save has arrived, whatever became of its answer.
export function hasArrived(base, sent, found) {
  // Against AI WARHOST itself adds a deck on the side of the people.
  const decks = (settings) => JSON.stringify(deckValues(settings.decks)[computerSide(sent)]);
  return differences(merged(base, sent, found), found).every(({ key }) => key === "decks" && decks(sent) === decks(found));
}

// ---------- changing the map or a mod ----------

const sizesOf = (settings) => ({ players: settings.players, team: settings.team, minPlayers: settings.minPlayers });

const ruleOf = (map) => map.rule === "Destruction" ? 1 : 2;

function takeMap(draft, map) {
  draft.map = map.id;
  if (map.rule) draft.combatRule = ruleOf(map);
}

// Each map of the lists has one rule, and no save with the other is taken. Only a file by hand can have them mixed up.
export const hasWrongRule = (settings) => {
  const map = mapOf(settings.map, settings.combatRule);
  return !map.unknown && settings.combatRule !== ruleOf(map);
};
export const mendRule = (draft) => takeMap(draft, mapOf(draft.map, draft.combatRule));

// Picks a map in `draft`. Returns the pack that had to be switched on for it, or null.
// draft.auto has the packs that are only on for a map that was picked and not saved.
export function pickMap(draft, saved, map) {
  // Picked already: the sizes somebody typed stay.
  if (map.id === draft.map && (!map.mod || isOn(draft, map.mod))) return null;
  for (const id of draft.auto || []) {
    if (id !== map.mod) switchMod(draft, saved, id, isOn(saved, id));
  }
  draft.auto = (draft.auto || []).filter((id) => id === map.mod);
  takeMap(draft, map);
  if (map.id === saved.map) {
    Object.assign(draft, sizesOf(saved));
    if (map.mod && isOn(saved, map.mod) && !isOn(draft, map.mod)) switchMod(draft, saved, map.mod, true);
  } else {
    draft.players = map.players;
    draft.team = map.team;
    // A full lobby. With the 2 of a small map, a 10v10 would count down for the first two.
    draft.minPlayers = mostToStart(draft);
  }
  if (!map.mod || isOn(draft, map.mod)) return null;
  switchMod(draft, saved, map.mod, true);
  draft.auto.push(map.mod);
  return MODS.get(map.mod);
}

function switchMod(draft, saved, id, on) {
  draft.mods = draft.mods.filter((mod) => mod !== id);
  if (on) {
    // In its old place when it was on before, because the order is the owner's.
    const place = saved.mods.indexOf(id);
    draft.mods.splice(place < 0 ? draft.mods.length : place, 0, id);
  }
  if (on && saved.pins[id]) draft.pins[id] = saved.pins[id];
  else delete draft.pins[id];
}

// Switches a mod. When its pack has the map, the map changes too, and changes back when the pack comes on again.
// Returns a sentence about that, or "".
export function setMod(draft, saved, id, on) {
  const now = mapOf(draft.map, draft.combatRule);
  switchMod(draft, saved, id, on);
  draft.auto = (draft.auto || []).filter((mod) => mod !== id);
  if (!on && now.mod === id) {
    const base = MAPS.filter((map) => !map.mod);
    const instead = base.find((map) => map.size === now.size && map.rule === now.rule && !map.variant) || base.find((map) => map.size === now.size && !map.variant) || base[0];
    draft.lost = { mod: id, map: draft.map, combatRule: draft.combatRule, ...sizesOf(draft) };
    takeMap(draft, instead);
    draft.players = instead.players;
    draft.team = instead.team;
    draft.minPlayers = Math.min(draft.minPlayers, mostToStart(draft));
    return now.name + " is in this pack, so the map is now " + instead.name + " " + instead.size + " from the base game. You can pick another on the Maps tab.";
  }
  if (on && draft.lost && draft.lost.mod === id) {
    const { mod, ...before } = draft.lost;
    Object.assign(draft, before);
    delete draft.lost;
    return "The map is " + mapOf(draft.map, draft.combatRule).name + " again.";
  }
  return "";
}

// Players against people and players against AI each keep the sizes that were typed for them.
export function setSetup(draft, setup, remembered) {
  if (draft.setup === setup) return;
  draft.sizes = { ...draft.sizes, [draft.setup]: sizesOf(draft) };
  const map = mapOf(draft.map, draft.combatRule), before = draft.sizes[setup] || (remembered && remembered.players <= map.players ? remembered : null);
  draft.setup = setup;
  if (before) Object.assign(draft, sizesOf(before));
  draft.players = Math.max(2, draft.players);
  draft.minPlayers = Math.min(draft.minPlayers, mostToStart(draft));
}

// ---------- checks and offers ----------

// More people than the map has room for: said in the save bar, with a way to put it right.
export function fitOf(draft) {
  const map = mapOf(draft.map, draft.combatRule);
  if (draft.players <= map.players) return null;
  return {
    text: "This map fits " + map.players + (againstAi(draft) ? ", the lobby holds " + draft.players + "." : " players, you allow " + draft.players + "."),
    fix() {
      draft.players = map.players;
      draft.team = Math.min(draft.team, map.team);
      draft.minPlayers = Math.min(draft.minPlayers, mostToStart(draft));
    },
  };
}

const DECK_CODE = /^[A-Za-z0-9+/=_-]{8,2000}$/; // the shape only. Whether the game knows the deck shows at the start
const NOT_A_CODE = "That is not a deck code. A code is one long word without spaces. Copy it from the deck builder in the game.";
const NO_CODE = "Paste a deck code. You can copy one from the deck builder in the game.";

// { place: sentence }, empty when all is well. A place is serverName, decks, or deck-<number of the row>.
export function mistakesIn(draft, saved) {
  const found = {}, known = new Set(saved.decks[0].concat(saved.decks[1]).map((deck) => deck.deckContent));
  if (!draft.serverName.trim()) found.serverName = "Give the server a name so people can find it.";
  if (againstAi(draft) && !draft.decks[computerSide(draft)].length) found.decks = "Add at least one deck for the AI.";
  for (const deck of againstAi(draft) ? draft.decks[computerSide(draft)] : []) {
    const code = deck.deckContent.trim();
    if (!DECK_CODE.test(code) && !known.has(code)) found["deck-" + deck.id] = code ? NOT_A_CODE : NO_CODE;
  }
  return found;
}

const says = (name, place) => new RegExp("(^|[^\\p{L}\\p{N}])" + place.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?![\\p{L}\\p{N}])", "u").test(name);
export const nameSaysMap = (name, map) => says(name, map.name);

// The server name that fits the map, when the old one still says another map or another size, or null.
// A wrong size is always worth an offer. A map's name can be an ordinary word, so that is only offered when this page changed the map.
export function betterName(draft, mapWasChanged) {
  const map = mapOf(draft.map, draft.combatRule), name = draft.serverName;
  if (map.unknown) return null;
  let next = name;
  if (mapWasChanged && !says(name, map.name)) {
    const other = placeNames().find((place) => place.length > 3 && says(name, place));
    if (other) next = next.replace(other, () => map.name);
  }
  next = next.replace(/\b\d{1,2}v\d{1,2}\b/, map.size);
  return next !== name && next.length <= NAME_LIMIT ? next : null;
}
