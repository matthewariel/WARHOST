// The slim black bar on top, which switches between the example evenings.
import { EVENINGS } from "./evenings.js";

function element(tag, text, attributes = {}) {
  const made = document.createElement(tag);
  made.textContent = text;
  for (const [name, value] of Object.entries(attributes)) made.setAttribute(name, value);
  return made;
}

export function drawBar(chosen) {
  const bar = element("nav", "", { class: "demo", "aria-label": "Example data" });
  const links = EVENINGS.map(({ key, label }) => element("a", label, { href: "?evening=" + key, ...(key === chosen ? { "aria-current": "page" } : {}) }));
  bar.append(element("b", "Example data"), ...links, element("span", "There is no server behind this page, so press anything."));
  document.body.prepend(bar);
}
