// The page in a real browser against made-up servers (tests/fake_engine.py). No Docker, no game server.
//
//   node tests/ui/page_test.mjs            everything
//   node tests/ui/page_test.mjs looks      contrast and accessibility in all ten looks
//   node tests/ui/page_test.mjs quick      what a push to dev has to pass, in Chromium about two minutes
//   node tests/ui/page_test.mjs flows      everything else. scripts/check_page.sh runs this
//   node tests/ui/page_test.mjs save,wall  only the groups with these names
//
// Four groups run at the same time in one browser, each with made-up servers of its own. PAGE_JOBS changes how many.
// Prints one line per check. Exit code 1 when one failed. `npm ci` in tests/ui installs what it needs, see docs/TESTING.md.
import fs from "node:fs";
import { createRequire } from "node:module";
import { SCREENS, deviceFor, isChromium, isTouch, launch, name as browserName } from "./browsers.mjs";
import { byFinger, byPage, byWheel, handTo, tabTo } from "./hands.mjs";
import { address, gamePort, machine as madeUp } from "./machine.mjs";
import { ServerPage } from "./page-object.mjs";
import { contrast, cutOff, tooSmall, tooWide } from "./measure.mjs";
import { controls, parts as controlParts } from "./controls.mjs";
import { SEEDS, walker } from "./walker.mjs";

const axe = fs.readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const asked = process.argv[2] || "all";
const browser = await launch();
const errors = [], strangers = [], pictures = [], groups = {};
let failed = 0, checked = 0;

const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

// Opens the page of the first made-up server and waits until it knows everything about it.
async function open(host, screen = "desk", { look, device = "dark", hash = "", motion = false, sheets = true, gaps, before, with: given, ready = "body:not(.unread) #strip" } = {}) {
  const context = await browser.newContext({ ...deviceFor(screen), reducedMotion: motion ? "no-preference" : "reduce", colorScheme: device });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error" && !/Failed to load resource/.test(message.text())) errors.push(message.text()); });
  page.on("request", (request) => {
    if (!request.url().startsWith(`http://${address}:`)) strangers.push(request.url());
    if (/\.(jpe?g|png|webp|gif|avif|dds)(\?|$)/i.test(request.url())) pictures.push(request.url());
  });
  if (look) await page.addInitScript((chosen) => { if (!localStorage.getItem("warhost-look")) localStorage.setItem("warhost-look", JSON.stringify(chosen)); }, look);
  if (before) await page.addInitScript(before, given);
  if (!sheets) await page.route("**/maps/**", (route) => route.fulfill({ status: 404, body: "" }));
  // The game gets new maps now and then. gaps.undrawn is a ground nobody has drawn yet, gaps.zoneless one whose zones are not known.
  if (gaps) await page.route("**/maps/index.json", async (route) => {
    const index = await (await route.fetch()).json();
    for (const [id, use] of Object.entries(index.maps)) {
      if (use.sheet === gaps.undrawn) delete index.maps[id];
      else if (use.sheet === gaps.zoneless) Object.assign(use, { zones: [], spawns: [] });
    }
    await route.fulfill({ json: index });
  });
  await page.goto(host.base + hash);
  if (ready) await page.waitForSelector(ready);
  if (!/gate/.test(ready)) await page.waitForSelector("#wall[data-complete]", { state: "attached" });
  await page.evaluate(() => document.fonts.ready);
  return page;
}
const close = (page) => page.context().close();
const text = async (page, selector) => (await page.locator(selector).innerText()).replace(/\s+/g, " ").trim();
const until = (page, selector, pattern, timeout = 12000) => page.waitForFunction(([where, source]) => {
  const el = document.querySelector(where);
  return el && new RegExp(source).test(el.innerText.replace(/\s+/g, " ").trim());
}, [selector, pattern.source], { timeout }).then(() => true, () => false);
// Waits only until it is there, not until it is in view. The tile of a second server comes a moment after the page.
const click = (page, selector) => page.locator(selector).first().evaluate((el) => el.click());
const tiles = (page, count) => page.waitForFunction((all) => document.querySelectorAll(".tile:not(.empty)").length === all, count); // those with a server
const calm = (page) => page.waitForTimeout(660); // the page takes no presses for 0.6 s after the save bar or the question was used
const pick = (page, id) => page.evaluate((map) => {
  const button = document.querySelector(`[data-id="${map}"]`);
  button.scrollIntoView({ block: "center", behavior: "instant" });
  button.click();
}, id);
const isRead = (page) => page.waitForSelector("body:not(.unread) #strip"); // the settings of the open server are there
// Where to press. A moment after a scroll the bar makes room for the button for all five servers on a phone, or takes it away, and that moves
// what is beside it. So the place counts only once the bar has noticed the scroll and nothing has moved for two frames.
const middle = (page, selector) => page.evaluate(async (where) => {
  const place = () => { const box = document.querySelector(where).getBoundingClientRect(); return [box.x + box.width / 2, box.y + box.height / 2]; };
  const tiles = document.getElementById("tiles"), head = document.getElementById("head");
  const hasNoticed = () => head.hidden || head.classList.contains("stuck") === (tiles.getBoundingClientRect().bottom < 0);
  for (let now = place(), look = 0; ; look += 1) {
    await new Promise((resolve) => { requestAnimationFrame(() => requestAnimationFrame(resolve)); });
    const before = now;
    now = place();
    if (look > 300 || (hasNoticed() && now.join() === before.join())) return now;
  }
}, selector);
const tap = (page, screen, at) => isTouch(screen) ? page.touchscreen.tap(...at) : page.mouse.click(...at);
// Two taps on one place, a tenth of a second apart. A busy machine can deliver the second one so late that it is a tap of its own. Then
// there is another try. The page's own clock decides. `ready` prepares each try and returns the place.
async function doubleTap(page, screen, ready) {
  for (let turn = 0; turn < 8; turn += 1) {
    const at = await ready(turn > 0);
    await page.evaluate(() => {
      if (!window.taps) addEventListener("click", (e) => { if (e.isTrusted) window.taps.push(e.timeStamp); }, true);
      window.taps = [];
    });
    await tap(page, screen, at);
    await page.waitForTimeout(120);
    await tap(page, screen, at);
    await page.waitForTimeout(700);
    const [first, second = first] = await page.evaluate(() => window.taps);
    if (second - first < 500) return;
  }
  throw new Error("this machine is too busy for a double tap");
}
const fetchState = (page, port) => page.evaluate((one) => fetch(`/api/s/${one}/state`).then((reply) => reply.json()), port); // with the sign-in of the page
const state = (host, number) => fetch(`${host.base}api/s/${host.id(number)}/state`).then((reply) => reply.json());
const accessibility = async (page, colours = true) => {
  await page.evaluate(axe);
  return page.evaluate(async (withColours) => (await window.axe.run({ include: [["html"]], exclude: [[".wall li:nth-child(n+9)"]] }, { resultTypes: ["violations"], rules: { "color-contrast": { enabled: withColours } } }))
    .violations.map((rule) => rule.id + ": " + rule.nodes.slice(0, 3).map((node) => node.target.join(" ")).join(", ")), colours);
};
const PADDY = "RDPort_PaddyField_2v2_CONQ", AIRPORT = "_3x3_Airport_3vs3_CONQ", HESSE = "_2x2_Hesse_2vs2_CONQ";

// ---------- all ten looks ----------

groups.looks = async ({ id, machine, ok, note, part: palette }) => {
  for (const light of ["dark", "light"]) {
    const low = [], bad = [], wide = [], best = { text: 99, edge: 99, symbol: 99, zone: 99 };
    for (const screen of ["desk", "phone"]) {
      const host = await machine({ states: ["lobby", "match", "crashed", "stopped", "stopped"], password: "secret", step: 60 });
      const page = await open(host, screen, { look: { palette, light }, ready: "#gate:not([hidden])" });
      const measure = async (view, colours = false) => {
        await page.waitForTimeout(60);
        const found = await page.evaluate(contrast);
        for (const kind of Object.keys(best)) best[kind] = Math.min(best[kind], found.best[kind]);
        low.push(...found.low.map((one) => `${screen} ${view}: ${one}`));
        bad.push(...(await accessibility(page, colours)).map((one) => `${screen} ${view}: ${one}`));
        wide.push(...(await page.evaluate(tooWide)).map((one) => `${screen} ${view}: ${one}`));
      };
      const go = (number) => click(page, `#srv-${id(number)}`);
      await page.click("#gate-form button");
      await measure("sign-in", true);
      await page.fill("#pw", "secret");
      await page.keyboard.press("Enter");
      await isRead(page);
      await page.waitForTimeout(400);
      await tiles(page, 5);
      await measure("lobby", true);
      await host.tell({ server: 3, state: "empty" }, { server: 1, do: { command: "about", nickname: "The other evening" } },
        { more: { left_out: [{ port: 20410, folder: "20410/settings" }], strays: [{ folder: "warno-pve", why: "name" }] } });
      await pick(page, "_3x3_WFuldaMalkes_3v3_CONQ");
      await page.waitForTimeout(300);
      await measure("picked map");
      await host.tell({ server: 0, save: { serverName: "Theirs", map: PADDY, mods: ["3811913066"], players: 4, team: 2 } });
      await page.waitForSelector("#dock-theirs");
      await measure("two people changed it");
      await page.click("#dock-theirs");
      await calm(page);
      await click(page, "#tab-mods");
      await click(page, "#mod-3595948209");
      await measure("mods");
      await click(page, "#dock-undo");
      await calm(page);
      await page.evaluate(() => scrollTo(0, 0));
      await page.click("#look-open");
      await measure("appearance");
      await page.keyboard.press("Escape");
      await host.tell({ server: 1, state: "match", players: 4 });
      await go(1);
      await until(page, "#srv-seats", /4 of 4/);
      await click(page, "#tab-maps");
      await page.evaluate(() => scrollTo(0, 0));
      await page.click("#go-big");
      await measure("the question");
      await page.click("#ask-later");
      await until(page, "#srv-state-sub", /Stops when everyone/);
      await calm(page);
      await measure("waits until all have left");
      await page.click("#enlarge");
      await page.waitForTimeout(300);
      await measure("large map");
      await page.click("#large-close");
      await go(2);
      await until(page, "#slips", /ended by itself/);
      await measure("a crash");
      if (screen === "phone") await click(page, "#srv-free");
      else await go(3);
      await until(page, "#shut", /This slot is free/);
      await measure("an empty slot", true);
      await host.tell({ server: 3, state: "held" });
      await until(page, "#shut", /Another container/);
      await measure("a server WARHOST leaves alone");
      await host.tell({ server: 3, state: "example" });
      await until(page, "#slips", /example/);
      await measure("the example");
      await go(4);
      await isRead(page);
      await click(page, "#tab-rules");
      await page.evaluate(() => {
        for (const value of ["pve", "2"]) document.querySelector(`#rules input[value="${value}"]`).click();
        for (let i = 0; i < 4; i += 1) document.querySelector("[aria-label='More: Max players']").click();
        document.querySelector("#add-deck").click();
        document.querySelector("#r-serverName").value = "";
        document.querySelector("#r-serverName").dispatchEvent(new Event("input", { bubbles: true }));
        document.querySelector("#dock-save").click();
      });
      await calm(page);
      await measure("rules with mistakes", true);
      await click(page, "#dock-undo");
      await calm(page);
      await click(page, `#go-${id(4)}`);
      await measure("starting");
      await host.tell({ layout: "one" }, { more: { left_out: [], strays: [] } });
      await until(page, "#slips", /room for five servers/);
      await page.click("#slips summary");
      await measure("one server in the container");
      await host.end();
      await until(page, "#slips", /lost contact/, 20000);
      await measure("no contact");
      await close(page);
    }
    ok(`${palette} ${light}: contrast`, !low.length, low.slice(0, 12).join("\n      "));
    note(`lowest text ${best.text.toFixed(2)}, edge ${best.edge.toFixed(2)}, symbol ${best.symbol.toFixed(2)}, zone ${best.zone.toFixed(2)}`);
    ok(`${palette} ${light}: axe-core finds nothing`, !bad.length, [...new Set(bad)].slice(0, 8).join("\n      "));
    ok(`${palette} ${light}: nothing wider than the screen`, !wide.length, [...new Set(wide)].slice(0, 8).join("; "));
  }
};

// ---------- sizes ----------

groups.sizes = async ({ id, machine, ok, part: count }) => {
  const host = await machine({ states: ["lobby", "match", "failed", "stopped", "ai"].slice(0, count) });
  for (const screen of Object.keys(SCREENS)) {
    const page = await open(host, screen), wide = [], small = [];
    const measure = async () => {
      wide.push(...await page.evaluate(tooWide));
      if (screen === "phone") small.push(...await page.evaluate(tooSmall));
    };
    await tiles(page, count);
    for (let server = 0; server < count; server += 1) {
      await click(page, `#srv-${id(server)}`);
      await isRead(page);
      for (const tab of ["maps", "mods", "rules"]) {
        await click(page, "#tab-" + tab);
        await measure();
      }
    }
    if (count < 5) {
      await click(page, await page.locator("#srv-free").count() ? "#srv-free" : `#srv-${id(4)}`);
      await page.waitForSelector("#shut:not([hidden])");
      await measure();
    }
    ok(`${count} servers, ${screen}: no sideways scrolling`, !wide.length, [...new Set(wide)].join("; "));
    if (screen === "phone") ok(`${count} servers, phone: every control is at least 44 x 44`, !small.length, [...new Set(small)].join("; "));
    const shared = SCREENS[screen][0] <= 860, rows = await page.locator(".tile").count(), empty = await page.locator(".tile.empty").count();
    ok(`${count} servers, ${screen}: five places, and on a phone one row for all that are empty`, rows === (shared ? Math.min(count + 1, 5) : 5) && empty === rows - count, `${rows} tiles, ${empty} empty`);
    if (count === 1) ok(`one server, ${screen}: nothing counts it`, !(await text(page, "#wh-count")) && await text(page, "#all-word") === "List", await text(page, "header"));
    await close(page);
  }
  await host.end();
};

// ---------- answers that are not there yet ----------

groups.early = async ({ machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"] }), page = await open(host, "phone", { ready: "body:not(:has(#gate:not([hidden])))" }), wrong = [];
  page.on("pageerror", (error) => wrong.push(error.message));
  await page.route("**/api/servers", (route) => route.abort());
  await page.reload();
  for (const isOpen of [true, false, true, false]) {
    await page.click("#look-open");
    await page.waitForSelector("#look", { state: isOpen ? "visible" : "hidden" });
  }
  await page.unroute("**/api/servers");
  await isRead(page);
  ok("Appearance opens and closes before any server has answered, and the page goes on", !wrong.length && new URL(page.url()).hash === `#${host.id(0)}/maps`, wrong.join("; ") || page.url());
  await page.route("**/api/servers", async (route) => {
    const reply = await route.fetch(), answer = await reply.json();
    for (const tile of answer.servers) if (tile.state !== "empty") tile.state = "no_answer";
    await route.fulfill({ response: reply, json: answer });
  });
  await click(page, "#go-big");
  for (let look = 0; look < 2; look += 1) await page.waitForResponse("**/api/servers");
  await page.waitForTimeout(100);
  ok("a WARHOST that answers slowly is not called silent, and an open question stays", await page.locator("#ask-no").isVisible() && /In lobby/.test(await text(page, "#srv-state")) && /^Stopped/.test(await text(page, `#ts-${host.id(1)}`)),
    await text(page, "#strip") + " | " + await text(page, `#ts-${host.id(1)}`));
  await close(page);
};

// ---------- what has to fit on the first screen ----------

groups.layout = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "stopped", "stopped"] });
  let page = await open(host, "laptop");
  await tiles(page, 5);
  ok("a tile and its button are two controls, not one inside the other", await page.evaluate(() => [...document.querySelectorAll(".tile")].every((tile) => { const [open, go] = [tile.querySelector(".t-open"), tile.querySelector(".go")]; return !open.contains(go) && !go.contains(open); })));
  await page.click(`#srv-${id(3)}`);
  await isRead(page);
  await page.click("#tab-rules");
  const boxes = (selector) => page.evaluate((all) => [...document.querySelectorAll(all)].filter((el) => el.checkVisibility()).map((el) => { const { top, bottom } = el.getBoundingClientRect(); return { top, bottom }; }), selector);
  const lowest = (all) => Math.max(...all.map(({ bottom }) => bottom)), highest = (all) => Math.min(...all.map(({ top }) => top));
  const rules = await boxes(".rule");
  ok("1366x768, five servers: all 12 rules of players against players are on the screen without scrolling", rules.length === 12 && await page.evaluate(() => scrollY) === 0 && lowest(rules) <= 768, `${rules.length} rules down to ${lowest(rules)} px`);

  await host.tell({ server: 0, mod: { id: "3705706772", latest: 15 } });
  await click(page, `#srv-${id(0)}`);
  await until(page, "#slips", /is out/);
  await page.evaluate(() => scrollTo(0, document.querySelector(".tabs").getBoundingClientRect().top + scrollY - document.querySelector(".strip").offsetHeight - 14));
  await page.click("#r-serverName");
  await page.keyboard.type("x");
  await page.waitForTimeout(200);
  const [all, [strip], [dock]] = [await boxes(".rule, .tabs"), await boxes("#strip"), await boxes("#dock")];
  ok("with a notice and the save bar open the rules still fit between the strip and the bar", highest(all) >= strip.bottom && lowest(all) <= dock.top, `rules from ${highest(all)} to ${lowest(all)}, free from ${strip.bottom} to ${dock.top}`);
  await click(page, "#dock-undo");

  // The number of maps and the key stand beside the first heading and may never run into it.
  for (const screen of ["desk", "laptop", "tablet", "phone"]) {
    await page.setViewportSize({ width: SCREENS[screen][0], height: SCREENS[screen][1] });
    await click(page, "#tab-maps");
    const hits = await page.evaluate(async () => {
      const found = [], from = document.getElementById("f-src");
      for (const { value } of from.options) {
        for (const rule of ["all", "Destruction"]) {
          document.querySelector(`#f-rule [value=${rule}]`).click();
          from.value = value;
          from.dispatchEvent(new Event("change", { bubbles: true }));
          await new Promise((resolve) => { requestAnimationFrame(resolve); });
          const heading = document.querySelector(".bay:not([hidden]) h3"), range = document.createRange();
          if (!heading) continue;
          range.selectNodeContents(heading);
          const words = [...document.querySelectorAll("#found *")].filter((el) => el.checkVisibility() && !el.children.length).map((el) => el.getBoundingClientRect()).filter((box) => box.width);
          if ([...range.getClientRects()].some((a) => a.width > 1 && words.some((b) => a.left < b.right && b.left < a.right && a.top < b.bottom - 1 && b.top < a.bottom - 1))) found.push(`${value} ${rule}`);
        }
      }
      document.getElementById("clear").click();
      return found;
    });
    ok(`${screen}: the number of maps and the key never run into the heading of a size, for any pack`, !hits.length, hits.join("; "));
  }
  await close(page);

  page = await open(host, "phone");
  await tiles(page, 5);
  const phone = await page.evaluate(() => ({ rows: [...document.querySelectorAll(".tile")].map((tile) => tile.offsetHeight), strip: document.getElementById("strip").getBoundingClientRect().bottom, map: document.querySelector("#wall [data-id]").getBoundingClientRect().top }));
  ok("phone: five servers are five even rows, and they and the strip are on the first screen", Math.max(...phone.rows) <= 62 && Math.max(...phone.rows) - Math.min(...phone.rows) <= 1 && phone.strip <= 844, JSON.stringify(phone));
  await host.tell({ server: 0, mod: { id: "3705706772", latest: 14 } });
  await until(page, "#slips", /^$/);
  const first = await page.evaluate(() => document.querySelector("#wall [data-id]").getBoundingClientRect().top + scrollY);
  ok("phone: the first map comes within a little more than one screen, with the nickname above it", first <= 945, `${Math.round(first)} px down`);
  await page.fill("#q", "x".repeat(70));
  ok("phone: a long word that no map has does not make the page wider", await page.locator("#none").isVisible() && !(await page.evaluate(tooWide)).length, (await page.evaluate(tooWide)).join("; "));
  await click(page, "#none-clear");
  await page.setViewportSize({ width: 640, height: 900 });
  await host.tell({ server: 1, state: "crashed" });
  await until(page, `#ts-${id(1)}`, /Starts again soon/);
  ok("in a narrow window the state on a tile ends with three dots where it has no room", !(await page.evaluate(cutOff)).length, (await page.evaluate(cutOff)).join("; "));
  await host.tell({ server: 1, state: "stopped" });
  await page.setViewportSize({ width: 390, height: 844 });

  // Red means a problem. The PACT look is red by day whatever the server does, and never in the dark.
  const ground = () => page.evaluate(() => ["#strip", ".tile.current"].map((part) => getComputedStyle(document.querySelector(part)).backgroundColor)), seen = {};
  for (const theme of ["dark", "light"]) {
    await page.evaluate((now) => { document.documentElement.dataset.theme = now; }, theme);
    await click(page, `#srv-${id(0)}`);
    const running = await ground();
    await click(page, `#srv-${id(1)}`);
    seen[theme] = { running, stopped: await ground() };
  }
  const redness = (colour) => { const [r, g, b] = colour.match(/\d+/g).map(Number); return r - Math.max(g, b); };
  ok("red never means stopped", seen.dark.stopped.every((colour) => redness(colour) < 20) && seen.light.running.join() === seen.light.stopped.join(), JSON.stringify(seen));
  await close(page);
  await host.end();
};

// ---------- start and stop ----------

