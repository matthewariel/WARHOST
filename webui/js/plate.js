// The open server's own sheet on the left: its map, what is worth knowing, and the facts. And what stands there instead of the
// tabs when this page cannot change a server.
import { byId, copyText, h, joinNames, say, setText } from "./dom.js";
import { MODS, aboutMod, fromWords, mapLine, mapOf, modName, packs, packName, ruleName, shortPack } from "./catalog.js";
import { press, wantRestart } from "./actions.js";
import { draft as draftOf, isClosed, isEmpty, isResting, isUp, page, publicName, saved, stateOf } from "./servers.js";
import { betterName, hasWrongRule, isOn, setMod } from "./settings.js";
import { drawMap, isComplete, zoneWords, zonesOf } from "./sheet.js";
import { focusStrip, mapCaption } from "./strip.js";
import { fillButton } from "./tiles.js";
import { mainAct } from "./words.js";
import { buildAbout, renderAbout } from "./about.js";

let sheetKey = "", memoKey = "", factKey = "", shutKey = "", render = () => {};
const row = (term, value, more) => h("div", {}, h("dt", {}, term), h("dd", {}, value, more ? h("small", {}, more) : null));

export function buildPlate(rerender, openLarge) {
  render = rerender;
  buildAbout();
  byId("enlarge").addEventListener("click", openLarge);
  byId("zones-on").addEventListener("change", (e) => {
    page.zones = e.target.checked;
    render();
  });
  byId("restart-plain").addEventListener("click", (e) => wantRestart(page.current, "plain", e.currentTarget));
  byId("facts-toggle").addEventListener("click", (e) => {
    const open = byId("facts").classList.toggle("open");
    e.currentTarget.setAttribute("aria-expanded", String(open));
  });
}

export function redrawPlate() { sheetKey = ""; }

function renderSheet(server, draft, map) {
  const old = saved(server), running = server.full && server.full.running, resting = isResting(server);
  const now = resting || !running ? mapOf(old.map, old.combatRule) : mapOf(running.map, running.combatRule);
  const picked = map.id !== old.map, waits = !resting && !picked && map !== now;
  byId("plate").classList.toggle("picked", picked);
  setText(byId("plate-title"), picked ? "Picked, not saved yet" : waits ? "Saved for the next start" : mapCaption(server));
  setText(byId("plate-now"), map !== now ? (resting ? "Was: " : "Now: ") + now.name + " " + now.size : "");

  const drawn = [map.id, page.zones, isComplete(map)].join();
  if (sheetKey !== drawn) {
    sheetKey = drawn;
    const sheet = drawMap(map, "plate", { zones: page.zones }), count = zonesOf(map).length;
    setText(byId(count ? "plate-zn" : "plate-zones"), zoneWords(map));
    byId("plate-zones").hidden = count > 0;
    byId("plate-zsw").hidden = !count;
    byId("zones-on").checked = page.zones;
    byId("plate-map").replaceChildren(sheet);
    byId("enlarge").style.setProperty("--off", sheet.dataset.off);
    byId("enlarge").setAttribute("aria-label", "Larger view of " + map.name);
  }
  setText(byId("plate-name"), map.name);
  setText(byId("plate-meta"), mapLine(map) + (map.file ? " (file " + map.file + ")" : ""));
  setText(byId("plate-series"), fromWords(map));
}

// ---------- short lines under the sheet ----------

// Mods that are on and made for an older WARNO. Friends have to choose that WARNO in Steam before they can join.
function olderMods(server, draft) {
  const { full } = server;
  if (!full || !full.versions.game) return [];
  return draft.mods.map((id) => ({ ...aboutMod(full.mods, id), id })).filter((mod) => mod.built_for && mod.built_for < full.versions.game);
}

const joinSteps = (name, build) => "How to join " + name + "\n1. In Steam, right-click WARNO and open Properties, then Betas.\n2. Choose compat_" + build
  + " and let Steam download it.\n3. Start WARNO and look for \"" + name + "\" in the server list.\nTo go back to the normal game, set Betas to None.";

async function giveSteps(button, text) {
  if (await copyText(text)) {
    button.textContent = "Copied";
    say("Copied. Paste it in Discord.");
    setTimeout(() => { button.textContent = "Copy the steps for them"; }, 2500);
    return;
  }
  const memo = button.closest(".memo");
  if (!memo.querySelector("textarea")) memo.append(h("textarea", { readOnly: true, value: text, "aria-label": "Join instructions" }));
  memo.querySelector("textarea").select();
  memo.querySelector("textarea").setSelectionRange(0, text.length); // for an iPhone, as in copyText
  say("Copy the selected text.");
}

