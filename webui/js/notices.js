// The slips above the maps: what is wrong, what waits for the next start, and what somebody should know.
import { byId, glyph, h, joinNames, people } from "./dom.js";
import { modName } from "./catalog.js";
import { press, stopNow, wantRestart } from "./actions.js";
import { cannotGetOnline, isDirty, isRestarting, isUp, page, playersIn, stateOf } from "./servers.js";
import { differences, isOn, settingsFrom } from "./settings.js";
import { dockerPage, place, timeOf } from "./words.js";

let key = "";

const list = (...items) => h("ul", {}, items.filter(Boolean).map((text) => h("li", {}, text)));
const button = (id, text, solid, action, off) => h("button", { class: "btn" + (solid ? " solid" : ""), type: "button", id, disabled: Boolean(off), on: { click: action } }, text);
const restartButton = (server, id, solid) => button(id, "Restart now", solid, (e) => wantRestart(server, "plain", e.currentTarget), server.doing || server.uncertain || isRestarting(server));

function contactLost() {
  return { key: "lost", bad: true, title: "This page has lost contact with WARHOST.",
    body: () => h("p", {}, "Your game servers run on without this page. What you see may be old, so nothing can be changed until WARHOST answers. The page keeps trying by itself.") };
}

function cannotStart(server) {
  const { problem, problem_code: code, starts_again_at: again, since } = server.now, ended = code === "ended", unsaved = Boolean(server.base) && isDirty(server);
  const container = server.container || "this container";
  return { key: ["failed", problem, code, again, unsaved, Boolean(server.doing)].join(), bad: true,
    title: ended ? "The game server ended by itself at " + timeOf(since) + "." : "This server could not start.",
    body: () => [h("p", {}, problem), list(
      again && !ended ? "WARHOST looks again every 30 seconds and starts the server by itself once that is over."
        : again ? "You do not have to do anything. If it keeps ending, it stays off after the third time." : ended ? "Start it again. Most of the time that is all it needs." : null,
      ended ? "If it ends again, switch off the mod you added last and try once more." : code === "mod" ? "Switch that mod off on the Mods tab, or pick another map." : null,
      ended || code === "port" || !code ? "To see more: in " + place() + (page.host === "docker" ? " look at the log of " + container + "." : " open Docker, click " + container + " and choose Logs.") : null)],
    // On a phone the strip has no room for the second button.
    acts: () => [again ? button("slip-off", "Leave it off", false, () => stopNow(server), server.doing) : "", button("slip-start", unsaved ? "Save and start" : again ? "Start it now" : "Start again", true, (e) => press(server, e.currentTarget), server.doing || server.conflict)] };
}

function cannotBeFound(server) {
  return { key: "eugen", bad: true, title: "This server can't reach WARNO's online service, so nobody can find it.",
    body: () => list(
      "Check that this machine has internet.",
      "Check the Eugen login and key in " + (page.host === "docker" ? "the container's settings" : "WARHOST's form in Unraid") + ". One key is good for five servers.",
      "If both are fine, the service itself may be down. The game's maker, Eugen, runs it. The server keeps trying by itself."),
    acts: () => [restartButton(server, "slip-restart-e", true)] };
}

// The settings folder cannot be read or written. The server itself may run, or stay off as its owner left it.
function folderTrouble(server) {
  const { problem } = server.now;
  return { key: "folder" + problem, bad: true, title: "Something is wrong with this server's settings folder.", body: () => h("p", {}, problem) };
}

function silent(server) {
  return { key: "silent", bad: true, title: "The WARHOST of this server does not answer.",
    body: () => h("p", {}, "Its game server may well be running. If this stays for more than a minute, restart " + (server.container || "its container") + " " + dockerPage() + ".") };
}

// One notice and one button for everything that waits for a restart.
function waitingFor(server) {
  const { full } = server;
  if (!full || !isUp(server) || !full.running || server.now.stops_when_empty) return null;
  const waiting = differences(settingsFrom(full.running), settingsFrom(full.saved)).map(({ text }) => text);
  for (const mod of full.mods) if (mod.on && mod.mode === "pin" && mod.running && mod.pinned && mod.running !== mod.pinned) waiting.push(modName(mod.id) + ": version " + mod.running + " to " + mod.pinned);
  const news = full.mods.filter((mod) => mod.pending && isOn(server.draft, mod.id)).map((mod) => modName(mod.id) + " " + mod.latest);
  if (!waiting.length && !news.length) return null;
  const inside = playersIn(server), match = stateOf(server) === "match";
  const now = inside ? " " + people(inside) + (inside === 1 ? " is" : " are") + (match ? " in the match now." : " in the lobby now.") : "";
  const itself = server.now.restarts_when_empty ? "It restarts once everyone has left."
    : server.now.counts_ai ? "Restart it when it suits you. WARNO counts the AI like people, so WARHOST cannot tell when nobody is in." : "The next start brings it.";
  const title = waiting.length ? "Waiting for the next start." : joinNames(news) + (news.length > 1 ? " are out." : " is out.");
  const text = waiting.length ? [...waiting, ...news.map((one) => one + " is out")].join(". ") + "." : itself;
  return { key: ["waiting", title, text, now, server.doing, server.uncertain, isRestarting(server)].join(), title, 
    body: () => h("p", {}, text, !waiting.length && server.now.restarts_when_empty ? h("span", { class: "only-l" }, now) : null), acts: () => [restartButton(server, "slip-restart", false)] };
}

export function renderNotices() {
  const server = page.current, slips = [], state = stateOf(server);
  if (page.lost) slips.push(contactLost());
  else if (page.updated) slips.push({ key: "updated", title: "WARHOST was updated.", body: () => h("p", {}, "Load the page again to get the new one. Unsaved changes stay."), acts: () => [button("slip-reload", "Load again", false, () => location.reload())] });
  if (state === "no_answer") slips.push(silent(server));
  if (server.told) {
    const told = server.told;
    slips.push({ key: "told" + told.title + told.text, bad: !/were saved/.test(told.title), title: told.title, body: () => h("p", {}, told.text),
      acts: server.uncertain ? null : () => [button("slip-close", "Close", false, () => { server.told = null; renderNotices(); byId("srv-name").focus({ preventScroll: true }); })] });
  }
  if (state === "failed") slips.push(cannotStart(server));
  else if (server.now.problem_code === "settings" && server.now.problem) slips.push(folderTrouble(server));
  if (cannotGetOnline(server)) slips.push(cannotBeFound(server));
  const waiting = waitingFor(server);
  if (waiting) slips.push(waiting);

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