groups.start = async ({ id, machine, ok, part: screen }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "stopped", "ai"], step: 2.5 }), page = await open(host, screen), named = (what) => `${screen}: ${what}`;
  const foot = (n) => text(page, `#ts-${id(n)}`), go = (n) => text(page, `#go-${id(n)}`);
  ok(named("a stopped server says so and offers Start"), /^Stopped/.test(await foot(1)) && await go(1) === "Start");
  // The page itself writes down what its tile says, because nobody out here looks often enough on a busy machine.
  await page.evaluate((id) => {
    const tile = document.getElementById(id), note = () => {
      const now = tile.innerText.replace(/\s+/g, " ").trim();
      if (now !== window.steps.at(-1)) window.steps.push(now);
    };
    window.steps = [];
    new MutationObserver(note).observe(tile, { childList: true, subtree: true, characterData: true });
  }, `ts-${id(1)}`);
  await page.click(`#go-${id(1)}`, { clickCount: 2, delay: 20 });
  ok(named("Start works without opening the server first, asks nothing, and a double tap does not stop it"), /^Starting/.test(await foot(1)) && await text(page, "#srv-name") === "Quick 2v2 | Jungle Law" && await page.locator("#ask").isHidden());
  await until(page, `#ts-${id(1)}`, /^In lobby/, 30000);
  const steps = await page.evaluate(() => window.steps);
  ok(named("the steps are said in words, and then it is in the lobby"), steps.some((step) => /Checking mods/.test(step)) && steps.some((step) => /Opening the lobby/.test(step)) && /In lobby.*0 of 4/.test(steps.at(-1)), steps.join(" > "));
  await calm(page);
  await wait(600);
  await page.click(`#go-${id(1)}`);
  ok(named("Stop with nobody in asks nothing"), await page.locator("#ask").isHidden() && /^Stopp/.test(await foot(1)));
  ok(named("and then it is stopped, and the sheet says what it is ready to start with"), await until(page, `#ts-${id(1)}`, /^Stopped/) && await text(page, "#plate-title") === "Ready to start with" && await page.locator("#restart").count() === 0);

  await click(page, `#srv-${id(0)}`);
  await page.waitForTimeout(700);
  await page.click(`#go-${id(0)}`);
  ok(named("Stop with people in asks, with the real number and three answers"), /^2 people are in the lobby on Friday 3v3/.test(await text(page, "#ask-title")) && (await page.locator("#ask button").allInnerTexts()).join("|") === "Stop when everyone has left|Stop now|Cancel");
  await page.keyboard.press("Escape");
  ok(named("Escape cancels, and the focus goes back to the button"), await page.locator("#ask").isHidden() && await page.evaluate(() => document.activeElement.id) === `go-${id(0)}` && /In lobby/.test(await foot(0)));
  await calm(page);
  await page.click("#go-big");
  await page.click("#ask-later");
  ok(named("Stop when everyone has left: tile and strip both say it, and it can be called off"), await until(page, `#ts-${id(0)}`, /Stops when empty, 2 still in/) && /Stops when everyone has left/.test(await text(page, "#srv-state-sub")) && await text(page, "#go-big") === "Keep running");
  await calm(page);
  const stopNow = screen === "phone" ? "#stop-now-s" : "#stop-now";
  ok(named("while it waits, Stop now is there too"), await page.locator(stopNow).isVisible());
  await page.click("#go-big");
  ok(named("Keep running calls it off"), await until(page, "#go-big", /^Stop$/) && !(await state(host, 0)).stops_when_empty);
  await calm(page);
  await host.tell({ server: 0, state: "match", players: 4 });
  ok(named("a match has its minutes, by the server's clock"), await until(page, "#srv-state", /In a match/) && /23 min/.test(await text(page, "#srv-state-sub")), await text(page, "#srv-state-sub"));
  await page.click("#go-big");
  ok(named("a match is named as a match"), /^4 people are in a match/.test(await text(page, "#ask-title")) && /ends the match/.test(await text(page, "#ask p")));
  await host.tell({ server: 0, state: "lobby", players: 1 });
  ok(named("the question follows what happens meanwhile"), await until(page, "#ask-title", /^1 person is in the lobby/));
  await page.click("#ask-now");
  ok(named("Stop now stops at once"), /^Stopp/.test(await foot(0)) && await until(page, `#ts-${id(0)}`, /^Stopped/));

  await click(page, `#srv-${id(4)}`);
  await until(page, "#srv-name", /Beginners/);
  await calm(page);
  ok(named("with computer players the page does not claim to know who is in"), !/\d of \d/.test(await foot(4)) && /AI/.test(await foot(4)), await foot(4));
  await page.click(`#go-${id(4)}`);
  ok(named("and Stop says why it cannot wait until everyone has left"), /Somebody may be in/.test(await text(page, "#ask-title")) && /counts the AI like people/.test(await text(page, "#ask p")) && (await page.locator("#ask button").allInnerTexts()).join("|") === "Stop now|Cancel");
  await page.click("#ask-no");
  await close(page);
  await host.end();

  // Everything is off, which is the usual evening.
  const rest = await machine({ states: ["stopped", "stopped", "stopped", "stopped", "stopped"], step: 4 }), calmer = await open(rest, screen), tile = (n) => text(calmer, `#ts-${id(n)}`);
  await until(calmer, `#ts-${id(4)}`, /^Stopped/);
  ok(named("All 5 stopped is said when it is so"), await until(calmer, "#wh-count", /^All 5 stopped$/), await text(calmer, "#wh-count"));
  const undone = [];
  // The page presses the second time itself, because the way from here can take a second on a busy machine. Returns how much later that was.
  const pressTwice = async (id, pause) => {
    const second = calmer.evaluate(([one, after]) => new Promise((resolve) => {
      const button = document.getElementById(one);
      button.addEventListener("click", ({ timeStamp }) => setTimeout(() => { button.click(); resolve(Math.round(performance.now() - timeStamp)); }, after), { once: true });
    }), [id, pause]);
    await calmer.click("#" + id);
    return second;
  };
  for (const [n, pause] of [[1, 150], [2, 700], [3, 1200], [4, 1900]]) {
    let took = await pressTwice(`go-${id(n)}`, pause);
    for (let turn = 0; turn < 6 && took > 2300; turn += 1) { // too late to be impatient, so once more
      await rest.tell({ server: n, state: "stopped" });
      await until(calmer, `#go-${id(n)}`, /^Start$/);
      await calm(calmer);
      took = await pressTwice(`go-${id(n)}`, pause);
    }
    await calmer.waitForTimeout(60);
    if (took > 2300 || !/^Starting/.test(await tile(n))) undone.push(`${took} ms: ${await tile(n)}`);
  }
  ok(named("an impatient second press within two seconds does not undo Start"), !undone.length, undone.join("; "));
  // How far the four are by now depends on the machine.
  const count = await calmer.evaluate(() => {
    const words = [...document.querySelectorAll(".t-state")].map((el) => el.innerText), of = (word) => words.filter((one) => one.startsWith(word)).length, [up, starting] = [of("In lobby"), of("Starting")];
    return { said: document.getElementById("wh-count").innerText, right: [up && `${up} running`, starting && `${starting} starting`].filter(Boolean).join(", "), starting };
  });
  ok(named("the count names what is going on"), count.starting && (screen === "phone" ? count.right.startsWith(count.said) : count.said === count.right), JSON.stringify(count));
  await calmer.waitForTimeout(1300);
  await calmer.click(`#go-${id(4)}`);
  ok(named("a later press stops it, in the middle of its start"), await until(calmer, `#ts-${id(4)}`, /^Stop/, 3000), await tile(4));

  // A picked map that is not saved belongs to its server, whichever one is open.
  await click(calmer, `#srv-${id(0)}`);
  await isRead(calmer);
  await pick(calmer, PADDY);
  await click(calmer, `#srv-${id(4)}`);
  ok(named("a tile with unsaved changes says so, and its button says Save and start"), await until(calmer, `#go-${id(0)}`, /^Save and start$/) && /Not saved/.test(await text(calmer, `#srv-${id(0)}`)));
  await calmer.evaluate(() => scrollTo(0, 0)); // on a phone the tiles are out of sight at the wall
  await calmer.click(`#go-${id(0)}`);
  const where = () => calmer.evaluate(() => document.getElementById("dock-save").getBoundingClientRect().left);
  await until(calmer, `#ts-${id(0)}`, /^Starting/);
  ok(named("and that starts the new map"), await until(calmer, `#ts-${id(0)}`, /^Starting.*Opening/, 15000) && (await state(rest, 0)).running.map === PADDY && await calmer.locator("#dock").isHidden());
  await click(calmer, `#srv-${id(0)}`);
  await pick(calmer, HESSE);
  await calmer.waitForTimeout(100);
  const [before, off] = [await where(), await calmer.locator("#dock-go").isDisabled()];
  ok(named("the buttons of the save bar keep their place when the lobby opens"), off && await until(calmer, `#ts-${id(0)}`, /^In lobby/, 15000) && await where() === before && await calmer.locator("#dock-go").isEnabled());
  if (screen === "desk") {
    await click(calmer, "#dock-undo");
    await rest.tell({ server: 0, state: "stopped" });
    await until(calmer, `#go-${id(0)}`, /^Start$/);
    // Scrolled until the upper part of the button is gone.
    await calmer.evaluate((port) => {
      scrollTo({ top: 0, behavior: "instant" });
      scrollTo({ top: document.getElementById("go-" + port).getBoundingClientRect().top + 10, behavior: "instant" });
    }, id(0));
    const box = await calmer.locator(`#go-${id(0)}`).boundingBox(), down = await calmer.evaluate(() => scrollY);
    await calmer.waitForTimeout(700); // after Undo the page takes no presses for a moment
    await calmer.mouse.click(box.x + 20, box.y + box.height - 5, { delay: 60 });
    ok("a tile that is half out of sight: its button works, and the page does not jump under the mouse", box.y < 0 && await until(calmer, `#ts-${id(0)}`, /^Starting/, 4000) && Math.abs(await calmer.evaluate(() => scrollY) - down) < 2, `${box.y}, ${down}`);
  }
  await close(calmer);
  await rest.end();
};

// ---------- every state has its own look and words ----------

groups.states = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["failed", "held", "double", "folder", "taken"], step: 60 });
  const page = await open(host), foot = (n) => text(page, `#ts-${id(n)}`), go = (n) => page.locator(`#go-${id(n)}`), stage = () => text(page, "#shut");
  const closed = { 1: [/^Problem ?, Another container has it/, /Another container runs this server.*30 seconds/], 2: [/^Problem ?, Two folders for one port/, /Two folders say they are this server.*Take one of them away/],
    3: [/^Problem ?, Folder can't be used/, /folder of this server cannot be used.*20\d\d\d\/settings|cannot use the folder/] };
  const wrong = [];
  for (const [key, [tile, words]] of Object.entries(closed)) {
    const n = Number(key);
    if (!tile.test(await foot(n)) || await go(n).isVisible()) wrong.push(await foot(n));
    await page.click(`#srv-${id(n)}`);
    if (!words.test(await stage()) || !/leaves it alone/.test(await stage()) || !await page.locator("#table").isHidden() || await page.locator("#go-big, #set-up").count() || !await page.locator("#dock").isHidden()) wrong.push(await stage());
  }
  ok("a server that WARHOST leaves alone: the tile says why, opened it says more, and nothing offers what cannot work", !wrong.length, wrong.join(" | "));
  ok("it counts as a problem, and an empty slot does not count", await text(page, "#wh-count") === "4 problems", await text(page, "#wh-count"));
  await page.click(`#srv-${id(4)}`);
  ok("an empty slot whose port is taken: says so, and there is no Set up", /^Port in use/.test(await foot(4)) && /cannot be used now.*is in use by another container or program/.test(await stage()) && await page.locator("#go-big, #set-up, .tile.empty .go:visible").count() === 0, await foot(4) + " | " + await stage());
  await host.tell({ server: 4, state: "bring" });
  ok("one that waits for files of your own: what to bring, and that a restart stops all", await until(page, "#shut", /your own files.*Write Config From Form.*stops all its servers/) && await page.locator("#set-up").count() === 0 && !/Something is wrong/.test(await text(page, "#slips")), await stage() + " | " + await text(page, "#slips"));
  await host.tell({ server: 1, state: "stopped" });
  await click(page, `#srv-${id(1)}`);
  ok("a server that is free again comes back by itself, with its settings", await until(page, "#srv-state", /Stopped/) && await page.locator("#table").isVisible() && await until(page, "#plate-name", /Jungle Law/));

  await click(page, `#srv-${id(0)}`);
  await host.tell({ server: 0, state: "failed" });
  ok("ended by itself: says when and what to do", await until(page, "#slips", new RegExp(`ended by itself at \\d+:\\d\\d[\\s\\S]*click .* and choose Logs.*begin with \\[${id(0)}\\]`)) && await text(page, "#go-big") === "Start", await text(page, "#slips"));
  await host.tell({ server: 0, state: "crashed" });
  ok("a crash that is repaired by itself: says so and offers to leave it off", await until(page, "#srv-state-sub", /Starts again at \d/) && await page.locator("#stop-trying").isVisible() && /do not have to do anything/.test(await text(page, "#slips")));
  await page.click("#stop-trying");
  ok("and then it stays off", await until(page, `#ts-${id(0)}`, /^Stopped/));
  await host.tell({ server: 0, state: "failed", more: { problem: "The Version of WEST FULDA 1.0 is not known.", problem_code: "mod", problem_mod: "3363584349" } });
  ok("a start that was refused: which mod, and what to do", await until(page, "#slips", /could not start[\s\S]*could not read WEST FULDA 1.0 on Steam[\s\S]*press Start to try again/), await text(page, "#slips"));
  await host.tell({ server: 0, state: "failed", more: { problem: "Game port 10400 is already in use. WARHOST looks every 30 seconds, and starts the server by itself once that is over.", problem_code: "port", starts_again_at: 2000000000 } });
  ok("a port that is taken for a while: it starts by itself, and nothing about a crash", await until(page, "#srv-state-sub", /starts by itself once it can/) && /10400 is already in use[\s\S]*looks every 30 seconds/.test(await text(page, "#slips")) && !/ended|third time/.test(await text(page, "#head") + await text(page, "#slips")), await text(page, "#slips"));
  await host.tell({ server: 0, state: "stopped", more: { problem: "WARHOST cannot write into the settings folder.", problem_code: "settings" } });
  ok("trouble with the settings folder is said of a stopped server too", await until(page, "#slips", /wrong with this server's settings folder[\s\S]*cannot write/) && await page.locator("#go-big").isEnabled(), await text(page, "#slips"));
  await host.tell({ server: 0, state: "eugen" });
  ok("up and not online: Problem, with what to check", await until(page, "#srv-state-sub", /Nobody can find it/) && /can't reach WARNO's online service/.test(await text(page, "#slips")) && /No answer/.test(await text(page, "#facts")) && await text(page, "#go-big") === "Stop", await text(page, "#head") + await text(page, "#slips") + await text(page, "#facts"));
  await host.tell({ server: 0, state: "lobby", more: { restarting: true } });
  ok("a restart that is being prepared: says so, and Stop still works", await until(page, "#srv-state-sub", /then restarts/) && await page.locator("#restart").isDisabled() && await page.locator("#go-big").isEnabled());
  await host.tell({ server: 0, state: "stopping", more: { restarting: true } });
  ok("and while it goes down: Then it starts again", await until(page, "#srv-state-sub", /Then it starts again/) && await page.locator("#go-big").isDisabled());
  await close(page);
  await host.end();
};

// ---------- empty slots and new servers ----------

groups.slots = async ({ id, machine, ok, part: screen }) => {
  const named = (what) => `${screen}: ${what}`, isShared = isTouch(screen), tileOf = (n) => isShared ? "#srv-free" : `#srv-${id(n)}`;

  // A new install: one example, four empty slots.
  let host = await machine({ states: ["example"], step: 0.4 }), page = await open(host, screen);
  const slots = await page.locator(".tile.empty").allInnerTexts(), asked = [];
  page.on("request", (request) => { if (request.method() === "POST") asked.push(new URL(request.url()).pathname + " " + request.postData()); });
  ok(named("the empty slots are shown, on a phone in one row"), isShared ? slots.length === 1 && /4 free slots.*Set up/s.test(slots[0]) && slots[0].includes(`${id(1)} to ${id(4)}`) : slots.length === 4 && slots.every((words, n) => words.includes(String(id(n + 1))) && /Set up/.test(words)), slots.join(" | "));
  ok(named("one server needs no count"), await text(page, "#wh-count") === "", await text(page, "#wh-count"));
  ok(named("the example says what it is"), /^Stopped ?, ?Example/i.test(await text(page, `#ts-${id(0)}`)) && /This is an example server[\s\S]*nobody can see it yet[\s\S]*Name it/.test(await text(page, "#slips")), await text(page, `#ts-${id(0)}`) + " | " + await text(page, "#slips"));
  await page.click("#go-big");
  const field = () => page.evaluate(() => { const at = document.activeElement; return at.id === "name-new" && at.selectionStart === 0 && at.selectionEnd === at.value.length; });
  ok(named("the first Start of an unchanged example leads to its name, which can be typed over, and starts nothing"), await field() && !asked.length && /press Start again/.test(await text(page, "#slips")), asked.join() + " | " + await text(page, "#slips"));
  await calm(page);
  await page.keyboard.type("Thursday 2v2");
  await calm(page);
  await click(page, "#dock-go");
  ok(named("with a name of its own it starts, and is no example any more"), await until(page, "#srv-state", /In lobby/) && await page.locator("#slip-name").count() === 0 && (await state(host, 0)).running.serverName === "Thursday 2v2" && !(await state(host, 0)).example);

  // Opening writes nothing, Set up makes one server, and it stays off.
  asked.length = 0;
  await page.evaluate(() => scrollTo(0, 0));
  await (isShared ? page.tap("#srv-free") : page.click(tileOf(2)));
  const at = isShared ? 1 : 2;
  ok(named("a tap on an empty slot only opens it"), await until(page, "#shut", new RegExp(`This slot is free.*game port ${id(at)}`)) && await page.locator("#table").isHidden() && await page.locator("#plate").isHidden() && new URL(page.url()).hash === `#${id(at)}/maps` && !asked.length, await text(page, "#shut") + " " + page.url() + " " + asked.join());
  await calm(page);
  await page.click(isShared ? "#go-free" : "#set-up");
  ok(named("Set up makes a stopped example there"), await until(page, "#srv-state", /Stopped/) && await page.locator("#table").isVisible() && asked.length === 1 && asked[0].startsWith(`/api/s/${id(at)}/create`) && (await state(host, at)).example === true && (await state(host, at)).state === "stopped", asked.join());
  ok(named("and it is a tile of its own, in its place"), await page.locator(`.tile:not(.empty) #srv-${id(at)}`).count() === 1 && (await page.locator(".tile .t-open").evaluateAll((all) => all.map((one) => one.id))).join() === (isShared ? ["srv-" + id(0), "srv-" + id(1), "srv-free"] : [0, 1, 2, 3, 4].map((n) => "srv-" + id(n))).join());
  ok(named("two servers are counted, the empty slots not"), await text(page, "#wh-count") === "1 of 2 running" && await text(page, "#all-word") === "Both", await text(page, "#wh-count"));
  ok(named("and the focus is on its Start"), await page.evaluate(() => document.activeElement.id) === "go-big", await page.evaluate(() => document.activeElement.outerHTML.slice(0, 80)));
  await calm(page);
  if (screen === "desk") {
    await page.click("#go-big");
    await calm(page);
    asked.length = 0;
    await page.click("#go-big");
    ok("a second Start starts the example as it is", await until(page, "#srv-state", /In lobby/) && asked[0].startsWith(`/api/s/${id(at)}/start`), asked.join());
  }

  // From the tile, without opening it first. And the port may be taken in the moment of the press.
  await page.evaluate(() => scrollTo(0, 0));
  await calm(page);
  const next = isShared ? 2 : 1;
  await host.tell({ server: next, mood: "refuse" });
  await page.click(isShared ? "#go-free" : `#go-${id(next)}`);
  ok(named("a Set up that is refused: the sentence of WARHOST, and the slot is still empty"), await until(page, "#slips", /did not work[\s\S]*The disk is full/) && /This slot is free/.test(await text(page, "#shut")), await text(page, "#slips"));
  await host.tell({ server: next, mood: "good" });
  await calm(page);
  await page.click(isShared ? "#go-free" : `#go-${id(next)}`);
  ok(named("and the next one works"), await until(page, "#srv-state", /Stopped/) && (await state(host, next)).example === true && !/did not work/.test(await text(page, "#slips")), await text(page, "#slips"));

  // A port that is taken while its slot is looked at.
  const last = isShared ? 3 : 4;
  await page.evaluate(() => scrollTo(0, 0));
  await page.click(isShared ? "#srv-free" : `#srv-${id(last)}`);
  await host.tell({ server: last, state: "taken" });
  ok(named("a port that is taken meanwhile: said in the open slot, without Set up"), await until(page, "#shut", /cannot be used now/) && await page.locator("#set-up").count() === 0, await text(page, "#shut"));
  if (isShared) ok(named("the row of all empty slots counts the free ones and stays with the open one"), await until(page, "#srv-free", /1 free slot/) && await page.locator("#go-free").isHidden(), await text(page, "#tiles"));
  await host.tell({ server: last, state: "empty" });
  ok(named("and free again it can be set up"), await until(page, "#shut", /This slot is free/) && await page.locator("#set-up").isVisible());
  await close(page);

  // Five servers leave no row for empty ones.
  await host.end();
  host = await machine({ states: ["match", "stopped", "stopped", "stopped", "stopped"] });
  page = await open(host, screen, { hash: `#${id(0) - 7}/rules` });
  ok(named("an address with a port that has no server shows the first one"), await text(page, "#srv-name") === "Friday 3v3 | Ramstein Air Base", page.url());
  ok(named("five servers: no empty slot"), await page.locator(".tile").count() === 5 && await page.locator(".tile.empty, #srv-free").count() === 0);
  await close(page);
  await host.end();

  // The first visit shows what matters.
  for (const [states, first, why] of [[["stopped", "stopped", "lobby"], 2, "the first that runs"], [["empty", "held", "stopped"], 2, "without one, the first that is set up and not closed"], [["empty", "empty", "empty", "held"], 3, "a closed one before an empty slot"]]) {
    host = await machine({ states });
    page = await open(host, screen);
    ok(named("a first visit opens " + why), new URL(page.url()).hash === `#${id(first)}/maps`, page.url());
    await close(page);
    await host.end();
  }
};

// ---------- nickname and Auto start ----------

groups.about = async ({ id, machine, ok, part: screen }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "stopped", "stopped"] }), page = await open(host, screen), named = (what) => `${screen}: ${what}`;
  const asked = [], field = page.locator("#nickname"), name = () => text(page, "#srv-name"), tile = (n) => text(page, `#srv-${id(n)}`), about = async (n) => { const { nickname, auto_start: auto } = await state(host, n); return `${nickname}/${auto}`; };
  page.on("request", (request) => { if (/\/about$/.test(request.url())) asked.push(new URL(request.url()).pathname.split("/")[3] + " " + request.postData()); });
  const arrives = async (n, words) => { for (let look = 0; look < 40 && await about(n) !== words; look += 1) await wait(150); return await about(n) === words; };
  const visit = async (n) => { await page.evaluate(() => scrollTo(0, 0)); await click(page, `#srv-${id(n)}`); await isRead(page); };
  const typed = async (words) => { await field.focus(); await page.keyboard.press("ControlOrMeta+A"); await page.keyboard.type(words); };
  ok(named("the row under the sheet: a nickname only this page shows, and Auto start as WARHOST has it"), await text(page, "#hint-nickname") === "Only on this page" && await page.isChecked("#auto-start") && /^Starts with the container/.test(await text(page, "#auto-words")), await text(page, "#auto-words"));

  await typed("Friday crew");
  await page.keyboard.press("Enter");
  ok(named("Enter keeps the nickname, says so, and the name of the server for the players stays"), await until(page, "#hint-nickname", /^Saved$/) && await about(0) === "Friday crew/true" && await name() === "Friday crew" && /Friday crew.*Friday 3v3 \| Ramstein/.test(await tile(0)) && (await state(host, 0)).saved.serverName === "Friday 3v3 | Ramstein Air Base", await tile(0));
  ok(named("it is no change for the save bar, and needs no restart"), await page.locator("#dock").isHidden() && !/Waiting for the next start/.test(await text(page, "#slips")));
  ok(named("and it is the title of the tab"), /Friday crew/.test(await page.title()), await page.title());
  asked.length = 0;
  await typed("Something else");
  await page.keyboard.press("Escape");
  ok(named("Escape takes back what was typed"), await field.inputValue() === "Friday crew");
  await page.keyboard.press("Tab");
  await page.waitForTimeout(400);
  ok(named("and nothing was sent"), !asked.length && await about(0) === "Friday crew/true", asked.join());

  // The tap that leaves the field opens another tile.
  await visit(1);
  await typed("Second");
  await visit(2);
  await until(page, "#srv-name", /Big Team/);
  await typed("Third");
  await visit(1);
  ok(named("two in quick succession, each left by opening another tile: each server has its own"), await until(page, "#srv-name", /^Second$/) && await until(page, `#srv-${id(2)}`, /Third/) && await about(1) === "Second/true" && await about(2) === "Third/false" && await about(0) === "Friday crew/true" && await field.inputValue() === "Second", [await about(1), await about(2), await about(0), asked.join()].join(" | "));

  await until(page, "#copy", /Copy/);
  await page.evaluate(() => { window.copies = document.execCommand; document.execCommand = () => false; });
  await click(page, "#copy");
  const steps = await page.locator("#plate-memos textarea").inputValue();
  ok(named("the steps for friends have the name they can find, and not the nickname"), /Quick 2v2 \| Jungle Law/.test(steps) && !/Second/.test(steps), steps);
  await page.evaluate(() => { document.execCommand = window.copies; });

  // Several quick changes: the last one counts, and a tile from before does not turn it back.
  await page.route("**/about", async (route) => { await wait(700); await route.continue(); });
  asked.length = 0;
  await page.evaluate(async () => { // all five before the first answer, also on a busy machine
    for (let press = 0; press < 5; press += 1) {
      document.getElementById("auto-start").click();
      await new Promise((resolve) => { setTimeout(resolve, 40); });
    }
  });
  const flips = [];
  for (let look = 0; look < 24; look += 1) {
    flips.push(await page.isChecked("#auto-start"));
    await page.waitForTimeout(150);
  }
  ok(named("five quick presses on Auto start: the last one wins, the switch never turns back, and only what is needed is sent"), flips.every((on) => !on) && await about(1) === "Second/false" && asked.length <= 2, flips.join() + " " + asked.join());
  ok(named("a stopped server with it off: what a restart of the container does"), /^Stays off after an update or a reboot/.test(await text(page, "#auto-words")), await text(page, "#auto-words"));
  await page.unroute("**/about");
  await host.tell({ server: 1, state: "lobby" });
  ok(named("started by hand with it off: on for now"), await until(page, "#auto-words", /^On for now.*stays off until you press Start/), await text(page, "#auto-words"));
  await visit(0);
  await field.blur();
  await host.tell({ server: 0, state: "stopped" });
  ok(named("stopped by hand with it on: off for now, and it comes back with the container"), await until(page, "#auto-words", /^Off for now. It starts again with the container/), await text(page, "#auto-words"));

  // Another window.
  await host.tell({ server: 0, do: { command: "about", nickname: "From next door" } });
  ok(named("a nickname that somebody else has changed"), await until(page, "#srv-name", /^From next door$/, 6000) && await field.inputValue() === "From next door");
  await typed("Mine is not ready");
  await host.tell({ server: 0, do: { command: "about", nickname: "Next door again" } });
  await until(page, "#srv-name", /^Next door again$/, 6000);
  ok(named("does not take away what is being typed here"), await field.inputValue() === "Mine is not ready");
  await page.keyboard.press("Escape");
  ok(named("and Escape goes to the newest one"), await field.inputValue() === "Next door again", await field.inputValue());

  // An answer that gets lost: it arrived, or it did not.
  await page.route("**/about", async (route) => { await route.fetch(); await route.abort(); });
  await typed("Arrived");
  await page.keyboard.press("Enter");
  ok(named("the answer is lost and the nickname had arrived: it stays, and nothing is said"), await until(page, "#hint-nickname", /^Saved$/) && await name() === "Arrived" && await about(0) === "Arrived/true" && !/nickname/i.test(await text(page, "#slips")), await text(page, "#slips"));
  await page.unroute("**/about");
  await page.route("**/about", (route) => route.abort());
  await typed("Lost on the way");
  await page.keyboard.press("Enter");
  ok(named("it had not arrived: back to the old one, and the page says so"), await until(page, "#slips", /nickname was not saved/i) && await until(page, "#srv-name", /^Arrived$/), await text(page, "#slips") + " | " + await name());
  const still = await field.inputValue();
  await field.blur();
  ok(named("what was typed stays in the field for another try, until it is left"), still === "Lost on the way" && await field.inputValue() === "Arrived", still + ", then " + await field.inputValue());
  await page.unroute("**/about");
  await calm(page);
  await click(page, "#slip-close");
  // All of it, also the page's look at all servers. When that gets through before Start is pressed, the page tells about the nickname at
  // once, and Start clears that as it clears every older notice.
  await page.route("**/api/**", (route) => route.abort());
  await typed("Lost with a start");
  await page.keyboard.press("Enter");
  await click(page, `#go-${id(0)}`);
  await until(page, "#slips", /did not answer in time/);
  await page.unroute("**/api/**");
  await until(page, `#ts-${id(0)}`, /Stopped/);
  ok(named("the connection is gone for a nickname and a Start: afterwards the page still says that the nickname was not saved"), await until(page, "#slips", /nickname was not saved/i) && (await wait(1500), /nickname was not saved/i.test(await text(page, "#slips"))), await text(page, "#slips"));
  await calm(page);
  await click(page, "#slip-close");
  await page.route("**/about", async (route) => { await wait(600); await route.abort(); }, { times: 1 });
  await typed("First thought");
  await page.keyboard.press("Enter");
  await typed("Second thought");
  await page.keyboard.press("Enter");
  ok(named("the first of two answers is lost: the second nickname still gets there"), await arrives(0, "Second thought/true") && await until(page, "#hint-nickname", /^Saved$/) && await name() === "Second thought" && !/nickname/i.test(await text(page, "#slips")), await name() + " | " + await about(0) + " | " + await text(page, "#slips"));
  await typed("Arrived");
  await page.keyboard.press("Enter");
  await until(page, "#srv-name", /^Arrived$/);
  await typed("An RTL mark \u202e turns words around");
  await page.keyboard.press("Enter");
  ok(named("one that WARHOST refuses: its sentence, and the old one is back"), await until(page, "#slips", /nickname was not saved[\s\S]*at most 40 characters/i) && await until(page, "#srv-name", /^Arrived$/), await text(page, "#slips") + " | " + await name());
  await calm(page);
  await click(page, "#slip-close");
  await typed("x".repeat(60));
  ok(named("the field takes no more than WARHOST does"), (await field.inputValue()).length === 40);
  await page.keyboard.press("Escape");
  await typed(" ");
  await page.keyboard.press("Enter");
  ok(named("an empty one gives the server's own name back"), await until(page, "#srv-name", /^Friday 3v3 \| Ramstein Air Base$/) && await about(0) === "/true", await name());

  // Names in every script, and as long as they may be.
  const names = ["\u05e9\u05e8\u05ea \u05d9\u05d5\u05dd \u05e9\u05d9\u05e9\u05d9", "\u0627\u0644\u062c\u0645\u0639\u0629 2v2", "\u91d1\u66dc\u65e5\u306e\u591c\u306e\u5bfe\u6226\u30b5\u30fc\u30d0\u30fc\u3078\u3088\u3046\u3053\u305d\u7686\u3055\u3093\u4eca\u591c\u3082\u697d\u3057\u304f\u904a\u3073\u307e\u3057\u3087\u3046", "W".repeat(40), "e\u0301\u0323\u0302\u0308 \u0e01\u0e49\u0e49\u0e49 \ud83d\udc68\u200d\ud83d\udc69\u200d\ud83d\udc67"];
  const trouble = [];
  for (const [n, nickname] of names.entries()) await host.tell({ server: n, do: { command: "about", nickname } });
  await until(page, "#srv-name", /\u05e9\u05e8\u05ea/);
  await page.evaluate(() => scrollTo(0, 0));
  trouble.push(...await page.evaluate(cutOff), ...await page.evaluate(tooWide));
  ok(named("names from right to left, long ones and tall ones: nothing is cut off, and nothing gets wider"), !trouble.length && await page.evaluate(() => [...document.querySelectorAll(".t-names b, #srv-name")].every((el) => el.querySelector("bdi"))), trouble.join("; "));
  if (screen === "phone") {
    const size = await field.evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
    ok("phone: the nickname has letters of 16 px, or an iPhone zooms in", size >= 16, size + " px");
  }
  await close(page);
  await host.end();

  // The sign-in runs out while a nickname is on its way.
  const locked = await machine({ states: ["stopped"], password: "secret" }), owner = await open(locked, screen, { ready: "#gate:not([hidden])" });
  const enter = async () => { await owner.fill("#pw", "secret"); await owner.keyboard.press("Enter"); await isRead(owner); };
  await enter();
  await owner.fill("#nickname", "Kept through the sign-in"); // before it runs out, or the sign-in page can come while this types, and gets the words
  await owner.context().clearCookies();
  await owner.keyboard.press("Enter");
  await owner.waitForSelector("#gate:not([hidden])");
  await enter();
  ok(named("a nickname typed when the sign-in has run out is kept after the next one"), await until(owner, "#srv-name", /^Kept through the sign-in$/) && await until(owner, "#hint-nickname", /Only on this page|Saved/) && (await fetchState(owner, id(0))).nickname === "Kept through the sign-in", await text(owner, "#srv-name"));
  await close(owner);
  await locked.end();
};

