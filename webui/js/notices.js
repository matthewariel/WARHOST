// The slips above the maps: what is wrong, what waits for the next start, and what somebody should know.
import { byId, glyph, h, inText, joinNames, people } from "./dom.js";
import { mapOf, modName } from "./catalog.js";
import { goToName, keepRunning, openServer, press, restartWhenEmpty, startWithout, stopNow, wantRestart } from "./actions.js";
import { cannotGetOnline, draft, isDirty, isEmpty, isRestarting, isUp, nameOf, page, playersIn, servers, stateOf } from "./servers.js";
import { differences, isOn, settingsFrom } from "./settings.js";
import { containerSlips } from "./container.js";
import { containerName, dockerPage, momentOf, secondOf } from "./words.js";

let key = "";

const list = (...items) => h("ul", {}, items.filter(Boolean).map((text) => h("li", {}, text)));
const button = (id, text, solid, action, off) => h("button", { class: "btn" + (solid ? " solid" : ""), type: "button", id, disabled: Boolean(off), on: { click: action } }, text);
const restartButton = (server, id, solid) => button(id, "Restart now", solid, (e) => wantRestart(server, "plain", e.currentTarget), server.doing || server.uncertain || isRestarting(server));

const details = (text) => h("details", {}, h("summary", {}, "Details"), h("p", {}, text));

function contactLost() {
  return { key: "lost", bad: true, title: "This page has lost contact with WARHOST.",
    body: () => h("p", {}, "What you see may be old, and nothing can be saved until WARHOST answers. While the container is on, your game servers run on without this page. The page keeps trying by itself.") };
}

function whereToLook(server) {
  const lines = page.layout === "many" ? " The lines of this server begin with [" + server.port + "]." : "";
  return (page.host === "docker" ? "To see more: look at the log of " + containerName() + "." : "To see more: in Unraid open Docker, click " + containerName() + " and choose Logs.") + lines;
}

// The mod that WARHOST could not look up, by its name.
const faulty = (server) => server.full && server.full.problem_mod ? modName(server.full.problem_mod) : "one of the mods";

// [what happened in one sentence, what to do]. Without a sentence, the one of the server says it best.
function whyItIsDown(server) {
  const { problem_code: code, starts_again_at: again } = server.now;
  if (code === "ended" && again) return ["It starts again at " + secondOf(again) + ". You do not have to do anything.", ["If it keeps ending, it stays off after the third time."]];
  if (code === "ended") return ["That was the third time within 10 minutes, so it stays off now.", ["Undo what you changed last, such as a new mod or another map, and press Start.", whereToLook(server)]];
  if (code === "mod") {
    return ["WARHOST could not read " + faulty(server) + " on Steam, so it does not know which version your players need.",
      [mapOf(draft(server).map).unknown ? "Switch it off on the Mods tab and pick another map, because this one may come from that mod." : "If only Steam is away for a moment, press Start to try again."]];
  }
  return [null, code === "port" || !code ? [whereToLook(server)] : []];
}

function cannotStart(server) {
  const { problem, problem_code: code, starts_again_at: again, since } = server.now, unsaved = Boolean(server.base) && isDirty(server), off = server.doing || server.conflict;
  const [text, lines] = whyItIsDown(server), mod = code === "mod" && server.full && server.full.problem_mod;
  const start = button("slip-start", unsaved ? "Save and start" : again ? "Start it now" : "Start again", true, (e) => press(server, e.currentTarget), off);
  // Its map may be in the mod, and then the server would start without a map.
  const canGoWithout = mod && server.base && isOn(server.draft, mod) && !mapOf(server.draft.map).unknown;
  return { key: ["failed", problem, code, momentOf(since), again, unsaved, Boolean(off), canGoWithout, mod].join(), bad: true,
    title: code === "ended" ? "The game server ended by itself " + momentOf(since) + "." : "This server could not start.",
    body: () => [h("p", {}, text || problem), list(...lines), text ? details(problem) : null],
    // On a phone the strip has no room for the second button.
    acts: () => [again ? button("slip-off", "Leave it off", false, () => stopNow(server), server.doing) : "",
      canGoWithout ? button("slip-fix", unsaved ? "Switch it off, save and start" : "Switch it off and start", true, () => startWithout(server, mod), off) : mod ? "" : start].filter(Boolean) };
}

