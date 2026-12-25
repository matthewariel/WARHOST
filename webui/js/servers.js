// What the page knows of each server, asking for news every two seconds, and sending what the owner wants.
// No drawing here: whoever draws calls onNews and looks at `page` and `servers`.
import { UNCERTAIN, Trouble, get, post, serverTime } from "./api.js";
import { meetMods } from "./catalog.js";
import * as drafts from "./drafts.js";
import { copyOf, differences, hasArrived, isOn, lobbyFrom, mendRule, merged, mistakesIn, same, sameLobby, settingsFrom } from "./settings.js";

const EVERY = 2000; // milliseconds between two looks
const LOST_AFTER = 6000; // without any answer. A page server that starts again is back sooner, and one whose PID 1 is silent answers for the others
const SILENT_AFTER = 4000; // the same for one server while the page itself still answers
const CHECK_MODS_EVERY = 60000; // while the mods matter. WARHOST itself asks Steam far less often
const RESTART_SECONDS = 345; // with new mods the answer to a restart can take that long, see docs/CONTROL.md

export const page = {
  current: null, // the server on show
  tab: "maps",
  question: null, // { server, kind }, see question.js
  password: false, // whether this server has one, so whether "Sign out" makes sense
  signedOut: false,
  lost: false, // nothing has answered for a while, so nothing on the page is live
  waking: false, // the tab was in the background, and its numbers are old until the first answer
  host: "", // "unraid" or "docker"
  version: "", // of the WARHOST this page came from
  updated: false, // that WARHOST is a newer one now
  zones: true, // whether zones are drawn on the server's own sheet and in the large view
};
export const servers = [];

let tell = () => {};
export const onNews = (listener) => { tell = listener; };

const newServer = (port) => ({
  port, self: false, gamePort: null, container: "",
  now: { state: "asking" }, // the live part of the last answer: state, since, players and so on
  shown: null, // settings a tile shows: what runs, or what is saved when nothing runs
  full: null, // the last full state
  changedAt: 0, stateAskedAt: 0, silentSince: 0, silentCode: "", // when questions were asked, to tell old answers from new ones
  turn: 0, doing: null, // the command on its way: start, stop, restart, save, keep_running
  startedAt: 0, pressedAt: 0,
  base: null, revision: "", draft: null, // saved settings the changes were made to, and those settings with the changes
  conflict: null, // { theirs, revision } when somebody else saved something in the meantime
  told: null, // { title, text } to show above the maps
  uncertain: null, // { what, turn, at } of the command whose answer never came. Nothing is offered until the state has been read again
  sent: null, // { base, settings, arrived, turn } of the last save, to know it again when its answer gets lost
  kept: Boolean(drafts.kept()[port]), // whether this tab has changes for it from before a reload
  modsAskedAt: -Infinity,
  mistakes: {}, rename: true, showAll: false, modSaid: null, wrongName: false,
});

export const serverAt = (port) => servers.find((server) => server.port === port);

// ---------- what a server is right now ----------

const LIVE = ["state", "since", "step", "restarting", "problem", "problem_code", "starts_again_at", "stops_when_empty", "restarts_when_empty",
  "players", "players_known", "counts_ai", "matchmaking"];
const CANNOT_ACT = ["away", "older", "locked", "no_answer", "asking"];

// The state in one word. A command on its way counts as done, so that a button answers at once.
export function stateOf(server) {
  if (page.lost) return "no_contact";
  if (server.silentSince && performance.now() - server.silentSince > SILENT_AFTER && !CANNOT_ACT.includes(server.now.state)) {
    return CANNOT_ACT.includes(server.silentCode) ? server.silentCode : "no_answer";
  }
  if (server.doing === "start") return "starting";
  if (server.doing === "stop") return "stopping";
  return server.now.state;
}
export const reachable = (server) => ![...CANNOT_ACT, "no_contact"].includes(stateOf(server));
export const isUp = (server) => ["lobby", "match"].includes(stateOf(server));
export const isResting = (server) => ["stopped", "failed"].includes(stateOf(server));
export const isMoving = (server) => ["starting", "stopping"].includes(stateOf(server));
export const cannotGetOnline = (server) => isUp(server) && server.now.problem_code === "eugen";
export const isRestarting = (server) => server.doing === "restart" || Boolean(server.now.restarting);

// How many are in, or null when nobody can know: computer players are counted like people, and a fresh server has not reported yet.
export function playersIn(server) {
  if (!isUp(server)) return 0;
  if (server.now.players_known) return server.now.players;
  // The first report comes a few seconds after the lobby has opened. Nobody joins that fast.
  return !server.now.counts_ai && serverTime() / 1000 - server.now.since < 20 ? 0 : null;
}