// ---------- a press that leaves a field ----------

// Leaving a field changes the page before the mouse button is up again. What is pressed then still has to work.
groups.name = async ({ id, machine, ok, part: screen }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "example"], step: 0.3 }), page = await open(host, screen), named = (what) => `${screen}: ${what}`;
  const asked = [], field = page.locator("#name-new"), name = () => text(page, "#srv-name"), focus = () => page.evaluate(() => document.activeElement.id), top = () => page.evaluate(() => scrollY);
  page.on("request", (request) => { if (request.method() === "POST") asked.push(new URL(request.url()).pathname.replace("/api/s/", "")); });
  const visit = async (n) => { await page.evaluate(() => scrollTo(0, 0)); await click(page, `#srv-${id(n)}`); await isRead(page); await calm(page); };
  const press = async (selector) => tap(page, screen, await middle(page, selector)), typed = async (words) => { await press("#name-edit"); await page.keyboard.type(words); };
  const has = async (n, words) => { for (let look = 0; look < 40 && (await state(host, n)).saved.serverName !== words; look += 1) await wait(150); return (await state(host, n)).saved.serverName === words; };
  const isShut = async () => await field.isHidden() && await page.locator("#srv-name").isVisible();

  // A stopped server.
  await visit(1);
  const old = await name();
  await press("#name-edit");
  ok(named("the pencil opens a field with the name in it, ready to be typed over, that says who sees it"), await focus() === "name-new" && await field.inputValue() === old && await field.evaluate((at) => at.selectionStart === 0 && at.selectionEnd === at.value.length) && /Players see this in WARNO/.test(await text(page, "#naming")), await focus());
  await page.keyboard.type("Not this one");
  ok(named("what is typed is a change that is not saved"), /Server name: Not this one/.test(await text(page, "#dock")) && /Not saved/.test(await text(page, `#srv-${id(1)}`)), await text(page, "#dock"));
  await click(page, "#tab-rules");
  ok(named("and the field on the Match rules tab has it as well"), await page.inputValue("#r-serverName") === "Not this one");
  await click(page, "#tab-maps");
  await press("#name-drop");
  ok(named("the cross brings the old name back, and nothing was sent"), await isShut() && await name() === old && await page.locator("#dock").isHidden() && !asked.length && await focus() === "name-edit", await name() + " " + asked.join());
  await calm(page);
  await typed("Nor this one");
  await page.keyboard.press("Escape");
  ok(named("so does Escape"), await isShut() && await name() === old && await page.locator("#dock").isHidden() && !asked.length);
  await calm(page);
  await pick(page, AIRPORT);
  await page.evaluate(() => scrollTo(0, 0));
  await typed("  Saturday 3v3 ");
  await press("#name-keep");
  ok(named("the tick saves the name and nothing else, and the picked map still waits"), await has(1, "Saturday 3v3") && (await state(host, 1)).saved.map !== AIRPORT && await until(page, "#dock", /^Map: .*Airport/) && !/Server name/.test(await text(page, "#dock")) && await isShut() && await name() === "Saturday 3v3" && asked.join() === `${id(1)}/save`, asked.join() + " | " + await text(page, "#dock"));
  await click(page, "#dock-undo");
  await calm(page);
  asked.length = 0;
  await press("#name-edit");
  await page.keyboard.press("Enter");
  ok(named("Enter without a change closes the field and sends nothing"), await isShut() && !asked.length);
  await calm(page);
  await typed(" ");
  await page.keyboard.press("Enter");
  const unnamed = await accessibility(page);
  ok(named("the field is still called Server name for a screen reader"), !unnamed.length && await page.getByRole("textbox", { name: "Server name", exact: true }).first().getAttribute("id") === "name-new", unnamed.join("; "));
  ok(named("no name at all: says why it is not saved, and the field stays"), /Give the server a name/.test(await text(page, "#naming")) && await focus() === "name-new" && !asked.length, await text(page, "#naming"));
  await page.keyboard.type("Sunday");
  ok(named("and that goes with the first letter"), /Players see this/.test(await text(page, "#naming")));
  await click(page, "#dock-save");
  ok(named("the save bar's own Save closes the field too"), await has(1, "Sunday") && await page.waitForSelector("#naming", { state: "hidden" }).then(() => true) && await name() === "Sunday");
  await calm(page);

  // Half typed, and then another server.
  await typed("Half a na");
  await visit(2);
  ok(named("another server: the field is closed, and what was typed waits on its own server as not saved"), await isShut() && /Not saved/.test(await text(page, `#srv-${id(1)}`)) && !/Half/.test(await name()), await text(page, `#srv-${id(1)}`));
  await visit(1);
  ok(named("back there it is still the change"), /Server name: Half a na/.test(await text(page, "#dock")));
  await press("#name-edit");
  ok(named("and the field has it"), await field.inputValue() === "Half a na");
  await host.tell({ server: 1, save: { serverName: "Theirs" } });
  ok(named("somebody else has saved another name: the save bar asks, and the tick waits for that"), await until(page, "#dock", /Somebody else changed this server/) && await page.locator("#name-keep").isDisabled());
  await click(page, "#dock-theirs");
  ok(named("their name is in"), await page.waitForFunction(() => document.getElementById("name-new").value === "Theirs", null, { timeout: 6000 }).then(() => true, () => false) && await page.locator("#dock").isHidden(), await field.inputValue());
  await calm(page);

  // The field is open, nobody types, and the saved name changes. The cross must not bring back the older one.
  await press("#name-edit");
  await host.tell({ server: 1, save: { serverName: "Theirs again" } });
  await page.waitForFunction(() => document.getElementById("name-new").value === "Theirs again");
  await press("#name-drop");
  ok(named("another name was saved while the field was open: the cross keeps that one"), await name() === "Theirs again" && await page.locator("#dock").isHidden(), await name());
  await calm(page);
  await press("#name-edit");
  await page.keyboard.press("End");
  await page.keyboard.type("x");
  await page.keyboard.press("Backspace");
  await page.keyboard.type(" new");
  ok(named("the old name in between does not close the field"), await field.inputValue() === "Theirs again new", await field.inputValue());
  await field.evaluate((at) => at.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", keyCode: 229, bubbles: true })));
  ok(named("Escape that only drops a word of Japanese or Chinese keeps the field"), await field.inputValue() === "Theirs again new" && await field.isVisible());
  await page.keyboard.press("Escape");
  await calm(page);

  // A pack that came with a map which is not saved yet goes with it, also when a name was saved in between.
  await host.tell({ server: 1, save: { map: HESSE, mods: [], serverName: "Packs" } });
  await until(page, "#srv-name", /^Packs$/);
  await pick(page, PADDY);
  await page.evaluate(() => scrollTo(0, 0));
  await typed("Packed");
  await press("#name-keep");
  const isKept = await has(1, "Packed");
  await calm(page);
  await pick(page, HESSE);
  ok(named("the name is saved in the middle of a choice: the pack for the other map still goes with that map"), isKept && await page.waitForSelector("#dock", { state: "hidden", timeout: 4000 }).then(() => true, () => false), await page.locator("#dock").isVisible() ? await text(page, "#dock") : isKept ? "" : "the name was not saved");

  // The pencil right after a nickname, with the button held as a hand holds it.
  await page.evaluate(() => scrollTo(0, 0));
  for (const [nickname, what] of [["Crew", "a new nickname"], ["", "an emptied one"]]) {
    await page.locator("#nickname").focus();
    await page.keyboard.press("ControlOrMeta+A");
    await (nickname ? page.keyboard.type(nickname) : page.keyboard.press("Delete"));
    const at = await middle(page, "#name-edit");
    if (isTouch(screen)) await page.touchscreen.tap(...at);
    else {
      await page.mouse.move(...at);
      await page.mouse.down();
      await page.waitForTimeout(90);
      await page.mouse.up();
    }
    ok(named(`the pencil pressed right after ${what}: the field opens, and the nickname is kept`), await until(page, "#strip", /Server name/) && await focus() === "name-new" && await until(page, "#hint-nickname", /^Saved$/) && (await state(host, 1)).nickname === nickname, await focus());
    await page.keyboard.press("Escape");
    await calm(page);
  }

  // A server that runs, with a nickname.
  await host.tell({ server: 0, do: { command: "about", nickname: "Friday crew" } });
  await visit(0);
  await until(page, "#srv-name", /^Friday crew$/);
  ok(named("the note under the nickname says what players see instead"), (isTouch(screen) ? /^Players see: Friday 3v3 \| Ramstein Air Base$/ : /^Players don't see it. In WARNO this server is called Friday 3v3 \| Ramstein Air Base$/).test(await text(page, "#nick-note")) && (isTouch(screen) || await text(page, "#srv-below") === "Players see: Friday 3v3 | Ramstein Air Base"), await text(page, "#nick-note"));
  await press("#name-edit");
  ok(named("with a nickname the field still has the name for the players"), await field.inputValue() === "Friday 3v3 | Ramstein Air Base", await field.inputValue());
  await page.keyboard.type("Next week 3v3");
  await page.keyboard.press("Enter");
  ok(named("on a server that runs the new name waits for the next start, and the page says so"), await has(0, "Next week 3v3") && await until(page, "#slips", /Waiting for the next start.*Server name: .*Next week 3v3/) && await name() === "Friday crew" && await text(page, "#srv-below") === "From the next start: Next week 3v3" && await page.locator("#srv-below").isVisible() && (await state(host, 0)).running.serverName === "Friday 3v3 | Ramstein Air Base", await text(page, "#slips"));

  ok(named("until then the note has the name that players still see"), /Friday 3v3 \| Ramstein Air Base$/.test(await text(page, "#nick-note")), await text(page, "#nick-note"));

  // The field is part of the strip, which stays at the top of the screen.
  await calm(page);
  for (const down of [260, 900]) {
    await page.evaluate((to) => scrollTo({ top: to, behavior: "instant" }), down);
    await page.waitForTimeout(150);
    await press("#name-edit");
    const before = await top();
    await page.keyboard.type("Typed far down the page");
    await page.waitForTimeout(150);
    ok(named(`typing ${down} px down does not move the page`), await focus() === "name-new" && Math.abs(await top() - before) < 2, `${before} to ${await top()}`);
    await page.keyboard.press("Escape");
    await calm(page);
  }

  // A double click.
  await visit(1);
  const [x, y] = await page.evaluate(() => { const box = document.getElementById("srv-name").getBoundingClientRect(); return [box.x + 20, box.y + box.height / 2]; });
  if (!isTouch(screen)) {
    // With a long name the pencil is where the cross opens, and the second click lands on that.
    await typed("A long name that brings the pencil far to the right");
    await press("#name-keep");
    await until(page, "#srv-name", /far to the right$/);
    await calm(page);
    const pencil = await middle(page, "#name-edit");
    await page.mouse.dblclick(...pencil);
    const under = await page.evaluate(([left, down]) => (document.elementFromPoint(left, down).closest("button") || {}).id, pencil);
    ok(named("a double click on the pencil opens the field too, and leaves it open"), await focus() === "name-new" && await field.isVisible() && under === "name-drop", `${await focus()}, under the pencil: ${under}`);
    await page.keyboard.press("Escape");
    await calm(page);
    await page.mouse.dblclick(x, y);
    ok(named("a double click on the name opens the field"), await focus() === "name-new");
    await page.keyboard.type("Clicked twice");
    await page.mouse.dblclick(...await middle(page, "#name-keep"));
    ok(named("a double click on the tick saves, and does not open the field again"), await has(1, "Clicked twice") && await isShut());
    await calm(page);
    await page.mouse.dblclick(...await middle(page, `#srv-${id(2)} .t-names b`));
    ok(named("a double click on the name in a tile opens that server and its field"), await until(page, "#strip", /Server name/) && await focus() === "name-new" && page.url().includes(`#${id(2)}/`) && await field.inputValue() === (await state(host, 2)).saved.serverName, page.url());
    await page.keyboard.press("Escape");
    await calm(page);
    await page.mouse.dblclick(...await middle(page, `#srv-${id(1)} .t-map`));
    ok(named("anywhere else on a tile it only opens the server"), page.url().includes(`#${id(1)}/`) && await isShut());
    await page.mouse.dblclick(...await middle(page, `#srv-${id(4)}`));
    ok(named("an empty slot has no name to change"), await until(page, "#shut", /This slot is free/) && await isShut() && await page.locator("#name-edit").isHidden());
    await page.mouse.dblclick(...await middle(page, "#srv-name"));
    await calm(page);
    await page.click("#set-up");
    ok(named("and what was clicked twice there is forgotten once it has a server"), await until(page, "#srv-state", /Stopped/) && await page.waitForTimeout(400).then(isShut) && await focus() !== "name-new", await focus());
  }

  // The example, from its notice to the first start.
  await visit(3);
  await page.click("#slip-name");
  ok(named("Name it on the example opens the field, on the tab that is open"), await focus() === "name-new" && await page.locator("#view-maps").isVisible());
  await page.keyboard.type("Thursday");
  asked.length = 0;
  await press("#name-keep");
  ok(named("with a name it is no example any more, and still off"), await has(3, "Thursday") && await until(page, "#slips", /^(?!.*example)/) && (await state(host, 3)).state === "stopped" && !(await state(host, 3)).example && asked.join() === `${id(3)}/save`, asked.join() + await text(page, "#slips"));
  await calm(page);

  // WARHOST refuses, and is silent.
  await host.tell({ server: 3, mood: "refuse" });
  await typed("Refused");
  await press("#name-keep");
  ok(named("a refused name is said, and it stays a change"), await until(page, "#slips", /did not work/) && /Server name: Refused/.test(await text(page, "#dock")), await text(page, "#slips"));
  await host.tell({ server: 3, mood: "good" });
  ok(named("and nothing has changed there"), (await state(host, 3)).saved.serverName === "Thursday");
  await click(page, "#dock-undo");
  await calm(page);
  await press("#name-edit");
  const troubles = [...await page.evaluate(tooWide), ...isTouch(screen) ? await page.evaluate(tooSmall) : [], ...await page.evaluate(cutOff), ...await accessibility(page)];
  ok(named("the open field: nothing is too wide, too small or cut off, and a screen reader can use it"), !troubles.length, troubles.join("; "));
  if (isTouch(screen)) ok(named("the field has letters of 16 px, or an iPhone zooms in"), await field.evaluate((el) => parseFloat(getComputedStyle(el).fontSize)) >= 16);
  await close(page);
};

groups.leaving = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped"], step: 0.2 }), page = await open(host), field = page.locator("#nickname");
  const press = async (selector, held = 150) => {
    await page.locator(selector).first().scrollIntoViewIfNeeded();
    await page.mouse.move(...await middle(page, selector));
    await page.mouse.down();
    await page.waitForTimeout(held); // the page has the answer to the nickname by then
    await page.mouse.up();
  };
  const typed = async (words) => { await field.focus(); await page.keyboard.press("ControlOrMeta+A"); await page.keyboard.type(words); };
  const asked = [], sent = (what) => asked.some((one) => one.endsWith("/" + what));
  page.on("request", (request) => { if (request.method() === "POST") asked.push(new URL(request.url()).pathname); });

  const lost = [];
  for (const [n, button, what] of [[1, "#go-big", "start"], [1, "#go-big", "stop"], [0, "#restart", "restart"]]) {
    await click(page, `#srv-${id(n)}`);
    await isRead(page);
    await until(page, "#go-big", what === "start" ? /^Start$/ : /^Stop$/);
    await page.waitForSelector(what === "stop" ? "#go-big:not([aria-disabled])" : "#go-big"); // Stop takes no press right after Start
    asked.length = 0;
    await typed(`Name for ${what}`);
    await press(button);
    await page.waitForFunction((wanted) => document.getElementById("srv-name").innerText === wanted, `Name for ${what}`);
    for (let look = 0; look < 20 && !sent(what); look += 1) {
      if (await page.locator("#ask-now").isVisible()) { // somebody is in
        await calm(page);
        await page.click("#ask-now");
      }
      await page.waitForTimeout(100);
    }
    if (!sent("about") || !sent(what)) lost.push(`${what}: ${asked.join()}`);
  }
  ok("a nickname is typed and Start, Stop or Restart pressed without leaving the field first: both happen", !lost.length, lost.join(" | "));

  // The one that is typed makes another number fit too, so the bar has something new to list.
  await calm(page); // a question was just answered, and a fast machine gets to Save before the page listens again
  await click(page, `#srv-${id(2)}`);
  await isRead(page);
  await click(page, "#tab-rules");
  await page.fill("#r-minPlayers", "15");
  await page.locator("#r-minPlayers").blur();
  await page.fill("#r-players", "12");
  await press("#dock-save");
  ok("fewer players than it takes to start, and Save at once: saved with the first press", await page.locator("#dock").waitFor({ state: "hidden", timeout: 4000 }).then(() => true, () => false) && (await state(host, 2)).saved.players === 12, await text(page, "#dock").catch(() => ""));
  await calm(page);

  // WARHOST refuses the nickname while the button is down on another server.
  await page.evaluate(() => scrollTo(0, 0));
  await typed("Turned \u202e around");
  await press(`#srv-${id(1)}`);
  ok("a refused nickname is said on the server that was opened with the same press", await until(page, "#slips", /nickname was not saved/i) && await page.locator(`#slip-open-${id(2)}`).count() === 1, await text(page, "#slips"));
  await press(`#slip-close-${id(2)}`);

  await typed("One");
  await page.keyboard.press("Enter");
  await until(page, "#hint-nickname", /^Saved$/);
  await page.keyboard.type(" and");
  const later = await text(page, "#hint-nickname");
  await page.keyboard.press("Enter");
  await until(page, "#hint-nickname", /^Saved$/);
  await click(page, `#srv-${id(2)}`);
  ok("Saved goes as soon as somebody types on or opens another server", later === "Only on this page" && await text(page, "#hint-nickname") === "Only on this page", later);
  await close(page);
};

// ---------- changes on two servers ----------

// The open server has changes and so stays on show, whatever is pressed on the tile of another one.
groups.two = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped"], step: 0.2 }), page = await open(host), asked = [];
  page.on("request", (request) => { if (request.method() === "POST") asked.push(new URL(request.url()).pathname); });
  const visit = async (n) => { await click(page, `#srv-${id(n)}`); await isRead(page); };
  const change = async (n) => { await visit(n); await page.click("#rules .seg label:has([name=r-upkeep][value='0'])"); await until(page, "#dock", /Command and control/); };
  await click(page, "#tab-rules");
  await change(1);
  await change(2);

  await click(page, `#go-${id(0)}`);
  await page.waitForSelector("#ask-now"); // somebody is in
  await calm(page);
  await page.click("#ask-now");
  ok("Stop on another tile stops that server, and the open one with its changes stays on show", await until(page, `#ts-${id(0)}`, /^Stopped/) && asked.filter((one) => /stop$/.test(one)).join() === `/api/s/${id(0)}/stop` && await page.locator("#dock-undo").isVisible(), asked.join());

  await page.route("**/api/s/*/state", (route) => route.abort()); // the page has not heard of it when it saves
  await host.tell({ server: 1, save: { upkeep: 7 } });
  await click(page, `#go-${id(1)}`);
  await page.waitForTimeout(300);
  await page.unroute("**/api/s/*/state");
  ok("Save and start on another tile, and somebody was faster: the page says that nothing happened", await until(page, "#slips", /Nothing was saved or started.*Somebody else changed this server/) && (await state(host, 1)).state === "stopped", [await text(page, "#slips"), await text(page, "#tiles"), asked.join()].join(" | "));
  await click(page, `#slip-open-${id(1)}`);
  await until(page, "#dock", /Somebody else changed/);
  await calm(page);
  await page.click("#dock-mine");
  ok("and that goes with the choice", await until(page, "#slips", /^((?!Nothing was saved).)*$/), await text(page, "#slips"));

  await calm(page);
  await page.click("#dock-undo");
  const gone = await page.locator("#dock").isHidden();
  await visit(2);
  ok("Undo takes back the changes of the open server, and those of the other one stay", gone && await page.locator("#dock").isVisible() && await page.isChecked("[name=r-upkeep][value='0']") && (await state(host, 2)).saved.upkeep === 7, await text(page, "#dock"));
  await close(page);
};

