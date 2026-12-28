// The row of servers along the top. Each tile opens its server, and its own button starts or stops it.
import { byId, glyph, h, inText, phone, setText } from "./dom.js";
import { MODS, fromWords, groundOf, mapOf, sheetOf, shortPack } from "./catalog.js";
import { blankSheet, drawMap } from "./sheet.js";
import { aboutOf, facing, isDirty, isEmpty, nameOf, page, playersIn, serverAt, servers, setUp } from "./servers.js";
import { againstAi } from "./settings.js";
import { mainAct, stillIn, wordsOf } from "./words.js";

const tiles = new Map(); // game port, or "free" for the row all empty slots share on a phone -> the parts of a tile that change
let onOpen = () => {}, onPress = () => {}, onRename = () => {};

export function buildTiles(open, press, rename) {
  onOpen = open;
  onPress = press;
  onRename = rename;
  // The tiles are stuck out of sight above the strip, and no browser brings back what is stuck. Only somebody with a keyboard gets there.
  // Under a mouse on a tile that is half gone the page must not jump, or the click is lost.
  byId("tiles").addEventListener("focusin", (e) => { if (e.target.matches(":focus-visible") && e.target.getBoundingClientRect().top < 0) scrollTo({ top: 0, behavior: "instant" }); });
}

const emptySlots = () => servers.filter(isEmpty);
// The slot behind the shared row: the open one, or else the first that can be set up.
function slotForAll() {
  const slots = emptySlots();
  return slots.find((slot) => slot === page.current) || slots.find((slot) => !slot.now.problem) || slots[0];
}
// The button that opens a server.
export const tileOf = (server) => byId("srv-" + (tiles.has(server.port) ? server.port : "free"));

// A double click on the name changes it. The whole tile is one button, so the place of the click has to tell. Not on a phone, where the
// row is small and a thumb often taps twice.
function isOnName(e, names) {
  const box = names.getBoundingClientRect();
  return !phone.matches && e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom;
}

function newTile(port) {
  const find = () => port === "free" ? slotForAll() : serverAt(port);
  const name = h("bdi"), publicName = h("bdi"), under = h("small", { hidden: true }, publicName), flag = h("span", { class: "t-flag", hidden: true }, h("i", { class: "flag" }), "Not saved");
  const names = h("span", { class: "t-names" }, h("b", {}, name), under);
  const auto = h("span", { class: "t-auto", hidden: true }, "Auto", h("span", { class: "sr" }, " start"));
  const map = h("span", { class: "t-map on-sheet" }), lines = h("span", { class: "t-lines" });
  const state = h("span", { class: "t-state", id: "ts-" + port }), short = h("span", { class: "t-short", "aria-hidden": "true" });
  const open = h("button", { class: "t-open", type: "button", id: "srv-" + port, "aria-describedby": "ts-" + port, on: { click() { onOpen(find()); }, dblclick(e) { if (isOnName(e, names) && !isEmpty(find())) onRename(find()); } } },
    h("span", { class: "t-name" }, names, flag), h("span", { class: "t-set" }, map, lines, auto));
  const go = h("button", { class: "go", type: "button", id: "go-" + port, on: { click() { onPress(find(), go); } } });
  const item = h("li", { class: "tile" }, open, h("div", { class: "t-foot" }, h("div", { class: "t-line2" }, state, short), go));
  return { name, under, publicName, flag, auto, map, lines, state, short, open, go, item, key: "" };
}

// Fills a Start or Stop button, here and in the strip.
export function fillButton(button, act) {
  const key = act.word + act.glyph + Boolean(act.off) + Boolean(act.soon);
  if (button.dataset.key === key) return;
  button.dataset.key = key;
  button.disabled = Boolean(act.off);
  button.classList.toggle("long", act.word.length > 8);
  if (act.soon) button.setAttribute("aria-disabled", "true");
  else button.removeAttribute("aria-disabled");
  button.replaceChildren(...(act.off ? [] : [glyph(act.glyph)]), h("span", {}, act.word));
}

// "10401 to 10404", or each one where one between them has a server.
function portWords(ports) {
  const inRow = ports.every((port, i) => !i || port === ports[i - 1] + 1);
  return ports.length < 3 ? ports.join(" and ") : inRow ? ports[0] + " to " + ports.at(-1) : ports.slice(0, -1).join(", ") + " and " + ports.at(-1);
}

// On a phone five rows are most of the screen, and those without a server would say four times the same.
function renderFree(tile) {
  const slot = slotForAll(), free = emptySlots().filter((one) => !one.now.problem), all = free.length ? free : emptySlots(), words = wordsOf(slot), act = mainAct(slot);
  const name = all.length + (free.length ? " free" : " empty") + (all.length === 1 ? " slot" : " slots"), ports = "Game port" + (all.length === 1 ? " " : "s ") + portWords(all.map((one) => one.port)), here = slot === page.current;
  const key = JSON.stringify([name, ports, words, act, here, slot.port]);
  if (key === tile.key) return;
  tile.key = key;
  tile.item.className = "tile empty away" + (here ? " current" : "");
  tile.open.setAttribute("aria-current", here ? "true" : "false");
  setText(tile.name, name);
  if (!tile.map.firstChild) tile.map.append(blankSheet("mini"));
  tile.state.replaceChildren(...(words.word === "Free" ? [h("span", {}, ports)] : [glyph(words.glyph), h("span", {}, words.word)]));
  renderButton(tile.go, act, "game port " + slot.port);
}