// The server runs, and a restart it was asked for could not be made.
function notRestarted(server) {
  const { problem, problem_code: code } = server.now, text = code === "mod" ? "WARHOST could not read " + faulty(server) + " on Steam, so the server goes on as it is." : problem;
  return { key: "refused" + text + problem, bad: true, title: "The restart was not made.", body: () => [h("p", {}, text), text === problem ? null : details(problem)] };
}

function cannotBeFound(server) {
  return { key: "eugen", bad: true, title: "This server can't reach WARNO's online service, so nobody can find it.",
    body: () => list(
      "Check that this machine has internet.",
      "Check the Eugen login and key in " + (page.host === "docker" ? "the container's settings" : "WARHOST's form in Unraid") + ". One key is good for five servers. A change there restarts the container, and that stops all its servers.",
      "If both are fine, the service itself may be down. The game's maker, Eugen, runs it. The server keeps trying by itself."),
    acts: () => [restartButton(server, "slip-restart-e", true)] };
}

// The settings folder cannot be read or written. The server itself may run, or stay off as its owner left it.
function folderTrouble(server) {
  const { problem } = server.now;
  return { key: "folder" + problem, bad: true, title: "Something is wrong with this server's settings folder.", body: () => h("p", {}, problem) };
}

// One for the whole page, because the same part of WARHOST runs all servers.
function silent() {
  return { key: "silent", bad: true, title: "WARHOST does not answer.",
    body: () => h("p", {}, "The part of it that runs the game servers is silent. They may well be running. If this stays for more than a minute, restart " + containerName() + " " + dockerPage() + ". That stops all its servers.") };
}

function example(server) {
  const again = server.toldExample ? " To start it as it is, press Start again." : "";
  return { key: "example" + again, title: "This is an example server.", body: () => h("p", {}, "It is off, and nobody can see it yet. Give it a name, pick a map, then press Save and start." + again),
    acts: () => [button("slip-name", "Name it", false, () => goToName(server))] };
}

// One notice for everything that waits for a restart.
function waitingFor(server) {
  const { full } = server;
  if (!full || !isUp(server) || !full.running || server.now.stops_when_empty) return null;
  const waiting = differences(settingsFrom(full.running), settingsFrom(full.saved)).map(({ text }) => text);
  for (const mod of full.mods) if (mod.on && mod.mode === "pin" && mod.running && mod.pinned && mod.running !== mod.pinned) waiting.push(modName(mod.id) + ": version " + mod.running + " to " + mod.pinned);
  const news = full.mods.filter((mod) => mod.pending && isOn(server.draft, mod.id)).map((mod) => modName(mod.id) + " " + mod.latest), { restart_asked: asked, address_changed: moved } = full;
  if (!waiting.length && !news.length && !asked && !moved) return null;
  const inside = playersIn(server), match = stateOf(server) === "match", byItself = server.now.restarts_when_empty;
  const now = inside ? " " + people(inside) + (inside === 1 ? " is" : " are") + (match ? " in the match now." : " in the lobby now.") : "";
  const itself = byItself ? "It restarts once everyone has left."
    : server.now.counts_ai ? "Restart it when it suits you. WARNO counts the AI like people, so WARHOST cannot tell when nobody is in." : "The next start brings it.";
  const title = moved ? "Your public IP address has changed." : waiting.length ? "Waiting for the next start." : news.length ? joinNames(news) + (news.length > 1 ? " are out." : " is out.") : "A restart is planned.";
  const more = [...waiting, ...news.map((one) => one + " is out")].join(". ");
  const text = moved ? ["New players can't get in before this server restarts.", byItself || server.now.counts_ai ? itself : "", more ? "It also brings: " + more + "." : ""].filter(Boolean).join(" ")
    : waiting.length ? more + "." + (byItself ? " " + itself : "") : itself;
  const off = server.doing || server.uncertain || isRestarting(server);
  const wait = asked ? button("slip-keep", "Call it off", false, () => keepRunning(server), off)
    : inside > 0 && !byItself ? button("slip-later", "Restart when everyone has left", false, () => restartWhenEmpty(server, "plain"), off) : null;
  return { key: ["waiting", title, text, now, off, wait && wait.id].join(), title,
    body: () => h("p", {}, text, byItself ? h("span", { class: "only-l" }, now) : null), acts: () => [wait, restartButton(server, "slip-restart", false)].filter(Boolean) };
}

