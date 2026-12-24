// The maps and mods this WARHOST knows (scenarios.json), and what is known of each map's ground and zones (maps/).
import { file } from "./api.js";

export const SIZES = ["1v1", "2v2", "3v3", "4v4", "10v10"];
const RULE_NAMES = { 1: "Destruction", 2: "Conquest" };
export const ruleName = (rule) => RULE_NAMES[rule] || String(rule);

export const MODS = new Map(); // mod id -> { id, name, author, kind, maps, version, builtFor }, the last two as this WARHOST was made with them
export const MAPS = []; // sorted by name
const byMapId = new Map(), strangers = new Map();
let places = []; // every map name, longest first
let sheets = { sheets: {}, maps: {} };

export const packs = () => [...MODS.values()].filter((mod) => mod.kind === "maps");
export const placeNames = () => places;

// "WEST FULDA 1.0" and "Red Dragon map pack" are said shorter on a small card.
export const shortPack = (mod) => mod.name.replace(/ map pack$/, "").replace(/ 1\.0$/, "");
export const packName = (mod) => shortPack(mod) + " pack";
export const fromWords = (map) => map.unknown ? "Not in the lists" : !map.mod ? "Base game" : shortPack(MODS.get(map.mod)) === map.name ? "Its own pack" : packName(MODS.get(map.mod));

// The colour of the small square that says where a map comes from: s1 to s7 in app.css.
export const packClass = (id) => "s" + (packs().findIndex((pack) => pack.id === id) + 1);

function readMod({ name, author, modList, builtFor }, kind, maps) {
  const [id, version] = modList.split("/");
  MODS.set(id, { id, name, author, kind, maps, version: Number(version) || null, builtFor: Number(builtFor) || null });
}

function readMap(entry, mod) {
  let name = entry.name.replaceAll("`", ""), file = null, variant = null;
  const size = SIZES.find((one) => entry.size.startsWith(one)) || entry.size;
  name = name.replace(/\s*\(file name ([^)]+)\)/, (_, found) => { file = found; return ""; });
  name = name.replace(/\s*\((duel|training|assault)\)/, (_, found) => { variant = found; return ""; });
  if (/no side ?spawn/.test(entry.size)) variant = "no side spawn";
  else if (/duel/.test(entry.size)) variant = "duel";
  const tiles = /_?(\d)x(\d)_/.exec(entry.id), rule = RULE_NAMES[entry.rule];
  return {
    id: entry.id, name, file, variant, size, rule, players: entry.players, team: entry.team, mod,
    cols: tiles ? +tiles[1] : 4, rows: tiles ? +tiles[2] : 3,
  };
}

export function readCatalog(data) {
  MODS.clear();
  MAPS.length = 0;
  byMapId.clear();
  strangers.clear();
  for (const group of data.groups) {
    const mod = group.modList ? group.modList.split("/")[0] : null;
    if (mod) readMod(group, "maps", group.scenarios.length);
    for (const entry of group.scenarios) MAPS.push(readMap(entry, mod));
  }
  for (const entry of data.mods) readMod(entry, "mod", 0);
  for (const map of MAPS) {
    map.from = map.mod ? packName(MODS.get(map.mod)) : "Base game";
    map.find = [map.name, map.file, map.id, map.from, map.mod ? MODS.get(map.mod).name : "", map.size, map.rule, map.variant].join(" ").toLowerCase();
    byMapId.set(map.id, map);
  }
  MAPS.sort((a, b) => a.name.localeCompare(b.name) || a.rule.localeCompare(b.rule) || (a.variant || "").localeCompare(b.variant || ""));
  places = [...new Set(MAPS.map((map) => map.name))].sort((a, b) => b.length - a.length);
}

// A map somebody wrote into variables.ini by hand gets a card with its bare id. Its size is anybody's guess, so nothing warns about it.
export function mapOf(id, rule = 2) {
  if (byMapId.has(id)) return byMapId.get(id);
  const key = id + "/" + rule;
  if (!strangers.has(key)) {
    strangers.set(key, { id, name: id || "No map yet", file: null, variant: null, size: "", rule: RULE_NAMES[rule] || "", players: 20, team: 10, mod: null,
      cols: 4, rows: 3, from: "Not in the lists", unknown: true });
  }
  return strangers.get(key);
}

// The mods in a server's own state can have more than the lists: whatever somebody wrote into variables.ini.
export function meetMods(found) {
  for (const { id, name, author } of found) {
    if (!MODS.has(id)) MODS.set(id, { id, name: name || "Workshop mod " + id, author, kind: "mod", maps: 0, unknown: true });
  }
}
// What the server knows of a mod, and what this WARHOST was made with where it has not asked Steam yet.
export function aboutMod(found, id) {
  const listed = MODS.get(id) || {}, known = (found || []).find((mod) => mod.id === id) || {};
  return { ...known, latest: known.latest || listed.version || null, built_for: known.built_for || listed.builtFor || null, unchecked: !known.latest };
}
export const modName = (id) => MODS.has(id) ? MODS.get(id).name : "Workshop mod " + id;

export const mapLine = (map) => [map.size, map.rule, map.variant].filter(Boolean).join(", ");
export const mapsLikeIt = (map) => MAPS.filter((other) => other.name === map.name && other.size === map.size && other.mod === map.mod && other.rule !== map.rule);

// ---------- ground and zones ----------
// maps/index.json has the size of every sheet and the zones and starting sides of every map, in the game's own numbers.
// The ground itself is one file per sheet, asked for when it is about to be seen. Without the folder maps/ every map keeps its sketch.

const ground = new Map(); // sheet -> its lines and areas, or null while they are on their way
const waiting = new Set();

export const onGround = (listener) => waiting.add(listener);
export const readSheets = (index) => { sheets = index && index.sheets && index.maps ? index : { sheets: {}, maps: {} }; };

// { sheet, w, h, zones, spawns, area }, or null for a map that only has a sketch.
export function sheetOf(map) {
  const use = sheets.maps[map.id], size = use && sheets.sheets[use.sheet];
  return size && size.w > 0 && size.h > 0 ? { sheet: use.sheet, w: size.w, h: size.h, zones: use.zones || [], spawns: use.spawns || [], area: use.area || null } : null;
}
export const hasSheets = () => MAPS.some(sheetOf);

// The ground of a sheet, or null. The first question fetches it, and every listener hears when it has come.
export function groundOf(sheet) {
  if (!ground.has(sheet)) {
    ground.set(sheet, null);
    const arrived = (found) => {
      ground.set(sheet, found);
      for (const listener of waiting) listener(sheet);
    };
    file("/maps/" + sheet + ".json").then(arrived, () => {
      arrived({}); // the zones show without it, and a later drawing asks again
      setTimeout(() => ground.delete(sheet), 30000);
    });
  }
  return ground.get(sheet);
}
