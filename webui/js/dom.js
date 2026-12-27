// Making elements, and the few words every part of the page needs. Text only ever goes in as text, never as HTML.

const SVG = "http://www.w3.org/2000/svg";

export const byId = (id) => document.getElementById(id);

// h("button", { class: "btn", type: "button", on: { click } }, "Save"). A child that is null or false is left out.
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (name === "class") el.className = value;
    else if (name === "on") for (const [event, listener] of Object.entries(value)) el.addEventListener(event, listener);
    else if (name in el && !name.startsWith("aria")) el[name] = value;
    else el.setAttribute(name, value === true ? "" : value);
  }
  el.append(...kids.flat().filter((kid) => kid != null && kid !== false));
  return el;
}

export function s(tag, attributes, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes || {})) el.setAttribute(name, value);
  el.append(...kids);
  return el;
}

// A symbol from the list at the top of index.html.
export const glyph = (id, cls = "glyph") => s("svg", { class: cls, "aria-hidden": "true", focusable: "false" }, s("use", { href: "#" + id }));

export const sideMark = (side) => side === "nato"
  ? s("svg", { class: "side n", viewBox: "0 0 12 12", "aria-hidden": "true" }, s("path", { d: "M1.500 1.500h9v9h-9z" }))
  : s("svg", { class: "side p", viewBox: "0 0 12 12", "aria-hidden": "true" }, s("path", { d: "M6 0l6 6-6 6-6-6z" }));

export const ruleMark = (rule, cls = "mk") => glyph(rule === "Destruction" ? "g-dest" : "g-conq", cls);

export function setText(el, text) {
  if (el.textContent !== text) el.textContent = text;
}

// A name inside a sentence. Letters that run from right to left would pull the words after them to their other side, so such a name is
// wrapped in the two marks that keep it to itself. Where a name stands in an element of its own, <bdi> does the same.
const RIGHT_TO_LEFT = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/;
export const inText = (name) => RIGHT_TO_LEFT.test(name) ? "\u2068" + name + "\u2069" : name;

// Read out by a screen reader. Emptied first, so that the same words twice are read twice.
export function say(text) {
  byId("live").textContent = "";
  setTimeout(() => { byId("live").textContent = text; }, 40);
}

export const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
export const people = (n) => plural(n, "person", "people");
export const joinNames = (names) => names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];

// Radio buttons that look like one control. A choice is [value, text, symbol, words only on small screens].
export function radios(name, choices, onPick) {
  return choices.map(([value, text, mark, more]) => h("label", {},
    h("input", { type: "radio", name, value: String(value), on: { change(e) { if (e.target.checked) onPick(value); } } }),
    mark || null,
    h("span", {}, text, more ? h("span", { class: "ph" }, more) : null)));
}

export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* plain http has no clipboard, so the old way */ }
  const box = h("textarea", { class: "sr", value: text, readOnly: true }), before = document.activeElement;
  document.body.append(box);
  box.select();
  box.setSelectionRange(0, text.length); // an iPhone does not select a read-only field any other way
  let done = false;
  try { done = document.execCommand("copy"); } catch (e) { done = false; }
  box.remove();
  if (before) before.focus();
  return done;
}

export const phone = matchMedia("(max-width: 53.75em)");
export const calmMotion = matchMedia("(prefers-reduced-motion: reduce)");
