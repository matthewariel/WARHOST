// The large view of the map on the server's own sheet, with its zones and the flip between Conquest and Destruction.
import { byId, h, joinNames, radios, ruleMark, setText, sideMark } from "./dom.js";
import { mapLine, mapOf, mapsLikeIt, onGround, sheetOf } from "./catalog.js";
import { draft, page, reachable } from "./servers.js";
import { drawMap, halvesOf, zoneWords, zonesOf } from "./sheet.js";

let redraw = null; // while the view is open

export function buildLarge(onClose) {
  const view = byId("large");
  view.addEventListener("click", (e) => { if (e.target === view) view.close(); });
  view.addEventListener("close", () => { redraw = null; onClose(); });
  onGround(() => { if (redraw) redraw(); });
}

// The same map under the other rule.
function twinOf(map) {
  const twins = mapsLikeIt(map);
  return twins.find((twin) => twin.variant === map.variant) || (map.variant ? null : twins[0]) || null;
}

function noteFor(map) {
  const sheet = sheetOf(map), zones = zonesOf(map);
  if (!sheet) return "A sketch drawn from the map's name. It does not show the real ground, and there is no zone data for this map yet.";
  if (!zones.length) return "Drawn from the map's real ground. No zone data for this map.";
  const halves = page.zones && halvesOf(map);
  return zoneWords(map) + (halves ? ": " + joinNames([halves.nato + " on NATO's side", ...(halves.middle ? [halves.middle + " in the middle"] : []), halves.pact + " on PACT's side"]) : "") + "." + (page.zones && zones.some((zone) => zone.points > 0) ? " The number is what a zone is worth." : "")
    + (sheet.area ? " The dashed line is the edge of this " + map.size + " setup." : "");
}

export function openLarge({ onPick, onZones }) {
  const settings = draft(page.current), from = mapOf(settings.map, settings.combatRule), twin = twinOf(from), view = byId("large");
  let map = from, beside = false;
  const box = h("div", { class: "large-map" }), note = h("p", { class: "sub", role: "status" }), sub = h("p", { class: "sub" });
  const legend = h("ul", { class: "legend" }, h("li", {}, sideMark("nato"), "NATO starts here"), h("li", {}, sideMark("pact"), "PACT starts here"),
    h("li", { id: "large-middle" }, h("span", { class: "front", "aria-hidden": "true" }), "The middle, as far from one start as from the other"));
  const pick = h("button", { class: "btn solid", type: "button", id: "large-pick", on: { click() {
    view.close();
    if (map.id !== settings.map) onPick(map);
  } } });
  const zones = h("label", { class: "switch" }, h("input", { type: "checkbox", role: "switch", id: "large-zones", checked: page.zones, on: { change(e) {
    page.zones = e.target.checked;
    draw();
    onZones();
  } } }), h("span", { class: "sl", "aria-hidden": "true" }), h("span", {}, "Zones"));
  const flip = twin ? h("div", { class: "seg", role: "radiogroup", "aria-label": "Rule" }, radios("large-rule", ["Conquest", "Destruction"].map((rule) => [rule, rule, ruleMark(rule)]), (rule) => {
    map = rule === from.rule ? from : twin;
    draw();
  })) : null;
  const draw = () => {
    box.replaceChildren(drawMap(map, "large", { zones: page.zones, beside }));
    setText(sub, mapLine(map) + ". " + map.from + ".");
    zones.hidden = !zonesOf(map).length;
    setText(note, noteFor(map));
    legend.hidden = !sheetOf(map)?.spawns.length;
    byId("large-middle").hidden = !page.zones || !halvesOf(map);
    pick.hidden = map.id === settings.map || !reachable(page.current) || !page.current.base;
    setText(pick, "Pick " + map.rule);
  };
  // A tall or square map takes the full height and the words stand beside it. A wide one, and every small screen, has them above and below.
  const shape = drawMap(from, "large").viewBox.baseVal;
  beside = matchMedia("(min-width: 62.5em)").matches && shape.height / shape.width > 0.75;
  view.classList.toggle("beside", beside);
  view.replaceChildren(h("div", { class: "large-in" },
    h("div", { class: "large-side" },
      h("div", { class: "large-top" }, h("div", {}, h("h2", { id: "large-title" }, map.name), sub),
        h("button", { class: "btn", type: "button", id: "large-close", on: { click() { view.close(); } } }, "Close")),
      h("div", { class: "large-foot" }, flip, zones, pick),
      h("div", { class: "large-foot" }, note, legend)),
    box));
  if (flip) flip.querySelector("[value=" + map.rule + "]").checked = true;
  redraw = draw;
  draw();
  view.showModal();
}

