// The row of servers along the top. Each tile opens its server, and its own button starts or stops it.
import { byId, glyph, h, setText } from "./dom.js";
import { MODS, fromWords, groundOf, mapOf, sheetOf, shortPack } from "./catalog.js";
import { blankSheet, drawMap } from "./sheet.js";
import { facing, isDirty, page, playersIn, servers, stateOf } from "./servers.js";
import { againstAi } from "./settings.js";
import { mainAct, stillIn, wordsOf } from "./words.js";

const tiles = new Map(); // port -> the parts of a tile that change
let onOpen = () => {}, onPress = () => {};

export function buildTiles(open, press) {
  onOpen = open;
  onPress = press;
  // The tiles are stuck out of sight above the strip, and no browser brings back what is stuck. Only somebody with a keyboard gets there.
  // Under a mouse on a tile that is half gone the page must not jump, or the click is lost.
  byId("tiles").addEventListener("focusin", (e) => { if (e.target.matches(":focus-visible") && e.target.getBoundingClientRect().top < 0) scrollTo({ top: 0, behavior: "instant" }); });
}

export const addressOf = (server) => location.protocol + "//" + location.hostname + ":" + server.port + "/";

function newTile(server) {
  const { port } = server, find = () => servers.find((one) => one.port === port);
  const name = h("b"), flag = h("span", { class: "t-flag", hidden: true }, h("i", { class: "flag" }), "Not saved");
  const map = h("span", { class: "t-map on-sheet" }), lines = h("span", { class: "t-lines" });
  const state = h("span", { class: "t-state", id: "ts-" + port }), short = h("span", { class: "t-short", "aria-hidden": "true" });
  const open = h("button", { class: "t-open", type: "button", id: "srv-" + port, "aria-describedby": "ts-" + port, on: { click() { onOpen(find()); } } },
    h("span", { class: "t-name" }, name, flag), h("span", { class: "t-set" }, map, lines));
  const go = h("button", { class: "go", type: "button", id: "go-" + port, on: { click() { onPress(find(), go); } } });
  const link = h("a", { class: "go", href: addressOf(server) }, "Open");
  const item = h("li", { class: "tile" }, open, h("div", { class: "t-foot" }, h("div", { class: "t-line2" }, state, short), go, link));
  return { name, flag, map, lines, state, short, open, go, link, item, key: "" };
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

function render(tile, server) {
  const settings = facing(server), known = Boolean(settings.map), map = mapOf(settings.map, settings.combatRule), words = wordsOf(server), act = mainAct(server);
  const unsaved = Boolean(server.base) && isDirty(server), here = server === page.current, draining = server.now.stops_when_empty && words.look === "live";
  const sheet = known && sheetOf(map), name = settings.serverName || server.container || "Server on port " + (server.gamePort || server.port);
  const key = JSON.stringify([name, map.id, settings.players, settings.setup, words, act, unsaved, here, draining && playersIn(server), sheet && Boolean(groundOf(sheet.sheet))]);
  if (key === tile.key) return;
  tile.key = key;
  tile.item.className = "tile " + words.look + (here ? " current" : "");
  tile.open.setAttribute("aria-current", here ? "true" : "false");
  setText(tile.name, name);
  tile.flag.hidden = !unsaved;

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
  ] : [h("span", {}, "Page port " + server.port)]));
  setText(tile.short, draining || !known ? "" : map.name + (map.size ? ", " + map.size : "") + (ai ? " vs AI" : "") + (pack && pack !== map.name ? ", " + pack : ""));

  const inside = playersIn(server), certain = words.seats && inside !== null;
  // On a phone the row has no room for both, and the seats say less.
  const seats = words.seats && words.sub ? words.look === "bad" ? h("span", { class: "only-l" }, words.seats + ", ") : words.seats + ", " : "";
  const small = draining ? stillIn(server).replace(/ (person|people) /, " ").toLowerCase() : words.seats ? words.sub ? [seats, words.sub.toLowerCase()] : [words.seats, certain ? h("span", { class: "only-l" }, " players") : ""] : words.sub;
  tile.state.replaceChildren(glyph(words.glyph), h("span", {},
    draining ? "Stops when empty, " : words.word,
    small && !draining ? h("span", { class: "sr" }, ", ") : null,
    small ? h("small", { class: draining ? "on" : null }, small) : null));

  tile.go.hidden = !act;
  if (act) {
    fillButton(tile.go, act);
    tile.go.setAttribute("aria-label", act.word + " " + name);
  }
  tile.link.hidden = !["older", "locked"].includes(stateOf(server));
  tile.link.setAttribute("aria-label", "Open the page of " + name);
}

// Every state is counted, so "All 5 stopped" is only said when it is true.
function countWords() {
  const states = servers.map((server) => wordsOf(server)), count = (test) => states.filter(test).length, all = servers.length;
  if (page.lost) return "No contact";
  const problems = count((words) => words.look === "bad"), up = count((words) => words.look === "live");
  const parts = [
    [problems, problems === 1 ? "problem" : "problems"], [up, "running"],
    [count((words) => words.glyph === "g-starting" && words.look === "busy"), "starting"], [count((words) => words.glyph === "g-stopping"), "stopping"],
    [count((words) => words.glyph === "g-away"), "switched off"], [count((words) => ["g-older", "g-locked", "g-silent"].includes(words.glyph)), "out of reach"],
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
  const list = byId("tiles"), several = servers.length > 1;
  for (const [port, tile] of tiles) {
    if (servers.some((server) => server.port === port)) continue;
    tile.item.remove();
    tiles.delete(port);
  }
  if (several) {
    servers.forEach((server, place) => {
      if (!tiles.has(server.port)) tiles.set(server.port, newTile(server));
      const tile = tiles.get(server.port);
      if (list.children[place] !== tile.item) list.insertBefore(tile.item, list.children[place] || null);
      render(tile, server);
    });
  }
  byId("servers").hidden = byId("all-five").hidden = !several;
  document.body.classList.toggle("single", !several);
  list.dataset.count = servers.length;
  renderCount(several ? countWords() : "");
  setText(byId("all-word"), servers.length === 2 ? "Both" : "All " + servers.length);
}
