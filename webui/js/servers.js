// What the page knows of each server, asking for news every two seconds, and sending what the owner wants.
// No drawing here: whoever draws calls onNews and looks at `page` and `servers`.
import { UNCERTAIN, Trouble, get, post, serverTime } from "./api.js";
import { meetMods } from "./catalog.js";
import * as drafts from "./drafts.js";
import { copyOf, differences, hasArrived, isOn, lobbyFrom, mendRule, merged, mistakesIn, same, sameLobby, settingsFrom } from "./settings.js";

const EVERY = 2000; // milliseconds between two looks
const LOST_AFTER = 6000; // without any answer. A page server that starts again is back sooner, and one whose PID 1 is silent still answers
const SILENT_AFTER = 4000; // the same for PID 1, while the page itself still answers
const CHECK_MODS_EVERY = 60000; // while the mods matter. WARHOST itself asks Steam far less often
const RESTART_SECONDS = 345; // with new mods the answer to a restart can take that long, see docs/CONTROL.md

export const page = {
  current: null, // the server on show
  tab: "maps",
  question: null, // { server, kind }, see question.js
  password: false, // whether the page has one, so whether "Sign out" makes sense
  signedOut: false,
  lost: false, // nothing has answered for a while, so nothing on the page is live
  silent: false, // the page's own server answers, and the part that runs the game servers does not
  waking: false, // the tab was in the background, and its numbers are old until the first answer
  version: "", // of the WARHOST this page came from
  updated: false, // that WARHOST is a newer one now
  zones: true, // whether zones are drawn on the server's own sheet and in the large view
  naming: null, // the server whose name field gets the focus as soon as it is drawn, see actions.js
  // About the container, from the top of /api/servers. docs/CONTROL.md has what they mean.
  host: "", container: "", layout: "many", folder: "", leftOut: [], strays: [], others: [],
};
export const servers = [];

let tell = () => {};
export const onNews = (listener) => { tell = listener; };

// `port` is the game port, and WARHOST knows a server by it. An empty slot is one of the servers, too.
const newServer = (port) => ({
  port,
  now: { state: "asking" }, // the live part of the last answer: state, since, players and so on
  shown: null, // settings a tile shows: what runs, or what is saved when nothing runs
  full: null, // the last full state
  changedAt: 0, stateAskedAt: 0, silentSince: 0, // when questions were asked, to tell old answers from new ones
  turn: 0, doing: null, // the command on its way: create, start, stop, drain, keep, restart, wait, save
  startedAt: 0, pressedAt: 0,
  base: null, revision: "", draft: null, // saved settings the changes were made to, and those settings with the changes
  conflict: null, // { theirs, revision } when somebody else saved something in the meantime
  told: null, // { title, text } to show above the maps
  uncertain: null, // { what, turn, at } of the command whose answer never came. Nothing is offered until the state has been read again
  sent: null, // { base, settings, arrived, turn } of the last save, to know it again when its answer gets lost
  kept: Boolean(drafts.kept()[port]), // whether this tab has changes for it from before a reload
  modsAskedAt: -Infinity,
  mistakes: {}, rename: true, showAll: false, modSaid: null, wrongName: false,
  toldExample: false, // the owner was sent to the name field once, so the next Start starts the example as it is
  about: { nickname: "", auto_start: false }, aboutAt: 0, // as WARHOST has them, and when it last answered to a change of them
  wish: {}, isSending: false, // those the owner has changed and WARHOST has not confirmed, and whether a question about them is on its way
  unsure: null, // { sent, at } of a wish whose answer never came
  justSaved: "", // "nickname" or "auto_start", to be said once
});

export const serverAt = (port) => servers.find((server) => server.port === port);

// ---------- what a server is right now ----------

const LIVE = ["state", "example", "since", "step", "restarting", "problem", "problem_code", "starts_again_at", "stops_when_empty", "restarts_when_empty",
  "players", "players_known", "counts_ai", "matchmaking"];
const live = (answer) => Object.fromEntries(LIVE.map((name) => [name, answer[name]]));

// An empty slot, and one whose server WARHOST must leave alone. Nothing can be started, stopped or saved there.
export const isEmpty = (server) => server.now.state === "empty";
export const isClosed = (server) => server.now.state === "closed";
// Every server that is set up, for the counts. A closed one has its settings somewhere, so it is one of them.
export const setUp = () => servers.filter((server) => !isEmpty(server));

