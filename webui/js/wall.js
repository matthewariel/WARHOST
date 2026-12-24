// The wall of map sheets, its search and its filters.
import { byId, glyph, h, plural, radios, ruleMark, s, say, setText, sideMark } from "./dom.js";
import { MAPS, MODS, SIZES, fromWords, hasSheets, mapOf, mapsLikeIt, onGround, packClass, packs, sheetOf, shortPack } from "./catalog.js";
import { mapCaption } from "./strip.js";
import { draft, isResting, page, saved, stateOf } from "./servers.js";
import { blankSheet, drawMap, isComplete, zoneCount } from "./sheet.js";

let key = ""; // what the marks on the wall were drawn from, see renderWall
const cards = new Map(); // map id -> { map, button, sheet, box, item, stamp, drawn, mates }
const bays = new Map(); // size -> { section, count, same }
const filter = { q: "", size: "all", rule: "all", src: "all" };

const inkOf = (id) => s("svg", { class: "ink " + (id === "base" ? "s-base" : packClass(id)), viewBox: "0 0 12 12", "aria-hidden": "true", focusable: "false" }, s("path", { d: "M.5 .5h11v11H.5z" }));

// ---------- drawing only what is near the screen ----------
// A sheet is drawn when it comes near the screen and put away again when it is far off, so all of them cost no more than about 60.
// Each frame draws for a few milliseconds, the ones on the screen first, so scrolling never waits for the wall.
const queue = new Set();
let drawing = false;

function drawSome() {
  const began = performance.now(), middle = innerHeight / 2;
  const todo = [...queue].map((card) => [card, Math.abs(card.item.getBoundingClientRect().top - middle)]).sort((a, b) => a[1] - b[1]);
  for (const [card, distance] of todo) {
    if (performance.now() - began > (distance < middle + 200 ? 8 : 3)) break;
    queue.delete(card);
    card.box.replaceChildren(drawMap(card.map, "wall"));
    card.drawn = true;
  }
  drawing = queue.size > 0;
  if (drawing) requestAnimationFrame(drawSome);
}

function startDrawing() {
  if (!queue.size || drawing) return;
  drawing = true;
  requestAnimationFrame(drawSome);
}

const nearScreen = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    const card = cards.get(target.dataset.sheet);
    if (isIntersecting) {
      if (!isComplete(card.map)) continue; // its ground is on the way, see onGround below
      if (!card.drawn) queue.add(card);
    } else {
      queue.delete(card);
      if (card.drawn) card.box.replaceChildren(blankSheet());
      card.drawn = false;
    }
  }
  startDrawing();
}, { rootMargin: "900px 0px" });

onGround((sheet) => {
  for (const card of new Set([...cards.values()].map((one) => one.mates[0]))) {
    const at = sheetOf(card.map), place = at && at.sheet === sheet && card.item.getBoundingClientRect();
    if (place && place.height && place.bottom > -900 && place.top < innerHeight + 900) queue.add(card);
  }
  startDrawing();
});

// ---------- the sheets ----------

// Without zones the two rules of one map are the same drawing, so they share one sheet with two choices. Sheets with zones stay
// apart, because the zones differ.
const sameDrawing = (a, b) => !zoneCount(a) && !zoneCount(b) && JSON.stringify(sheetOf(a)) === JSON.stringify(sheetOf(b));
const mateOf = (map) => mapsLikeIt(map).find((other) => other.variant === map.variant && sameDrawing(map, other)) || null;