// ---------- about the container ----------

groups.container = async ({ id, machine, ok, part: screen }) => {
  const named = (what) => `${screen}: ${what}`, title = (page) => page.locator(".slip h2").allInnerTexts();
  let host = await machine({ states: ["lobby"], layout: "one" }), page = await open(host, screen);
  ok(named("the folder of one server: one tile, no count, and the page says that there is room for five"), await page.locator(".tile").count() === 1 && await page.locator(".tile.empty").count() === 0 && await text(page, "#wh-count") === "" && await page.locator("#all-five").isHidden() && (await title(page)).join() === "This container has room for five servers.", (await title(page)).join());
  await page.click("#slips summary");
  const steps = await text(page, "#slips ol");
  ok(named("with the field to change, what to write there, and that it stops the server"), /Edit\..*Settings Folder.*stops its server/.test(steps) && /\/mnt\/user\/appdata\/warno/.test(steps) && /keeps its settings and its port/.test(await text(page, "#slips")), steps);
  await page.click("#slip-five");
  await page.reload();
  await isRead(page);
  ok(named("closed once, it stays away after a reload"), await page.locator("#slip-five").count() === 0 && !(await title(page)).length, (await title(page)).join());
  await host.tell({ server: 0, state: "failed" });
  ok(named("with one server the log needs no port"), await until(page, "#slips", /choose Logs/) && !/begin with \[/.test(await text(page, "#slips")), await text(page, "#slips"));
  await close(page);
  await host.end();

  host = await machine({ states: ["lobby", "stopped"] });
  page = await open(host, screen);
  await host.tell({ others: ["newer", "older"] });
  ok(named("other containers with a page: one notice, with their ports"), await until(page, "#slips", /You have more WARHOST containers\./, 20000) && new RegExp(`on ports ${host.port + 1} and ${host.port + 2}`).test(await text(page, "#slips")) && (await title(page)).length === 1, await text(page, "#slips"));
  await page.click("#slips summary");
  const order = await text(page, "#slips ol");
  ok(named("and how to bring them together, the older ones after an update"), /^Update the others.*start once.*stop the others.*remove the others. The settings stay/i.test(order) && /same|folder/i.test(await text(page, "#slips")), order);
  await host.tell({ others: [] });
  ok(named("it goes when they are gone"), await until(page, "#slips", /^$/, 40000), await text(page, "#slips"));
  await host.tell({ more: { left_out: [{ port: 20410, folder: "20410/settings" }], strays: [{ folder: "warno-pve", why: "name" }, { folder: "old", why: "link" }, { folder: "deep", why: "nested" }] } });
  ok(named("folders that are not used: one line for each, in one notice"), await until(page, "#slips", /game port 20410 \(20410\/settings\) stays off.*warno-pve.*is no game port.*old is a link.*restart the container.*deep has servers.*restart the container/) && (await title(page)).length === 1, await text(page, "#slips"));
  await calm(page);
  await click(page, "#slip-unused");
  await host.tell({ more: { left_out: [], strays: [{ folder: "warno-new", why: "name" }] } });
  ok(named("closed, it comes back when there is something else to say"), await until(page, "#slips", /warno-new/), await text(page, "#slips"));
  // With five servers there is no port left to name a folder after.
  await host.tell(...[2, 3, 4].map((n) => ({ server: n, state: "stopped" })), { more: { left_out: [], strays: [{ folder: "warno-new", why: "name" }, { folder: "20401 - Copy", why: "copy" }] } });
  ok(named("with all five places taken nobody is sent to a free one"), await until(page, "#slips", /warno-new[^.]*\. All five places are taken.*Copy[^.]*\. All five places are taken/) && !/free/.test(await text(page, "#slips")), await text(page, "#slips"));
  await host.tell(...[2, 3, 4].map((n) => ({ server: n, state: "empty" })), { more: { left_out: [], strays: [] } });

  // The part that runs the servers is silent: one notice, and nothing is lost.
  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  await pick(page, PADDY);
  await click(page, `#srv-${id(0)}`);
  await isRead(page);
  await pick(page, AIRPORT);
  await host.tell({ mood: "silent" });
  ok(named("WARHOST is silent: every server says so"), await until(page, "#tiles", /No answer.*No answer/, 20000) && await until(page, "#srv-state", /No answer/, 20000), await text(page, "#tiles"));
  ok(named("in one notice, which says that a restart stops all"), (await title(page)).join() === "WARHOST does not answer." && /stops all its servers/.test(await text(page, "#slips")) && await page.locator(".go:visible, #go-big, #set-up").count() === 0, await text(page, "#slips"));
  await page.waitForTimeout(3000);
  await page.reload();
  ok(named("also after a reload the servers are there"), await until(page, "#tiles", /Friday.*Quick 2v2/, 20000) && /No answer/.test(await text(page, "#tiles")), await text(page, "#tiles"));
  await host.tell({ mood: "good" });
  ok(named("when it answers again the unsaved changes of both servers are still there"), await until(page, "#dock-title", /Airport/, 20000) && await until(page, `#srv-${id(1)}`, /Not saved/, 20000), await text(page, "#tiles"));

  // The whole container is replaced by a newer one.
  await page.route("**/api/servers", async (route) => {
    const reply = await route.fetch(), answer = await reply.json();
    answer.versions.warhost = "99.0";
    await route.fulfill({ response: reply, json: answer });
  });
  ok(named("a newer WARHOST: said once, and it keeps the unsaved changes"), await until(page, "#slips", /WARHOST was updated/) && (await title(page)).filter((one) => /updated/.test(one)).length === 1 && await page.locator("#slip-reload").isVisible());
  await page.unroute("**/api/servers");
  await close(page);
  await host.end();
};

// ---------- an engine that is slow, wrong, or not there ----------

groups.trouble = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.5 }), page = await open(host);
  await until(page, `#ts-${id(1)}`, /Stopped/);
  await host.tell({ server: 1, mood: "slow" });
  await page.click(`#go-${id(1)}`);
  await page.waitForTimeout(200);
  ok("a slow answer: the button has answered at once", /^Starting/.test(await text(page, `#ts-${id(1)}`)));
  ok("and the lobby opens after all", await until(page, `#ts-${id(1)}`, /^In lobby/, 20000));
  await host.tell({ server: 1, mood: "good" }, { server: 1, state: "stopped" });
  await until(page, "#go-big", /^Start$/);

  await host.tell({ server: 1, mood: "refuse" });
  await page.waitForTimeout(700);
  await page.click("#go-big");
  ok("a refusal: the sentence of the server, and nothing pretends to have worked", await until(page, "#slips", /did not work[\s\S]*The disk is full/) && !/^Starting/.test(await text(page, `#ts-${id(1)}`)));
  await host.tell({ server: 1, mood: "good" });
  await page.click("#slip-close");
  ok("the notice can be closed", await page.locator("#slip-close").count() === 0);

  await pick(page, PADDY);
  for (const mood of ["cut", "nonsense"]) {
    await until(page, "#go-big", /^Save and start$/);
    await host.tell({ server: 1, mood });
    await page.evaluate(() => document.getElementById("dock-save").click());
    ok(`an answer that is ${mood}: the page does not know, says so, and offers nothing yet`, await until(page, "#slips", /did not answer in time/) && await page.locator("#go-big").isDisabled(), [await text(page, "#slips"), await text(page, "#go-big"), await text(page, "#dock")].join(" | "));
    await host.tell({ server: 1, mood: "good" });
    // The save did arrive, only its answer was lost.
    ok("and when it can read the server again it says what really happened", await until(page, "#slips", /saved after all/) && await page.locator("#dock").isHidden() && (await state(host, 1)).saved.map === (mood === "cut" ? PADDY : HESSE));
    await calm(page);
    if (mood === "cut") await pick(page, HESSE);
  }

  await click(page, `#srv-${id(0)}`);
  await until(page, "#srv-seats", /2 of 6 players/);
  let release;
  const later = new Promise((resolve) => { release = resolve; });
  await page.route("**/restart", async (route) => { await later; await route.fulfill({ status: 422, json: { ok: false, error: "Called off.", error_code: "called_off" } }); });
  await page.click("#restart");
  await page.click("#ask-now");
  ok("a restart that looks its mods up for minutes: the page says so", await until(page, "#srv-state-sub", /then restarts/) && await page.locator("#restart").isDisabled());
  await calm(page);
  await page.click("#go-big");
  await page.click("#ask-now");
  release();
  ok("and Stop calls it off", await until(page, "#srv-state", /^Stopped/) && !/did not work/.test(await text(page, "#slips")), await text(page, "#head"));
  await page.unroute("**/restart");
  await host.tell({ server: 0, state: "lobby", players: 2 });
  await until(page, "#srv-seats", /2 of 6 players/);
  await host.tell({ server: 0, mood: "silent" });
  ok("PID 1 is silent: after some seconds no old number is left", await until(page, "#srv-state", /No answer/, 20000) && !/\d of \d/.test(await text(page, "#head")) && /does not answer/.test(await text(page, "#slips")) && await page.locator("#go-big").count() === 0, await text(page, "#head"));
  await host.tell({ server: 0, mood: "good" });
  ok("and it comes back by itself", await until(page, "#srv-seats", /2 of 6 players/, 20000) && await page.locator(".slip").count() === 0, await text(page, "#slips"));

  await pick(page, AIRPORT);
  await host.tell({ page: "off" });
  ok("the page server is gone: says so within seconds, shows no old number, and offers nothing", await until(page, "#slips", /lost contact/, 12000) && !/\d of \d/.test(await text(page, "#head")) && await page.locator("#go-big, .go:visible").count() === 0 && await page.locator("#dock-save").isDisabled());
  ok("nickname and Auto start wait too", await page.locator("#nickname").isDisabled() && await page.locator("#auto-start").isDisabled());
  ok("and what cannot be pressed looks like it", await page.evaluate(() => [...document.querySelectorAll(".btn:disabled")].filter((el) => el.checkVisibility()).every((el) => getComputedStyle(el).backgroundColor === "rgba(0, 0, 0, 0)")));
  ok("unsaved changes are still there", /Airport/.test(await text(page, "#dock-title")));
  await host.tell({ page: "on" });
  ok("and it recovers by itself, changes included", await until(page, "#srv-seats", /2 of 6 players/, 20000) && await page.locator("#dock-save").isEnabled() && /Airport/.test(await text(page, "#dock-title")));
  await close(page);

  // The lists of maps and mods come once. One that is lost on the way must not leave the page empty.
  const unlucky = await open(host);
  await unlucky.route("**/scenarios.json", (route) => route.abort());
  await unlucky.reload();
  ok("without its lists the page says that it keeps trying", await until(unlucky, "#waiting", /keeps trying/));
  await unlucky.unroute("**/scenarios.json");
  ok("and shows the servers as soon as it has them", await until(unlucky, "#srv-seats", /2 of 6 players/));
  await close(unlucky);

  const cut = await open(host);
  for (const [what, where] of [["script", "**/js/main.js"], ["stylesheet", "**/app.css"]]) {
    await cut.route(where, (route) => route.abort(), { times: 1 });
    await cut.reload({ waitUntil: "commit" });
    // A stylesheet that never came throws when somebody asks for its rules.
    const dressed = await cut.waitForFunction(() => { try { return [...document.styleSheets].every((sheet) => sheet.cssRules.length); } catch (e) { return false; } }, null, { timeout: 12000 }).then(() => true, () => false);
    ok(`a ${what} that is lost on the way: the page loads itself again`, dressed && await until(cut, "#srv-seats", /2 of 6 players/));
  }
  await close(cut);

  // In the background nothing is asked, and old numbers are not shown on the way back.
  const quiet = await open(host), requests = [];
  quiet.on("request", (request) => requests.push(request.url()));
  const hide = (hidden) => quiet.evaluate((now) => { Object.defineProperty(document, "hidden", { configurable: true, value: now }); document.dispatchEvent(new Event("visibilitychange")); }, hidden);
  await quiet.waitForTimeout(4500);
  const awake = requests.length;
  await hide(true);
  await quiet.waitForTimeout(500);
  requests.length = 0;
  await quiet.waitForTimeout(6000);
  ok("a tab in the background asks for nothing", awake >= 2 && requests.length === 0, `${awake} then ${requests.length}`);
  await host.tell({ server: 0, players: 5 });
  await hide(false);
  ok("and shows the new number as soon as it is back", await until(quiet, "#srv-seats", /5 of 6 players/, 1500));
  await close(quiet);
  await host.end();

  // The question leaves the rest of the page free, so somebody can press Save under it.
  const evening = await machine({ states: ["lobby"] }), late = await open(evening);
  await pick(late, PADDY);
  await late.click("#go-big");
  await calm(late);
  let arrive;
  const onItsWay = new Promise((resolve) => { arrive = resolve; });
  await late.route("**/save", async (route) => { await onItsWay; await route.continue(); });
  await click(late, "#dock-save");
  ok("the question while a save is on its way: its answers wait, and it can be cancelled", await late.locator("#ask-now").isDisabled() && await late.locator("#ask-later").isDisabled() && await late.locator("#ask-no").isEnabled());
  arrive();
  await late.waitForSelector("#dock", { state: "hidden" });
  await calm(late);
  await late.click("#ask-now", { timeout: 5000 });
  ok("then Stop now stops, and the change is saved", await until(late, "#srv-state", /^Stopped/) && (await state(evening, 0)).saved.map === PADDY, await text(late, "#head"));
  await close(late);
  await evening.end();
};