// The state in one word. A command on its way counts as done, so that a button answers at once.
export function stateOf(server) {
  if (page.lost) return "no_contact";
  if (server.now.state === "asking") return "asking";
  // The page's own server knows an empty slot also without PID 1, and says so. Nothing could be set up there, though.
  if ((server.silentSince && performance.now() - server.silentSince > SILENT_AFTER) || (page.silent && (isEmpty(server) || isClosed(server)))) return "no_answer";
  if (server.doing === "start") return "starting";
  if (server.doing === "stop") return "stopping";
  return server.now.state;
}
export const reachable = (server) => !["empty", "closed", "asking", "no_answer", "no_contact"].includes(stateOf(server));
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
// Nickname and Auto start as the page shows them. What the owner wants counts from the first moment on.
export const aboutOf = (server) => ({ ...server.about, ...server.wish });
// What this page calls a server. Players never see the nickname, so what is meant for them has publicName.
export const nameOf = (server, settings = saved(server)) => isEmpty(server) ? "Empty slot" : aboutOf(server).nickname || settings.serverName || "Server on port " + server.port;
export const publicName = (server) => saved(server).serverName;

// ---------- answers ----------

function takeContainer(answer) {
  Object.assign(page, { host: answer.host, container: answer.container || "", layout: answer.layout, folder: answer.folder || "",
    leftOut: answer.left_out || [], strays: answer.strays || [], others: answer.others || [],
    updated: Boolean(page.version && answer.versions.warhost && answer.versions.warhost !== page.version) });
}

function takeTile(server, tile, askedAt) {
  if (tile.state !== "no_answer") takeAbout(server, tile, askedAt); // without PID 1 a tile is what the page's own server remembers
  if (askedAt < server.changedAt) return;
  // Only the open server is asked for its full state, and that counts for more than a tile, which can be some seconds old.
  if (server !== page.current) server.silentSince = 0;
  else if (server.stateAskedAt && askedAt - server.stateAskedAt < 3 * EVERY) return;
  server.now = live(tile);
  if (tile.lobby && tile.lobby.map) server.shown = settingsFrom(tile.lobby);
  if (isGone(tile)) clear(server);
}

function takeState(server, state, askedAt) {
  if (askedAt < server.changedAt || askedAt < server.stateAskedAt) return;
  takeAbout(server, state, askedAt);
  Object.assign(server, { stateAskedAt: askedAt, silentSince: 0, now: live(state) });
  page.silent = false;
  if (isGone(state)) clear(server);
  if (state.saved) {
    server.full = state;
    meetMods(state.mods);
    server.shown = settingsFrom(["stopped", "failed"].includes(state.state) ? state.saved : state.running || state.saved, state.mods);
    takeSaved(server, settingsFrom(state.saved, state.mods), state.revision);
  }
  if (server.uncertain && askedAt >= server.uncertain.at) {
    server.told = whatBecameOf(server) || aboutAField(server);
    server.uncertain = null;
  }
}

// A slot that is free has no server any more, and its next one starts from the beginning. With a problem the settings folder may only be
// out of reach, for example before the array has started, and then unsaved changes must stay.
const isGone = (answer) => answer.state === "empty" && !answer.problem;
const clear = (server) => Object.assign(server, { shown: null, full: null, base: null, revision: "", draft: null, conflict: null, sent: null, kept: false,
  mistakes: {}, modSaid: null, wrongName: false, toldExample: false });

// The notice that a nickname or Auto start was not kept, if there is one. It has nothing to do with saving and starting.
const aboutAField = (server) => server.told && server.told.field ? server.told : null;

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
  const ports = answer.servers.map((tile) => tile.port), silent = answer.servers.some((tile) => tile.state === "no_answer");
  takeContainer(answer);
  // This question gives up sooner than the one about the open server. A PID 1 that takes three seconds is slow, and not silent.
  if (silent && page.current && page.current.stateAskedAt && askedAt - page.current.stateAskedAt < 3 * EVERY) return;
  page.silent = silent;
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
const isWaitedFor = (server) => server !== page.current && (server.uncertain || (reachable(server) && (isMoving(server) || (server.kept && !server.base))));

export const lookAt = (server) => once("/api/s/" + server.port + "/state", (state, askedAt) => takeState(server, state, askedAt), (trouble) => {
  // A server that WARHOST does not know leaves with the next look at all of them.
  if (["offline", "unknown_server"].includes(trouble.code) || server.silentSince) return;
  server.silentSince = performance.now();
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
  if (page.current) {
    lookAt(page.current);
    checkMods(page.current);
  }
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
  servers.forEach(sendWishes); // a nickname that was typed when the sign-in had run out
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
    // The bar below shows what is different, see takeSaved. It only does so for the server on show.
    if (server !== page.current) server.told = { title: "Nothing was saved or started.", text: "Somebody else changed this server while you did. Open it to choose which changes count." };
    lookAt(server);
  } else {
    server.told = trouble.code === "mod" ? { title: "The restart was not made.", text: "WARHOST could not read one of the mods on Steam, so the server goes on as it is. What you saved is kept.", details: trouble.message }
      : { title: "That did not work.", text: trouble.message };
    lookAt(server);
  }
}