function addCard(list, map, pick) {
  const mate = mateOf(map), all = mate ? [map, mate].sort((a, b) => a.rule.localeCompare(b.rule)) : [map], real = Boolean(sheetOf(map));
  const comma = () => h("span", { class: "sr" }, ", "), choice = (one) => [ruleMark(one.rule), one.rule], stamp = h("span", { class: "stamp" }), box = h("span", { class: "m-map" }, blankSheet());
  const inside = [
    h("span", { class: "m-top" }, h("b", {}, map.size), comma(), real && !mate ? h("span", { class: "m-rule" }, map.rule, ruleMark(map.rule)) : null, comma()),
    box,
    h("span", { class: "m-text" },
      h("span", { class: "m-name" }, map.name, map.variant ? h("em", {}, ", " + map.variant) : null), comma(),
      h("span", { class: "m-foot" },
        h("span", { class: "series" }, inkOf(map.mod || "base"), map.mod && fromWords(map) !== "Its own pack" ? shortPack(MODS.get(map.mod)) : fromWords(map)),
        hasSheets() ? h("span", { class: "how" }, zoneCount(map) || (real ? "No zone data" : "Sketch")) : null),
      stamp),
  ];
  let sheet, buttons;
  if (mate) {
    buttons = all.map((one) => h("button", { type: "button", tabIndex: -1, "aria-pressed": "false", "aria-label": one.name + (one.variant ? ", " + one.variant : "") + ", " + one.size + ", " + one.rule, on: { click() { pick(one); } } }, choice(one)));
    sheet = h("div", { class: "sheet on-sheet pair" }, inside, h("div", { class: "two" }, buttons));
  } else {
    sheet = h("button", { class: "sheet on-sheet", type: "button", tabIndex: -1, "aria-pressed": "false", on: { click() { pick(map); } } }, inside, real ? null : h("span", { class: "two" }, h("span", {}, choice(map))));
    buttons = [sheet];
  }
  const item = h("li", {}, sheet);
  const mates = all.map((one, i) => ({ map: one, button: buttons[i], sheet, box, item, stamp, drawn: false }));
  for (const card of mates) {
    card.mates = mates;
    card.button.dataset.id = card.map.id;
    cards.set(card.map.id, card);
  }
  sheet.dataset.sheet = all[0].id;
  nearScreen.observe(sheet);
  list.append(item);
}

// The headings and filters come at once and the sheets size by size, beginning with `first`, so that a phone is never busy for long.
export function buildWall(pick, first) {
  for (const size of SIZES) {
    const list = h("ul", { class: "wall", "aria-label": size + " maps" }), count = h("span"), same = h("span", { class: "same", hidden: true }, "Same size as now");
    const section = h("section", { class: "bay", id: "bay-" + size }, h("h3", {}, size, count, same), list);
    byId("wall").append(section);
    bays.set(size, { section, list, count, same });
  }
  const starts = [["nato", "NATO starts"], ["pact", "PACT starts"]].map(([side, text]) => h("span", {}, h("span", { class: "chip on-sheet" }, sideMark(side)), text));
  const anySketch = MAPS.some((map) => !sheetOf(map));
  byId("wall-key").replaceChildren(...(hasSheets() ? [...starts, anySketch ? h("span", { class: "of-sketches" }, "Sketches come last: drawn from the name, no zones") : ""] : ["Sketches drawn from each map's name. No zones yet."]));
  byId("wall").addEventListener("keydown", moveByKey);
  byId("wall").addEventListener("focusin", (e) => {
    const button = e.target.closest("[data-id]");
    if (button) rove(button);
  });
  buildFilters();
  const sizes = [...SIZES].sort((a, b) => (b === first) - (a === first)), next = () => {
    const size = sizes.shift(), here = MAPS.filter((map) => map.size === size); // real ground first, it says the most; inside each part by name
    for (const map of [...here.filter(sheetOf), ...here.filter((one) => !sheetOf(one))]) if (!cards.has(map.id)) addCard(bays.get(size).list, map, pick);
    applyFilter();
    key = "";
    renderWall();
    if (sizes.length) setTimeout(next, 30);
    else byId("wall").dataset.complete = "true";
  };
  next();
}

// ---------- keyboard ----------
// Tab stops at one sheet only, and the arrow keys walk on from there.

const shown = () => [...byId("wall").querySelectorAll("li:not([hidden]) [data-id]:not([hidden])")];
let roving = null;
function rove(button) {
  if (roving) roving.tabIndex = -1;
  roving = button;
  button.tabIndex = 0;
}

// The sheet straight below or above, across the headings of the sizes too.
function inNextRow(all, from, down, columns) {
  const row = (button) => button.closest("li").getBoundingClientRect().top, middle = (button) => { const box = button.getBoundingClientRect(); return box.left + box.width / 2; };
  let best = null, least = Infinity;
  for (let i = from + (down ? 1 : -1); i >= 0 && i < all.length && Math.abs(i - from) <= columns * 4; i += down ? 1 : -1) {
    const away = Math.abs(row(all[i]) - row(all[from]));
    if (away < 4) continue;
    const distance = away * 4 + Math.abs(middle(all[i]) - middle(all[from]));
    if (distance < least) [least, best] = [distance, i];
  }
  return best;
}