// ---------- saving ----------

groups.save = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.4 }), page = await open(host), buttons = async () => (await page.locator("#dock .acts button").allInnerTexts()).join("|");
  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  await pick(page, HESSE);
  ok("a stopped server: Save, and Save and start", await buttons() === "Undo|Save|Save and start" && await text(page, "#go-big") === "Save and start" && /Not saved/.test(await text(page, `#srv-${id(1)}`)));
  await page.click("#dock-save");
  ok("saved: nothing is waiting, and the server has it", await page.waitForSelector("#dock", { state: "hidden" }).then(() => true) && await page.locator(".slip").count() === 0 && (await state(host, 1)).saved.map === HESSE && /Hesse/.test(await text(page, `#srv-${id(1)}`)));
  await calm(page);
  await pick(page, PADDY);
  ok("the name that still says another map is offered a new one", /Also rename it to "Quick 2v2 \| Paddy Field"/.test(await text(page, "#dock")), await text(page, "#dock"));
  await page.click("#dock-go");
  ok("Save and start starts it, with the pack switched on", await until(page, `#ts-${id(1)}`, /^In lobby/) && (await state(host, 1)).running.map === PADDY && (await state(host, 1)).running.mods.join() === "3811913066" && await text(page, "#srv-name") === "Quick 2v2 | Paddy Field");

  await click(page, `#srv-${id(0)}`);
  await isRead(page);
  await pick(page, AIRPORT);
  ok("a running server: Save, and Save and restart", await buttons() === "Undo|Save|Save and restart");
  await page.click("#dock-save");
  ok("saved on a running server: it waits for the next start", await until(page, "#slips", /Waiting for the next start.*Ramstein Air Base to Airport/) && /Now: Ramstein/.test(await text(page, "#plate-now")) && await text(page, "#plate-title") === "Saved for the next start");
  await calm(page);
  await page.click("#slip-restart");
  ok("a restart with people in asks first", /^2 people/.test(await text(page, "#ask-title")));
  await page.click("#ask-now");
  ok("after the restart the new map plays and the notice is gone", await until(page, "#plate-title", /Map now playing/) && await text(page, "#plate-name") === "Airport" && await page.locator(".slip").count() === 0);
  ok("a map pack that is left on is named also once it is saved", /Ramstein Air Base pack is on, but this map does not need it. Players without it cannot join/.test(await text(page, "#plate-memos")), await text(page, "#plate-memos"));

  // Mods: a newer version, a pin, one nobody here knows.
  await host.tell({ server: 0, state: "stopped" }, { server: 0, save: { map: "_2x2_Ramstein_Conquest", mods: ["3705706772"] } }, { server: 0, state: "lobby", players: 2 }, { server: 0, mod: { id: "3705706772", latest: 15 } });
  ok("a newer mod: one notice that says what happens by itself", await until(page, "#slips", /Ramstein Air Base 15 is out.*restarts once everyone has left.*2 people are in the lobby/), await text(page, "#slips"));
  await host.tell({ server: 0, more: { address_changed: true } });
  ok("a new public address: why nobody new gets in, what happens by itself, and what comes along", await until(page, "#slips", /Your public IP address has changed. New players can't get in before this server restarts. It restarts once everyone has left. It also brings: Ramstein Air Base 15 is out.*2 people are in the lobby.*Restart now/), await text(page, "#slips"));
  await host.tell({ server: 0, more: { address_changed: true, restarts_when_empty: false } });
  ok("and when it may not restart by itself, it promises nothing", await until(page, "#slips", /before this server restarts. It also brings/), await text(page, "#slips"));
  await host.tell({ server: 0, more: { address_changed: false, restarts_when_empty: true } });
  await until(page, "#slips", /15 is out/);
  await page.click("#tab-mods");
  const mod = (id) => text(page, `.mod:has(#mod-${id})`);
  ok("the Mods tab: what runs, the newest, and what it was built for", /Version 14 Update waiting.*Version 15.*v217301/.test(await mod("3705706772")), await mod("3705706772"));
  await page.click(".mod:has(#mod-3705706772) .radio:has-text('Pin')");
  ok("pinning is a change like any other", /Ramstein Air Base: stays on version 14/.test(await text(page, "#dock-title")));
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  const pinned = (await state(host, 0)).mods.find(({ id }) => id === "3705706772");
  ok("and is kept", pinned.mode === "pin" && pinned.pinned === 14 && await page.locator(".slip").count() === 0, JSON.stringify(pinned));
  await calm(page);
  await click(page, "#mod-3705706772");
  ok("switching a pack off takes another map, and says so", /map is now .* from the base game/.test(await mod("3705706772")) && await page.locator("#tab-maps .new").count() === 1);
  await click(page, "#mod-3705706772");
  ok("switching it on again brings the map and the pin back", await page.locator("#dock").isHidden());
  await host.tell({ server: 0, write: "ModList = 3705706772/14-999000111/5" });
  ok("a mod somebody wrote into the file by hand is shown", await page.waitForSelector("#mod-999000111").then(() => true, () => false) && /Workshop mod 999000111/.test(await mod("999000111")));
  await page.click("#tab-rules");
  await page.click("#rules .seg label:has([name=r-incomeRate][value='5'])");
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  ok("and kept by a save", (await state(host, 0)).saved.mods.join() === "3705706772,999000111" && (await state(host, 0)).saved.incomeRate === 5);
  await calm(page);
  ok("a pack for an older WARNO: the steps for friends", await (async () => {
    await click(page, `#srv-${id(1)}`);
    await until(page, "#plate-memos", /Red Dragon is made for an older WARNO.*v201602 in Steam/);
    await page.click("#copy");
    return until(page, "#copy", /Copied/);
  })());
  const pasted = await page.evaluate(() => {
    const paper = document.createElement("textarea");
    paper.id = "paper";
    paper.style.position = "fixed";
    document.body.append(paper);
    paper.focus();
  }).then(() => page.keyboard.press(process.platform === "darwin" ? "Meta+V" : "Control+V")).then(() => page.inputValue("#paper"));
  await page.evaluate(() => document.getElementById("paper").remove());
  ok("which can be pasted, although the page is no https", /^How to join Quick 2v2[\s\S]*Betas[\s\S]*compat_201602[\s\S]*Betas to None\.$/.test(pasted) && !await page.evaluate(() => isSecureContext), JSON.stringify(pasted));

  // Somebody else saves while this page has changes of its own.
  await calm(page);
  await click(page, `#srv-${id(1)}`);
  await click(page, "#tab-rules");
  await page.click("#rules .seg label:has([name=r-scoreLimit][value='4000'])");
  await page.click("#rules .seg label:has([name=r-upkeep][value='7'])");
  await host.tell({ server: 1, save: { scoreLimit: 2000, serverName: "Theirs" } });
  ok("somebody else saved: both sides are shown and nothing is overwritten", await until(page, "#dock", /Somebody else changed.*They saved.*Theirs.*1000 to 2000.*You changed.*1000 to 4000/) && await buttons() === "Take theirs|Keep mine", await text(page, "#dock"));
  await page.click("#dock-mine");
  ok("Keep mine: theirs where only they changed something, mine for the rest", await page.inputValue("#r-serverName") === "Theirs" && /Score limit: 2000 to 4000, 1 more/.test(await text(page, "#dock-title")), await text(page, "#dock-title"));
  await calm(page);
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  const both = (await state(host, 1)).saved;
  ok("and it is saved like that", both.serverName === "Theirs" && both.scoreLimit === 4000 && both.upkeep === 7);
  await calm(page);
  await page.click("#rules .seg label:has([name=r-upkeep][value='0'])");
  await page.route("**/api/s/*/state", (route) => route.abort()); // the page has not heard of it when it saves
  await host.tell({ server: 1, save: { upkeep: 5 } });
  await page.click("#dock-save");
  await page.unroute("**/api/s/*/state");
  ok("changed a moment before the save: refused, and then the same choice", await until(page, "#dock", /Somebody else changed/) && (await state(host, 1)).saved.upkeep === 5);
  await calm(page);
  await page.click("#dock-theirs");
  ok("Take theirs drops mine", await page.locator("#dock").isHidden() && await page.isChecked("[name=r-upkeep][value='5']"));

  await close(page);
  await host.end();

  const alone = await machine({ states: ["stopped"] }), owner = await open(alone);
  await alone.tell({ server: 0, mod: { id: "3705706772", latest: 99 } });
  await click(owner, "#tab-mods");
  ok("a stopped server has no notice about a newer mod, because the next start brings it", await until(owner, ".mod:has(#mod-3705706772)", /Version 99/) && await owner.locator(".slip").count() === 0);
  await click(owner, "#tab-maps");
  await pick(owner, AIRPORT);
  await owner.uncheck("#dock-name");
  await owner.click("#dock-save");
  await owner.waitForSelector("#dock", { state: "hidden" });
  ok("without the tick the name stays, and the page goes on offering a better one", /Ramstein/.test((await state(alone, 0)).saved.serverName) && /still says Friday 3v3 \| Ramstein Air Base.*Rename to "Friday 3v3 \| Airport"/.test(await text(owner, "#plate-memos")), await text(owner, "#plate-memos"));
  await calm(owner);
  await owner.locator("#plate-memos .link", { hasText: "Rename to" }).click();
  ok("which is a change like any other", /Server name: Friday 3v3 \| Airport/.test(await text(owner, "#dock-title")));
  await close(owner);
  await alone.end();
};

// ---------- rules ----------

groups.rules = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["stopped"] }), page = await open(host, "desk", { hash: `#${id(0)}/rules` });
  const label = (name, value) => page.click(`#rules .seg label:has([name=r-${name}][value='${value}'])`);
  await page.fill("#r-serverName", "[EU] <b>Bold</b> & \"quoted\"");
  await label("gameType", 1);
  await label("timeLimit", 0);
  await page.focus("#r-initMoney");
  for (let i = 0; i < 2; i += 1) await page.keyboard.press("ArrowRight");
  ok("the ruler only stops at amounts the server takes", await text(page, "output") === "2500");
  await page.click("[aria-label='Fewer: Team size']");
  ok("fewer can play, so fewer are needed to start", await page.inputValue("#r-team") === "2" && +(await page.getAttribute("#r-minPlayers", "max")) === 4);
  await pick(page, await page.evaluate(() => document.querySelector("#wall [aria-pressed=true]").dataset.id));
  await wait(400);
  ok("picking the map that is picked already leaves typed numbers alone", await page.inputValue("#r-team") === "2");
  await page.click("#dock-save");
  ok("a name the server refuses: its sentence, and the change stays", await until(page, "#slips", /did not work[\s\S]*Server name cannot/) && await page.locator("#dock").isVisible(), await text(page, "#slips"));
  await page.fill("#r-serverName", "<img src=x onerror=alert(1)> & Friends");
  await calm(page);
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  const saved = (await state(host, 0)).saved;
  ok("a save writes exactly what was set", saved.serverName === "<img src=x onerror=alert(1)> & Friends" && saved.gameType === 1 && saved.timeLimit === 0 && saved.initMoney === 2500 && saved.team === 2, JSON.stringify(saved));
  ok("a name is text and never HTML", await text(page, "#srv-name") === "<img src=x onerror=alert(1)> & Friends" && await page.locator("img").count() === 0, await text(page, "#srv-name"));

  await host.tell({ server: 0, write: "TimeLimit = 5400" }, { server: 0, write: "GameType = 3" }, { server: 0, write: "InitMoney = 1234" }, { server: 0, write: "Map = SM_Somewhere" }, { server: 0, write: "RconPassword = x" });
  ok("values from a file by hand are shown and stay to be picked", await until(page, "output", /1234/) && await page.isChecked("[name=r-timeLimit][value='5400']") && await page.isChecked("[name=r-gameType][value='3']") && /90/.test(await text(page, ".rule:has([name=r-timeLimit])")), await text(page, "#rules"));
  ok("a map nobody here knows is named as it is", await text(page, "#plate-name") === "SM_Somewhere" && /Not in the lists/.test(await text(page, "#plate-series")));
  ok("and what the page keeps without showing it is said", /keeps but does not show: RconPassword/.test(await text(page, "#plate-memos")));
  await host.tell({ server: 0, write: "Map = " + HESSE }, { server: 0, write: "GameType = 0" });
  await until(page, "#plate-name", /Hesse/);

  await label("setup", "pve");
  ok("players against AI: the sides, the number of computer players and the decks", await page.locator("#ai").isVisible() && /6, as many as Max players/.test(await text(page, "#ai")), await text(page, "#ai"));
  await page.click("#dock-save");
  ok("without a deck it is not saved, and says why", /Add at least one deck/.test(await text(page, "#err-decks")));
  await calm(page);
  await page.click("#add-deck");
  await page.keyboard.type("Red armour");
  await page.locator(".d-code input").fill("two words");
  await page.click("#dock-save");
  ok("a deck code that cannot be one is not saved", /not a deck code/.test(await text(page, ".deck .err")));
  await calm(page);
  await page.locator(".d-code input").fill("FBKxYRAHgqTQxNpEXicHUD");
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  const ai = (await state(host, 0)).saved;
  ok("then it is, on the side of the computer, and the other side gets a deck of its own", ai.setup === "pve" && ai.decks[1][0].name === "Red armour" && ai.decks[0].length === 1, JSON.stringify(ai.decks));
  await calm(page);
  await label("humanSide", 2);
  ok("the other side has its own decks", /sample/.test(await page.inputValue(".d-name input")));
  await click(page, "#dock-undo");
  await calm(page);
  await label("setup", "pvp");
  await page.click("#dock-save");
  await page.waitForSelector("#dock", { state: "hidden" });
  await calm(page);
  await label("setup", "pve");
  ok("changing to players and back loses no deck", await page.inputValue(".d-name input") === "Red armour");
  await click(page, "#dock-undo");
  await calm(page);
  await click(page, "#tab-maps");
  await pick(page, "RDPort_MudFight_1v1_CONQ");
  await click(page, "#tab-rules");
  await page.fill("#r-players", "4");
  await page.keyboard.press("Tab");
  ok("more players than the map holds: said in the save bar, with a way to put it right", /This map fits 2 players, you allow 4/.test(await text(page, "#dock .fit")));
  await page.click("#dock-fit");
  ok("which works", await page.locator("#dock .fit").count() === 0 && await page.inputValue("#r-players") === "2");
  await click(page, "#dock-undo");
  await calm(page);

  // On the way to 20 there is a 2.
  await host.tell({ server: 0, save: { setup: "pvp", players: 6, team: 3, minPlayers: 5 } });
  await page.waitForFunction(() => document.getElementById("r-minPlayers").value === "5" && document.getElementById("r-team").value === "3");
  await page.fill("#r-minPlayers", "6");
  for (const [field, number] of [["#r-players", "20"], ["#r-team", "10"]]) {
    await page.focus(field);
    await page.keyboard.press("Control+A");
    await page.keyboard.type(number, { delay: 60 });
    await page.keyboard.press("Tab");
  }
  ok("typing 20 and 10 leaves the number of players to start alone", await page.inputValue("#r-players") === "20" && await page.inputValue("#r-team") === "10" && await page.inputValue("#r-minPlayers") === "6", await page.inputValue("#r-minPlayers"));
  await click(page, "#dock-undo");
  await calm(page);

  // The map was changed by hand, and the rule was not.
  await host.tell({ server: 0, write: "CombatRule = 1" });
  ok("a combat rule that does not fit the map is said", await until(page, "#plate-memos", /file says Destruction, but Hesse is Conquest only/, 5000), await text(page, "#plate-memos"));
  await page.fill("#r-serverName", "Fits again");
  await click(page, "#dock-save");
  ok("and the next save puts it right instead of being refused", await page.waitForSelector("#dock", { state: "hidden", timeout: 5000 }).then(() => true, () => false) && (await state(host, 0)).saved.combatRule === 2 && (await state(host, 0)).saved.serverName === "Fits again", await text(page, "#slips"));
  await calm(page);

  // Two things that only a file by hand can change are changes like any other.
  await host.tell({ server: 0, write: "Map = SM_Somewhere" }, { server: 0, write: "ModList = 999000111/1-999000112/1" });
  await until(page, "#plate-name", /SM_Somewhere/);
  await page.fill("#r-serverName", "Mine");
  await host.tell({ server: 0, write: "CombatRule = 1" }, { server: 0, write: "ModList = 999000112/1-999000111/1" });
  ok("somebody else changed the combat rule and the order of the mods: both are said", await until(page, "#dock", /They saved.*Combat rule: Conquest to Destruction/, 6000) && /Order of the mods/.test(await text(page, "#dock")), await text(page, "#dock"));
  if (await page.locator("#dock-mine").count()) await page.click("#dock-mine");
  await calm(page);
  await click(page, "#dock-save");
  await page.waitForSelector("#dock", { state: "hidden", timeout: 5000 }).catch(() => {});
  const kept = (await state(host, 0)).saved;
  ok("and Keep mine does not put the old ones back", kept.serverName === "Mine" && kept.combatRule === 1 && kept.mods.join() === "999000112,999000111", JSON.stringify([kept.serverName, kept.combatRule, kept.mods]));
  await calm(page);

  // The sizes for the other kind of players are only kept in the page until they are saved. Later the map may be another one.
  const save = async () => {
    await page.click("#dock-save");
    await page.waitForSelector("#dock", { state: "hidden" });
    await calm(page);
  };
  await host.tell({ server: 0, save: { setup: "pvp", map: HESSE, mods: [], combatRule: 2, players: 20, team: 10, minPlayers: 20 } });
  await page.waitForFunction(() => document.getElementById("r-team").value === "10");
  await label("setup", "pve");
  await save();
  await click(page, "#tab-maps");
  await pick(page, "RDPort_MudFight_1v1_CONQ");
  await save();
  await click(page, "#tab-rules");
  await label("setup", "pvp");
  ok("back to players against players on a smaller map: the sizes of the large one do not come back", await page.inputValue("#r-players") === "2" && await page.locator("#dock .fit").count() === 0, await text(page, "#dock"));
  await close(page);
  await host.end();
};

// ---------- fingers ----------

groups.taps = async ({ id, machine, ok, part: screen }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.4 });
  const page = await open(host, screen), slipped = [];
  const covered = (ids) => page.evaluate((all) => all.filter((id) => { const box = document.getElementById(id).getBoundingClientRect(), on = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2); return !on || on.closest("button")?.id !== id; }), ids);
  await pick(page, AIRPORT);
  await page.click("#go-big");
  await page.waitForTimeout(150);
  const hidden = await covered(["ask-later", "ask-now", "ask-no"]);
  await tap(page, screen, await middle(page, "#ask-no"));
  ok(`${screen}: with an unsaved change the three answers to Stop can be tapped, and Cancel saves nothing`, !hidden.length && await page.locator("#ask").isHidden() && /Airport/.test(await text(page, "#dock-title")), hidden.join());
  await calm(page);
  await click(page, "#dock-undo");
  await calm(page);
  const tidy = async () => {
    if (!await page.locator("#dock").isHidden()) await click(page, "#dock-undo");
    await calm(page);
  };
  // With the maps right under the button.
  for (const button of ["#dock-save", "#dock-undo", "#ask-later", "#ask-no"]) {
    const question = button.startsWith("#ask");
    await doubleTap(page, screen, async (again) => {
      if (again) await tidy();
      await host.tell({ server: 0, state: "lobby", players: 2 }, { server: 1, state: "stopped" });
      await click(page, `#srv-${id(question ? 0 : 1)}`);
      await isRead(page);
      await until(page, "#srv-state", question ? /In lobby/ : /Stopped/);
      await page.evaluate(() => scrollTo(0, document.querySelector("#wall").getBoundingClientRect().top + scrollY + 200));
      if (question) await click(page, "#go-big");
      else await pick(page, (await state(host, 1)).saved.map === PADDY ? "RDPort_JungleLaw_2v2_CONQ" : PADDY);
      await page.waitForTimeout(150);
      return middle(page, button);
    });
    if (!await page.locator("#dock").isHidden()) slipped.push(button + " " + await text(page, "#dock-title"));
    if (button === "#ask-later") await click(page, "#go-big");
    await tidy();
  }
  ok(`${screen}: a double tap in the save bar or on an answer picks no other map`, !slipped.length, slipped.join("; "));
  await close(page);
  await host.end();
};

// ---------- the browser's own buttons, a reload, and signing in ----------

