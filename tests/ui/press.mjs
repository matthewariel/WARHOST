// Finds everything on the page that can be used, and uses it as a person does: with a mouse, a finger, or a key.
// controls.mjs and walker.mjs share it. Nothing here knows what a control is for.

// Runs in the page before its own scripts. It keeps who listens for a click, and which line of the source made a control.
export function watchFromTheStart() {
  const listens = new WeakSet(), born = new WeakMap(), used = ["button", "a", "input", "select", "textarea", "summary"];
  const listen = EventTarget.prototype.addEventListener, make = Document.prototype.createElement;
  EventTarget.prototype.addEventListener = function (kind, ...rest) {
    if (/^(click|change|input|pointerdown|mousedown|touchstart)$/.test(kind) && this instanceof Element) listens.add(this);
    return listen.call(this, kind, ...rest);
  };
  Error.stackTraceLimit = 25;
  Document.prototype.createElement = function (tag, ...rest) {
    const el = make.call(this, tag, ...rest);
    if (used.includes(tag)) born.set(el, [...new Error().stack.matchAll(/\/js\/([\w-]+\.js:\d+:\d+)/g)].map(([, place]) => place));
    return el;
  };

  // What a finger aims at: the drawn box of a radio button is its label.
  const aimOf = (el) => el.matches("[type=radio], [type=checkbox]") && el.closest("label") || el;
  const words = (el) => (el.innerText || "").replace(/\s+/g, " ").trim();
  function keyOf(el) {
    if (el.id) return "#" + el.id;
    if (el.dataset.id) return "map " + el.dataset.id;
    const parent = el.parentElement.closest("[id]"), said = el.getAttribute("aria-label") || (el.matches("input") ? el.name + "=" + el.value : words(el));
    return (parent ? "#" + parent.id : "page") + " " + el.localName + " " + said;
  }
  function all() {
    const top = document.querySelector("dialog:modal") || document, seen = {}, found = [];
    for (const el of top === document ? document.querySelectorAll("body *") : [top, ...top.querySelectorAll("*")]) {
      if (!el.matches([...used, "[role=button]"].join()) && !listens.has(el)) continue;
      const aim = aimOf(el), box = aim.getBoundingClientRect();
      if (!el.checkVisibility() || getComputedStyle(aim).pointerEvents === "none") continue; // only words, as the zones on a phone
      if (!aim.checkVisibility({ visibilityProperty: true }) || !box.width || !box.height || aim.closest(".sr")) continue;
      const key = keyOf(el);
      seen[key] = (seen[key] || 0) + 1;
      found.push([seen[key] > 1 ? key + " (" + seen[key] + ")" : key, el]);
    }
    return found;
  }
  const about = (key, el) => {
    const group = el.closest("[role=radiogroup], [role=group], .rule"), field = el.closest(".rule, .deck, .mod, .tile, .slip, .memo");
    return { key, id: el.id, tag: el.localName, type: el.type || "", name: el.name || "", value: el.value ?? "", checked: Boolean(el.checked), selected: el.getAttribute("aria-selected") === "true",
      off: Boolean(el.disabled) || el.getAttribute("aria-disabled") === "true", said: el.getAttribute("aria-label") || "", words: words(aimOf(el)), href: el.href || "", map: el.dataset.id || "",
      max: el.max || "", readOnly: Boolean(el.readOnly), done: el.enterKeyHint === "done", group: group ? group.getAttribute("aria-label") || "" : "", tile: +el.closest(".tile")?.querySelector(".t-open").id.slice(4) || 0, inside: field ? field.className.split(" ")[0] : "", mod: el.closest(".mod")?.querySelector("[role=switch]").id.slice(4) || "",
      pane: el.closest("[role=tabpanel]")?.id || "", born: born.get(el) || [] };
  };
  // Everything a screen reader was told, because one sentence can follow another at once.
  const heard = [];
  addEventListener("DOMContentLoaded", () => {
    const live = document.getElementById("live");
    if (live) new MutationObserver(() => { if (live.textContent) heard.push(live.textContent); }).observe(live, { childList: true });
  });
  window.watched = { heard, list: (within) => all().filter(([, el]) => !within || el.closest(within)).map(([key, el]) => about(key, el)), find: (key) => all().find(([one]) => one === key)?.[1] || null, aimOf };
}

export const list = (page, within = "") => page.evaluate((where) => window.watched.list(where), within);

// What gets typed where. `odd` replaces it.
const typed = (control) => control.type === "search" ? "jungle" : control.type === "password" ? "secret" : control.type === "number" ? String(+control.value === 3 ? 2 : 3)
  : /^code-/.test(control.id) ? "FBKxYRAHgqTQxNpEXicHUE" : "Typed by a person";

// Uses the control once. `how` is mouse, finger, or keys. Throws when a person could not reach it: hidden, covered, or gone.
// Returns what was typed or chosen, if anything. The limit is long because WebKit without a graphics card draws the page for up to three
// seconds after a jump to the top, and on a busy machine for longer.
export async function use(page, control, how, { odd, timeout = 20000, twice = false } = {}) {
  const el = (await page.evaluateHandle((key) => window.watched.find(key), control.key)).asElement();
  if (!el) throw new Error("it is not there any more");
  const aim = (await el.evaluateHandle((one) => window.watched.aimOf(one))).asElement();
  // The tiles are stuck out of sight above the strip. A person scrolls up to them, and only Chromium does that by itself.
  await aim.evaluate((one) => { if (one.closest("#servers") && one.getBoundingClientRect().top < 0) scrollTo({ top: 0, behavior: "instant" }); });
  const point = (more = {}) => how === "finger" ? aim.tap({ timeout, ...more }) : aim.click({ timeout, ...more });
  const focus = async () => {
    await aim.scrollIntoViewIfNeeded({ timeout });
    await el.focus();
    if (!await el.evaluate((one) => document.activeElement === one)) throw new Error("the keyboard cannot reach it");
  };
  if (control.tag === "select") {
    const other = await el.evaluate((one) => [...one.options].find((option, i) => i && !option.selected).value);
    if (how === "keys") {
      await focus();
      await page.keyboard.press("ArrowDown");
      return el.evaluate((one) => one.value);
    }
    await el.selectOption(other, { timeout }); // the list itself belongs to the device
    return other;
  }
  if (/^(text|search|password|number)$/.test(control.type)) {
    const text = odd ?? typed(control);
    if (how === "keys") await focus();
    else await point();
    await page.keyboard.press("Control+A");
    if (text) await page.keyboard.insertText(text);
    else await page.keyboard.press("Delete");
    if (control.done) await page.keyboard.press("Enter"); // the key says so on a phone
    return text;
  }
  if (control.type === "range") {
    const last = +control.value === +control.max;
    if (how === "keys") {
      await focus();
      await page.keyboard.press(last ? "Home" : "End");
    } else {
      const box = await el.boundingBox();
      await point({ position: { x: last ? 6 : box.width - 6, y: box.height / 2 } });
    }
    return last ? "0" : control.max;
  }
  if (control.tag === "dialog") { // its backdrop, and only where nothing else is
    await (how === "finger" ? page.touchscreen.tap(3, 3) : page.mouse.click(3, 3));
    return null;
  }
  if (how === "keys") {
    await focus();
    await page.keyboard.press(/^(radio|checkbox)$/.test(control.type) ? "Space" : "Enter");
    return null;
  }
  await point(twice && how !== "finger" ? { clickCount: 2, delay: 15 } : {});
  if (twice && how === "finger") {
    const box = await aim.boundingBox().catch(() => null);
    if (box) await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
  }
  return null;
}
