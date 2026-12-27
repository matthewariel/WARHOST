// The violet bar at the bottom. It is there as long as something is not saved, and it is where a change made by somebody else shows up.
import { byId, glyph, h, say } from "./dom.js";
import { MODS, mapOf } from "./catalog.js";
import { hush, saveAnd, undo, wantRestart } from "./actions.js";
import { changesOf, isClosed, isMoving, isResting, isRestarting, isUp, page, reachable, settleConflict, stateOf } from "./servers.js";
import { betterName, differences, fitOf, isOn } from "./settings.js";
import { focusStrip } from "./strip.js";

let key = "", actsKey = "", render = () => {};
export const buildSaveBar = (rerender) => { render = rerender; };

const button = (id, text, cls, action, off) => h("button", { class: "btn " + cls, id, type: "button", disabled: Boolean(off), on: { click(e) {
  hush();
  action(e.currentTarget);
} } }, text);
const listOf = (changes) => h("ul", { class: "all" }, changes.map(({ text }) => h("li", {}, text)));

// Somebody else saved in the meantime. Both sides are shown, and the owner chooses.
function conflictParts(server) {
  const theirs = differences(server.base, server.conflict.theirs), mine = changesOf(server), both = mine.filter((change) => theirs.some((other) => other.key === change.key));
  const choose = (whose) => () => {
    settleConflict(server, whose);
    say(whose === "mine" ? "Your changes are kept. Not saved yet." : "Their settings are in, yours are gone.");
    render();
    focusStrip();
  };
  return h("div", { class: "dock-in" }, h("div", { class: "words" },
    h("h2", { id: "dock-title" }, "Somebody else changed this server while you did."),
    h("div", { class: "sides" }, h("div", {}, h("h3", {}, "They saved"), listOf(theirs)), h("div", {}, h("h3", {}, "You changed"), listOf(mine))),
    h("p", {}, "Keep mine puts your changes on top of theirs" + (both.length ? ", and yours count where both changed the same." : "."))),
  h("div", { class: "acts" }, button("dock-theirs", "Take theirs", "", choose("theirs")), button("dock-mine", "Keep mine", "solid", choose("mine"))));
}

function changeParts(server, changes) {
  const { draft, base } = server, map = mapOf(draft.map, draft.combatRule), fit = fitOf(draft), name = draft.map !== base.map ? betterName(draft, true) : null;
  const newPack = map.mod && isOn(draft, map.mod) && !isOn(base, map.mod) ? "The " + map.from + " is now on for this map." : "";
  const off = Boolean(server.doing || server.uncertain) || !reachable(server);
  const when = !reachable(server) ? "Your changes stay here until the server answers again." : isResting(server) ? "" : isMoving(server) ? "Used at the next start." : "With Save, this waits for the next start.";
  // Without contact the button stays the one it was.
  const rests = reachable(server) ? isResting(server) : ["stopped", "failed"].includes(server.now.state);
  // While a server starts the button keeps its place, so nothing moves under the thumb.
  const go = rests ? button("dock-go", "Save and start", "solid", () => saveAnd(server, "start"), off)
    : button("dock-go", "Save and restart", "solid", (from) => wantRestart(server, "save", from), off || !isUp(server) || isRestarting(server));
  return h("div", { class: "dock-in" }, h("div", { class: "words" },
    h("h2", { id: "dock-title" }, changes[0].text + (changes.length > 1 ? ", " + (changes.length - 1) + " more" : "")),
    fit ? h("p", { class: "fit" }, glyph("g-problem"), h("span", {}, fit.text), h("button", { class: "link", type: "button", id: "dock-fit", on: { click() {
      fit.fix();
      say("It fits now. Not saved yet.");
      render();
      (byId("dock-save") || byId("srv-name")).focus();
    } } }, "Make it fit")) : null,
    name ? h("label", { class: "tickbox" }, h("input", { type: "checkbox", id: "dock-name", checked: server.rename, on: { change(e) { server.rename = e.target.checked; } } }), h("span", {}, "Also rename it to \"" + name + "\"")) : null,
    h("div", { class: "more" },
      newPack || when ? h("p", {}, [newPack, when].filter(Boolean).join(" ")) : null,
      changes.length > 1 ? h("button", { class: "link", type: "button", id: "dock-all", "aria-expanded": String(server.showAll), on: { click() {
        server.showAll = !server.showAll;
        render();
      } } }, server.showAll ? "Hide the list" : "Show all " + changes.length) : null),
    server.showAll && changes.length > 1 ? listOf(changes) : null),
  h("div", { class: "acts" },
    button("dock-undo", "Undo", "", () => undo(server), server.doing), button("dock-save", "Save", "", () => saveAnd(server, null), off), go));
}

export function renderSaveBar() {
  // A closed server keeps its changes until WARHOST may touch it again.
  const server = page.current, changes = isClosed(server) ? [] : changesOf(server), dock = byId("dock");
  const now = !changes.length ? "" : JSON.stringify([server.port, changes, server.conflict, server.showAll, stateOf(server), Boolean(server.doing || server.uncertain), isRestarting(server),
    server.draft.players, server.draft.map, MODS.size, server.rename, server.draft.serverName]);
  if (now === key) return;
  key = now;
  const focused = dock.contains(document.activeElement) ? document.activeElement.id : null;
  dock.hidden = !changes.length;
  const parts = changes.length ? server.conflict ? conflictParts(server) : changeParts(server, changes) : null;
  // Leaving a field can change what the bar lists while the mouse button is still down on Save. The buttons stay when they are the
  // same as before, or that click is lost.
  const actsNow = parts ? server.port + [...parts.querySelectorAll(".acts button")].map((one) => one.id + one.textContent + one.disabled).join() : "";
  if (parts && actsNow === actsKey && dock.querySelector(".acts")) dock.querySelector(".words").replaceWith(parts.querySelector(".words"));
  else dock.replaceChildren(...(parts ? [parts] : []));
  actsKey = actsNow;
  if (focused && byId(focused)) byId(focused).focus();
}
