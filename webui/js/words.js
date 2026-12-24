// The words, the symbol and the button for every state a server can be in. The tiles and the strip use the same ones.
import { serverTime } from "./api.js";
import { people } from "./dom.js";
import { cannotGetOnline, facing, isDirty, isRestarting, isUp, page, playersIn, stateOf } from "./servers.js";

const STEPS = ["mods", "starting", "opening"];
export const STEP_WORDS = ["Checking mods", "Starting the game", "Opening the lobby"];
// After Start the same button does nothing for this long, so an impatient second tap does not stop the server again.
export const CALM = 2500;

// In Unraid a server is found on the Docker page. Elsewhere there is only Docker itself.
export const place = () => page.host === "docker" ? "Docker" : "Unraid";
export const dockerPage = () => page.host === "docker" ? "in Docker" : "on Unraid's Docker page";

// "at 12:39 PM", and with its day when that was not today: servers are off for days.
export function momentOf(seconds) {
  const then = new Date(seconds * 1000), time = "at " + then.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return then.toDateString() === new Date(serverTime()).toDateString() ? time : "on " + then.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + time;
}
// For what happens within a minute or so.
export const secondOf = (seconds) => new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });

const matchMinutes = (server) => Math.max(0, Math.floor((serverTime() / 1000 - server.now.since) / 60));
export const stepOf = (server) => Math.max(0, STEPS.indexOf(server.doing === "start" ? "mods" : server.now.step));

// "2 of 6", or with computer players in the count only what is certain.
function seatWords(server, most) {
  const inside = playersIn(server);
  return inside === null ? server.now.counts_ai ? "Up to " + most + " with AI" : "Up to " + most : inside + " of " + most;
}

// Who is still in on a server that stops when everyone has left.
export function stillIn(server) {
  const inside = playersIn(server);
  return inside === null ? "Not counted right now" : people(inside) + " still in";
}

// { word, sub, long, tail, glyph, look, seats }
//   sub    second line on a tile          long   second line in the strip       tail   more for the strip on wide screens
//   look   live, busy, bad or away: how the foot of a tile is drawn             seats  how many are in, only while running
export function wordsOf(server) {
  const { now } = server, most = facing(server).players, inside = playersIn(server);
  const words = (word, glyph, look, sub = "", long = sub, tail = "") => ({ word, glyph, look, sub, long, tail });
  switch (stateOf(server)) {
    case "stopped": return words("Stopped", "g-stopped", "", "", "", "Ready when you are");
    case "starting": return words("Starting", "g-starting", "busy", STEP_WORDS[stepOf(server)], STEP_WORDS[stepOf(server)], ", step " + (stepOf(server) + 1) + " of 3");
    case "stopping": return words("Stopping", "g-stopping", "busy", "", isRestarting(server) ? "Then it starts again" : "Takes a second or two");
    case "failed": {
      const crashed = now.problem_code === "ended";
      if (now.starts_again_at) return crashed ? words("Problem", "g-problem", "bad", "Starts again soon", "Starts again at " + secondOf(now.starts_again_at))
        : words("Problem", "g-problem", "bad", "Waits to start", "It starts by itself once it can");
      return crashed ? words("Problem", "g-problem", "bad", "Ended by itself", "The game server ended by itself") : words("Problem", "g-problem", "bad", "Did not start", "It could not start");
    }
    case "away": return words("Switched off", "g-away", "away", "Start it in " + place(), "In " + place());
    case "older": return words("Older WARHOST", "g-older", "away", "Update it in " + place());
    case "locked": return words("Locked", "g-locked", "away", "Has its own password");
    case "asking": return words("Asking", "g-asking", "away", "", "Waiting for its first answer");
    case "no_answer": return words("No answer", "g-silent", "away", "WARHOST is silent", "WARHOST does not answer there");
    case "no_contact": return words("No contact", "g-silent", "away", "", "This page has lost contact");
  }
  const seats = seatWords(server, most), match = stateOf(server) === "match";
  if (cannotGetOnline(server)) return { ...words("Problem", "g-problem", "bad", "Can't get online", "Nobody can find it"), seats };
  if (isRestarting(server)) return { ...words(match ? "In a match" : "In lobby", "g-starting", "live", "Restarting", "Looks at the new setup, then restarts"), seats };
  if (now.stops_when_empty) return { ...words(match ? "In a match" : "In lobby", "g-drain", "live", "Stops when empty", "Stops when everyone has left"), seats };
  if (match) return { ...words("In a match", "g-match", "live", matchMinutes(server) + " min", matchMinutes(server) + " min in"), seats };
  const full = inside !== null && inside >= most;
  return { ...words("In lobby", "g-lobby", "live", full ? "Full" : "", full ? "Full, nobody else can join" : "People can join"), seats };
}

// One button per server, and what it does depends only on the state. `off` cannot be pressed, `soon` will be in a moment.
export function mainAct(server) {
  const state = stateOf(server);
  if (["away", "older", "locked", "no_answer", "asking", "no_contact"].includes(state)) return null;
  if (server.uncertain) return { key: "wait", word: "Checking", glyph: "g-play", off: true };
  if (state === "stopping") return { key: "wait", word: isRestarting(server) ? "Restarting" : "Stopping", glyph: "g-stop", off: true };
  if (!isUp(server) && state !== "starting") {
    // After a reload the changes that are not saved come with the first full state.
    if (server.kept && !server.base) return { key: "wait", word: "Start", glyph: "g-play", off: true };
    // Never start an old setup in silence while a new one waits to be saved.
    return { key: "start", word: server.base && isDirty(server) ? "Save and start" : "Start", glyph: "g-play", off: Boolean(server.doing || server.conflict) };
  }
  if (server.now.stops_when_empty && state !== "starting") return { key: "keep", word: "Keep running", glyph: "g-play", off: Boolean(server.doing) };
  return { key: "stop", word: "Stop", glyph: "g-stop", soon: Date.now() - server.startedAt < CALM || Boolean(server.doing && server.doing !== "restart") };
}