export const changesOf = (server) => server.base ? differences(server.base, server.draft) : [];
export const isDirty = (server) => changesOf(server).length > 0;

// The settings a server is shown with: what runs, or for a resting one what Start would use, unsaved changes included.
export function facing(server) {
  if (isResting(server) && server.base && isDirty(server)) return { ...server.draft, serverName: server.draft.serverName.trim() || server.base.serverName };
  return server.shown || settingsFrom(null);
}
export const saved = (server) => server.base || server.shown || settingsFrom(null);
export const draft = (server) => server.draft || saved(server);
export const nameOf = (server) => saved(server).serverName || server.container || "Server " + server.port;

// ---------- answers ----------

const isPlain = (state) => !CANNOT_ACT.includes(state);

function takeTile(server, tile, askedAt) {
  server.self = Boolean(tile.self);
  if (tile.game_port != null) server.gamePort = tile.game_port;
  if (tile.container) server.container = tile.container;
  if (askedAt < server.changedAt) return;
  // Only the open server is asked for its full state, and that counts for more than a tile, which can be some seconds old. A tile also
  // gives up sooner: a WARHOST that takes three seconds is slow, and not silent.
  if (server !== page.current) server.silentSince = 0;
  else if (server.stateAskedAt && askedAt - server.stateAskedAt < 3 * EVERY && (isPlain(tile.state) || tile.state === "no_answer")) return;
  server.now = Object.fromEntries(LIVE.map((name) => [name, tile[name]]));
  if (tile.lobby && tile.lobby.map) server.shown = settingsFrom(tile.lobby);
}

function takeState(server, state, askedAt) {
  if (askedAt < server.changedAt || askedAt < server.stateAskedAt) return;
  const first = state.running || state.saved, second = state.saved;
  Object.assign(server, { full: state, stateAskedAt: askedAt, silentSince: 0, gamePort: state.ports.game, container: state.container || server.container });
  server.now = Object.fromEntries(LIVE.map((name) => [name, state[name]]));
  meetMods(state.mods);
  server.shown = settingsFrom(["stopped", "failed"].includes(state.state) ? second : first, state.mods);
  if (server.self) {
    page.host = state.host;
    page.updated = Boolean(page.version && state.versions.warhost && state.versions.warhost !== page.version);
  }
  takeSaved(server, settingsFrom(state.saved, state.mods), state.revision);
  if (server.uncertain && askedAt >= server.uncertain.at) {
    server.told = whatBecameOf(server);
    server.uncertain = null;
  }
}

// The state has been read again after a command whose answer got lost.
function whatBecameOf(server) {
  if (!server.sent || server.sent.turn !== server.uncertain.turn) return null; // it was no save, and the state itself says the rest
  if (!server.sent.arrived) return { title: "Your changes were not saved.", text: "WARHOST did not answer in time. It answers again now, and your changes are still here." };
  const rest = isDirty(server) ? " What the bar below still shows is not saved yet." : "", start = server.uncertain.what === "start" && isResting(server) ? " The server was not started." : "";
  return { title: "Your changes were saved after all.", text: "Only the answer got lost." + start + rest };
}

// New saved settings. What the owner has typed and not saved is never thrown away here.
function takeSaved(server, theirs, revision) {
  const old = !server.base && drafts.kept()[server.port];
  if (old && old.base && old.draft && old.draft.map) {
    try {
      if (!same(old.base, old.draft)) Object.assign(server, { base: old.base, draft: old.draft, rename: old.rename !== false });
    } catch (e) { /* kept by another version of this page */ }
  }
  if (server.sent && !server.sent.arrived && hasArrived(server.sent.base, server.sent.settings, theirs)) {
    // The owner's own save, whose answer is late or lost. What was typed since stays a change.
    server.sent.arrived = true;
    Object.assign(server, { draft: merged(server.sent.settings, server.draft, theirs), base: theirs, revision, conflict: null });
  } else if (!server.base || !isDirty(server) || same(server.draft, theirs)) {
    if (!server.base || !same(server.base, theirs) || !same(server.draft, theirs)) Object.assign(server, { base: theirs, draft: copyOf(theirs) });
    Object.assign(server, { revision, conflict: null });
  } else if (same(server.base, theirs)) {
    Object.assign(server, { revision, conflict: null });
  } else {
    server.conflict = { theirs, revision };
  }
}

// ---------- looking ----------

let timer = 0, lastAnswer = 0, visibleSince = 0, signedInAt = 0;
const onTheWay = new Set();