groups.browser = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], password: "secret" }), page = await open(host, "desk", { ready: "#gate:not([hidden])" });
  ok("before the sign-in the page does not say where it runs", await text(page, "#gate-line") === "Your own WARNO server");
  const ground = await page.evaluate(() => ["signal", "chart", "olive", "field", "graphite"].map((palette) => {
    const { dataset } = document.documentElement, before = { palette: dataset.palette, theme: dataset.theme };
    Object.assign(dataset, { palette, theme: "dark" });
    const parts = getComputedStyle(document.getElementById("gate-map")).backgroundColor.match(/\d+/g).slice(0, 3).map(Number);
    Object.assign(dataset, before);
    return Math.max(...parts);
  }));
  ok("the sign-in page is dark in every dark look", ground.every((lightest) => lightest < 90), ground.join());
  await page.fill("#pw", "wrong");
  await page.keyboard.press("Enter");
  ok("a wrong password says so and keeps the focus there", await until(page, "#pw-err", /not the password/) && await page.evaluate(() => document.activeElement.id) === "pw");
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await page.waitForSelector("body:not(.unread) #strip", { timeout: 20000 });
  ok("the right one opens the page of the server it belongs to", /Friday/.test(await text(page, "#srv-name")) && await page.locator("#signout").isVisible() && page.url().endsWith(`#${id(0)}/maps`), page.url());
  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  await click(page, "#tab-rules");
  await page.click("#rules .seg label:has([name=r-incomeRate][value='5'])");
  await page.reload();
  ok("a reload comes back to the same server, tab and unsaved change", await until(page, "#dock-title", /Income: x1 to x2/) && /Quick/.test(await text(page, "#srv-name")) && await page.locator("#view-rules").isVisible());
  await page.click("#signout");
  await page.waitForSelector("#gate:not([hidden])");
  ok("signed out: says what is not saved, and where it runs", /Quick 2v2 \| Jungle Law are not saved yet/.test(await text(page, "#gate-kept")) && await text(page, "#gate-line") === "Your own WARNO server on Unraid");
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await isRead(page);
  ok("and the change is there again after the sign-in, at the top of the page", await until(page, "#dock-title", /Income/) && await page.evaluate(() => scrollY) === 0);
  await host.tell({ server: 1, save: { serverName: "Theirs", scoreLimit: 4000 } });
  await page.reload();
  ok("somebody else saved during a reload: the choice is offered then too", await until(page, "#dock", /They saved.*Theirs.*You changed.*Income/), await text(page, "body"));
  await page.click("#dock-theirs");
  await calm(page);
  await page.context().clearCookies();
  ok("a sign-in that has ended: back to the sign-in page", await page.waitForSelector("#gate:not([hidden])", { timeout: 8000 }).then(() => true, () => false));
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await isRead(page);
  await click(page, `#srv-${id(0)}`);
  await isRead(page);

  await page.evaluate(() => scrollTo(0, 0));
  const url = page.url(), closed = {};
  await page.click("#enlarge");
  await page.goBack();
  closed.large = !await page.evaluate(() => document.getElementById("large").open) && page.url() === url;
  await page.click("#look-open");
  await page.goBack();
  closed.panel = await page.locator("#look").isHidden() && page.url() === url;
  await page.click("#go-big");
  await page.goBack();
  closed.question = await page.locator("#ask").isHidden() && page.url() === url;
  ok("Back closes the large map, the Appearance panel and the question before it leaves the page", Object.values(closed).every(Boolean), JSON.stringify(closed));
  await close(page);
  await host.end();

  const free = await machine({ states: ["stopped"] }), visitor = await open(free, "desk", { device: "light" }), look = () => visitor.evaluate(() => `${document.documentElement.dataset.palette} ${document.documentElement.dataset.theme}`);
  ok("without a password there is no sign-in and no Sign out", await visitor.locator("#gate").isHidden() && await visitor.locator("#signout").isHidden());
  const first = await look();
  await visitor.click("#look-open");
  await visitor.click("#look-light label:has([value=device])");
  const asDevice = await look();
  await visitor.reload();
  const again = await look();
  await visitor.emulateMedia({ colorScheme: "dark" });
  await visitor.waitForFunction(() => document.documentElement.dataset.theme === "dark", null, { timeout: 5000 }).catch(() => {});
  ok("the first visit is Signal in dark, also on a light device", first === "signal dark", first);
  ok("Same as my device follows the device, also after a reload, and changes with it", asDevice === "signal light" && again === "signal light" && await look() === "signal dark", `${asDevice}, ${again}, then ${await look()}`);
  await visitor.click("#look-open");
  await visitor.click(".pal:has([value=chart])");
  await visitor.click("#look-light label:has([value=light])");
  await visitor.reload();
  ok("a chosen look is there at once and after a reload, with its own icon", await look() === "chart light" && await visitor.getAttribute("#icon", "href") === "/icons/chart.svg");
  await close(visitor);
  await free.end();
};

// ---------- keyboard ----------

groups.keyboard = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped"], step: 0.4 }), page = await open(host), at = () => page.evaluate(() => document.activeElement.id || document.activeElement.className);
  await tiles(page, 3);
  await page.focus("#look-open");
  const order = [];
  for (let i = 0; i < 13; i += 1) {
    await page.keyboard.press("Tab");
    order.push(await at());
  }
  ok("Tab goes tile, its button, next tile, the empty slots too, and then to the strip", order.join() === [0, 1, 2, 3, 4].flatMap((n) => [`srv-${id(n)}`, `go-${id(n)}`]).concat("name-edit", "restart", "go-big").join(), order.join());
  await page.focus(`#srv-${id(2)}`);
  await page.keyboard.press("Enter");
  await page.focus(`#go-${id(2)}`);
  await page.keyboard.press("Space");
  ok("Enter opens a server, Space starts it", /Big Team/.test(await text(page, "#srv-name")) && /^(Starting|In lobby)/.test(await text(page, `#ts-${id(2)}`)));
  await page.evaluate(() => scrollTo(0, 2500));
  await page.focus("#go-big");
  for (let i = 0; i < 6 && !/^go-\d/.test(await at()); i += 1) await page.keyboard.press("Shift+Tab");
  ok("going back with Tab from far down the page brings the servers into view", await page.waitForFunction(() => /^go-\d/.test(document.activeElement.id) && document.activeElement.getBoundingClientRect().top >= 0, null, { timeout: 3000 }).then(() => true, () => false), await at());
  await page.focus("#tab-maps");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  ok("the arrow keys move between the tabs", await at() === "tab-rules");
  await click(page, "#tab-maps");
  await isRead(page);
  await page.focus("#q");
  await page.keyboard.type("jungle");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  ok("search, Enter, Enter picks a map", /Jungle Law/.test(await text(page, "#dock-title")));
  await click(page, "#clear");
  // Each key from the same sheet, against the order and the rows on the screen.
  const near = await page.evaluate((id) => {
    const all = [...document.querySelectorAll("#wall [data-id]")].filter((button) => button.offsetParent), from = document.querySelector(`[data-id="${id}"]`), at = all.indexOf(from);
    const top = (button) => Math.round(button.closest("li").getBoundingClientRect().top), tops = [...new Set(all.map(top))].sort((a, b) => a - b), row = tops.indexOf(top(from));
    const inRow = (to) => all.filter((button) => top(button) === tops[to]).map((button) => button.dataset.id), one = (button) => [button?.dataset.id];
    return { ArrowRight: one(all[at + 1]), ArrowLeft: one(all[at - 1]), Home: one(all[0]), End: one(all.at(-1)), ArrowDown: inRow(row + 1), ArrowUp: inRow(row - 1) };
  }, AIRPORT);
  const astray = [];
  for (const [key, there] of Object.entries(near)) {
    await page.focus(`[data-id="${AIRPORT}"]`);
    await page.keyboard.press(key);
    const came = await page.evaluate(() => document.activeElement.dataset.id);
    if (!came || came === AIRPORT || !there.includes(came)) astray.push(`${key} went to ${came}, not to ${there.join(" or ") || "anything"}`);
  }
  ok("the arrow keys go to the very next sheet and the very next row, Home and End to the first and the last", !astray.length, astray.join("; "));
  await page.focus("#look-open");
  await page.keyboard.press("Enter");
  await page.keyboard.press("ArrowDown");
  const palette = await page.evaluate(() => document.documentElement.dataset.palette);
  await page.keyboard.press("Escape");
  ok("Appearance works from the keyboard", palette === "chart" && await at() === "look-open");
  await page.focus(`#srv-${id(3)}`);
  await page.keyboard.press("Enter");
  await page.waitForSelector("#set-up");
  await page.focus("#restart, #go-big");
  await page.keyboard.press("Tab");
  const slot = await at();
  await page.keyboard.press("Enter");
  await until(page, "#srv-state", /Stopped/);
  ok("in an empty slot Tab leads to its Set up, and Enter makes the server and stays at its button", slot === "set-up" && await at() === "go-big", slot + ", " + await at());
  await page.evaluate(() => document.getElementById("nickname").focus());
  await page.keyboard.type("Keys only");
  await page.keyboard.press("Tab");
  const tick = await at();
  await page.keyboard.press("Space");
  ok("Tab leaves the nickname and keeps it, and Space turns Auto start on", tick === "auto-start" && await until(page, "#srv-name", /^Keys only$/) && await page.waitForFunction((port) => fetch(`/api/s/${port}/state`).then((reply) => reply.json()).then((now) => now.nickname === "Keys only" && now.auto_start), id(3), { timeout: 5000 }).then(() => true, () => false));
  await close(page);
  await host.end();
};

// ---------- the wall and the sheets ----------

// A press takes about a tenth of a second, and a map that has just been scrolled to can be drawn in that time. A browser only makes a click
// of it when what was pressed is still there as the button is let go.
groups.press = async ({ machine, ok }) => {
  const host = await machine({ states: ["lobby"] }), page = await open(host);
  // The page draws in the next frame. Without frames it waits until the button is down.
  await page.evaluate(() => {
    const frame = window.requestAnimationFrame, held = [], far = [...document.querySelectorAll("#wall button.sheet")].at(-60);
    window.requestAnimationFrame = (draw) => held.push(draw);
    window.drawNow = () => { window.requestAnimationFrame = frame; held.forEach((draw) => frame(draw)); };
    far.id = "far";
    far.scrollIntoView({ block: "center", behavior: "instant" });
    window.isHeld = () => held.length > 0 && !far.querySelector(".map path");
  });
  await page.waitForFunction(() => window.isHeld());
  const map = await page.locator("#far .m-map").boundingBox();
  await page.mouse.move(map.x + map.width / 2, map.y + map.height / 2);
  await page.mouse.down();
  await page.evaluate(() => window.drawNow());
  await page.waitForSelector("#far .map path", { state: "attached" });
  await page.mouse.up();
  ok("a map that is drawn while somebody presses it is picked all the same", await page.waitForSelector("#far.picked", { timeout: 3000 }).then(() => true, () => false));
  await close(page);
  await host.end();
};

groups.wall = async ({ machine, ok, note }) => {
  const host = await machine({ states: ["lobby"] }), index = JSON.parse(fs.readFileSync(new URL("../../webui/maps/index.json", import.meta.url), "utf8"));
  const total = JSON.parse(fs.readFileSync(new URL("../../webui/scenarios.json", import.meta.url), "utf8")).groups.flatMap((group) => group.scenarios).length;
  const page = await open(host);
  await page.waitForSelector("#wall [data-id]");
  const wall = await page.evaluate((known) => {
    let misplaced = 0;
    for (const list of document.querySelectorAll(".wall")) {
      let sketch = false;
      for (const item of list.children) {
        const real = Boolean(known[item.querySelector("[data-id]").dataset.id]);
        if (real && sketch) misplaced += 1;
        if (!real) sketch = true;
      }
    }
    const ids = [...document.querySelectorAll("#wall [data-id]")].map((el) => el.dataset.id);
    return { misplaced, count: ids.length, different: new Set(ids).size, filter: document.querySelectorAll("#f-rule input").length };
  }, index.maps);
  ok("every map of the lists is on the wall once, and the ones with real ground come first", wall.misplaced === 0 && wall.count === wall.different && wall.count === total, JSON.stringify(wall));
  const drawn = () => page.evaluate(() => document.querySelectorAll("#wall .map:has(path)").length);
  await page.waitForTimeout(600);
  const top = await drawn();
  let most = 0;
  for (let i = 0; i < 24; i += 1) {
    await page.mouse.move(900, 600);
    await page.mouse.wheel(0, 700);
    await page.waitForTimeout(40);
    most = Math.max(most, await drawn());
  }
  const countHoles = () => page.evaluate(() => [...document.querySelectorAll(".sheet")].filter((sheet) => { const box = sheet.getBoundingClientRect(); return box.height && box.bottom > 0 && box.top < innerHeight && !sheet.querySelector(".map path"); }).length);
  let holes = await countHoles();
  for (let look = 0; look < 50 && holes; look += 1) { // a busy machine takes its time to draw them
    await page.waitForTimeout(100);
    holes = await countHoles();
  }
  ok("only sheets near the screen are drawn, and none in view is empty", top < 80 && most < 90 && holes === 0, `${top} at the start, never more than ${most}, ${holes} empty`);

  const count = async (choose) => {
    await page.evaluate(choose);
    return page.evaluate(() => document.querySelectorAll("#wall li:not([hidden]) [data-id]:not([hidden])").length);
  };
  const all = [await count(() => document.querySelector("#f-size [value='2v2']").click()), await count(() => document.querySelector("#f-rule [value=Destruction]").click()), await count(() => document.querySelector("#clear").click())];
  ok("size and rule narrow the wall, and clearing brings every map back", all[0] < total && all[1] < all[0] && all[1] > 0 && all[2] === total, all.join());

  // The large view. Ramstein is there for both rules.
  await page.evaluate(() => scrollTo(0, 0));
  ok("the server's own sheet counts the zones in words", /12 zones to hold/.test(await text(page, "#plate-zsw")));
  await page.click("#plate-zsw .sl");
  ok("the switch hides the zones and keeps the starting sides", await page.locator("#plate-map .zones").count() === 0 && await page.locator("#plate-map .sn").count() === 1);
  await page.click("#plate-zsw .sl");
  await page.click("#enlarge");
  const marks = () => page.evaluate(() => ({ worth: [...document.querySelectorAll("#large .z-worth")].map((el) => +el.textContent), hatched: new Set([...document.querySelectorAll("#large .z-hatch")].map((el) => el.className.baseVal)).size, ground: document.querySelectorAll("#large .woods").length }));
  const sum = (list) => list.reduce((a, b) => a + b, 0), points = (id) => sum(index.maps[id].zones.map((zone) => zone.points));
  let shown = await marks();
  ok("large view, Conquest: hatched zones with the game's own values, on real ground", sum(shown.worth) === points("_2x2_Ramstein_Conquest") && shown.hatched === 3 && shown.ground === 1, JSON.stringify(shown));
  // Whose half a zone lies in, counted here by its corners and in the drawing by what it covers. A side can start anywhere in its area.
  const cornersOf = (d) => {
    let [x, y] = [0, 0];
    return d.slice(1).replace(/z$/, "").split(/(?=[lhvLHV])/).flatMap((part, n) => {
      const kind = n ? part[0] : "L", numbers = ((n ? part.slice(1) : part).match(/-?\d*\.?\d+/g) || []).map(Number), found = [];
      for (let i = 0; i < numbers.length; i += /[hv]/i.test(kind) ? 1 : 2) {
        const own = kind === kind.toUpperCase();
        if (/h/i.test(kind)) x = own ? numbers[i] : x + numbers[i];
        else if (/v/i.test(kind)) y = own ? numbers[i] : y + numbers[i];
        else [x, y] = own ? [numbers[i], numbers[i + 1]] : [x + numbers[i], y + numbers[i + 1]];
        found.push([x, y]);
      }
      return found;
    });
  };
  // Points a hundredth of an edge apart, all around the area.
  const around = (d) => cornersOf(d).flatMap(([x, y], i, all) => {
    const [toX, toY] = all[(i + 1) % all.length];
    return Array.from({ length: 100 }, (_, n) => [x + ((toX - x) * n) / 100, y + ((toY - y) * n) / 100]);
  });
  const halves = (id) => {
    const { zones, spawns } = index.maps[id], edges = { nato: [], pact: [] };
    for (const { side, d } of spawns) edges[side].push(...around(d));
    const near = (side, x, y) => edges[side].reduce((best, [ax, ay]) => Math.min(best, Math.hypot(ax - x, ay - y)), Infinity);
    return zones.map(({ d }) => {
      const corners = cornersOf(d), closer = corners.filter(([x, y]) => near("nato", x, y) < near("pact", x, y)).length / corners.length;
      return closer === 1 ? "nato" : closer === 0 ? "pact" : "either";
    });
  };
  const drawnAs = await page.evaluate(() => Object.fromEntries([["nato", ".z-line.z-n"], ["pact", ".z-line.z-p"], ["middle", ".z-line:not(.z-n):not(.z-p)"]].map(([side, line]) => [side, (document.querySelector("#large " + line)?.getAttribute("d").match(/M/g) || []).length])));
  const expected = halves("_2x2_Ramstein_Conquest"), sure = (side) => expected.filter((one) => one === side).length, unsure = sure("either");
  ok("zones have the colour of the side that starts closer, and those in the middle neither", drawnAs.nato + drawnAs.pact + drawnAs.middle === expected.length && drawnAs.nato >= sure("nato") && drawnAs.pact >= sure("pact") && drawnAs.middle <= unsure && drawnAs.middle > 0, JSON.stringify({ drawnAs, expected }));
  // On every map, also where one side has a long strip to start from and the other a few small places.
  const counted = await page.evaluate(async () => {
    const [{ halvesOf }, { MAPS }] = [await import("/js/sheet.js"), await import("/js/catalog.js")];
    return MAPS.map((map) => [map.id, halvesOf(map)]);
  });
  const unlike = counted.filter(([, found]) => found).map(([id, found]) => [id, found, halves(id)]).filter(([, found, all]) => {
    const least = (side) => all.filter((one) => one === side).length;
    return found.nato + found.middle + found.pact !== all.length || found.nato < least("nato") || found.pact < least("pact") || found.middle > least("either");
  });
  ok("and so it is on every map with zones", !unlike.length && counted.filter(([, found]) => found).length === Object.values(index.maps).filter(({ zones }) => zones.length).length, unlike.slice(0, 5).map((one) => JSON.stringify(one)).join("\n      "));
  // Ramstein has as many zones on one side as on the other, so the numbers alone would not notice swapped colours.
  const strangers = await page.evaluate((starts) => {
    const near = (side, [x, y]) => Math.min(...starts.filter((at) => at.side === side).map((at) => Math.hypot(at.x - x, at.y - y))), wrong = [];
    for (const [cls, own, other] of [["z-n", "nato", "pact"], ["z-p", "pact", "nato"]]) {
      for (const layer of ["z-tint", "z-line"]) {
        for (const zone of (document.querySelector(`#large .${layer}.${cls}`)?.getAttribute("d") || "").split("Z").filter(Boolean)) {
          const corners = zone.slice(1).split("L").map((pair) => pair.split(" ").map(Number)), closer = corners.filter((at) => near(own, at) < near(other, at)).length;
          if (closer * 2 <= corners.length) wrong.push(`${layer} ${id(0)} at ${corners[0]}`);
        }
      }
    }
    return wrong;
  }, index.maps["_2x2_Ramstein_Conquest"].spawns.flatMap(({ side, d }) => around(d).map(([x, y]) => ({ side, x, y }))));
  ok("and each zone has it on its own ground", !strangers.length, strangers.join("; "));
  ok("the words say the same, and the middle is a line with its own entry in the legend", new RegExp(`${drawnAs.nato} on NATO's side, ${drawnAs.middle} in the middle and ${drawnAs.pact} on PACT's side`).test(await text(page, "#large")) && await page.locator("#large .m-n").count() === 1 && await page.locator("#large-middle").isVisible(), await text(page, "#large .large-foot:last-child"));
  await page.click("#large .seg label:has([value=Destruction])");
  shown = await marks();
  ok("flip to Destruction: other marks, other values", sum(shown.worth) === points("_2x2_Ramstein_Destruction") && shown.hatched === 0);
  await page.click("#large-pick");
  ok("Pick Destruction picks the one on view", !await page.evaluate(() => document.getElementById("large").open) && /Destruction/.test(await text(page, "#dock")) && /Destruction/.test(await text(page, "#plate-meta")));
  await page.click("#enlarge");
  ok("there is no button to pick the map that is picked already", await page.locator("#large-pick").isHidden());
  await page.click("#large .switch .sl");
  ok("the Zones switch works in the large view too", await page.locator("#large .zones").count() === 0 && await page.locator("#large .sn").count() === 1);
  await page.click("#large .switch .sl");
  await page.keyboard.press("Escape");
  await click(page, "#dock-undo");
  await calm(page);

  // Which maps have what changes as more ground is drawn, so the examples are looked up.
  const lists = JSON.parse(fs.readFileSync(new URL("../../webui/scenarios.json", import.meta.url), "utf8")).groups.flatMap((group) => group.scenarios);
  const large = async (id, on = page) => {
    await pick(on, id);
    await on.evaluate(() => scrollTo(0, 0));
    await on.click("#enlarge");
    await on.waitForSelector("#large[open] .large-foot");
    const seen = await on.evaluate(() => ({ words: [...document.querySelectorAll("#large .large-foot")].map((el) => el.innerText).join(" ").replace(/\s+/g, " "), flips: document.querySelectorAll("#large .seg").length, edges: document.querySelectorAll("#large .limit").length,
      starts: document.querySelectorAll("#large .sn, #large .sp").length, zones: document.querySelectorAll("#large .z-line").length }));
    await on.keyboard.press("Escape");
    return seen;
  };
  ok("a map with one rule offers no flip", (await large("RDPort_JungleLaw_2v2_CONQ")).flips === 0);
  const part = lists.find(({ id }) => index.maps[id]?.area && index.maps[id].zones.length), whole = part && await large(part.id);
  ok("a setup on a part of the ground shows its edge and says so", whole && whole.edges === 1 && /dashed line is the edge of this/.test(whole.words), JSON.stringify(whole));
  const conquest = lists.filter(({ rule }) => rule === 2).length;
  ok("the filter for a rule leaves only its own maps", await count(() => document.querySelector("#f-rule [value=Conquest]").click()) === conquest, `${conquest} maps of the lists are Conquest`);
  await close(page);

  // The game gets new maps, and some time passes until they are drawn. Volcano stands for one without a drawing, Rocks for one whose
  // zones are not known. Their two rules look the same then, so they share a sheet with two choices.
  const gaps = { undrawn: "_3x3_Volcano", zoneless: "_3x3_Rocks" }, early = await open(host, "desk", { gaps });
  const sketch = await large("_3x3_Volcano_3vs3_CONQ", early);
  ok("a sketch says that it is not the real ground, and shows no zones and no sides", /does not show the real ground, and there is no zone data/.test(sketch.words) && !sketch.starts && !sketch.zones && /No zone data for this map yet/.test(await text(early, "#plate-zones")) && await early.locator("#plate-zsw").isHidden(), JSON.stringify(sketch));
  const ground = await large("_3x3_Rocks_3vs3_CONQ", early);
  ok("real ground without zones says so too, and explains no starts", !/starts here/.test(ground.words) && /Drawn from the map's real ground\. No zone data for this map\./.test(ground.words) && !ground.starts && !ground.zones, JSON.stringify(ground));
  await click(early, "#dock-undo");
  await calm(early);
  for (const [first, second] of [["_3x3_Volcano_3vs3_CONQ", "_3x3_Volcano_3vs3_DEST"], ["_3x3_Rocks_3vs3_CONQ", "_3x3_Rocks_3vs3_DEST"]]) {
    ok(`${second}: both rules are on one sheet`, await early.evaluate((ids) => new Set(ids.map((id) => document.querySelector(`[data-id="${id}"]`).closest(".sheet.pair"))).size === 1 && Boolean(document.querySelector(`.pair [data-id="${ids[0]}"]`)), [first, second]));
    await pick(early, second);
    ok("the second choice picks its own rule only", /Destruction/.test(await text(early, "#plate-meta")) && await early.evaluate((ids) => document.querySelectorAll(".sheet.picked").length === 1 && ids.map((id) => document.querySelector(`[data-id="${id}"]`).getAttribute("aria-pressed")).join() === "false,true", [first, second]));
    await early.focus(`[data-id="${first}"]`);
    await early.keyboard.press("ArrowRight");
    ok("the arrow keys walk through both choices", await early.evaluate(() => document.activeElement.dataset.id) === second);
    await click(early, "#dock-undo");
    await calm(early);
  }
  ok("a filter leaves one choice of a shared sheet", await early.evaluate(() => {
    document.querySelector("#f-rule [value=Conquest]").click();
    return [...document.querySelectorAll('.pair [data-id^="_3x3_Volcano_3vs3"]')].map((button) => button.hidden).join();
  }) === "false,true");
  await close(early);

  const bare = await open(host, "desk", { sheets: false });
  await bare.waitForSelector("#wall[data-complete]");
  ok("without maps/ every map is a sketch, without zones or sides, and the page says so", await bare.locator(".how").count() === 0 && await bare.locator(".zones, .sn, .sp").count() === 0 && /drawn from each map's name\. No zones yet/.test(await text(bare, "#wall-key")));
  await bare.click("#enlarge");
  ok("and the large view works", /A sketch drawn from the map's name/.test(await text(bare, "#large")) && await bare.locator("#large .map path").count() > 3);
  await close(bare);
  await host.end();
};

// ---------- the last entry of every list ----------

groups.reach = async ({ machine, ok }) => {
  const host = await machine({ states: ["lobby"] });
  for (const [screen, hand] of [["laptop", "wheel"], ["phone", "finger"], ["laptop", "keyboard"]]) {
    const page = await open(host, screen), seen = new ServerPage(page), missed = [];
    const move = hand !== "finger" ? byWheel(page) : isChromium ? await byFinger(page) : byPage(page);
    for (let number = 0; number < seen.lists().length; number += 1) {
      const list = seen.lists()[number];
      await seen.tab(list.tab);
      await page.evaluate(() => scrollTo(0, 0));
      const place = hand === "keyboard" ? await tabTo(page, list) : await handTo(page, list, move), key = place && await list.key();
      if (place) await (hand === "keyboard" ? page.keyboard.press(list.press) : tap(page, screen, [place.x, place.y]));
      await page.waitForTimeout(100);
      if (!place || !await list.chosen(key)) missed.push(list.name);
      await seen.undo(); // the last map would bring other numbers into the match rules
      await page.reload();
      await seen.settled();
    }
    ok(`${screen}: the last entry of every list can be reached and used by ${hand}`, !missed.length, missed.join(", "));
    await close(page);
  }
  await host.end();
};

// ---------- scrolling ----------
// Only in Chromium: no other browser tells how much CPU time a task of the page took.

groups.scroll = async ({ machine, ok, note }) => {
  const host = await machine({ states: ["lobby"] }), found = [];
  // CPU time of the page's own thread, because clock time would measure the neighbours on a shared machine. Even so a busy machine
  // makes it longer, and a page that is really too slow is so every time.
  while (found.length < 3 && !(Math.min(...found) <= 50)) {
    const page = await open(host), cdp = await page.context().newCDPSession(page), events = [];
    await page.waitForTimeout(800);
    cdp.on("Tracing.dataCollected", (data) => events.push(...data.value));
    await cdp.send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["toplevel", "devtools.timeline"] } });
    await page.evaluate(async () => { for (let y = 0; y < document.documentElement.scrollHeight - innerHeight; y += 60) { scrollTo(0, y); await new Promise((resolve) => { requestAnimationFrame(resolve); }); } });
    const complete = new Promise((resolve) => { cdp.once("Tracing.tracingComplete", resolve); });
    await cdp.send("Tracing.end");
    await complete;
    const main = new Set(events.filter((e) => e.name === "thread_name" && e.args.name === "CrRendererMain").map((e) => `${e.pid}:${e.tid}`));
    const tasks = events.filter((e) => e.ph === "X" && /RunTask/.test(e.name) && e.tdur && main.has(`${e.pid}:${e.tid}`)).map((e) => e.tdur / 1000);
    found.push(tasks.length > 100 ? Math.max(...tasks) : 9999);
    await close(page);
  }
  const words = `longest task ${found.map((ms) => ms.toFixed(0)).join(", then ")} ms of CPU, limit 50`;
  ok("scrolling past all sheets makes no long task", Math.min(...found) <= 50, words);
  note(words);
  await host.end();
};