// What a command on another server's tile led to, while the open one stays open because of its unsaved changes.
function saidElsewhere(server) {
  const { title, text } = server.told;
  return { key: "elsewhere" + server.port + title + text, bad: !/were saved/.test(title), title: inText(nameOf(server)) + ": " + title, body: () => h("p", {}, text),
    acts: () => [button("slip-close-" + server.port, "Close", false, () => { server.told = null; renderNotices(); }), button("slip-open-" + server.port, "Open it", true, () => openServer(server))] };
}

export function renderNotices() {
  const server = page.current, slips = [], state = stateOf(server);
  if (page.lost) slips.push(contactLost());
  else if (page.updated) slips.push({ key: "updated", title: "WARHOST was updated.", body: () => h("p", {}, "Load the page again to get the new one. Unsaved changes stay."), acts: () => [button("slip-reload", "Load again", false, () => location.reload())] });
  if (state === "no_answer") slips.push(silent());
  if (server.told) {
    const told = server.told;
    slips.push({ key: "told" + told.title + told.text, bad: !/were saved/.test(told.title), title: told.title, body: () => [h("p", {}, told.text), told.details ? details(told.details) : null],
      acts: server.uncertain ? null : () => [button("slip-close", "Close", false, () => { server.told = null; renderNotices(); byId("srv-name").focus({ preventScroll: true }); })] });
  }
  if (state === "failed") slips.push(cannotStart(server));
  else if (server.now.problem_code === "settings" && server.now.problem && !isEmpty(server)) slips.push(folderTrouble(server));
  else if (isUp(server) && server.now.problem && !cannotGetOnline(server)) slips.push(notRestarted(server));
  if (cannotGetOnline(server)) slips.push(cannotBeFound(server));
  const waiting = waitingFor(server);
  if (waiting) slips.push(waiting);
  if (state === "stopped" && server.now.example) slips.push(example(server));
  slips.push(...servers.filter((other) => other !== server && other.told).map(saidElsewhere));
  if (!page.lost && state !== "no_answer") { // what WARHOST found in its folder says nothing new while it is silent
    slips.push(...containerSlips((id, title, close) => Object.assign(button(id, "Close", false, () => {
      close();
      renderNotices();
      byId("srv-name").focus({ preventScroll: true });
    }), { ariaLabel: "Close: " + title })));
  }

  const now = server.port + slips.map((slip) => slip.key + Boolean(slip.acts)).join("#");
  if (now === key) return;
  key = now;
  const focused = byId("slips").contains(document.activeElement) ? document.activeElement.id : null;
  byId("slips").replaceChildren(...slips.map((slip) => h("section", { class: "slip" + (slip.bad ? " bad" : ""), role: slip.bad ? "alert" : null },
    glyph(slip.bad ? "g-problem" : "g-info"),
    h("div", { class: "body" }, h("h2", {}, slip.title), slip.body()),
    slip.acts ? h("div", { class: "acts" }, slip.acts()) : null)));
  if (focused && byId(focused)) byId(focused).focus({ preventScroll: true });
}
