// The Mods tab: what is on, which version runs, and whether a mod is kept up to date or stays on one version.
import { byId, h, say, setText } from "./dom.js";
import { MODS, mapOf } from "./catalog.js";
import { differences, isOn, setMod } from "./settings.js";
import { draft, page, saved } from "./servers.js";
import { timeOf } from "./words.js";

const rows = new Map(); // mod id -> the parts of its row that change
let render = () => {}, showMaps = () => {};

export function buildMods(rerender, onShowMaps) {
  render = rerender;
  showMaps = onShowMaps;
}

const known = (id) => (page.current.full ? page.current.full.mods : []).find((mod) => mod.id === id) || {};
const nextStart = (id) => known(id).running || known(id).latest || null; // the version a pin would hold

export function switchMod(id, on) {
  const server = page.current;
  if (!server.base) return;
  const text = setMod(server.draft, server.base, id, on);
  server.modSaid = text ? { id, text } : null;
  say(MODS.get(id).name + " is " + (on ? "on" : "off") + ". " + text + " Not saved yet.");
  render();
}

function pinMod(id, pinned) {
  const server = page.current;
  if (!server.base) return;
  if (pinned) server.draft.pins[id] = server.base.pins[id] || nextStart(id);
  else delete server.draft.pins[id];
  say(MODS.get(id).name + (pinned ? " stays on version " + server.draft.pins[id] : " is kept up to date") + ". Not saved yet.");
  render();
}

function newRow(mod) {
  const { id } = mod, on = h("input", { type: "checkbox", role: "switch", id: "mod-" + id, "aria-labelledby": "mn-" + id, on: { change(e) { switchMod(id, e.target.checked); } } }), word = h("span", { "aria-hidden": "true" });
  const running = h("dd"), latest = h("dd"), built = h("dd"), was = h("p", { class: "was" }), said = h("p", { class: "say" }), note = h("p", { class: "calm mod-note" });
  const follow = h("input", { type: "radio", name: "pol-" + id, on: { change() { pinMod(id, false); } } }), pin = h("input", { type: "radio", name: "pol-" + id, on: { change() { pinMod(id, true); } } }), pinText = h("span");
  const policy = h("div", { class: "mod-pol", role: "radiogroup", "aria-label": "Updates for " + mod.name },
    h("label", { class: "radio" }, follow, h("span", {}, "Keep up to date")), h("label", { class: "radio" }, pin, pinText));
  const row = h("div", { class: "mod" },
    h("div", { class: "mod-id" }, h("label", { class: "switch" }, on, h("span", { class: "sl", "aria-hidden": "true" }), word),
      h("div", {}, h("h4", { id: "mn-" + id }, mod.name), h("div", { class: "by" },
        mod.author ? h("span", {}, "By " + mod.author) : mod.unknown ? h("span", {}, "Added by hand, Workshop id " + id) : null,
        mod.maps ? h("button", { class: "link", type: "button", on: { click() { showMaps(id); } } }, "See its " + mod.maps + " maps") : null))),
    h("div", {}, h("dl", { class: "ver" }, h("div", {}, h("dt", {}, "Running"), running), h("div", {}, h("dt", {}, "Latest"), latest), h("div", {}, h("dt", {}, "Built for"), built)), policy),
    note, said, was);
  byId(mod.kind === "maps" ? "mods-maps" : "mods-play").append(row);
  return { row, on, word, running, latest, built, was, said, note, follow, pin, pinText, policy };
}

function fill(cell, text, more, cls) {
  if (cell.dataset.text === text + more) return;
  cell.dataset.text = text + more;
  cell.replaceChildren(text, more ? h("small", { class: cls }, more) : "");
}

export function renderMods() {
  const server = page.current, now = draft(server), old = saved(server), changed = new Set(server.base ? differences(old, now).map(({ key }) => key) : []);
  const game = server.full && server.full.versions.game;
  for (const mod of MODS.values()) {
    // One that somebody added by hand belongs to that server alone.
    const here = !mod.unknown || known(mod.id).id || isOn(now, mod.id);
    if (!rows.has(mod.id)) {
      if (!here) continue;
      rows.set(mod.id, newRow(mod));
    }
    const row = rows.get(mod.id), { running, latest, built_for: built, pending, note } = known(mod.id), on = isOn(now, mod.id), pinned = now.pins[mod.id] || null;
    row.row.hidden = !here;
    row.row.classList.toggle("off", !on && !running);
    row.on.checked = on;
    setText(row.word, on ? "On" : "Off");
    fill(row.running, running ? "Version " + running : on ? "At the next start" : "Not running", running && pending && on && !pinned ? "Update waiting" : "");
    fill(row.latest, latest ? "Version " + latest : "Not known yet", "");
    fill(row.built, built ? "v" + built : "Not known yet", built && game && built < game ? "Older than your game" : "", "old");
    const offer = pinned || old.pins[mod.id] || nextStart(mod.id);
    row.policy.hidden = !on;
    row.follow.checked = !pinned;
    row.pin.checked = Boolean(pinned);
    row.pin.disabled = !offer;
    setText(row.pinText, offer ? "Pin version " + offer : "Pin a version, once one is known");
    setText(row.note, note || "");
    const was = isOn(old, mod.id) !== on ? (isOn(old, mod.id) ? "on" : "off") : old.pins[mod.id] ? "pinned to version " + old.pins[mod.id] : "kept up to date";
    setText(row.was, changed.has("mod-" + mod.id) ? "Not saved. Was " + was + "." : "");
    setText(row.said, server.modSaid && server.modSaid.id === mod.id ? server.modSaid.text
      : on && (now.auto || []).includes(mod.id) ? "Switched on because " + mapOf(now.map, now.combatRule).name + " needs it." : "");
  }
  const looked = server.full && server.full.last_mod_check;
  setText(byId("mods-checked"), looked ? "Last looked on Steam at " + timeOf(looked) + ". While the server runs, WARHOST looks every 30 minutes." : "WARHOST looks on Steam for new versions at every start, and every 30 minutes while the server runs.");
}