// One question at a time per address. Returns what `take` makes of the answer.
async function once(address, take, fail) {
  if (onTheWay.has(address)) return;
  onTheWay.add(address);
  const askedAt = performance.now();
  try {
    const answer = await get(address);
    heard();
    take(answer, askedAt);
  } catch (trouble) {
    if (!(trouble instanceof Trouble)) throw trouble;
    if (trouble.ours) heard();
    if (trouble.code === "sign_in" && askedAt >= signedInAt) leave(); // not when it was asked before the sign-in
    else fail(trouble, askedAt);
  } finally {
    onTheWay.delete(address);
  }
  if (!page.signedOut) tell();
}

function heard() {
  lastAnswer = performance.now();
  page.lost = page.waking = false;
}

const lookAtAll = () => once("/api/servers", (answer, askedAt) => {
  const ports = answer.servers.map((tile) => tile.port);
  for (const tile of answer.servers) {
    let server = serverAt(tile.port);
    if (!server) servers.push(server = newServer(tile.port));
    takeTile(server, tile, askedAt);
    if (isWaitedFor(server)) lookAt(server);
  }
  servers.sort((a, b) => a.port - b.port);
  for (const gone of servers.filter((server) => !ports.includes(server.port))) servers.splice(servers.indexOf(gone), 1);
  if (!servers.includes(page.current)) page.current = null;
}, () => {});

// Besides the open server, the full state is only worth a question while a tile is about to change, after an answer that got lost, or
// to put kept changes on it.
const isWaitedFor = (server) => server !== page.current && reachable(server) && (isMoving(server) || server.uncertain || (server.kept && !server.base));

export const lookAt = (server) => once("/api/s/" + server.port + "/state", (state, askedAt) => takeState(server, state, askedAt), (trouble) => {
  if (trouble.code === "offline" || server.silentSince) return;
  Object.assign(server, { silentSince: performance.now(), silentCode: trouble.code });
});

function look() {
  clearTimeout(timer);
  if (document.hidden || page.signedOut) return;
  timer = setTimeout(look, EVERY);
  const now = performance.now();
  if (!page.lost && now - lastAnswer > LOST_AFTER && now - visibleSince > 1500) { // only an answer ends this, see heard()
    Object.assign(page, { lost: true, waking: false });
    tell();
  }
  lookAtAll();
  if (page.current && !["older", "locked"].includes(page.current.now.state)) lookAt(page.current);
  if (page.current) checkMods(page.current);
}

// The page shows all mods of the lists, also those this server never had. So WARHOST asks Steam about them when somebody looks
// at the mods or needs another pack. The news comes with a later state.
function checkMods(server) {
  const now = performance.now(), isAsked = page.tab === "mods" || (server.base && server.draft.mods.some((id) => !isOn(server.base, id)));
  if (!isAsked || !reachable(server) || now - server.modsAskedAt < CHECK_MODS_EVERY) return;
  server.modsAskedAt = now;
  send(server, "check_mods").catch(() => { server.modsAskedAt = now - CHECK_MODS_EVERY + 2 * EVERY; }); // meanwhile the page has the versions of its lists
}

export function begin() {
  lastAnswer = visibleSince = performance.now();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    visibleSince = performance.now();
    page.waking = !page.lost && visibleSince - lastAnswer > LOST_AFTER;
    if (page.waking) tell();
    look();
  });
  look();
}

export function comeBack() { // after a sign-in. What was on the page before is old
  Object.assign(page, { signedOut: false, lost: false, waking: true });
  lastAnswer = signedInAt = performance.now();
  tell();
  look();
}

function leave() {
  clearTimeout(timer);
  page.signedOut = true;
  tell();
}

export async function signOut() {
  try {
    await post("/api/sign-out");
  } catch (trouble) {
    if (trouble.code !== "sign_in") { // the cookie is still good, and the next person at this computer would be in
      page.current.told = { title: "You are still signed in.", text: "WARHOST did not answer. Try again in a moment." };
      tell();
      return;
    }
  }
  leave();
}

// ---------- commands ----------

const send = (server, name, body) => post("/api/s/" + server.port + "/" + name, body, name === "restart" ? RESTART_SECONDS : undefined);

async function doing(server, what, work) {
  // A restart can take minutes to look its mods up, and Stop calls it off. Its own answer then means nothing any more.
  if (server.doing && !(server.doing === "restart" && what === "stop")) return false;
  const turn = server.turn += 1, isOver = () => server.turn !== turn;
  Object.assign(server, { doing: what, told: null });
  tell();
  try {
    await work();
    return !isOver();
  } catch (trouble) {
    if (!(trouble instanceof Trouble)) throw trouble;
    if (!isOver()) refused(server, what, trouble);
    return false;
  } finally {
    if (!isOver()) server.doing = null;
    if (!page.signedOut) {
      tell();
      lookAtAll();
    }
  }
}