export const create = (server) => doing(server, "create", async () => took(server, await send(server, "create")));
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

// One step of a save. `stored` is what the server has after it.
async function write(server, stored, name, body) {
  server.sent = { base: server.base, settings: stored, arrived: false, turn: server.turn };
  settle(server, await send(server, name, body), stored);
}

// The name alone. Everything else that is not saved stays a change.
export function saveName(server) {
  mendRule(server.draft);
  const stored = { ...copyOf(server.base), serverName: server.draft.serverName };
  mendRule(stored);
  return doing(server, "save", () => write(server, stored, "save", { lobby: lobbyFrom(stored), revision: server.revision }));
}

// Saves first and pins then, because only a save tells whether somebody else was faster.
export async function save(server, andStart) {
  mendRule(server.draft);
  const wanted = copyOf(server.draft), before = server.base;
  if (andStart) server.startedAt = Date.now();
  return doing(server, andStart ? "start" : "save", async () => {
    if (!sameLobby(before, wanted)) {
      await write(server, { ...copyOf(wanted), pins: before.pins }, "save", { lobby: lobbyFrom(wanted), revision: server.revision });
    }
    for (const id of wanted.mods) {
      const pin = wanted.pins[id] || null;
      if ((before.pins[id] || null) === pin) continue;
      const stored = copyOf(server.base);
      if (pin) stored.pins[id] = pin;
      else delete stored.pins[id];
      await write(server, stored, "mod", pin ? { id, mode: "pin", version: pin } : { id, mode: "follow" });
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
  Object.assign(server, { draft: whose === "mine" ? merged(server.base, server.draft, theirs) : copyOf(theirs), base: theirs, revision, conflict: null, sent: null, mistakes: {}, told: aboutAField(server) });
}

// ---------- nickname and Auto start ----------
// WARHOST keeps both at once, and they never touch the game server. So they have nothing to do with Save, with changes that are not saved,
// or with a command that is on its way. Until the answer is there the page shows what the owner wants.

export function change(server, field, value) {
  server.wish[field] = value;
  if (server.told && server.told.field) server.told = null;
  tell();
  sendWishes(server);
}

// One question at a time, so that of several quick changes the last one wins.
async function sendWishes(server) {
  if (server.isSending) return;
  server.isSending = true;
  while (Object.keys(server.wish).length && !page.signedOut) {
    const sent = { ...server.wish };
    server.unsure = null;
    try {
      const state = await send(server, "about", sent);
      heard();
      server.aboutAt = performance.now();
      takeAbout(server, state, server.aboutAt);
      settleWish(server, sent, true);
    } catch (trouble) {
      if (!(trouble instanceof Trouble)) throw trouble;
      if (trouble.ours) heard();
      if (trouble.code === "sign_in") {
        leave(); // the wish goes out after the sign-in
      } else if (UNCERTAIN.includes(trouble.code)) {
        server.unsure = { sent, at: performance.now() };
        lookAt(server);
        break;
      } else {
        settleWish(server, sent, false, trouble.message);
      }
    }
    if (!page.signedOut) tell();
  }
  server.isSending = false;
}

// A change made while this one was on its way stays a wish, and goes out next.
function settleWish(server, sent, isSaved, why) {
  for (const [field, value] of Object.entries(sent)) {
    if (server.wish[field] !== value) continue;
    delete server.wish[field];
    if (isSaved) server.justSaved = field;
    else server.told = { field, title: field === "nickname" ? "The nickname was not saved." : "Auto start was not changed.", text: why };
  }
}

function takeAbout(server, answer, askedAt) {
  if (askedAt < server.aboutAt) return;
  server.about = { nickname: answer.nickname || "", auto_start: Boolean(answer.auto_start) };
  if (!server.unsure || askedAt < server.unsure.at) return;
  // The answer to a change got lost. What WARHOST has now tells what became of it.
  const { sent } = server.unsure, isThere = (field) => server.about[field] === sent[field], fields = Object.keys(sent);
  server.unsure = null;
  settleWish(server, Object.fromEntries(fields.filter(isThere).map((field) => [field, sent[field]])), true);
  settleWish(server, Object.fromEntries(fields.filter((field) => !isThere(field)).map((field) => [field, sent[field]])), false, "WARHOST did not answer in time, so it is as it was before. Try again.");
  sendWishes(server); // what the owner has changed since then has not been sent yet
}

export function keepDrafts() {
  const open = {};
  for (const server of servers) {
    if (server.base && isDirty(server)) open[server.port] = { base: server.base, draft: server.draft, rename: server.rename };
  }
  // A server that has not answered yet since the reload keeps what was stored for it.
  for (const [port, old] of Object.entries(drafts.kept())) {
    const server = serverAt(+port);
    if (!server || (server.kept && !server.base)) open[port] = old;
  }
  drafts.keep(open);
}