// ---------- servers that are not the open one ----------

groups.others = async ({ id, machine, ok, note }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.5 }), page = await open(host), foot = () => text(page, `#ts-${id(1)}`), go = () => text(page, `#go-${id(1)}`);
  await tiles(page, 2);

  // Looked at while another container had it, and left again before it was free.
  await host.tell({ server: 1, state: "held" });
  await until(page, `#ts-${id(1)}`, /Another container/);
  await click(page, `#srv-${id(1)}`);
  await page.waitForTimeout(2500);
  await click(page, `#srv-${id(0)}`);
  await host.tell({ server: 1, state: "match", players: 3 });
  await until(page, `#ts-${id(1)}`, /In a match/);
  await page.waitForTimeout(6000);
  ok("a server that another container had comes back on its tile, without being opened, and stays", /In a match/.test(await foot()) && await go() === "Stop" && await text(page, "#wh-count") === "2 of 2 running", await foot());
  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  await host.tell({ server: 1, mood: "cut" });
  await page.waitForTimeout(2300);
  await host.tell({ server: 1, mood: "good" });
  await click(page, `#srv-${id(0)}`);
  await page.waitForTimeout(9000);
  ok("one answer that was lost right before another server was opened does no harm", /In a match/.test(await foot()), await foot());

  // Unsaved changes of a server that is not open, after a reload.
  await host.tell({ server: 1, state: "stopped" });
  await click(page, `#srv-${id(1)}`);
  await until(page, "#srv-state", /Stopped/);
  await pick(page, PADDY);
  await click(page, `#srv-${id(0)}`);
  await page.route(`**/api/s/${id(1)}/state`, async (route) => { await wait(1500); await route.continue(); });
  await page.reload();
  await until(page, `#ts-${id(1)}`, /Stopped/);
  ok("after a reload Start waits until the unsaved changes of that server are known", await page.locator(`#go-${id(1)}`).isDisabled());
  ok("and then its tile has them again", await until(page, `#go-${id(1)}`, /^Save and start$/) && /Not saved/.test(await text(page, `#srv-${id(1)}`)) && /Paddy Field/.test(await text(page, `#srv-${id(1)}`)), await text(page, `.tile:has(#srv-${id(1)})`));
  await page.unroute(`**/api/s/${id(1)}/state`);
  await click(page, `#go-${id(1)}`);
  ok("so that its button starts the new setup, not the old one", await until(page, `#ts-${id(1)}`, /^In lobby/) && (await state(host, 1)).running.map === PADDY);

  // The open server has unsaved changes, so it stays open.
  await click(page, `#srv-${id(0)}`);
  await isRead(page);
  await click(page, "#tab-rules");
  await page.fill("#r-serverName", "Mine");
  await calm(page);
  const began = Date.now();
  await click(page, `#go-${id(1)}`);
  await until(page, `#ts-${id(1)}`, /^Stopped/);
  const took = (Date.now() - began) / 1000;
  ok("a server stopped on its tile is shown as stopped soon after it is", took < 5, `${took.toFixed(1)} s`);
  note(`stopped on the tile after ${took.toFixed(1)} s`);
  await page.route(`**/api/s/${id(1)}/*`, (route) => route.abort()); // the command, and the look after it
  await calm(page);
  await click(page, `#go-${id(1)}`);
  const checking = await until(page, `#go-${id(1)}`, /^Checking$/, 4000);
  await page.waitForTimeout(500);
  await page.unroute(`**/api/s/${id(1)}/*`);
  ok("an answer that got lost on another tile, and the look after it too: its button comes back by itself", checking && await until(page, `#go-${id(1)}`, /^Start$/, 6000) && !/did not answer/.test(await text(page, "#slips")), await go() + " | " + await text(page, "#slips"));
  await page.route("**/start", (route) => route.fulfill({ status: 422, json: { ok: false, error: "Port 10401 is used by another program.", error_code: "port" } }));
  await calm(page);
  await click(page, `#go-${id(1)}`);
  ok("a start that is refused on another tile: says so, with the name of that server", await until(page, "#slips", /Quick 2v2[\s\S]*did not work[\s\S]*Port 10401 is used/, 5000) && /Mine/.test(await page.inputValue("#r-serverName")), await text(page, "#slips"));
  await page.waitForTimeout(3000);
  if (await page.locator(`#slip-open-${id(1)}`).count()) await page.click(`#slip-open-${id(1)}`);
  ok("and opens it", /Quick 2v2/.test(await text(page, "#srv-name")) && /Port 10401/.test(await text(page, "#slips")));
  await close(page);
  await host.end();
};

// ---------- answers that get lost, come late, or come from somebody else ----------

groups.answers = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "match"], password: "secret" });
  const enter = async () => {
    const page = await open(host, "desk", { ready: "#gate:not([hidden])" });
    await page.fill("#pw", "secret");
    await page.keyboard.press("Enter");
    await isRead(page);
    await page.waitForSelector("#wall[data-complete]", { state: "attached" });
    return page;
  };
  let page = await enter();
  const lose = (how) => page.route("**/save", async (route) => { const answer = await route.fetch(); await how(route, answer); });
  await click(page, "#tab-rules");
  await page.fill("#r-serverName", "My evening");
  await lose(async (route) => { await wait(1200); await route.abort(); });
  await click(page, "#dock-save");
  await page.waitForTimeout(400);
  await page.fill("#r-serverName", "My evening 2");
  ok("a save whose answer is lost, and somebody types on: it was saved, and the rest is still a change", await until(page, "#slips", /were saved after all/) && !/Somebody else/.test(await text(page, "#dock")) && /Server name: My evening 2/.test(await text(page, "#dock-title")), await text(page, "#slips") + " | " + await text(page, "#dock"));
  await page.unroute("**/save");
  await calm(page);
  await click(page, "#dock-undo");
  await calm(page);
  await lose(async (route) => { await route.abort(); });
  await click(page, "[name=r-upkeep][value='7']");
  await click(page, "#tab-mods");
  // Once, in WebKit on GitHub, the pin was not among the changes. Whether the press or the change was lost shows here.
  await page.evaluate(() => {
    window.met = [];
    for (const kind of ["pointerdown", "pointerup", "click", "change"]) addEventListener(kind, (e) => window.met.push([kind, e.target.localName, (e.target.innerText || e.target.name || "").slice(0, 20), Math.round(e.timeStamp), Math.round(performance.now())].join(" ")), true);
  });
  await page.click(".mod:has(#mod-3705706772) .radio:has-text('Pin')");
  ok("a press on Pin is a change at once", await until(page, "#dock-title", /, 1 more$/, 3000), JSON.stringify([await page.evaluate(() => window.met), await text(page, "#dock"), await text(page, "#slips")]));
  await click(page, "#dock-save");
  const left = async () => (await page.locator("#dock-title").allInnerTexts()).join();
  ok("a rule and a pin, and the first answer is lost: only the pin is left to save", await until(page, "#slips", /were saved after all/) && !/Somebody else/.test(await text(page, "#dock")) && /Ramstein Air Base: stays on version 14$/.test(await left()) && (await fetchState(page, id(0))).saved.upkeep === 7, await text(page, "#slips") + " | " + await text(page, "#dock"));
  await page.unroute("**/save");
  await calm(page);
  await click(page, "#dock-undo");
  await calm(page);
  await click(page, "#tab-rules");
  await page.fill("#r-serverName", "At eight");
  await lose(async (route, answer) => { await wait(5000); await route.fulfill({ response: answer }); });
  await click(page, "#dock-save");
  await page.waitForTimeout(300);
  await page.fill("#r-serverName", "At nine");
  const seen = [];
  for (let i = 0; i < 24; i += 1) {
    seen.push(await text(page, "#dock"));
    await page.waitForTimeout(250);
  }
  ok("a save whose answer comes late is never shown as somebody else's", !seen.some((words) => /Somebody else/.test(words)) && /At nine/.test(seen.at(-1)), [...new Set(seen)].join(" | "));
  await page.unroute("**/save");
  await calm(page);
  await click(page, "#dock-undo");

  // WARHOST keeps the mods in the order they were switched on, which is not the order of the lists.
  await click(page, "#tab-mods");
  await click(page, "#mod-3388575848");
  await click(page, "#mod-3595948209");
  await lose(async (route) => { await route.abort(); });
  await click(page, "#dock-save");
  ok("two new mods, and the answer to the save is lost: it was saved", await until(page, "#slips", /were saved after all/) && await page.locator("#dock").isHidden() && (await fetchState(page, id(0))).saved.mods.slice(-2).join() === "3388575848,3595948209", await text(page, "#slips") + " | " + await text(page, "#dock"));
  await page.unroute("**/save");
  await calm(page);
  await page.route("**/stop", (route) => route.abort());
  await click(page, "#go-big");
  await click(page, "#ask-now");
  await until(page, "#slips", /did not answer in time/);
  ok("later a Stop gets lost: nothing is said about the save before it", await until(page, "#go-big", /^Stop$/) && !/saved/.test(await text(page, "#slips")) && (await fetchState(page, id(0))).state === "lobby", await text(page, "#slips"));
  await page.unroute("**/stop");
  await calm(page);

  await page.route("**/api/sign-out", (route) => route.abort());
  await click(page, "#signout");
  ok("Sign out without an answer: still signed in, and the page says so", await until(page, "#slips", /still signed in/, 4000) && await page.locator("#gate").isHidden());
  await page.unroute("**/api/sign-out");

  // Back in a tab that had lost contact.
  const hide = (hidden) => page.evaluate((now) => { Object.defineProperty(document, "hidden", { configurable: true, value: now }); document.dispatchEvent(new Event("visibilitychange")); }, hidden);
  await host.tell({ page: "off" });
  await until(page, "#slips", /lost contact/);
  await hide(true);
  await page.waitForTimeout(1000);
  await hide(false);
  const back = [];
  for (let i = 0; i < 12; i += 1) {
    back.push(await text(page, "#srv-state") + " " + await text(page, "#srv-seats"));
    await page.waitForTimeout(200);
  }
  ok("a tab that had lost contact does not show old numbers when it comes back", back.every((words) => /No contact/.test(words)), [...new Set(back)].join(" | "));
  await host.tell({ page: "on" });
  await until(page, "#srv-seats", /2 of 6 players/, 20000);

  // The sign-in ends, and much has happened before the next one.
  await page.context().clearCookies();
  await page.waitForSelector("#gate:not([hidden])");
  await host.tell({ server: 0, state: "match", players: 6 });
  await page.route("**/api/s*", async (route) => { await wait(/sign-in/.test(route.request().url()) ? 0 : 1500); await route.continue(); });
  await page.route("**/api/s/**", async (route) => { await wait(1500); await route.continue(); });
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#app:not([hidden])");
  await page.waitForTimeout(400);
  const then = await page.evaluate(() => [".c-state", ".c-seats"].filter((part) => document.querySelector(part).checkVisibility({ visibilityProperty: true })).length);
  ok("after a sign-in the old numbers are not shown as live", then === 0 && await until(page, "#srv-seats", /6 of 6/));
  await close(page);

  // Only the questions about the open server get no answer. The page server and the others are well.
  page = await enter();
  await tiles(page, 2);
  await until(page, `#ts-${id(1)}`, /In a match/);
  await host.tell({ server: 0, mood: "silent" });
  const strip = [];
  for (const start = Date.now(); Date.now() - start < 14000; await page.waitForTimeout(150)) {
    const now = await text(page, "#srv-state") + ", other: " + (await text(page, `#ts-${id(1)}`)).slice(0, 10);
    if (now !== strip.at(-1)) strip.push(now);
  }
  ok("one silent server: the page goes straight to No answer, and never says that it lost contact", !strip.some((words) => /No contact/.test(words)) && /^No answer, other: In a match/.test(strip.at(-1)) && strip.length === 2, strip.join(" > "));
  await host.tell({ server: 0, mood: "good" });
  await close(page);
  await host.end();

  // A proxy that answers for a page server that is gone, with a page of its own.
  const plain = await machine({ states: ["lobby", "match"] }), visitor = await open(plain);
  await tiles(visitor, 2);
  await until(visitor, `#ts-${id(1)}`, /In a match/);
  await visitor.route("**/api/**", (route) => route.fulfill({ status: 502, contentType: "text/html", body: "<html>Bad gateway</html>" }));
  ok("a proxy that answers for a dead page server: lost contact, and no button that cannot work", await until(visitor, "#slips", /lost contact/) && await visitor.locator(".go:visible, #go-big").count() === 0 && await text(visitor, "#wh-count") === "No contact", await text(visitor, "#slips") + " | " + await text(visitor, "#tiles"));
  await close(visitor);
  await plain.end();
};

// ---------- what stands where, while things change ----------