function moveByKey(e) {
  const button = e.target.closest("[data-id]");
  if (!button) return;
  const all = shown(), at = all.indexOf(button), columns = getComputedStyle(button.closest(".wall")).gridTemplateColumns.split(" ").length;
  const next = { ArrowRight: () => at + 1, ArrowLeft: () => at - 1, Home: () => 0, End: () => all.length - 1, ArrowDown: () => inNextRow(all, at, true, columns), ArrowUp: () => inNextRow(all, at, false, columns) }[e.key];
  if (!next) return;
  e.preventDefault();
  const to = all[next()];
  if (!to) return;
  rove(to);
  to.focus();
}

// ---------- filters ----------

const isFiltered = () => Boolean(filter.q || filter.size !== "all" || filter.rule !== "all" || filter.src !== "all");

function fits(map, words) {
  return (filter.size === "all" || map.size === filter.size) && (filter.rule === "all" || map.rule === filter.rule)
    && (filter.src === "all" || (map.mod || "base") === filter.src) && words.every((word) => map.find.includes(word));
}

function applyFilter() {
  const words = filter.q.toLowerCase().split(/\s+/).filter(Boolean), perSize = {}, on = isFiltered();
  const found = new Set(MAPS.filter((map) => fits(map, words))), count = found.size;
  for (const map of found) perSize[map.size] = (perSize[map.size] || 0) + 1;
  for (const card of cards.values()) {
    card.fits = found.has(card.map);
    if (card.mates.length > 1) card.button.hidden = !card.fits;
  }
  for (const card of cards.values()) card.item.hidden = !card.mates.some((mate) => mate.fits);
  for (const [size, bay] of bays) {
    bay.section.hidden = !perSize[size];
    setText(bay.count, plural(perSize[size] || 0, "map", "maps") + ", up to " + parseInt(size, 10) * 2 + " players");
  }
  setText(byId("found-n"), String(count));
  setText(byId("found-w"), (count === 1 ? "map" : "maps") + (on ? " of " + MAPS.length : ""));
  byId("clear").hidden = !on;
  byId("found").classList.toggle("on", on);
  byId("none").hidden = count > 0;
  byId("found").hidden = !count;
  if (!count) {
    setText(byId("none-text"), "No map matches" + (filter.q ? " \"" + filter.q + "\"" : "") + (filter.size !== "all" ? " in " + filter.size : "") + (filter.rule !== "all" ? " with " + filter.rule : "")
      + (filter.src !== "all" ? " from " + (filter.src === "base" ? "the base game" : MODS.get(filter.src).name) : "") + ".");
  }
  if (!roving || roving.closest("[hidden]")) {
    const first = shown()[0];
    if (first) rove(first);
  }
  for (const input of byId("filters").querySelectorAll("input[type=radio]")) input.checked = filter[input.name.slice(2)] === input.value;
  byId("f-src").value = filter.src;
  if (byId("q").value !== filter.q) byId("q").value = filter.q;
}

export function showPack(id) {
  Object.assign(filter, { q: "", size: "all", rule: "all", src: id });
  applyFilter();
}

