// The Appearance panel: five looks, light or dark. look.js sets the same choice before the first paint, themes.css has the colours.
import { byId, glyph, h, radios, s } from "./dom.js";

const LOOKS = [["signal", "Signal red", "The PACT side, brick red"], ["chart", "Sea chart", "The NATO side, deep blue"], ["olive", "Olive canvas", "Army green and mustard"],
  ["field", "Field green", "Drafting-table green"], ["graphite", "Graphite", "Neutral grey"]];
const root = document.documentElement, night = matchMedia("(prefers-color-scheme: dark)");
let onToggle = () => {};

const lightNow = () => root.dataset.light || "device";

function apply(change) {
  Object.assign(root.dataset, change);
  try { localStorage.setItem("warhost-look", JSON.stringify({ palette: root.dataset.palette, light: lightNow() })); } catch (e) { /* private window: the choice lasts until the page is closed */ }
  show();
}

function show() {
  root.dataset.theme = lightNow() === "device" ? (night.matches ? "dark" : "light") : lightNow();
  // The NATO look has the NATO icon.
  const icon = root.dataset.palette === "chart" ? "/icons/chart.svg" : "/icons/default.svg";
  if (byId("icon").getAttribute("href") !== icon) byId("icon").setAttribute("href", icon);
  for (const input of byId("look-pal").querySelectorAll("input")) input.checked = input.value === root.dataset.palette;
  for (const input of byId("look-light").querySelectorAll("input")) input.checked = input.value === lightNow();
  for (const swatch of byId("look-pal").querySelectorAll(".swatch")) swatch.dataset.theme = root.dataset.theme;
}

// A small drawing of the page, which wears the look itself.
function swatch(palette) {
  const part = (cls, d) => s("path", { class: cls, d });
  const sheets = [0, 1, 2].flatMap((i) => {
    const x = 5 + i * 37;
    return [part("d", `M${x} 24h32v16h-32z`), part("e", `M${x + 2} 26h28v12h-28z`), ...(i === 1 ? [part("w", `M${x + 2} 32q8 -5 13 0t15 -1V38h-28z`)] : []),
      part("f f" + i, `M${x + 2} ${30 + i}q7 -5 14 0t14 -2M${x + 7} 38q4 -7 9 -3t12 -3`)];
  });
  return s("svg", { class: "swatch", "data-palette": palette, viewBox: "0 0 116 42", "aria-hidden": "true", focusable: "false" },
    part("a", "M0 0h116v42H0z"), part("b", "M4 3h34v8H4zM41 3h34v8H41zM78 3h34v8H78z"), part("g", "M4.500 8h33v3h-33z"), part("c", "M0 11h116v9H0z"),
    part("r", "M0 10.500h116v1.500H0z"), part("k", "M98 13h14v5H98z"), ...sheets);
}

export const isPanelOpen = () => !byId("look").hidden;

export function closePanel() { if (isPanelOpen()) toggle(false); }

function toggle(open) {
  byId("look").hidden = !open;
  byId("look-open").setAttribute("aria-expanded", String(open));
  if (open) byId("look-pal").querySelector("input:checked").focus();
  onToggle();
}

export function buildAppearance(listener) {
  onToggle = listener;
  byId("look-light").append(...radios("look-light", [["light", "Light"], ["dark", "Dark"], ["device", "Same as my device"]], (light) => apply({ light })));
  byId("look-pal").append(...LOOKS.map(([id, name, text]) => h("label", { class: "pal" },
    h("input", { type: "radio", name: "look-pal", value: id, on: { change() { apply({ palette: id }); } } }), swatch(id), h("span", {}, h("b", {}, name), h("small", {}, text)), glyph("g-tick"))));
  byId("look-open").addEventListener("click", () => toggle(!isPanelOpen()));
  // An iPhone sends no click from a place where nothing can be pressed.
  document.addEventListener("pointerdown", (e) => { if (isPanelOpen() && !e.target.closest("#look, #look-open")) toggle(false); });
  byId("look").addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    toggle(false);
    byId("look-open").focus();
  });
  byId("look").addEventListener("focusout", (e) => { if (e.relatedTarget && !e.relatedTarget.closest("#look, #look-open")) toggle(false); });
  night.addEventListener("change", show);
  show();
}