function memosFor(server, draft, map) {
  const memos = [], add = (key, cls, ...kids) => memos.push({ key, cls, kids }), link = (text, click) => h("button", { class: "link", type: "button", on: { click } }, text);
  const old = saved(server), picked = map.id !== old.map, usable = Boolean(server.base);
  if (map.mod && isOn(draft, map.mod) && !isOn(old, map.mod)) add("needs" + map.mod, "said", h("p", {}, "Needs the " + map.from + ", which is now on."));
  for (const pack of packs()) {
    if (!usable || pack.id === map.mod || !isOn(draft, pack.id)) continue;
    add("spare" + pack.id, "", h("p", {}, "The " + packName(pack) + " is on, but this map does not need it. Players without it cannot join."), link("Switch it off", () => {
      setMod(server.draft, server.base, pack.id, false);
      render();
      focusStrip();
    }));
  }
  const name = usable && !picked ? betterName(draft, server.wrongName) : null; // while the map is not saved yet, the save bar has this offer
  if (name) {
    add("name" + name, "", h("p", {}, "The server name still says " + draft.serverName + "."), link("Rename to \"" + name + "\"", () => {
      server.draft.serverName = name;
      say("Server name is now " + name + ". Not saved yet.");
      render();
      focusStrip();
    }));
  }
  const older = olderMods(server, draft);
  if (older.length) {
    const build = Math.min(...older.map((mod) => mod.built_for)), names = older.map((mod) => MODS.has(mod.id) ? shortPack(MODS.get(mod.id)) : modName(mod.id));
    add("older" + names + build + publicName(server), "", h("p", {}, joinNames(names) + (older.length > 1 ? " are" : " is") + " made for an older WARNO. To join, friends switch WARNO to v" + build + " in Steam."),
      h("button", { class: "link", type: "button", id: "copy", on: { click(e) { giveSteps(e.currentTarget, joinSteps(publicName(server), build)); } } }, "Copy the steps for them"));
  }
  if (usable && !picked && hasWrongRule(old)) {
    add("rule" + old.map, "", h("p", {}, "The settings file says " + ruleName(old.combatRule) + ", but " + map.name + " is " + map.rule + " only. The next save puts that right."));
  }
  if (server.full && server.full.unsaved_note) add("note" + server.full.unsaved_note, "calm", h("p", {}, server.full.unsaved_note));
  return memos;
}

// ---------- facts ----------

function onlineWords(server) {
  if (stateOf(server) === "starting") return "Connecting";
  if (!isUp(server)) return isResting(server) ? "Connects when started" : "Not known";
  return { connected: "Connected", connecting: "Connecting", failing: "No answer" }[server.now.matchmaking] || "Not known yet";
}

function renderFacts(server) {
  const versions = server.full ? server.full.versions : {}, online = onlineWords(server), now = [server.port, online, versions.game, versions.warhost].join();
  if (now === factKey) return;
  factKey = now;
  byId("facts").replaceChildren(
    row("Game port", String(server.port), "Forward TCP and UDP in your router"),
    row("WARNO online", online),
    ...(versions.game ? [row("Checked for", (versions.game_name ? versions.game_name + ", " : "") + "v" + versions.game, "The WARNO update its map and mod lists fit")] : []),
    ...(versions.warhost ? [row("WARHOST", "Version " + versions.warhost)] : []));
}

// ---------- a slot without a server this page could change ----------

// [heading, sentence, more sentences]. What PID 1 says of a problem is a sentence of its own.
function shutWords(server) {
  const { problem, problem_code: code } = server.now, slot = "Game port " + server.port;
  const allStop = "A restart of the container stops all its servers.", warning = /restart the container/.test(problem) ? allStop : ""; // PID 1's sentence does not say so
  if (["no_answer", "no_contact"].includes(stateOf(server))) return ["Nothing to show yet", "This page shows the server as soon as WARHOST answers."];
  if (isClosed(server)) {
    const title = { held: "Another container runs this server", double: "Two folders say they are this server" }[code] || "The folder of this server cannot be used";
    return [title, problem, warning || "The server comes back here by itself when that is over. Until then WARHOST leaves it alone."];
  }
  if (code === "port") return ["This slot cannot be used now", slot + " is in use by another container or program.", "When that one is gone, you can set the slot up here."];
  if (code === "settings") return ["This slot waits for your own files", problem, allStop];
  if (problem) return ["This slot cannot be set up yet", problem, warning];
  return ["This slot is free", "Set it up, and it gets a server of its own on game port " + server.port + ".", "It begins as an example that is off. Nothing starts before you say so."];
}

const setUpButton = h("button", { class: "btn solid", type: "button", id: "set-up", on: { click(e) { press(page.current, e.currentTarget); } } });

function renderShut(server) {
  const isSlot = isEmpty(server) || isClosed(server), shut = isSlot || (!server.base && ["no_answer", "no_contact"].includes(stateOf(server))), act = isSlot ? mainAct(server) : null;
  byId("shut").hidden = !shut;
  byId("table").hidden = shut;
  if (act) fillButton(setUpButton, act);
  const words = shut ? shutWords(server) : [], now = [...words, Boolean(act)].join();
  if (!shut || now === shutKey) return;
  shutKey = now;
  const [title, text, more] = words;
  byId("shut").replaceChildren(h("h2", { id: "shut-title" }, title), h("p", {}, text), ...(more ? [h("p", { class: "calm" }, more)] : []), ...(act ? [setUpButton] : []));
}

export function renderPlate() {
  const server = page.current, draft = draftOf(server), map = mapOf(draft.map, draft.combatRule), isSlot = isEmpty(server) || isClosed(server);
  byId("plate").hidden = !draft.map || isSlot;
  if (draft.map) renderSheet(server, draft, map);
  renderAbout(server);
  const memos = memosFor(server, draft, map), now = server.port + memos.map((memo) => memo.key).join("#");
  if (now !== memoKey) {
    memoKey = now;
    byId("plate-memos").replaceChildren(...memos.map(({ cls, kids }) => h("div", { class: "memo " + cls }, kids)));
  }
  renderFacts(server);
  document.querySelector(".plate-restart").hidden = !isUp(server);
  renderShut(server);
}