function buildFilters() {
  let typing = 0;
  const sayCount = () => say(byId("none").hidden ? byId("found-n").textContent + " " + byId("found-w").textContent + "." : byId("none-text").textContent);
  const set = (field) => (value) => {
    filter[field] = value;
    applyFilter();
    sayCount();
  };
  const lanes = (n) => s("svg", { class: "mk", viewBox: "0 0 16 16", "aria-hidden": "true" },
    s("path", { d: Array.from({ length: n }, (_, i) => "M1 " + ((16 * (i + 0.5)) / n).toFixed(1) + "H15").join(""), "stroke-width": n > 4 ? 0.9 : 1.8 }));
  byId("f-size").append(...radios("f-size", [["all", "All"], ...SIZES.map((size) => [size, size, lanes(parseInt(size, 10))])], set("size")));
  byId("f-rule").append(...radios("f-rule", [["all", "Both", null, " rules"], ["Conquest", "Conquest", glyph("g-conq", "mk")], ["Destruction", "Destruction", glyph("g-dest", "mk")]], set("rule")));

  const count = (id) => MAPS.filter((map) => (map.mod || "base") === id).length;
  const sources = [["all", "All packs", MAPS.length], ["base", "Base game", count("base")], ...packs().map((pack) => [pack.id, pack.name, count(pack.id)])];
  for (const [id, name, n] of sources) {
    const text = MODS.has(id) ? shortPack(MODS.get(id)) : id === "all" ? "All" : name;
    byId("f-packs").append(h("label", {}, h("input", { type: "radio", name: "f-src", value: id, on: { change() { set("src")(id); } } }), id === "all" ? null : inkOf(id), h("span", {}, text), h("span", { class: "n" }, String(n))));
    byId("f-src").append(h("option", { value: id }, name + " (" + n + ")"));
  }
  byId("f-src").addEventListener("change", (e) => set("src")(e.target.value));
  byId("q").addEventListener("input", (e) => {
    filter.q = e.target.value.trim();
    applyFilter();
    clearTimeout(typing);
    typing = setTimeout(sayCount, 500);
  });
  byId("filters").addEventListener("submit", (e) => { // Enter in the search goes to the first sheet found
    e.preventDefault();
    if (document.activeElement !== byId("q")) return;
    const first = shown()[0];
    if (first) rove(first);
    (first || byId("none-clear")).focus();
  });
  const clear = () => {
    showPack("all");
    byId("q").focus();
    say("All " + MAPS.length + " maps");
  };
  byId("clear").addEventListener("click", clear);
  byId("none-clear").addEventListener("click", clear);
}

// ---------- which sheets are marked ----------

let firstSize = "";

// The size this server has now comes first, because people mostly swap like for like.
function putFirst(size) {
  if (firstSize === size || !bays.has(size)) return;
  firstSize = size;
  for (const one of [size, ...SIZES.filter((other) => other !== size)]) byId("wall").append(bays.get(one).section);
  for (const [one, bay] of bays) bay.same.hidden = one !== size;
  const first = shown()[0];
  if (first && !byId("wall").contains(document.activeElement)) rove(first);
}

export function renderWall() {
  if (!cards.size || !page.current) return;
  const server = page.current, old = saved(server), wanted = draft(server).map, running = server.full && !isResting(server) && server.full.running;
  const now = running ? running.map : old.map, picked = wanted !== old.map ? wanted : null, caption = stateOf(server) === "stopping" ? "Was playing" : mapCaption(server).replace("Map now", "Now");
  const state = [server.port, now, old.map, wanted, caption].join();
  if (state === key) return;
  key = state;
  putFirst(mapOf(now, old.combatRule).size);
  const wordFor = (id) => id === picked ? "Picked, not saved" : id === now ? caption : !picked && id === old.map ? "Saved, for the next start" : "";
  for (const [id, card] of cards) {
    card.button.setAttribute("aria-pressed", String(id === wanted));
    if (card !== card.mates[0]) continue;
    const isPicked = card.mates.some((mate) => mate.map.id === picked);
    const words = isPicked ? wordFor(picked) : card.mates.map((mate) => wordFor(mate.map.id)).find(Boolean) || "";
    card.sheet.classList.toggle("picked", isPicked);
    card.sheet.classList.toggle("live", Boolean(words) && !isPicked);
    setText(card.stamp, words);
  }
}

// Picking a map can make the page above grow: hold the tapped sheet still, and clear of the save bar.
export function heldStill(map, change) {
  const card = cards.get(map.id), before = card && card.item.getBoundingClientRect().top;
  change();
  if (!card) return;
  const box = card.item.getBoundingClientRect(), dock = byId("dock"), room = innerHeight - (dock.hidden ? 0 : dock.offsetHeight) - 12;
  let by = box.top - before;
  by += Math.max(0, box.bottom - by - room);
  if (Math.abs(by) > 1) scrollBy({ top: by, behavior: "instant" });
}
