// What WARHOST would answer. docs/ARCHITECTURE.md, "WebUI backend", has the addresses, and docs/CONTROL.md every field.
import { EXAMPLE, NEWER } from "./evenings.js";
import { aiPlayers, catchUp, countsAi, isThere, isUp, keepRunning, newServer, restart, restartWhenEmpty, start, stop, stopWhenEmpty } from "./server.js";

const refusal = (status, code, sentence) => [status, { ok: false, error: sentence, error_code: code }];
const seconds = (time) => Math.floor(time / 1000);

// Returns [status, body]. `address` is what comes after /api/, `body` what the page sends, and `pause` waits some milliseconds.
export async function answerFor(machine, address, body, pause) {
  const time = Date.now(), { servers } = machine;
  for (const server of servers) catchUp(server, time);
  if (address === "hello") return [200, { warhost: machine.version, port: 11400, password: false }];
  if (address === "servers") {
    return [200, { ok: true, servers: servers.map((server) => tileOf(machine, server)), layout: "many", folder: "", left_out: [], strays: [], others: [],
      page: 11400, ...container(machine) }];
  }
  const [, port, command] = /^s\/(\d+)\/(\w+)$/.exec(address) || [], server = servers.find((one) => one.port === +port);
  if (!server) return refusal(404, "unknown_server", "WARHOST has no server on that game port.");
  if (!isThere(server) && !["state", "create"].includes(command)) return refusal(422, "not_set_up", "There is no server on this game port that WARHOST could do this with.");
  return await (COMMANDS[command] || (() => null))(server, body, time, pause, machine) || [200, stateOf(machine, server)];
}

const NOBODY_KNOWS = "With computer players WARHOST cannot tell when everyone has left. Do it now, or later when you know that nobody is in.";

// Each returns a refusal, or nothing when all is well. The answer is the new state then.
const COMMANDS = {
  create(server, body, time, pause, { servers }) {
    if (server.problem) return refusal(422, server.code, server.problem);
    if (server.state === "empty") Object.assign(server, newServer(servers.indexOf(server), structuredClone(EXAMPLE), { state: "stopped", example: true }, time));
    return null;
  },
  about(server, { nickname = server.nickname, auto_start = server.autoStart }) {
    Object.assign(server, { nickname: nickname.trim(), autoStart: auto_start });
    return null;
  },
  start: (server, body, time) => { start(server, time); },
  keep_running: (server, body, time) => { keepRunning(server, time); },
  stop(server, { when }, time) {
    if (when !== "empty") {
      stop(server, time);
      return null;
    }
    if (countsAi(server)) return refusal(422, "counts_ai", NOBODY_KNOWS);
    stopWhenEmpty(server, time);
    return null;
  },
  // Answers once the old server goes down, or at once when it is to wait for the last player.
  async restart(server, { when }, time, pause) {
    if (when === "empty") {
      if (countsAi(server)) return refusal(422, "counts_ai", NOBODY_KNOWS);
      restartWhenEmpty(server, time);
      return null;
    }
    restart(server, time);
    while (isUp(server) && server.restarting) {
      await pause(100);
      catchUp(server, Date.now());
    }
    return server.restarting || server.state === "starting" ? null : refusal(422, "called_off", "The restart was called off, because the server was stopped.");
  },
  save(server, { lobby, revision }) {
    if (revision !== String(server.revision)) return refusal(409, "changed_elsewhere", "Somebody else has changed these settings.");
    if (!lobby.serverName.trim()) return refusal(422, "", "Server name is empty.");
    const { players, team, minPlayers, setup, other } = server.saved;
    Object.assign(server, { example: false, saved: { ...lobby, other: lobby.setup === setup ? other : { players, team, minPlayers } } });
    server.revision += 1;
    return null;
  },
  check_mods: () => null, // the example knows them all
  mod(server, { id, mode, version }) {
    if (mode === "pin") server.pins[id] = version;
    else delete server.pins[id];
    server.revision += 1;
    return null;
  },
};

// ---------- the state ----------

const withAi = (lobby) => lobby && { ...lobby, ai: aiPlayers(lobby) };

// What is the same for every server.
const container = ({ lists, version }) => ({ address: "192.168.1.50", host: "unraid", container: "WARHOST",
  versions: { warhost: version, game: Number(lists.game.version), game_name: lists.game.update } });

function stateOf(machine, server) {
  const isReal = isThere(server), up = isUp(server), ai = countsAi(server), mods = isReal ? modsOf(machine.lists, server) : [];
  const looked = Date.now() - Date.now() % (30 * 60000) - 4 * 60000;
  return {
    ok: true, state: server.state, nickname: server.nickname, auto_start: server.autoStart, example: server.example,
    since: seconds(server.since), step: server.step, restarting: server.restarting,
    problem: server.problem, problem_code: server.code, problem_mod: "", starts_again_at: null,
    stops_when_empty: server.leaving, restarts_when_empty: up && !ai && !server.leaving && (server.waiting || mods.some((mod) => mod.pending)), restart_asked: server.waiting, address_changed: false,
    players: ai ? aiPlayers(server.running) : server.players, players_known: up && !ai, counts_ai: ai,
    matchmaking: !up ? "unknown" : server.code === "eugen" ? "failing" : "connected",
    running: withAi(server.running), saved: isReal ? withAi(server.saved) : null, revision: isReal ? String(server.revision) : "", unsaved_note: "",
    mods, last_mod_check: isReal ? seconds(looked) : null, ports: { game: server.port, page: 11400 }, ...container(machine),
  };
}

function modsOf(lists, server) {
  const listed = [...lists.groups.filter((group) => group.modList).map((group) => ({ ...group, kind: "maps" })), ...lists.mods.map((mod) => ({ ...mod, kind: "mod" }))];
  const found = listed.map(({ name, author, kind, modList, builtFor }) => {
    const [id, version] = modList.split("/");
    return { id, name, author, kind, built_for: Number(builtFor) || null, latest: Number(version) + (NEWER[id] || 0) };
  });
  // The versions a server runs with are looked up once, at its start.
  if (server.running && !server.versions) {
    server.versions = Object.fromEntries(found.filter(({ id }) => server.running.mods.includes(id)).map(({ id, latest }) => [id, server.pins[id] || latest - server.behind]));
  }
  return found.map((mod) => {
    const pinned = server.pins[mod.id] || null, running = server.versions && server.versions[mod.id] || null, on = server.saved.mods.includes(mod.id);
    return { ...mod, on, mode: pinned ? "pin" : "follow", pinned, running, pending: Boolean(running && on && !pinned && running !== mod.latest),
      checked: seconds(server.since), note: "" };
  });
}

// ---------- the short form ----------

const ON_A_TILE = ["state", "nickname", "auto_start", "example", "since", "step", "restarting", "problem", "problem_code", "starts_again_at",
  "players", "players_known", "counts_ai", "stops_when_empty", "restarts_when_empty"];

function tileOf(machine, server) {
  const state = stateOf(machine, server);
  return { port: server.port, ...Object.fromEntries(ON_A_TILE.map((name) => [name, state[name]])), lobby: state.running || state.saved || {} };
}