// The answer to a command is the new state. Any look that was asked for earlier is out of date.
function took(server, state) {
  heard();
  server.changedAt = performance.now();
  takeState(server, state, server.changedAt);
}

function refused(server, what, trouble) {
  if (trouble.ours) heard();
  if (!UNCERTAIN.includes(trouble.code) && server.sent && server.sent.turn === server.turn) server.sent = null;
  if (trouble.code === "sign_in") {
    leave();
  } else if (UNCERTAIN.includes(trouble.code)) {
    server.uncertain = { what, turn: server.turn, at: performance.now() };
    server.told = { title: "WARHOST did not answer in time.", text: "Nobody knows yet whether this worked, so the page looks at the server again first." };
    lookAt(server);
  } else if (trouble.code === "changed_elsewhere") {
    lookAt(server); // shows what is different, see takeSaved
  } else {
    server.told = trouble.code === "mod" ? { title: "The restart was not made.", text: "WARHOST could not read one of the mods on Steam, so the server goes on as it is. What you saved is kept.", details: trouble.message }
      : { title: "That did not work.", text: trouble.message };
    lookAt(server);
  }
}

export const start = (server) => {
  server.startedAt = Date.now();
  return doing(server, "start", async () => took(server, await send(server, "start")));
};
export const stop = (server) => doing(server, "stop", async () => took(server, await send(server, "stop", { when: "now" })));
export const stopWhenEmpty = (server) => doing(server, "drain", async () => took(server, await send(server, "stop", { when: "empty" })));
export const keepRunning = (server) => doing(server, "keep", async () => took(server, await send(server, "keep_running")));
export const restart = (server) => doing(server, "restart", async () => took(server, await send(server, "restart")));
export const restartWhenEmpty = (server) => doing(server, "wait", async () => took(server, await send(server, "restart", { when: "empty" })));

export function check(server) {
  server.mistakes = mistakesIn(server.draft, server.base);
  return !Object.keys(server.mistakes).length;
}

// Saves first and pins then, because only a save tells whether somebody else was faster.
export async function save(server, andStart) {
  mendRule(server.draft);
  const wanted = copyOf(server.draft), before = server.base, write = async (stored, name, body) => {
    server.sent = { base: server.base, settings: stored, arrived: false, turn: server.turn };
    settle(server, await send(server, name, body), stored);
  };
  if (andStart) server.startedAt = Date.now();
  return doing(server, andStart ? "start" : "save", async () => {
    if (!sameLobby(before, wanted)) {
      await write({ ...copyOf(wanted), pins: before.pins }, "save", { lobby: lobbyFrom(wanted), revision: server.revision });
    }
    for (const id of wanted.mods) {
      const pin = wanted.pins[id] || null;
      if ((before.pins[id] || null) === pin) continue;
      const stored = copyOf(server.base);
      if (pin) stored.pins[id] = pin;
      else delete stored.pins[id];
      await write(stored, "mod", pin ? { id, mode: "pin", version: pin } : { id, mode: "follow" });
    }
    if (andStart) took(server, await send(server, "start"));
  });
}

// `stored` is what this step wrote. The answer is the new base, and whatever else is in the draft stays a change:
// pins that are sent next, and what was typed while the save was on its way.
function settle(server, state, stored) {
  const base = settingsFrom(state.saved, state.mods);
  Object.assign(server, { draft: merged(stored, server.draft, base), base, sent: null });
  took(server, state);
}

export function undo(server) {
  Object.assign(server, { draft: copyOf(server.base), sent: null, mistakes: {}, modSaid: null, showAll: false, rename: true });
}

// Somebody else has saved too. "Mine" puts the owner's own changes on top of theirs, and still has to be saved.
export function settleConflict(server, whose) {
  const { theirs, revision } = server.conflict;
  Object.assign(server, { draft: whose === "mine" ? merged(server.base, server.draft, theirs) : copyOf(theirs), base: theirs, revision, conflict: null, sent: null, mistakes: {} });
}

// A server whose container is gone for good.
export async function forget(server) {
  await post("/api/forget", { port: server.port }).catch(() => {});
  page.current = null;
  lookAtAll();
}

export function keepDrafts() {
  const open = {};
  for (const server of servers) {
    if (server.base && isDirty(server)) open[server.port] = { base: server.base, draft: server.draft, rename: server.rename };
  }
  // A server that has not answered yet since the reload keeps what was stored for it.
  for (const [port, old] of Object.entries(drafts.kept())) {
    const server = serverAt(+port);
    if (!server || !server.base) open[port] = old;
  }
  drafts.keep(open);
}
