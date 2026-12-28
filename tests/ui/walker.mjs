// A clumsy visitor: a random walk over the page with clicks, double taps, odd words, Back, reloads, other screen sizes, a second
// window that saves in between, servers that change, and answers that come late, wrong or not at all. After every step it looks
// whether something happened that may never happen, see `whatIsWrong`.
//
//   node tests/ui/walker.mjs --minutes 20            new random walks for 20 minutes, for the weekly run
//                                                  It ends after three failures, or --failures 1
//   node tests/ui/walker.mjs --seed 7                one walk again. --length 60 is how many steps it has
//   node tests/ui/walker.mjs --seed 7 --steps '[…]'  only these steps, as a failed walk prints them
//
// page_test.mjs runs a few fixed walks as the group "walker".
import { chromium } from "playwright";
import { gamePort, machine as madeUp } from "./machine.mjs";
import { cutOff, tooWide } from "./measure.mjs";
import { watchFromTheStart } from "./press.mjs";

const SCREENS = { desk: [1440, 900], laptop: [1366, 768], tablet: [1024, 768], narrow: [700, 900], phone: [390, 844] };
const BEGINNINGS = ["lobby", "match", "stopped", "failed", "example", "empty"]; // of a server when the walk starts
const STATES = ["lobby", "match", "stopped", "failed", "crashed", "ai", "eugen", "starting", "example", "empty", "taken", "held"];
const ODD = ["", "   ", "x".repeat(70), "[EU] 3v3 | \"Friday\" & <b>co</b>", "🙂🙂🙂", "шестеро друзей", "مرحبا بالعالم", "0", "-5", "1e9", "20", "3.7", "jungle", "zzzz", "AAAAAAAAAAAA", "Airport 10v10"];
const KEYS = ["Escape", "Escape", "Enter", "Tab", "Tab", "ArrowDown", "ArrowRight", "ArrowLeft", "End", "Space"];
const SLOTS = 5; // of the container. He can set up a server in each of them
const RECOVERS_WITHIN = 45000; // a save whose answer never comes is given up after 30 seconds, see SECONDS in webui/control.py