function renderButton(button, act, name) {
  button.hidden = !act;
  if (!act) return;
  fillButton(button, act);
  button.setAttribute("aria-label", act.word + " " + name);
}

function render(tile, server) {
  const settings = facing(server), known = Boolean(settings.map), map = mapOf(settings.map, settings.combatRule), words = wordsOf(server), act = mainAct(server), empty = isEmpty(server);
  const unsaved = Boolean(server.base) && isDirty(server), here = server === page.current, draining = server.now.stops_when_empty && words.look === "live";
  const sheet = known && sheetOf(map), { nickname, auto_start: auto } = aboutOf(server), name = empty ? "Empty" : nameOf(server, settings), under = nickname && !empty ? settings.serverName : "";
  const key = JSON.stringify([name, under, auto, map.id, settings.players, settings.setup, words, act, unsaved, here, draining && playersIn(server), sheet && Boolean(groundOf(sheet.sheet))]);
  if (key === tile.key) return;
  tile.key = key;
  tile.item.className = "tile " + words.look + (empty ? " empty" : "") + (here ? " current" : "");
  tile.open.setAttribute("aria-current", here ? "true" : "false");
  setText(tile.name, name);
  setText(tile.publicName, under);
  tile.under.hidden = !under;
  tile.flag.hidden = !unsaved;
  tile.auto.hidden = !auto || empty;

  const drawn = known + map.id + "/" + Boolean(sheet && groundOf(sheet.sheet));
  if (tile.map.dataset.drawn !== drawn) {
    tile.map.dataset.drawn = drawn;
    tile.map.replaceChildren(known ? drawMap(map, "mini") : blankSheet("mini"));
  }
  const ai = againstAi(settings), pack = map.mod ? shortPack(MODS.get(map.mod)) : null;
  tile.lines.replaceChildren(...(known ? [
    h("strong", {}, map.name),
    h("span", {}, ai ? map.size + " vs AI" : [map.size, settings.players + " players"].filter(Boolean).join(", ")),
    pack === map.name ? "" : h("span", { class: "series" }, map.mod ? map.from : fromWords(map)), // a pack named like its map says nothing new
  ] : [h("span", {}, "Game port " + server.port)]));
  setText(tile.short, draining || !known ? "" : map.name + (map.size ? ", " + map.size : "") + (ai ? " vs AI" : "") + (pack && pack !== map.name ? ", " + pack : ""));

  const inside = playersIn(server), certain = words.seats && inside !== null;
  // On a phone the row has no room for both, and the seats say less.
  const seats = words.seats && words.sub ? words.look === "bad" ? h("span", { class: "only-l" }, words.seats + ", ") : words.seats + ", " : "";
  const small = draining ? stillIn(server).replace(/ (person|people) /, " ").toLowerCase() : words.seats ? words.sub ? [seats, words.sub.toLowerCase()] : [words.seats, certain ? h("span", { class: "only-l" }, " players") : ""] : words.sub;
  tile.state.replaceChildren(glyph(words.glyph), h("span", {},
    draining ? "Stops when empty, " : words.word,
    small && !draining ? h("span", { class: "sr" }, ", ") : null,
    small ? h("small", { class: draining ? "on" : null }, small) : null));

  renderButton(tile.go, act, empty ? "game port " + server.port : inText(name));
}

// Every state is counted, so "All 5 stopped" is only said when it is true. Empty slots are no servers, and a single server needs no count.
function countWords() {
  const states = setUp().map((server) => wordsOf(server)), count = (test) => states.filter(test).length, all = states.length;
  if (all < 2) return "";
  if (page.lost) return "No contact";
  const problems = count((words) => words.look === "bad"), up = count((words) => words.look === "live");
  const parts = [
    [problems, problems === 1 ? "problem" : "problems"], [up, "running"],
    [count((words) => words.glyph === "g-starting" && words.look === "busy"), "starting"], [count((words) => words.glyph === "g-stopping"), "stopping"],
    [count((words) => words.glyph === "g-silent"), "out of reach"],
  ].filter(([n]) => n);
  if (count((words) => words.glyph === "g-asking")) return "";
  if (!parts.length) return all === 2 ? "Both stopped" : "All " + all + " stopped";
  return parts.length === 1 && up ? up + " of " + all + " running" : parts.map((part) => part.join(" ")).join(", ");
}

// The tiles say the rest, so a phone gets the first part only.
function renderCount(words) {
  const box = byId("wh-count"), [first, ...rest] = words.split(", ");
  if (box.dataset.words === words) return;
  box.dataset.words = words;
  box.replaceChildren(first, ...(rest.length ? [h("span", { class: "only-l" }, ", " + rest.join(", "))] : []));
}

export function renderTiles() {
  const list = byId("tiles"), shared = phone.matches && servers.some(isEmpty), shown = shared ? [...setUp().map((server) => server.port), "free"] : servers.map((server) => server.port);
  for (const [port, tile] of tiles) {
    if (shown.includes(port)) continue;
    tile.item.remove();
    tiles.delete(port);
  }
  shown.forEach((port, place) => {
    if (!tiles.has(port)) tiles.set(port, newTile(port));
    const tile = tiles.get(port);
    if (list.children[place] !== tile.item) list.insertBefore(tile.item, list.children[place] || null);
    if (port === "free") renderFree(tile);
    else render(tile, serverAt(port));
  });
  list.dataset.count = shown.length;
  byId("all-five").hidden = servers.length < 2;
  renderCount(countWords());
  const all = setUp().length;
  setText(byId("all-word"), all === 2 ? "Both" : all > 2 ? "All " + all : "List");
}