groups.steady = async ({ id, machine, ok }) => {
  let host = await machine({ states: ["stopped", "stopped", "stopped", "stopped", "stopped"], step: 1 }), page = await open(host, "phone");
  await tiles(page, 5);
  const wrong = [];
  for (const number of [4, 2, 0]) {
    await page.evaluate(() => scrollTo(0, 0));
    await tap(page, "phone", await middle(page, `#srv-${id(number)}`));
    await isRead(page);
    await page.waitForTimeout(700);
    const at = await middle(page, "#go-big");
    await tap(page, "phone", at);
    await page.waitForTimeout(180);
    await tap(page, "phone", at);
    await page.waitForTimeout(500);
    const all = await Promise.all([0, 1, 2, 3, 4].map(async (n) => (await state(host, n)).state));
    if (all.some((word, n) => (word === "stopped") === (n === number))) wrong.push(`server ${number}: ${all.join()}`);
    for (let n = 0; n < 5; n += 1) await host.tell({ server: n, state: "stopped" });
    await until(page, "#wh-count", /All 5 stopped/);
  }
  ok("phone: a double tap on the large Start starts this server and no other", !wrong.length, wrong.join("; "));

  // The place of a sheet on the wall, while the page above it changes.
  await click(page, `#srv-${id(0)}`);
  await isRead(page);
  await page.evaluate(() => scrollTo(0, 2500));
  await page.waitForTimeout(300);
  const place = () => page.evaluate(() => [...document.querySelectorAll("#wall li:not([hidden])")].map((item) => [item.querySelector("[data-id]").dataset.id, item.getBoundingClientRect().top]).find(([, top]) => top > 150));
  const [sheet, top] = await place(), where = () => page.evaluate((map) => document.querySelector(`[data-id="${map}"]`).closest("li").getBoundingClientRect().top, sheet);
  const moved = [];
  const look = async (what) => { await page.waitForTimeout(250); const now = await where(); if (Math.abs(now - top) > 1.5) moved.push(`${what}: ${Math.round(now - top)} px`); };
  await click(page, "#go-big");
  await look("starting");
  await until(page, "#srv-state", /In lobby/);
  await look("in its lobby");
  await host.tell({ server: 0, state: "crashed" });
  await until(page, "#srv-state", /Problem/);
  await look("a crash");
  ok("phone: a sheet on the wall stays under the finger while the server starts, opens and ends", !moved.length, moved.join("; "));
  const problem = page.locator("#to-slips");
  ok("and then Problem in the strip leads to the notice, which is out of sight", await problem.isVisible().catch(() => false) && await problem.click().then(() => true) && await page.waitForTimeout(700).then(() => page.evaluate(() => { const slip = document.querySelector(".slip").getBoundingClientRect(), strip = document.getElementById("strip").getBoundingClientRect(); return slip.top >= strip.bottom - 1 && slip.bottom <= innerHeight; })));

  // Somebody looks at the server, not at the wall.
  await host.tell({ server: 0, state: "lobby", players: 2 });
  await until(page, "#slips", /^$/);
  await page.evaluate(() => scrollTo(0, 0));
  await tap(page, "phone", await middle(page, `#srv-${id(0)}`));
  await page.waitForTimeout(700);
  await host.tell({ server: 0, state: "crashed" });
  await page.waitForSelector(".slip");
  await page.waitForTimeout(300);
  const seen = await page.evaluate(() => { const slip = document.querySelector(".slip").getBoundingClientRect(), strip = document.getElementById("strip").getBoundingClientRect(); return [slip.top, slip.bottom, strip.bottom].map(Math.round); });
  ok("phone: the notice about a server that ended comes into view, below the strip", seen[0] >= seen[2] - 1 && seen[1] <= 844, `notice ${seen[0]} to ${seen[1]}, strip ends at ${seen[2]}`);

  // Lettering and room on a phone.
  await host.tell({ server: 0, save: { serverName: "Gypsy Playing Grog" } }, { server: 0, state: "lobby", players: 2 }, { server: 1, state: "failed" }, { server: 2, state: "eugen" }, { server: 3, state: "held" });
  await until(page, `#ts-${id(3)}`, /Another container/);
  await until(page, "#srv-name", /Gypsy/);
  await page.evaluate(() => scrollTo(0, 0));
  const drawn = await page.evaluate((port) => {
    const name = document.getElementById("srv-name"), range = document.createRange(), box = (el) => el.getBoundingClientRect();
    range.selectNodeContents(name);
    const base = (el) => { const mark = document.createElement("span"); mark.style.cssText = "display:inline-block;width:0;height:0"; el.append(mark); const at = box(mark).bottom; mark.remove(); return at; };
    const lines = (el) => Math.round(box(el).height / parseFloat(getComputedStyle(el).lineHeight));
    const short = document.querySelector(`.tile:has(#srv-${port + 2}) .t-short`), row = box(short.parentElement);
    return { cut: name.scrollHeight - name.clientHeight, apart: Math.abs(base(document.querySelector("#srv-state .word")) - base(document.querySelector("#srv-state-sub"))), count: lines(document.getElementById("wh-count")), words: document.getElementById("wh-count").innerText,
      sliver: getComputedStyle(short).display === "none" || box(short).top >= row.bottom ? 0 : box(short).width, badge: document.getElementById("ts-" + (port + 2)).innerText.replace(/\s+/g, " ") };
  }, id(0));
  ok("phone: no letter of a server's name is cut off, and its state stands on one line", drawn.cut <= 0 && drawn.apart < 0.6, JSON.stringify(drawn));
  ok("phone: the count in the header has one line, the most important part", drawn.count === 1 && /problem/.test(drawn.words) && !/running/.test(drawn.words), JSON.stringify(drawn));
  ok("phone: what a server is set up with is there with room for a few letters, or not at all", (drawn.sliver === 0 || drawn.sliver >= 40) && /can't get online/i.test(drawn.badge), JSON.stringify(drawn));
  await close(page);
  await host.end();

  host = await machine({ states: ["stopped"] });
  page = await open(host, "desk");
  await page.fill("#q", "ripple");
  await page.waitForTimeout(200);
  const chips = () => page.evaluate(() => [...document.querySelectorAll("#wall-key > span")].filter((part) => part.checkVisibility()).map((part) => [part.innerText, part.querySelector(".chip")?.getBoundingClientRect().width || 0]));
  ok("desk: the legend keeps its two marks during a search", (await chips()).length === 2 && (await chips()).every(([, width]) => width > 10), JSON.stringify(await chips()));
  await page.setViewportSize({ width: 390, height: 844 });
  ok("phone: the legend has both sides", (await chips()).map(([words]) => words).slice(0, 2).join() === "NATO side,PACT side", JSON.stringify(await chips()));
  await close(page);
  await host.end();

  host = await machine({ states: ["stopped", "stopped", "stopped", "stopped", "stopped"] });
  page = await open(host, "laptop", { hash: `#${id(0)}/rules`, look: { palette: "olive", light: "dark" } });
  await tiles(page, 5);
  await page.click("#rules .seg label:has([name=r-timeLimit][value='3600'])");
  await page.waitForTimeout(200);
  const [rules, bar] = await page.evaluate(() => [Math.max(...[...document.querySelectorAll(".rule")].filter((el) => el.checkVisibility()).map((el) => el.getBoundingClientRect().bottom)), document.getElementById("dock").getBoundingClientRect().top]);
  ok("1366x768: the save bar covers no match rule", rules <= bar, `rules end at ${rules}, the bar begins at ${bar}`);

  await host.tell({ page: "off" });
  await until(page, "#slips", /lost contact/);
  const lost = await page.evaluate(() => ({ slips: document.getElementById("slips").innerText.replace(/\s+/g, " "), go: document.getElementById("dock-go").innerText, ink: ["dock-save", "dock-go", "dock-undo"].map((one) => getComputedStyle(document.getElementById(one)).color) }));
  ok("no contact with unsaved changes: nothing can be saved, a stopped server still gets Save and start, and what cannot be pressed is dimmed", /nothing can be saved until/.test(lost.slips) && lost.go === "Save and start" && lost.ink[0] === lost.ink[1] && lost.ink[0] !== lost.ink[2], JSON.stringify(lost));
  await close(page);
  await host.end();
};

// ---------- what the page says ----------

groups.words = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["match", "crashed", "failed"], players: 4 }), page = await open(host);
  await tiles(page, 3);
  await host.tell({ server: 0, state: "match", players: 4, more: { stops_when_empty: true, players_known: false } });
  await until(page, `#ts-${id(0)}`, /Stops when empty/);
  await page.setViewportSize({ width: 390, height: 844 });
  ok("nobody has counted yet: the page says that, and no number", /Not counted/i.test(await text(page, `#ts-${id(0)}`)) && /Not counted/i.test(await text(page, "#drain-n")) && !/null|\b0 people/.test(await text(page, "#head")), await text(page, `#ts-${id(0)}`) + " | " + await text(page, "#drain-n"));
  await page.setViewportSize({ width: 1440, height: 900 });

  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  const again = new Date((await state(host, 1)).starts_again_at * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" });
  const crash = await text(page, "#slips");
  ok("a server that ended says when it starts again", crash.includes(again) && (await text(page, "#srv-state-sub")).includes(again) && !/in 20 seconds/.test(crash), crash + " | " + await text(page, "#srv-state-sub"));
  ok("and says once that it ended, without the words of the system", (crash.match(/ended by itself/g) || []).length === 1 && !/signal/i.test(crash), crash);
  await click(page, `#srv-${id(2)}`);
  await until(page, "#slips", /stays off/);
  const third = await text(page, "#slips");
  ok("after the third time it does not say that starting again is all it needs", !/all it needs/.test(third) && /changed last/.test(third) && /Logs/.test(third), third);

  const days = Math.floor(Date.now() / 1000) - 3 * 86400, day = new Date(days * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  await host.tell({ server: 2, more: { since: days, last_mod_check: days } });
  await until(page, "#slips", new RegExp(day));
  await click(page, "#tab-mods");
  ok("a time of another day comes with the day", (await text(page, "#slips")).includes(`on ${day} at `) && (await text(page, "#mods-checked")).includes(`on ${day} at `), await text(page, "#slips") + " | " + await text(page, "#mods-checked"));
  await close(page);
  await host.end();
};

// ---------- mods ----------

groups.mods = async ({ id, machine, ok }) => {
  const UNKNOWN = "3999999999", host = await machine({ states: ["lobby", "failed"], step: 0.4 }), page = await open(host), mod = (id) => text(page, `.mod:has(#mod-${id})`);
  // Its author may update the pack any day, so here it is made for an older WARNO whatever the lists say.
  const lists = JSON.parse(fs.readFileSync(new URL("../../webui/scenarios.json", import.meta.url), "utf8"));
  lists.groups.find((group) => group.modList.startsWith("3811913066")).builtFor = "201602";
  await page.route("**/scenarios.json", (route) => route.fulfill({ json: lists }));
  await page.route("**/check_mods", (route) => route.abort()); // a map of another pack asks, too
  await page.reload();
  await page.waitForSelector("#wall[data-complete]", { state: "attached" });
  await tiles(page, 2);
  await pick(page, "RDPort_MudFight_1v1_CONQ");
  ok("a pack for an older WARNO says so when its map is picked, also on a server that never had it", await until(page, "#plate-memos", /Red Dragon is made for an older WARNO.*v201602/), await text(page, "#plate-memos"));
  await click(page, "#dock-undo");
  await calm(page);
  await click(page, "#tab-mods");
  const first = await text(page, "#view-mods");
  ok("every mod has a version and a game build at once, without Steam", !/Not known yet/.test(first) && /v201602/.test(await mod("3811913066")) && (await mod("3388575848")).includes(`Version ${lists.mods.find((one) => one.id === "3388575848").modList.split("/")[1]}`), first);
  ok("and says that Steam has not been asked yet", /Not checked yet/.test(await mod("3388575848")), await mod("3388575848"));
  await page.unroute("**/check_mods");
  await host.tell({ server: 0, mod: { id: "3388575848", latest: 12 } });
  await click(page, "#tab-maps");
  await click(page, "#tab-mods");
  ok("the page asks for the newest ones when somebody looks at the mods", await until(page, "#view-mods", /^(?!.*Not checked yet).*Version 12/), await text(page, "#view-mods"));

  // A mod that nobody can look up keeps a server from starting.
  const why = `Could not read Version for Workshop item ${UNKNOWN}. DepotDownloader exited with status 1. No earlier Version is saved for it, so the server does not start.`;
  await click(page, `#srv-${id(1)}`);
  await host.tell({ server: 1, save: { map: HESSE, mods: [] } }, { server: 1, write: `ModList = ${UNKNOWN}` }, { server: 1, state: "failed", more: { problem: why, problem_code: "mod", problem_mod: UNKNOWN } });
  await until(page, "#slips", /could not start/);
  const slip = await page.evaluate(() => ({ words: document.getElementById("slips").innerText.replace(/\s+/g, " "), hidden: document.querySelector(".slip details")?.textContent || "" }));
  ok("a mod that cannot be read: one plain sentence with its name, and the technical one behind Details", /could not start/.test(slip.words) && slip.words.includes(UNKNOWN) && !/DepotDownloader/.test(slip.words) && /DepotDownloader exited/.test(slip.hidden), JSON.stringify(slip));
  ok("the server's sheet does not call that ready", await text(page, "#plate-title") !== "Ready to start with", await text(page, "#plate-title"));
  ok("the Mods tab marks the mod", /kept this server from starting/.test(await mod(UNKNOWN)), await mod(UNKNOWN));
  if (await page.locator("#slip-fix").count()) await page.click("#slip-fix");
  ok("and one button switches it off and starts the server", await until(page, "#srv-state", /In lobby/, 20000) && (await state(host, 1)).running.mods.length === 0);

  // A lost map: the mod nobody can read may be the one that has the map.
  await host.tell({ server: 1, write: "Map = SM_Somewhere" }, { server: 1, write: `ModList = ${UNKNOWN}` }, { server: 1, state: "failed", more: { problem: why, problem_code: "mod", problem_mod: UNKNOWN } });
  await until(page, "#slips", /could not start/);
  ok("with a map nobody knows it does not start blindly, because the map may be in that mod", /another map/.test(await text(page, "#slips")) && !/and start/.test(await text(page, "#slips")), await text(page, "#slips"));
  await close(page);
  await host.end();
};

// ---------- the next map waits for the last player ----------

groups.later = async ({ id, machine, ok, part: screen }) => {
  const host = await machine({ states: ["match", "ai"], players: 4, step: 0.5 }), page = await open(host, screen), named = (what) => `${screen}: ${what}`;
  await pick(page, AIRPORT);
  await click(page, "#dock-go");
  await page.waitForSelector("#ask:not([hidden])");
  ok(named("Save and restart during a match offers to wait"), (await page.locator("#ask button").allInnerTexts()).join("|") === "Restart when everyone has left|Save and restart now|Cancel", (await page.locator("#ask button").allInnerTexts()).join("|"));
  await calm(page);
  if (await page.locator("#ask-later").count()) await page.click("#ask-later");
  ok(named("then it is saved, the match goes on, and the page says what comes"), await until(page, "#slips", /Airport[\s\S]*restarts once everyone has left/, 6000) && (await state(host, 0)).state === "match" && (await state(host, 0)).saved.map === AIRPORT && await page.locator("#dock").isHidden(), await text(page, "#slips"));
  await calm(page);
  await click(page, "#slip-keep").catch(() => {});
  ok(named("it can be called off"), await until(page, "#slip-later", /when everyone has left/, 4000) && !(await state(host, 0)).restart_asked, await text(page, "#slips"));
  await calm(page);
  await doubleTap(page, screen, async () => {
    if (await page.locator("#slip-keep").count()) await click(page, "#slip-keep"); // the second tap of the try before came too late
    await until(page, "#slip-later", /./, 4000);
    await calm(page);
    await page.locator("#slip-later").scrollIntoViewIfNeeded();
    return middle(page, "#slip-later");
  });
  await calm(page);
  ok(named("a double tap on it does not call it off again"), (await state(host, 0)).restart_asked === true, await text(page, "#slips"));
  await click(page, "#slip-later").catch(() => {});
  await until(page, "#slip-keep", /./, 4000);
  await host.tell({ server: 0, players: 0 });
  ok(named("and once the last one has left the new map plays"), await until(page, "#plate-title", /Map now playing/, 6000) && await text(page, "#plate-name") === "Airport" && (await state(host, 0)).running.map === AIRPORT, await text(page, "#plate"));
  await click(page, `#srv-${id(1)}`);
  await until(page, "#srv-name", /Beginners/);
  await click(page, "#restart");
  ok(named("with computer players nobody knows when, so it is not offered"), (await page.locator("#ask button").allInnerTexts()).join("|") === "Restart now|Cancel");
  await close(page);
  await host.end();
};

// ---------- where browsers differ ----------

groups.engines = async ({ id, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], password: "secret" }), enter = async (page) => {
    await page.fill("#pw", "secret");
    await page.keyboard.press("Enter");
    await isRead(page);
  };
  const gate = { ready: "#gate:not([hidden])" };

  let page = await open(host, "desk", gate);
  ok("a browser of today is not called too old", await page.locator("#too-old").isHidden());
  await page.route("**/api/sign-in", () => {}); // an answer that never comes
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await until(page, "#gate-form button", /Checking/);
  await page.reload();
  await page.unroute("**/api/sign-in"); // not before, or the first question may still get through
  await page.waitForSelector(gate.ready);
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter"); // Firefox puts back what a form was like, a button that is off included
  ok("a reload while the password is being checked: the next try signs in", await page.waitForSelector("body:not(.unread) #strip", { timeout: 8000 }).then(() => true, () => false));
  await close(page);

  // What a browser older than the ones in docs/TESTING.md says about itself.
  for (const [who, missing] of [["Firefox 120", ":has("], ["Safari 16.1", "color-mix("]]) {
    const old = await open(host, "phone", { ...gate, before: (lacks) => { const ask = CSS.supports.bind(CSS); CSS.supports = (...words) => !words.join().includes(lacks) && ask(...words); }, with: missing });
    ok(`${who}: a sentence says that it is too old, and which one to get`, await old.locator("#too-old").isVisible() && /too old for this page[\s\S]*Safari 16.2, Firefox 121, Chrome 111/.test(await text(old, "#too-old")));
    await close(old);
  }

  const fresh = await open(host, "desk", gate), files = [];
  fresh.on("request", (request) => { if (!/\/api\//.test(request.url())) files.push(new URL(request.url()).pathname); });
  await fresh.reload();
  await enter(fresh);
  await fresh.waitForSelector("#wall[data-complete]", { state: "attached" });
  // WebKit never uses a list that index.html asks for ahead, whatever the attributes say. That costs two small files.
  const ahead = browserName === "webkit" ? ["/scenarios.json", "/maps/index.json"] : [], twice = files.filter((one, place) => files.indexOf(one) !== place && !ahead.includes(one));
  ok("the page asks for each of its files once", files.length > 25 && !twice.length, `${files.length} files, twice: ${twice.join()}`);
  await close(fresh);

  // A phone.
  page = await open(host, "phone", gate);
  await enter(page);
  await click(page, `#srv-${id(1)}`);
  await isRead(page);
  await until(page, "#copy", /Copy/);
  await page.evaluate(() => { document.execCommand = () => false; });
  await page.click("#copy");
  await page.waitForSelector(".memo textarea");
  const marked = await page.evaluate(() => { const box = document.querySelector(".memo textarea"); return [box.selectionStart, box.selectionEnd, box.value.length]; });
  ok("where nothing can be copied the text is there, marked from its beginning to its end", marked[0] === 0 && marked[2] > 100 && marked[1] === marked[2], marked.join());
  await click(page, "#tab-rules");
  await click(page, "[name=r-setup][value=pve]");
  await click(page, "#add-deck");
  await page.evaluate(() => scrollTo(0, 0));
  await page.evaluate(() => { for (const kind of ["click", "mousedown", "mouseup"]) addEventListener(kind, (e) => { if (!e.target.closest("button, a, label, input, select")) e.stopImmediatePropagation(); }, true); }); // as on an iPhone
  await page.click("#look-open");
  await tap(page, "phone", await middle(page, "#wh-count"));
  ok("a tap beside the Appearance panel closes it, also on an iPhone, which sends no click from there", await page.locator("#look").waitFor({ state: "hidden", timeout: 3000 }).then(() => true, () => false));
  const fields = await page.evaluate(() => [...document.querySelectorAll("input:not([type=radio]):not([type=checkbox]):not([type=range]), select, textarea")].map((el) => [el.id || el.className || el.tagName, parseFloat(getComputedStyle(el).fontSize)]));
  ok("no field has letters below 16 px, because an iPhone zooms into those", fields.length > 9 && fields.every(([, size]) => size >= 16), JSON.stringify(fields));
  const zooms = [];
  for (const tab of ["maps", "mods", "rules"]) {
    await click(page, "#tab-" + tab);
    zooms.push(...await page.evaluate(() => [...document.querySelectorAll("button, a, label, summary, select, input:not([type=range])")].filter((el) => getComputedStyle(el).touchAction !== "manipulation").map((el) => el.id || el.className || el.tagName)));
  }
  ok("two quick taps on a control never zoom the page", !zooms.length, [...new Set(zooms)].join());
  await close(page);

  // A phone on its side, with the camera in the screen on one side and round corners on the other. Only Chromium can pretend to have that.
  if (isChromium) {
    const inset = { left: 59, right: 59, bottom: 21 }, size = { width: 852, height: 393 }, hidden = [];
    const side = await open(host, "phone", gate), screen = await side.context().newCDPSession(side);
    await side.setViewportSize(size);
    await screen.send("Emulation.setSafeAreaInsetsOverride", { insets: inset });
    const look = async (view, within = "body") => hidden.push(...(await side.evaluate(([{ left, right, bottom }, where]) => {
      const reaches = (el) => { const box = el.getBoundingClientRect(); return box.width && (box.left < left - 1 || box.right > innerWidth - right + 1 || (el.closest(".dock, .ask") && box.bottom > innerHeight - bottom + 1)); };
      return [...document.querySelectorAll(where + " :is(h1, h2, h3, p, small, strong, a, input, select, .btn, .go, .big, .link, .seg, .switch, .enlarge, .map)")]
        .filter((el) => el.checkVisibility() && !el.closest(".sr, .cover, .t-lines") && reaches(el)).map((el) => el.id || el.getAttribute("class") || el.tagName);
    }, [inset, within])).map((one) => `${view}: ${one}`));
    await look("sign-in");
    await enter(side);
    for (const tab of ["maps", "mods", "rules"]) {
      await click(side, "#tab-" + tab);
      await look(tab);
    }
    await pick(side, AIRPORT);
    await look("save bar");
    await click(side, "#go-big");
    await look("question");
    await click(side, "#ask-no");
    await click(side, "#look-open");
    await look("appearance", "#look");
    await side.keyboard.press("Escape");
    await click(side, "#enlarge");
    await look("large map", "#large");
    ok("a phone on its side: nothing lies under the camera or the bar at the bottom", !hidden.length, [...new Set(hidden)].join("; "));
    await close(side);
  }
  await host.end();
};

// ---------- every control, in every state ----------

groups.controls = (tools) => controls({ ...tools, open });
groups.walker = (tools) => walker({ ...tools, browser });

// ---------- run ----------

// Groups that say everything once per screen, theme, or number of servers. Each of these runs on its own.
const PARTS = { looks: ["signal", "chart", "olive", "field", "graphite"], sizes: [1, 2, 3, 5], start: ["desk", "phone"], taps: ["phone", "upright", "laptop"], later: ["desk", "phone"], slots: ["desk", "phone"], about: ["desk", "phone"], name: ["desk", "phone"], container: ["desk", "phone"], controls: controlParts, walker: SEEDS };
// The two long groups are the same page in every browser, so on every push only Chromium has them. The weekly run asks for them by name.
const GROUPS = { all: Object.keys(groups), flows: Object.keys(groups).filter((name) => name !== "looks" && (isChromium || !["controls", "walker"].includes(name))) };
// A push to dev has to pass these, and so does scripts/check_quick.sh: what most changes to the page would break. In two parts, for two machines.
GROUPS["quick-look"] = ["sizes", "states", "layout", "wall", "mods", "rules"];
GROUPS["quick-use"] = ["press", "start", "slots", "about", "name", "save"];
GROUPS.quick = [...GROUPS["quick-look"], ...GROUPS["quick-use"]];
const names = [...new Set(asked.split(",").flatMap((name) => GROUPS[name] || [name]))];
for (const name of names) if (!groups[name]) throw new Error(`there is no group ${name}, only ${Object.keys(groups).join(", ")}`);
const jobs = names.flatMap((name) => (PARTS[name] || [""]).map((part) => ({ name, part })));

// A lane does one job after the other on ports of its own. A page looks for other containers on ten ports, so no lane sees another.
async function lane(number) {
  const port = 21400 + 10 * number, id = (server) => gamePort(port, server);
  for (let job = jobs.shift(); job; job = jobs.shift()) {
    const { name, part } = job, lines = [], started = [], began = Date.now(), note = (text) => lines.push("      " + text);
    const ok = (what, good, more = "") => {
      checked += 1;
      if (!good) failed += 1;
      lines.push(`${good ? "pass" : "FAIL"}  ${what}${more && !good ? "\n      " + more : ""}`);
    };
    const machine = async (options) => {
      started.push(await madeUp({ port, ...options }));
      return started.at(-1);
    };
    await groups[name]({ port, id, machine, ok, note, part }).catch((error) => ok(`${name} stopped on an error`, false, error.stack.split("\n").slice(0, 12).join("\n      ")));
    await Promise.all(started.map((host) => host.end()));
    console.log(`\n${name}${part ? ", " + part : ""} (${Math.round((Date.now() - began) / 1000)} s)\n${lines.join("\n")}`);
  }
}
const last = jobs.filter(({ name }) => name === "scroll" && isChromium); // it measures, so nothing else may run beside it
jobs.splice(0, jobs.length, ...jobs.filter(({ name }) => name !== "scroll"));
await Promise.all(Array.from({ length: Number(process.env.PAGE_JOBS || 4) }, (_, number) => lane(number)));
jobs.push(...last);
await lane(0);
await browser.close();
console.log("");
for (const [what, found] of [["no errors in the page", errors], ["the page asks nobody but its own server", strangers], ["the page asks for no picture file", pictures]]) {
  checked += 1;
  if (found.length) failed += 1;
  console.log(`${found.length ? "FAIL" : "pass"}  ${what}${found.length ? "\n      " + [...new Set(found)].slice(0, 6).join("\n      ") : ""}`);
}
console.log(failed ? `\n${failed} of ${checked} checks failed` : `\nAll ${checked} checks passed`);
process.exit(failed ? 1 : 0);
