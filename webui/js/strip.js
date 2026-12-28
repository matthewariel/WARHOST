// The bar that never leaves the screen: the open server, how it is, and one large Start or Stop.
import { byId, calmMotion, glyph, h, setText } from "./dom.js";
import { mapOf } from "./catalog.js";
import { facing, isClosed, isDirty, isEmpty, isResting, isRestarting, isUp, nameOf, page, playersIn, stateOf } from "./servers.js";
import { nameSaysMap, sizeWords } from "./settings.js";
import { fillButton } from "./tiles.js";
import { STEP_WORDS, mainAct, stepOf, stillIn, wordsOf } from "./words.js";

let key = "", actsKey = "", acts = {};
const bigButton = h("button", { class: "big", id: "go-big", type: "button", on: { click() { acts.press(page.current, bigButton); } } });

// { press, stopNow, restart }: what the buttons do.
export function buildStrip(actions) {
  acts = actions;
  byId("stop-now-s").addEventListener("click", () => acts.stopNow(page.current));
  byId("to-slips").addEventListener("click", () => {
    const top = byId("slips").getBoundingClientRect().top + scrollY - byId("strip").offsetHeight;
    scrollTo({ top, behavior: calmMotion.matches ? "instant" : "smooth" });
  });
}

export function focusStrip() {
  (bigButton.isConnected && !bigButton.disabled ? bigButton : byId("srv-name")).focus({ preventScroll: true });
}

// What stands over the name of the map, here and on the server's own sheet.
export function mapCaption(server) {
  const state = stateOf(server);
  if (state === "starting") return "Map loading";
  if (state === "stopping") return "Map";
  if (isUp(server)) return "Map now playing";
  if (state === "stopped") return "Ready to start with"; // one that could not start is anything but ready
  return "Set up with";
}

function seats(server, settings, map) {
  if (isUp(server)) {
    const inside = playersIn(server), most = settings.players;
    if (inside === null) {
      return [h("small", {}, server.now.counts_ai ? "The AI is counted too" : "Not counted yet"), h("strong", {}, !server.now.counts_ai ? "Up to " + most + " players"
        : server.now.players ? server.now.players + " in, AI included" : "Up to " + most + " with AI")];
    }
    return [h("span", { class: "n" }, inside + " of " + most + " players"), h("div", { class: "scale-box", "aria-hidden": "true" },
      h("span", { class: "end" }, "0"),
      h("div", { class: "scale" }, Array.from({ length: most }, (_, i) => h("i", { class: i < inside ? "on" : "" }))),
      h("span", { class: "end" }, String(most)))];
  }
  if (stateOf(server) === "starting") {
    const step = stepOf(server);
    return [h("small", {}, "About 10 seconds"), h("ol", { class: "rise", "aria-label": "Start steps" }, STEP_WORDS.map((text, i) =>
      h("li", { class: i < step ? "done" : i === step ? "cur" : "", "aria-current": i === step ? "step" : null }, h("span", { class: "sr" }, text))))];
  }
  if (isEmpty(server) || isClosed(server)) return [h("small", {}, "Game port"), h("strong", {}, String(server.port))];
  return [h("small", {}, "Set up for"), h("strong", {}, [map.size, sizeWords(settings)].filter(Boolean).join(", "))];
}

function sideActs(server) {
  if (!isUp(server) && !(stateOf(server) === "failed" && server.now.starts_again_at)) return null;
  const busy = Boolean(server.doing || server.uncertain);
  if (!isUp(server)) return h("button", { class: "quiet", type: "button", id: "stop-trying", disabled: busy, on: { click() { acts.stopNow(server); } } }, "Leave it off");
  if (server.now.stops_when_empty) return h("button", { class: "quiet", type: "button", id: "stop-now", disabled: busy, on: { click() { acts.stopNow(server); } } }, "Stop now");
  return h("button", { class: "quiet", type: "button", id: "restart", disabled: busy || isRestarting(server), on: { click(e) { acts.restart(server, "plain", e.currentTarget); } } }, isRestarting(server) ? "Restarting" : "Restart");
}

export function renderStrip() {
  const server = page.current, words = wordsOf(server), act = mainAct(server), settings = facing(server), map = mapOf(settings.map, settings.combatRule);
  const inside = playersIn(server), state = stateOf(server), draining = Boolean(server.now.stops_when_empty) && isUp(server), name = nameOf(server, settings);
  document.title = (isUp(server) && inside !== null ? inside + "/" + settings.players + " " : words.word + ", ") + name + ", WARHOST";
  const now = JSON.stringify([server.port, name, map.id, settings.players, settings.setup, words, act, inside, server.now.players, Boolean(server.doing || server.uncertain), isRestarting(server), server.now.starts_again_at]);
  if (now === key) return;
  key = now;
  byId("srv-name").replaceChildren(h("bdi", {}, name));

  const stateBox = byId("srv-state"), sub = byId("srv-state-sub"), cell = stateBox.parentElement;
  stateBox.className = "state " + (words.look === "live" ? "is-up" : words.look === "bad" ? "is-down" : "");
  stateBox.replaceChildren(glyph(words.glyph), h("span", { class: "word" }, words.word));
  cell.classList.toggle("drain", draining);
  byId("to-slips").hidden = words.look !== "bad" || isClosed(server); // what is wrong with a closed one stands right below
  sub.classList.toggle("bare", !words.long && !words.seats);
  sub.replaceChildren(
    ...(words.seats ? [h("span", { class: "only-s" }, draining ? "" : words.seats + (state === "match" || words.look === "bad" ? ", " : ""))] : []),
    h("span", { class: words.look === "live" && state === "lobby" && !draining ? "only-l" : "" }, words.long),
    ...(words.tail ? [h("span", { class: "only-l" }, words.tail)] : []));

  const hasScale = isUp(server) && inside !== null;
  byId("srv-seats").classList.toggle("wide-only", !hasScale && state !== "starting");
  byId("srv-seats").replaceChildren(...seats(server, settings, map));

  setText(byId("srv-map-l"), isResting(server) && server.base && isDirty(server) ? "Not saved yet" : mapCaption(server));
  setText(byId("srv-map"), map.name);
  byId("srv-map").parentElement.classList.toggle("mute", !settings.map || nameSaysMap(name, map)); // the name already says it

  byId("drain-row").hidden = !draining;
  setText(byId("drain-n"), stillIn(server) + ". New people can still join.");
  byId("stop-now-s").disabled = Boolean(server.doing);

  // Leaving the field for the nickname draws the page again while the mouse button is still down. A button that is taken out then
  // gets no click, so they are only touched when they change themselves.
  const actsNow = JSON.stringify([server.port, state, act, draining, Boolean(server.doing || server.uncertain), isRestarting(server), server.now.starts_again_at]);
  if (actsNow === actsKey) return;
  actsKey = actsNow;
  const box = byId("acts-main"), hadFocus = box.contains(document.activeElement);
  if (act) fillButton(bigButton, act);
  box.replaceChildren(...[sideActs(server), act ? bigButton : wayOut(state)].filter(Boolean));
  if (hadFocus) focusStrip();
}

// What to expect when no button here can help.
function wayOut(state) {
  const text = { closed: "WARHOST looks again every 30 seconds.", no_answer: "Nothing can be started or stopped until it answers.", no_contact: "Nothing works here until WARHOST answers." }[state];
  return text ? h("p", { class: "away-word" }, text) : null;
}
