// One example server, as a plain object that can be stored, and what happens to it as time goes by.
// There are no timers: before anybody looks at a server, catchUp() lets everything happen that is due by then.

const SECOND = 1000, MINUTE = 60 * SECOND;
const MATCH_WITHOUT_LIMIT = 90 * MINUTE;
const between = (low, high) => (low + Math.random() * (high - low)) * SECOND;

export const isUp = (server) => server.state === "lobby" || server.state === "match";
export const countsAi = (server) => isUp(server) && server.running.setup === "pve";
export const aiPlayers = (lobby) => Math.min(lobby.players, 19); // Eugen's server keeps one place of 20 free

// Whether there is a server on that game port that WARHOST may do something with.
export const isThere = (server) => !["empty", "closed"].includes(server.state);

// `now` is an entry of EVENINGS, or nothing for a stopped server.
export function newServer(number, lobby, now = { state: "stopped" }, time, nickname = "") {
  const example = Boolean(now.example);
  const server = { port: 10400 + number, nickname: isThere(now) ? nickname : "", autoStart: isThere(now) && !example && number < 2, example, saved: lobby, pins: {}, revision: 1,
    running: null, behind: 0, versions: null, players: 0, next: null, nextAt: null, visitAt: null };
  turn(server, now.state, time - (now.minutes || 0) * MINUTE);
  if (now.state === "starting") begin(server, time);
  if (isUp(server)) {
    Object.assign(server, { running: structuredClone(lobby), players: now.players, behind: now.behind || 0 });
    server.visitAt = server.state === "match" ? endOfMatch(server) : now.code === "eugen" ? null : time + between(5, 9);
  }
  return Object.assign(server, { problem: now.problem || "", code: now.code || "" });
}

function turn(server, state, at) {
  Object.assign(server, { state, since: at, step: "", problem: "", code: "", leaving: false, waiting: false, restarting: false, next: null, nextAt: null, visitAt: null });
}
const plan = (server, next, at) => Object.assign(server, { next, nextAt: at });

export function catchUp(server, time) {
  for (;;) {
    const step = server.nextAt ?? Infinity, visit = server.visitAt ?? Infinity;
    if (Math.min(step, visit) > time) return;
    if (step <= visit) STEPS[server.next](server, step);
    else somebodyMoves(server, visit);
  }
}

// ---------- starting and stopping ----------

const STEPS = {
  runGame(server, at) {
    server.step = "starting";
    plan(server, "openLobby", at + 4 * SECOND);
  },
  openLobby(server, at) {
    server.step = "opening";
    plan(server, "open", at + 2 * SECOND);
  },
  open(server, at) {
    turn(server, "lobby", at);
    server.players = 0;
    server.visitAt = at + between(7, 12);
  },
  goDown(server, at) {
    turn(server, "stopping", at);
    server.restarting = true;
    plan(server, "begin", at + 1.5 * SECOND);
  },
  begin: (server, at) => begin(server, at),
  rest(server, at) {
    turn(server, "stopped", at);
    server.running = server.versions = null;
  },
};

function begin(server, at) {
  turn(server, "starting", at);
  server.example = false;
  Object.assign(server, { step: "mods", running: structuredClone(server.saved), behind: 0, versions: null, players: 0 });
  plan(server, "runGame", at + (server.saved.mods.length ? 3 : 1) * SECOND);
}

export function start(server, time) {
  if (server.state === "stopped" || server.state === "failed") begin(server, time);
}

export function stop(server, time) {
  if (server.state === "stopped" || server.state === "failed") {
    STEPS.rest(server, time);
    return;
  }
  turn(server, "stopping", time);
  plan(server, "rest", time + 1.5 * SECOND);
}

// The new settings are looked at while the server still runs.
export function restart(server, time) {
  if (!isUp(server)) {
    start(server, time);
    return;
  }
  server.restarting = true;
  plan(server, "goDown", time + 2 * SECOND);
}

export function stopWhenEmpty(server, time) {
  if (!server.players) {
    stop(server, time);
    return;
  }
  Object.assign(server, { leaving: true, waiting: false, visitAt: time + between(3, 5) });
}

export function restartWhenEmpty(server, time) {
  if (!isUp(server) || !server.players) {
    restart(server, time);
    return;
  }
  Object.assign(server, { leaving: false, waiting: true, visitAt: time + between(3, 5) });
}

export function keepRunning(server, time) {
  if (!server.leaving && !server.waiting) return;
  server.leaving = server.waiting = false;
  server.visitAt = server.state === "match" ? Math.max(endOfMatch(server), time + MINUTE) : time + between(8, 15);
}

// ---------- people ----------

const endOfMatch = (server) => server.since + (server.running.timeLimit * SECOND || MATCH_WITHOUT_LIMIT) + 5 * MINUTE;

function somebodyMoves(server, at) {
  const most = server.running.players;
  if (server.leaving || server.waiting) {
    // Quicker than in real life, so that somebody who only looks around sees the server stop.
    server.players -= Math.min(server.players, Math.ceil(most / 6));
    if (server.players) server.visitAt = at + between(2, 4);
    else if (server.leaving) stop(server, at);
    else {
      Object.assign(server, { waiting: false, visitAt: null });
      restart(server, at);
    }
  } else if (server.state === "match") {
    const stay = Math.ceil(server.players / 2);
    turn(server, "lobby", at);
    Object.assign(server, { players: stay, visitAt: at + between(8, 15) });
  } else if (countsAi(server) || server.players >= most) {
    const { players, next, nextAt, restarting } = server;
    turn(server, "match", at);
    Object.assign(server, { players, next, nextAt, restarting, visitAt: endOfMatch(server) });
  } else {
    const some = Math.ceil(Math.random() * most / 6), comes = server.players < 2 || Math.random() < .65;
    server.players = Math.min(most, server.players + (comes ? some : -Math.min(some, server.players - 1)));
    server.visitAt = at + (server.players >= most ? between(15, 25) : between(8, 20));
  }
}
