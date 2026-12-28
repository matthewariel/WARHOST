// What a press on a button does. servers.js talks to WARHOST, this file decides what to ask and what to say first.
import { byId, calmMotion, phone, say } from "./dom.js";
import * as servers from "./servers.js";
import { page } from "./servers.js";
import { betterName, setMod } from "./settings.js";
import { focusStrip } from "./strip.js";
import { mainAct, wordsOf } from "./words.js";

let render = () => {};
export const onChange = (listener) => { render = listener; };

// ---------- double taps ----------
// The save bar and the question go away when they are used, and the second tap of a double tap would land on whatever lies
// under them. So the page takes no presses for a moment.
let quietUntil = 0; // by the clock of the events, because a busy phone delivers a tap late
let last = null, quietPlace = null; // where the last press was, and where alone the page takes none
const NEAR = 40; // pixels between the two taps of a thumb
export const hush = () => {
  quietUntil = performance.now() + 600;
  quietPlace = null;
};
export const unhush = () => { quietUntil = 0; };
// After a button that turns into another one only the same place is quiet, because somebody may start three servers in a second.
export function hushHere() {
  if (!last || (performance.now() < quietUntil && !quietPlace)) return; // the whole page is quiet already
  hush();
  quietPlace = last;
}
// A press of a key has no place, only a button.
const isThere = (e, place) => e.detail ? Math.hypot(e.clientX - place.clientX, e.clientY - place.clientY) < NEAR : e.target === place.target;
const isQuiet = (e) => e.timeStamp < quietUntil && (!quietPlace || isThere(e, quietPlace));
document.addEventListener("click", (e) => {
  if (!e.isTrusted) return;
  if (!isQuiet(e)) {
    last = e;
    return;
  }
  e.preventDefault();
  e.stopPropagation();
}, true);
// The second click of a double click on a button that is gone by then lands on what is under it, and so does the double click itself.
document.addEventListener("dblclick", (e) => { if (isQuiet(e)) e.stopPropagation(); }, true);
// Neither does its press take the focus from a field that the first click has opened.
document.addEventListener("mousedown", (e) => { if (quietPlace && isQuiet(e)) e.preventDefault(); }, true);

// ---------- which server is on show ----------

function show(server) {
  // What was said about the server before has been read by now, unless its answer is still to come. A nickname is sent when its field is
  // left, so the press that opens another server can bring the refusal at the same moment.
  const { told, uncertain } = page.current;
  if (page.current !== server && !uncertain && !(told && told.field)) page.current.told = null;
  page.current = server;
  servers.lookAt(server);
}

export function openServer(server) {
  show(server);
  render();
  const words = wordsOf(server);
  say(["Showing " + servers.nameOf(server), words.word, words.long + words.tail].filter(Boolean).join(". ") + ".");
  if (phone.matches) scrollTo({ top: byId("head").offsetTop + byId("servers").offsetHeight, behavior: calmMotion.matches ? "instant" : "smooth" });
  else scrollTo({ top: 0, behavior: "instant" });
}

// ---------- start, stop, restart ----------

const hasPeople = (server) => servers.playersIn(server) !== 0;
const unsaved = (server) => Boolean(server.base) && servers.isDirty(server);

export function press(server, button) {
  const act = mainAct(server);
  if (!act || act.off || act.soon || Date.now() - server.pressedAt < 600) return; // a double tap must not start and stop at once
  server.pressedAt = Date.now();
  hushHere();
  page.question = null;
  // The server you press is the one the strip shows, unless the open one has unsaved changes.
  if (server !== page.current && !(servers.reachable(page.current) && unsaved(page.current))) show(server);
  if (act.key === "create") setUp(server, button);
  else if (act.key === "start") {
    if (unsaved(server)) {
      if (!servers.check(server)) show(server);
      saveAnd(server, "start");
    } else if (server.now.example && !server.toldExample) {
      nameFirst(server);
      return;
    } else servers.start(server);
    setTimeout(render, 2550); // the button can stop the server from now on, see CALM in words.js
  } else if (act.key === "keep") servers.keepRunning(server);
  else if (act.key === "stop") {
    if (servers.isUp(server) && hasPeople(server)) ask(server, "stop", button);
    else servers.stop(server);
  }
}