// The same numbers for the same seed.
function numbers(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------- in the page ----------

// Settings as { key of a change: its value as text }, for the page's own and for those a server has. A mod that is off is not in it.
function valuesOf(settings) {
  const plain = (value) => typeof value === "string" ? value.trim() : value, decks = [0, 1].map((side) => (settings.decks[side] || []).filter((deck) => deck.deckContent.trim())
    .map(({ name, deckContent, iaLevel }) => [(name || "").trim(), deckContent.trim(), iaLevel]));
  const values = { ...settings, decks, ...Object.fromEntries(settings.mods.map((id) => ["mod-" + id, [true, settings.pins[id] || null]])) };
  return Object.fromEntries(Object.entries(values).map(([key, value]) => [key, JSON.stringify(plain(value))]));
}

// Keeps a diary of what was used and what was asked, in the order in which it happened, and with the server that was on show.
function keepDiary() {
  let knows = null;
  addEventListener("DOMContentLoaded", () => { if (location.protocol.startsWith("http")) import(location.origin + "/js/servers.js").then((module) => { knows = module; }, () => {}); });
  const now = () => ({ open: knows?.page.current?.port ?? null, question: knows?.page.question?.server.port ?? null }), diary = window.diary = [];
  const ask = window.fetch;
  window.fetch = (address, options) => {
    if (options && options.method === "POST") {
      const [, port, name] = /^\/api\/(?:s\/(\d+)\/)?([\w-]+)$/.exec(address) || [];
      diary.push({ kind: "ask", port: port ? +port : null, name, ...now() });
    }
    return ask(address, options);
  };
  for (const kind of ["click", "input", "change"]) {
    addEventListener(kind, (e) => {
      const el = e.target instanceof Element && (e.target.closest("button, a, input, select, summary, label") || e.target);
      if (el) diary.push({ kind, id: el.id, said: el.getAttribute("aria-label") || "", pane: el.closest("#rules, #naming, #view-mods, #wall, #dock, #plate-memos, #slips, #large") ? "edit" : "", ...now() });
    }, true);
  }
}

// What the page knows and shows.
async function readPage() {
  const [{ page, servers }, settings, { kept }] = await Promise.all([import(location.origin + "/js/servers.js"), import(location.origin + "/js/settings.js"), import(location.origin + "/js/drafts.js")]), by = (id) => document.getElementById(id);
  const changes = {}, put = (port, base, draft) => {
    if (!base || !draft) return;
    const values = window.valuesOf(draft);
    changes[port] = Object.fromEntries(settings.differences(base, draft).filter(({ key }) => key !== "modOrder").map(({ key }) => [key, key in values ? values[key] : "[false,null]"]));
  };
  for (const [port, old] of Object.entries(kept())) put(port, old.base, old.draft);
  for (const server of servers) if (server.base) put(server.port, server.base, server.draft);
  const seen = (el) => Boolean(el) && el.checkVisibility(), way = (id) => {
    const el = by(id);
    if (!seen(el) || el.disabled) return `${id} is not there`;
    const box = el.getBoundingClientRect(), hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return hit && el.contains(hit) ? "" : `${id} is out of reach`;
  };
  const stuck = [];
  if (by("large").open) stuck.push(way("large-close"));
  else {
    if (seen(by("ask"))) stuck.push(way("ask-no"));
    if (seen(by("look")) && scrollY === 0) stuck.push(way("look-open"));
  }
  const main = by("go-big"), gate = seen(by("gate"));
  return {
    changes, gate, about: Object.fromEntries(servers.map((server) => [server.port, server.about.nickname + " " + server.about.auto_start])), ready: Boolean(page.current), stuck: stuck.filter(Boolean),
    // Whether the page works: contact, no command on its way, and a button or a word that leads on.
    works: gate || Boolean(page.current && !page.lost && !page.waking && servers.every((server) => !server.uncertain && !(server.doing && server.doing !== "restart") && !["asking", "no_answer"].includes(server.now.state) && !server.silentSince && !Object.keys(server.wish).length)
      && (seen(by("shut")) || page.current.base && (seen(main) && !main.disabled || seen(by("dock-mine")) || seen(document.querySelector(".away-word"))))),
    says: gate ? "the sign-in page" : [by("strip")?.innerText, by("slips")?.innerText].join(" ").replace(/\s+/g, " ").slice(0, 300),
    diary: window.diary.splice(0),
  };
}

// ---------- one walk ----------

const HARMLESS = ["check_mods", "sign-in", "sign-out"];
// The buttons that may change something on a server. Everything else on the page must never do that.
const COMMANDS = /^(go-\d+|go-free|go-big|set-up|restart|restart-plain|stop-now|stop-now-s|stop-trying|slip-(start|off|fix|restart|restart-e|later|keep)|ask-(now|later)|dock-(save|go)|name-keep)$/;

// What a seed decides before the first step.
function kindOf(seed) {
  const random = numbers(seed * 7919), touch = random() < 0.5;
  return { touch, screen: touch ? "phone" : "desk", password: random() < 0.34 ? "secret" : "", states: ["lobby", ...Array.from({ length: Math.floor(random() * 3) + 1 }, () => BEGINNINGS[Math.floor(random() * BEGINNINGS.length)])], opening: random() < 0.5 ? ["a map", "#srv-@1", "a map"] : [] };
}

class Walk {
  constructor(browser, port, seed) {
    Object.assign(this, { browser, port, first: gamePort(port, 0), seed, random: numbers(seed), kind: kindOf(seed), errors: [], steps: [], allowed: null, chain: {}, stored: {}, isTroubled: false });
    this.named = new Set(); // where he has touched the nickname or Auto start
    this.gone = new Set(); // servers whose folder was taken away, and their changes with them
  }

  async begin() {
    const { touch, screen, password, states } = this.kind, [width, height] = SCREENS[screen];
    this.host = await madeUp({ port: this.port, states, password, step: 0.3 });
    this.context = await this.browser.newContext({ viewport: { width, height }, hasTouch: touch, reducedMotion: "reduce", colorScheme: "dark" });
    this.page = await this.context.newPage();
    this.page.setDefaultTimeout(15000);
    this.page.on("pageerror", (error) => this.errors.push(error.stack.split("\n").slice(0, 4).join(" ").replace(/\s+/g, " ")));
    this.page.on("console", (message) => { if (message.type() === "error" && !/Failed to load resource/.test(message.text())) this.errors.push(message.text()); });
    this.page.on("dialog", (dialog) => dialog.accept());
    await this.page.addInitScript(watchFromTheStart);
    await this.page.addInitScript(keepDiary);
    await this.page.addInitScript({ content: `window.valuesOf = ${valuesOf}` });
    await this.page.goto(this.host.base);
    if (password) await this.signIn(this.page);
    await this.page.waitForSelector("#wall[data-complete]", { state: "attached" });
    await this.settle();
  }
  async end() {
    await this.context?.close();
    await this.host?.end();
  }
  async signIn(page) {
    await page.waitForSelector("#gate:not([hidden])");
    await page.fill("#pw", "secret");
    await page.keyboard.press("Enter");
  }

  // ---------- deciding ----------

  // The next step, as plain data that can be printed and done again. Ports are written as @0, @1, ... for the first, second, ... server.
  async decide() {
    const [kind, which, more, last] = [this.random(), this.random(), this.random(), this.random()], among = (all, number = which) => all[Math.floor(number * all.length)];
    const server = Math.floor(which * this.kind.states.length), pause = more < 0.6 ? 0 : Math.round(more * 500);
    // With unsaved changes on two servers a page mixes things up most easily, and chance alone hardly ever gets there.
    const first = this.kind.opening[this.steps.length];
    if (first === "a map") return ["press", among((await this.page.evaluate(() => window.watched.list("#wall"))).filter(({ map, off }) => map && !off).map(({ key }) => key))];
    if (first) return ["press", first];
    if (this.isTroubled && last < 0.3) return ["calm"];
    if (kind < 0.52) {
      const controls = (await this.page.evaluate(() => window.watched.list()).catch(() => [])).filter((control) => !control.off);
      if (!controls.length) return ["wait", 300];
      // Most presses go to the few buttons that matter, or the 230 maps would get nearly all of them.
      const main = controls.filter(({ map, inside, name }) => !map && !/^(rule|mod)$/.test(inside) && !/^(f-|look-)/.test(name)), orders = controls.filter(({ id }) => COMMANDS.test(id) || id === "dock-undo");
      const control = among([orders, main, controls].find((some, i) => some.length && more < [this.isTroubled ? 0.6 : 0.35, 0.75, 1][i])), key = this.unport(control.key);
      if (/^(text|search|password|number)$/.test(control.type)) return ["type", key, control.type === "password" && last < 0.6 ? "secret" : among(ODD, last)];
      if (control.tag === "select") return ["choose", key, last];
      return [last < 0.2 ? "twice" : last < 0.3 ? "enter" : "press", key];
    }
    if (kind < 0.58) return ["key", among(KEYS)];
    if (kind < 0.62) return ["back"];
    if (kind < 0.64) return ["forward"];
    if (kind < 0.68) return ["reload"];
    if (kind < 0.72) return ["press", "#tab-" + among(["maps", "mods", "rules"])];
    if (kind < 0.75) return ["size", among(Object.keys(SCREENS))];
    if (kind < 0.79) return ["wheel", Math.round((which - 0.4) * 3000)];
    if (kind < 0.82) return ["other window", server, among(["Theirs", "Their 2v2", "Somebody else's night"], more)];
    if (kind < 0.85) return ["server", { server, do: { command: "about", ...(more < 0.5 ? { nickname: among(["Their name for it", "", "الجمعة"], last) } : { auto_start: last < 0.5 }) } }];
    if (kind < 0.90) return ["server", { server, state: among(STATES, more), players: Math.floor(last * 5) }];
    if (kind < 0.92) return ["server", { server, mod: { id: "3705706772", latest: 15 + Math.floor(more * 9) } }];
    if (kind < 0.93 && !this.isTroubled) return ["container", { mood: "silent" }];
    if (kind < 0.98 && !this.isTroubled) return ["server", { server, mood: among(["slow", "stuck", "refuse", "cut", "nonsense", "other"], more) }];
    return ["wait", 100 + pause];
  }
  unport(key) { return key.replace(/\d{5}(?!\d)/g, (port) => +port - this.first >= 0 && +port - this.first < SLOTS ? "@" + (port - this.first) : port); }
  toPort(key) { return key.replace(/@(\d)/g, (_, i) => String(this.first + +i)); }

  // ---------- doing ----------

  async do([what, first, second]) {
    const { page } = this;
    if (what === "press" || what === "twice" || what === "enter" || what === "type" || what === "choose") {
      const at = await page.evaluate(([key, isKey]) => {
        const el = window.watched.find(key);
        if (!el) return null;
        const aim = window.watched.aimOf(el);
        aim.scrollIntoView({ block: "nearest", behavior: "instant" });
        // The servers stick above the top edge once he is far down, and no scrolling to them brings them back. So he goes up first.
        if (aim.getBoundingClientRect().bottom <= 0) scrollTo({ top: 0, behavior: "instant" });
        if (isKey) el.focus();
        const box = aim.getBoundingClientRect(), bottom = Math.min(box.bottom, innerHeight), top = Math.max(box.top, 0);
        return el.localName === "dialog" ? [3, 3] : [box.x + box.width / 2, (top + bottom) / 2];
      }, [this.toPort(first), what === "enter"]);
      if (!at) return; // gone in the meantime, so the finger meets nothing
      const tap = () => this.kind.touch ? page.touchscreen.tap(...at) : page.mouse.click(...at);
      if (what === "enter") await page.keyboard.press("Enter");
      else if (what === "choose") await page.evaluate(([key, number]) => {
        const el = window.watched.find(key);
        if (!el) return;
        el.selectedIndex = Math.floor(number * el.options.length);
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }, [this.toPort(first), second]);
      else await tap();
      if (what === "twice") await tap();
      if (what === "type" && await page.evaluate(() => /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName))) {
        await page.keyboard.press("Control+A");
        if (second) await page.keyboard.insertText(second);
        else await page.keyboard.press("Delete");
        if (/^#pw$/.test(first)) await page.keyboard.press("Enter");
      }
    }
    if (what === "key") await page.keyboard.press(first);
    if (what === "back") await this.travel("goBack");
    if (what === "forward") await this.travel("goForward");
    if (what === "reload") await page.reload();
    if (what === "size") await page.setViewportSize({ width: SCREENS[first][0], height: SCREENS[first][1] });
    if (what === "wheel") await page.mouse.wheel(0, first);
    if (what === "wait") await page.waitForTimeout(first);
    if (what === "server" && first.do) { // what he wants of an empty slot is refused, as it is on the page
      if (!await this.isShut(first.server)) await this.host.tell(first);
    } else if (what === "server" || what === "container") {
      if (first.state === "empty") this.gone.add(this.first + first.server);
      await this.host.tell(first);
      if (first.mood) this.isTroubled = true;
    }
    if (what === "calm") {
      await this.host.tell({ mood: "good" }, ...this.kind.states.map((_, server) => ({ server, mood: "good" })));
      this.isTroubled = false;
    }
    if (what === "other window") await this.saveInAnotherWindow(first, second);
    if (page.url() === "about:blank") await this.travel("goForward"); // he went back once too often, and comes again
    if (page.url() === "about:blank") await page.goto(this.host.base);
    await page.waitForFunction(() => document.readyState === "complete" && window.diary, null, { timeout: 15000 });
  }

  // The browser itself refuses a step while the one before is still on its way. A person would not notice.
  async travel(way) {
    await this.page[way]({ waitUntil: "commit" }).catch((error) => { if (!/Protocol error|interrupted|ERR_ABORTED/.test(error.message)) throw error; });
  }

  // An empty slot, or a server that WARHOST leaves alone.
  async isShut(number) { return ["empty", "closed"].includes((await this.host.state(number)).state); }

  // As somebody does it on another device. While the servers are in trouble he has no luck.
  async saveInAnotherWindow(number, name) {
    const server = this.first + number;
    if (this.isTroubled || await this.isShut(number)) return;
    if (!this.other) {
      this.other = await this.context.newPage();
      this.other.on("pageerror", (error) => this.errors.push("in the other window: " + error.message));
    }
    const { other, host } = this;
    await other.goto("about:blank");
    await other.goto(`${host.base}#${server}/rules`);
    await other.waitForSelector("body:not(.unread) #strip, #gate:not([hidden])");
    if (await other.locator("#gate").isVisible()) await this.signIn(other); // the first window has signed out for both
    await other.waitForSelector("body:not(.unread) #strip");
    const isNew = await other.evaluate((text) => {
      const field = document.getElementById("r-serverName"), was = field.value;
      field.value = text;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      document.getElementById("dock-save")?.click();
      return was !== text;
    }, name);
    if (isNew) await other.waitForSelector("#dock", { state: "hidden" });
    await this.page.bringToFront();
  }

  // ---------- looking ----------

  // The page first and the servers then, so that whatever the page has heard of is there. An answer can be some steps late, so the last
  // six settings of each server are kept.
  async look() {
    const now = await this.page.evaluate(readPage);
    for (let i = 0; i < SLOTS; i += 1) {
      const { had } = await this.host.state(i), port = this.first + i;
      this.stored[port] = [...this.stored[port] || [], ...had.filter(({ saved }) => saved).map(({ saved, pins }) => valuesOf({ ...saved, pins }))].slice(-6);
    }
    return now;
  }
  // After trouble, and at the beginning and the end: the page has to work again within seconds.
  async settle() {
    const began = Date.now();
    for (;;) {
      const now = await this.look().catch(() => null);
      if (now) {
        this.keep(now);
        const other = now.works && !now.gate ? await this.otherName(now) : "";
        if (now.works && !other) return "";
        if (Date.now() - began > RECOVERS_WITHIN) return `${RECOVERS_WITHIN / 1000} seconds after all trouble ended ${other || `the page still does not work. It says: ${now.says}`}`;
      }
      await this.page.waitForTimeout(100);
    }
  }
  // Once nothing is on its way, a nickname and Auto start are the same on the page and on the server.
  async otherName(now) {
    for (let i = 0; i < SLOTS; i += 1) {
      const { nickname, auto_start: auto } = await this.host.state(i), shown = now.about[this.first + i];
      if (shown !== `${nickname} ${auto}`) return `the page has "${shown}" for @${i}, and WARHOST "${nickname} ${auto}"`;
    }
    return "";
  }
  // What was asked and changed between two looks counts for the step in between.
  keep(now) {
    this.diary = [...this.diary || [], ...now.diary];
    this.now = now;
  }

  async whatIsWrong(step) {
    const before = this.now;
    this.diary = [];
    this.now = null;
    await this.page.evaluate(() => new Promise((resolve) => { requestAnimationFrame(() => requestAnimationFrame(resolve)); }));
    if (step[0] === "calm") {
      const still = await this.settle();
      if (still) return still;
    } else this.keep(await this.look());
    const { now, diary } = this;
    if (this.errors.length) return "a script error: " + this.errors[0];
    if (now.stuck.length) return "no way out: " + now.stuck.join(", ");
    const asked = this.wrongAsk(diary, step);
    if (asked) return asked;
    if (before) {
      const lost = this.lostChange(before, now, diary, step);
      if (lost) return lost;
    }
    const wide = await this.page.evaluate(tooWide);
    if (wide.length) return "wider than the screen: " + wide.slice(0, 5).join(", ");
    const cut = await this.page.evaluate(cutOff);
    return cut.length ? "words are cut off: " + cut.slice(0, 5).join(", ") : "";
  }

  // Every request needs a press on a button that may cause it, for the server that button belongs to. A press gives one command,
  // and a save may be followed by the start or restart that belongs to the same button.
  wrongAsk(diary, [what]) {
    let commands = 0;
    for (const { kind, id = "", said = "", port, name, open, question } of diary) {
      // The button all empty slots share on a phone says which one it is about.
      if (kind === "click") this.allowed = COMMANDS.test(id) ? { id, port: id.startsWith("ask-") ? question : +((id === "go-free" ? said : id).match(/\d{5}$/)?.[0] || open) } : null;
      if (["nickname", "auto-start"].includes(id)) this.named.add(open);
      if (kind !== "ask") continue;
      if (name === "about") { // outside the save bar, and again after a sign-in or a lost answer
        if (!this.named.has(port)) return `a nickname or Auto start went to ${this.unport(String(port))}, and he never touched them there`;
        continue;
      }
      if (name === "check_mods" && port !== open) return `it asked for the mods of ${this.unport(String(port))} while ${this.unport(String(open))} is open`;
      if (HARMLESS.includes(name)) continue;
      if (["save", "mod"].includes(name)) {
        const isGoingOn = name === "mod" && port in this.chain;
        if (!isGoingOn && this.allowed?.port !== port) return `a ${name} went to ${this.unport(String(port))} without a press that is meant for it`;
        if (!isGoingOn) this.chain[port] = !["dock-save", "name-keep"].includes(this.allowed.id);
        this.allowed = null;
      } else if (this.chain[port]) this.chain[port] = false;
      else if (this.allowed?.port === port) {
        this.allowed = null;
        commands += 1;
      } else return `${name} went to ${this.unport(String(port))} without a press that is meant for it`;
    }
    return commands > 1 && what === "twice" ? "a double tap gave two commands: " + diary.filter(({ kind }) => kind === "ask").map(({ name }) => name).join(", ") : "";
  }

  // A change that is not saved stays, unless somebody edits that server himself or the server has it.
  lostChange(before, now, diary, [what]) {
    for (const [port, changes] of Object.entries(before.changes)) {
      const isEdited = diary.some((one) => one.pane === "edit" && one.open === +port);
      if (isEdited) this.gone.delete(+port); // the changes of its next server
      if (what === "choose" || isEdited || this.gone.has(+port)) continue;
      for (const [key, value] of Object.entries(changes)) {
        if (now.changes[port]?.[key] === value || (this.stored[port] || []).some((all) => (all[key] ?? "[false,null]") === value)) continue;
        return `a change that was not saved is gone from ${this.unport(port)}: ${key} was ${value}, and now ${now.changes[port]?.[key] ?? "nothing is changed"}`;
      }
    }
    return "";
  }

  // Returns what went wrong, or "". Without `steps` it makes them up.
  async go({ length = 60, steps = null, until = Infinity } = {}) {
    await this.begin();
    for (let i = 0; i < (steps ? steps.length : length) && Date.now() < until; i += 1) {
      const step = steps ? steps[i] : await this.decide();
      this.steps.push(step);
      try {
        await this.do(step);
        const wrong = await this.whatIsWrong(step);
        if (wrong) return wrong;
      } catch (error) { return "the walk cannot go on: " + error.message.split("\n")[0]; }
    }
    // What the last step led to may come with the page's next look at the servers.
    if (steps) this.steps.push(["wait", 2500]);
    this.steps.push(["calm"]);
    try {
      for (const step of this.steps.slice(steps ? -2 : -1)) {
        await this.do(step);
        const wrong = await this.whatIsWrong(step);
        if (wrong) return wrong;
      }
      return "";
    } catch (error) { return "the walk cannot go on: " + error.message.split("\n")[0]; }
  }
}

async function walk(browser, port, seed, options) {
  const one = new Walk(browser, port, seed);
  try {
    const wrong = await one.go(options);
    return { wrong, steps: one.steps, says: one.now?.says || "nothing" };
  } finally { await one.end(); }
}

// Leaves out steps as long as it still goes wrong in the same way, for at most `patience` milliseconds.
async function shorten(browser, port, seed, steps, wrong, patience) {
  const until = Date.now() + patience, kind = (words) => words.replace(/[:"@\d].*/, "");
  let best = steps, again = false;
  for (let part = steps.length; part >= 1 && Date.now() < until; part = Math.floor(part / 2)) {
    for (let from = best.length - part; from >= 0 && Date.now() < until; from -= part) {
      const less = part === steps.length ? best : best.filter((_, i) => i < from || i >= from + part);
      const found = await walk(browser, port, seed, { steps: less });
      if (!found.wrong || kind(found.wrong) !== kind(wrong)) continue;
      again = true;
      best = found.steps;
    }
    if (!again) return { best, again };
  }
  return { best, again };
}

export async function report(browser, port, seed, { length, patience = 60000, until } = {}) {
  const { wrong, steps, says } = await walk(browser, port, seed, { length, until });
  if (!wrong) return { steps: steps.length, wrong: "" };
  const { best, again } = await shorten(browser, port, seed, steps, wrong, patience);
  return { steps: steps.length, wrong: [wrong, `The page says: ${says}`, `Seed ${seed}, ${JSON.stringify(kindOf(seed))}, after ${steps.length} steps. ${again ? `These ${best.length} are enough` : "The same steps went well the second time, so it depends on the moment. All of them"}:`,
    ...best.map((step) => "  " + JSON.stringify(step)), "Again with:", `  node tests/ui/walker.mjs --seed ${seed} --steps '${JSON.stringify(best).replaceAll("'", "\\u0027")}'`].join("\n") };
}

export const SEEDS = [1, 2, 3, 4];

export async function walker({ browser, port, ok, part: seed }) {
  const { steps, wrong } = await report(browser, port, seed);
  ok(`a clumsy visitor (walk ${seed}, ${steps} steps) breaks nothing, loses nothing, and never starts or stops what he did not press`, !wrong, wrong.replaceAll("\n", "\n      "));
}

if (process.argv[1] === import.meta.filename) {
  const said = Object.fromEntries(process.argv.slice(2).join("\n").split(/(?:^|\n)--/).filter(Boolean).map((one) => one.split("\n")));
  const browser = await chromium.launch(), port = Number(said.port || 21490), steps = said.steps && JSON.parse(said.steps);
  let bad = 0, walks = 0, count = 0;
  if (steps) {
    const { wrong } = await walk(browser, port, Number(said.seed), { steps });
    console.log(wrong || "These steps went well.");
    bad = wrong ? 1 : 0;
  } else {
    const until = Date.now() + Number(said.minutes || 0) * 60000;
    for (let seed = Number(said.seed || Math.floor(Math.random() * 1e9)); bad < Number(said.failures || 3) && (!walks || Date.now() < until); seed += 1) {
      const found = await report(browser, port, seed, { length: Number(said.length || 60) });
      walks += 1;
      count += found.steps;
      console.log(`${found.wrong ? "FAIL" : "pass"}  walk ${seed}, ${found.steps} steps${found.wrong ? "\n      " + found.wrong.replaceAll("\n", "\n      ") : ""}`);
      if (found.wrong) bad += 1;
    }
    console.log(`\n${walks} walks, ${count} steps, ${bad} failed`);
  }
  await browser.close();
  process.exit(bad ? 1 : 0);
}