// An empty slot gets the example, which stays off. Then the button is gone, or on a phone it is the one of the next slot, so the focus
// goes to the Start of the new server. Only on a tile of its own it is that Start already.
async function setUp(server, button) {
  await servers.create(server);
  const at = document.activeElement, isLeft = !at || at === document.body || at === button;
  if (page.current === server && !servers.isEmpty(server) && isLeft && button.id !== "go-" + server.port) focusStrip();
}

// Nobody finds a server that is still called like the example. So the first Start leads to its name, and says that a second one starts it as it is.
function nameFirst(server) {
  server.toldExample = true;
  goToName(server);
  say("This is still the example. Give it a name first, or press Start again to start it as it is.");
}

// naming.js opens the field for it.
export function goToName(server) {
  if (page.current !== server) show(server);
  page.naming = server;
  render();
}

export function stopNow(server) {
  hush();
  servers.stop(server);
  focusStrip();
}

// kind: "plain", or "save" for Save and restart.
export function wantRestart(server, kind, button) {
  hushHere();
  if (kind === "save" && !servers.check(server)) showMistake(server);
  else if (hasPeople(server)) ask(server, kind, button);
  else restartNow(server, kind);
}

export function restartNow(server, kind) {
  if (kind === "save") saveAnd(server, "restart");
  else servers.restart(server);
  focusStrip();
}

// The notice above the maps has this button and the next one in the same place.
export function restartWhenEmpty(server, kind) {
  hushHere();
  if (kind === "save") saveAnd(server, "restartWhenEmpty");
  else servers.restartWhenEmpty(server);
  focusStrip();
}

export function keepRunning(server) {
  hushHere();
  servers.keepRunning(server);
}

// For a mod that keeps a server from starting.
export function startWithout(server, mod) {
  hushHere();
  setMod(server.draft, server.base, mod, false);
  saveAnd(server, "start");
}

// ---------- the question before people are sent out ----------

let askedFrom = null;
export function ask(server, kind, button) {
  page.question = { server, kind };
  askedFrom = button ? button.id : null;
  render();
  byId("ask-title").focus({ preventScroll: true });
}

export function endQuestion() {
  hush();
  page.question = null;
  render();
  const button = askedFrom && byId(askedFrom);
  if (button && !button.disabled && button.offsetParent) button.focus({ preventScroll: true });
  else focusStrip();
}

// ---------- save ----------

function showMistake(server) {
  page.tab = "rules";
  render();
  const [place, sentence] = Object.entries(server.mistakes)[0];
  say(sentence);
  const field = byId(place === "serverName" ? "r-serverName" : place === "decks" ? "add-deck" : "code-" + place.slice(5));
  if (field) field.focus();
}

// then: null, "start", "restart" or "restartWhenEmpty".
export async function saveAnd(server, then) {
  if (!servers.check(server)) {
    showMistake(server);
    return;
  }
  const { draft, base } = server, moved = draft.map !== base.map, name = moved && server.rename ? betterName(draft, true) : null;
  if (name) draft.serverName = name;
  draft.serverName = draft.serverName.trim();
  Object.assign(server, { modSaid: null, showAll: false, wrongName: moved || server.wrongName });
  const done = servers.save(server, then === "start");
  focusStrip();
  const well = await done;
  hush(); // the bar goes away only now, with the server's answer
  if (well && (then === "restart" || then === "restartWhenEmpty")) servers[then](server);
  if (well && !then) say(servers.isUp(server) ? "Saved. Used at the next start." : "Saved.");
}

export function undo(server) {
  servers.undo(server);
  say("Changes undone.");
  render();
  focusStrip();
}
