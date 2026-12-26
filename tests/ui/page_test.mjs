// The page in a real browser against made-up servers (tests/fake_engine.py). No Docker, no game server.
//
//   node tests/ui/page_test.mjs            everything
//   node tests/ui/page_test.mjs looks      contrast and accessibility in all ten looks
//   node tests/ui/page_test.mjs flows      everything else. scripts/check_page.sh runs this
//   node tests/ui/page_test.mjs save,wall  only the groups with these names
//
// Four groups run at the same time in one browser, each with made-up servers of its own. PAGE_JOBS changes how many.
// Prints one line per check. Exit code 1 when one failed. `npm ci` in tests/ui installs what it needs, see docs/TESTING.md.
import fs from "node:fs";
import { createRequire } from "node:module";
import { SCREENS, deviceFor, isChromium, isTouch, launch, name as browserName } from "./browsers.mjs";
import { byFinger, byPage, byWheel, handTo, tabTo } from "./hands.mjs";
import { address, machine as madeUp } from "./machine.mjs";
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
async function open(host, screen = "desk", { look, device = "dark", hash = "", motion = false, sheets = true, before, with: given, ready = "body:not(.unread) #strip" } = {}) {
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
const tiles = (page, count) => page.waitForFunction((all) => document.querySelectorAll(".tile").length === all, count); // the others come one by one, in any order
const calm = (page) => page.waitForTimeout(660); // the page takes no presses for 0.6 s after the save bar or the question was used
const pick = (page, id) => page.evaluate((map) => {
  const button = document.querySelector(`[data-id="${map}"]`);
  button.scrollIntoView({ block: "center", behavior: "instant" });
  button.click();
}, id);
const isRead = (page) => page.waitForSelector("body:not(.unread) #strip"); // the settings of the open server are there
const middle = (page, selector) => page.evaluate((where) => { const box = document.querySelector(where).getBoundingClientRect(); return [box.x + box.width / 2, box.y + box.height / 2]; }, selector);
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
const state = (host, number) => fetch(`${host.base}api/s/${host.port + number}/state`).then((reply) => reply.json());
const accessibility = async (page, colours = true) => {
  await page.evaluate(axe);
  return page.evaluate(async (withColours) => (await window.axe.run({ include: [["html"]], exclude: [[".wall li:nth-child(n+9)"]] }, { resultTypes: ["violations"], rules: { "color-contrast": { enabled: withColours } } }))
    .violations.map((rule) => rule.id + ": " + rule.nodes.slice(0, 3).map((node) => node.target.join(" ")).join(", ")), colours);
};
const PADDY = "RDPort_PaddyField_2v2_CONQ", AIRPORT = "_3x3_Airport_3vs3_CONQ", HESSE = "_2x2_Hesse_2vs2_CONQ";

// ---------- all ten looks ----------

groups.looks = async ({ own, machine, ok, note, part: palette }) => {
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
      const go = (number) => click(page, `#srv-${own + number}`);
      await page.click("#gate-form button");
      await measure("sign-in", true);
      await page.fill("#pw", "secret");
      await page.keyboard.press("Enter");
      await isRead(page);
      await page.waitForTimeout(400);
      await tiles(page, 5);
      await measure("lobby", true);
      await host.tell({ server: 3, page: "off" }); // looked at below, once the page has noticed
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
      await until(page, "#ts-" + (own + 3), /Switched off/, 25000);
      await go(3);
      await page.waitForSelector("#shut:not([hidden])");
      await measure("switched off");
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
      await click(page, `#go-${own + 4}`);
      await measure("starting");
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

groups.sizes = async ({ own, machine, ok, part: count }) => {
  const host = await machine({ states: ["lobby", "match", "failed", "stopped", "ai"].slice(0, count) });
  for (const screen of Object.keys(SCREENS)) {
    const page = await open(host, screen), wide = [], small = [];
    if (count > 1) await tiles(page, count);
    for (let server = 0; server < count; server += 1) {
      if (count > 1) {
        await click(page, `#srv-${own + server}`);
        await isRead(page);
      }
      for (const tab of ["maps", "mods", "rules"]) {
        await click(page, "#tab-" + tab);
        wide.push(...await page.evaluate(tooWide));
        if (screen === "phone") small.push(...await page.evaluate(tooSmall));
      }
    }
    ok(`${count} servers, ${screen}: no sideways scrolling`, !wide.length, [...new Set(wide)].join("; "));
    if (screen === "phone") ok(`${count} servers, phone: every control is at least 44 x 44`, !small.length, [...new Set(small)].join("; "));
    if (count === 1) ok(`one server, ${screen}: no row of tiles, and nothing talks about all of them`, await page.locator("#servers").isHidden() && !(await text(page, "#wh-count")) && await page.locator("#all-five").isHidden());
    await close(page);
  }
  await host.end();
};

// ---------- answers that are not there yet ----------

groups.early = async ({ machine, ok }) => {
  const host = await machine(), page = await open(host, "phone", { ready: "body:not(:has(#gate:not([hidden])))" }), wrong = [];
  page.on("pageerror", (error) => wrong.push(error.message));
  await page.route("**/api/servers", (route) => route.abort());
  await page.reload();
  for (const isOpen of [true, false, true, false]) {
    await page.click("#look-open");
    await page.waitForSelector("#look", { state: isOpen ? "visible" : "hidden" });
  }
  await page.unroute("**/api/servers");
  await isRead(page);
  ok("Appearance opens and closes before any server has answered, and the page goes on", !wrong.length && new URL(page.url()).hash === `#${host.port}/maps`, wrong.join("; ") || page.url());
  await page.route("**/api/servers", async (route) => {
    const reply = await route.fetch(), answer = await reply.json();
    answer.servers[0].state = "no_answer";
    await route.fulfill({ response: reply, json: answer });
  });
  await click(page, "#go-big");
  for (let look = 0; look < 2; look += 1) await page.waitForResponse("**/api/servers");
  await page.waitForTimeout(100);
  ok("a WARHOST that answers slowly is not called silent, and an open question stays", await page.locator("#ask-no").isVisible() && /In lobby/.test(await text(page, "#srv-state")), await text(page, "#strip"));
  await close(page);
};

// ---------- what has to fit on the first screen ----------

groups.layout = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "stopped", "stopped"] });
  let page = await open(host, "laptop");
  await tiles(page, 5);
  ok("a tile and its button are two controls, not one inside the other", await page.evaluate(() => [...document.querySelectorAll(".tile")].every((tile) => { const [open, go] = [tile.querySelector(".t-open"), tile.querySelector(".go")]; return !open.contains(go) && !go.contains(open); })));
  await page.click(`#srv-${own + 3}`);
  await isRead(page);
  await page.click("#tab-rules");
  const boxes = (selector) => page.evaluate((all) => [...document.querySelectorAll(all)].filter((el) => el.checkVisibility()).map((el) => { const { top, bottom } = el.getBoundingClientRect(); return { top, bottom }; }), selector);
  const lowest = (all) => Math.max(...all.map(({ bottom }) => bottom)), highest = (all) => Math.min(...all.map(({ top }) => top));
  const rules = await boxes(".rule");
  ok("1366x768, five servers: all 12 rules of players against players are on the screen without scrolling", rules.length === 12 && await page.evaluate(() => scrollY) === 0 && lowest(rules) <= 768, `${rules.length} rules down to ${lowest(rules)} px`);

  await host.tell({ server: 0, mod: { id: "3705706772", latest: 15 } });
  await click(page, `#srv-${own}`);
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
  ok("phone: the first map comes within a little more than one screen", first <= 910, `${Math.round(first)} px down`);
  await page.fill("#q", "x".repeat(70));
  ok("phone: a long word that no map has does not make the page wider", await page.locator("#none").isVisible() && !(await page.evaluate(tooWide)).length, (await page.evaluate(tooWide)).join("; "));
  await click(page, "#none-clear");
  await page.setViewportSize({ width: 640, height: 900 });
  await host.tell({ server: 1, state: "crashed" });
  await until(page, `#ts-${own + 1}`, /Starts again soon/);
  ok("in a narrow window the state on a tile ends with three dots where it has no room", !(await page.evaluate(cutOff)).length, (await page.evaluate(cutOff)).join("; "));
  await host.tell({ server: 1, state: "stopped" });
  await page.setViewportSize({ width: 390, height: 844 });

  // Red means a problem. The PACT look is red by day whatever the server does, and never in the dark.
  const ground = () => page.evaluate(() => ["#strip", ".tile.current"].map((part) => getComputedStyle(document.querySelector(part)).backgroundColor)), seen = {};
  for (const theme of ["dark", "light"]) {
    await page.evaluate((now) => { document.documentElement.dataset.theme = now; }, theme);
    await click(page, `#srv-${own}`);
    const running = await ground();
    await click(page, `#srv-${own + 1}`);
    seen[theme] = { running, stopped: await ground() };
  }
  const redness = (colour) => { const [r, g, b] = colour.match(/\d+/g).map(Number); return r - Math.max(g, b); };
  ok("red never means stopped", seen.dark.stopped.every((colour) => redness(colour) < 20) && seen.light.running.join() === seen.light.stopped.join(), JSON.stringify(seen));
  await close(page);
  await host.end();
};

// ---------- start and stop ----------

groups.start = async ({ own, machine, ok, part: screen }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped", "stopped", "ai"], step: 2.5 }), page = await open(host, screen), named = (what) => `${screen}: ${what}`;
  const foot = (n) => text(page, `#ts-${own + n}`), go = (n) => text(page, `#go-${own + n}`);
  ok(named("a stopped server says so and offers Start"), /^Stopped/.test(await foot(1)) && await go(1) === "Start");
  // The page itself writes down what its tile says, because nobody out here looks often enough on a busy machine.
  await page.evaluate((id) => {
    const tile = document.getElementById(id), note = () => {
      const now = tile.innerText.replace(/\s+/g, " ").trim();
      if (now !== window.steps.at(-1)) window.steps.push(now);
    };
    window.steps = [];
    new MutationObserver(note).observe(tile, { childList: true, subtree: true, characterData: true });
  }, `ts-${own + 1}`);
  await page.click(`#go-${own + 1}`, { clickCount: 2, delay: 20 });
  ok(named("Start works without opening the server first, asks nothing, and a double tap does not stop it"), /^Starting/.test(await foot(1)) && await text(page, "#srv-name") === "Quick 2v2 | Jungle Law" && await page.locator("#ask").isHidden());
  await until(page, `#ts-${own + 1}`, /^In lobby/, 30000);
  const steps = await page.evaluate(() => window.steps);
  ok(named("the steps are said in words, and then it is in the lobby"), steps.some((step) => /Checking mods/.test(step)) && steps.some((step) => /Opening the lobby/.test(step)) && /In lobby.*0 of 4/.test(steps.at(-1)), steps.join(" > "));
  await calm(page);
  await wait(600);
  await page.click(`#go-${own + 1}`);
  ok(named("Stop with nobody in asks nothing"), await page.locator("#ask").isHidden() && /^Stopp/.test(await foot(1)));
  ok(named("and then it is stopped, and the sheet says what it is ready to start with"), await until(page, `#ts-${own + 1}`, /^Stopped/) && await text(page, "#plate-title") === "Ready to start with" && await page.locator("#restart").count() === 0);

  await click(page, `#srv-${own}`);
  await page.waitForTimeout(700);
  await page.click(`#go-${own}`);
  ok(named("Stop with people in asks, with the real number and three answers"), /^2 people are in the lobby on Friday 3v3/.test(await text(page, "#ask-title")) && (await page.locator("#ask button").allInnerTexts()).join("|") === "Stop when everyone has left|Stop now|Cancel");
  await page.keyboard.press("Escape");
  ok(named("Escape cancels, and the focus goes back to the button"), await page.locator("#ask").isHidden() && await page.evaluate(() => document.activeElement.id) === `go-${own}` && /In lobby/.test(await foot(0)));
  await calm(page);
  await page.click("#go-big");
  await page.click("#ask-later");
  ok(named("Stop when everyone has left: tile and strip both say it, and it can be called off"), await until(page, `#ts-${own}`, /Stops when empty, 2 still in/) && /Stops when everyone has left/.test(await text(page, "#srv-state-sub")) && await text(page, "#go-big") === "Keep running");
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
  ok(named("Stop now stops at once"), /^Stopp/.test(await foot(0)) && await until(page, `#ts-${own}`, /^Stopped/));

  await click(page, `#srv-${own + 4}`);
  await until(page, "#srv-name", /Beginners/);
  await calm(page);
  ok(named("with computer players the page does not claim to know who is in"), !/\d of \d/.test(await foot(4)) && /AI/.test(await foot(4)), await foot(4));
  await page.click(`#go-${own + 4}`);
  ok(named("and Stop says why it cannot wait until everyone has left"), /Somebody may be in/.test(await text(page, "#ask-title")) && /counts the AI like people/.test(await text(page, "#ask p")) && (await page.locator("#ask button").allInnerTexts()).join("|") === "Stop now|Cancel");
  await page.click("#ask-no");
  await close(page);
  await host.end();

  // Everything is off, which is the usual evening.
  const rest = await machine({ states: ["stopped", "stopped", "stopped", "stopped", "stopped"], step: 4 }), calmer = await open(rest, screen), tile = (n) => text(calmer, `#ts-${own + n}`);
  await until(calmer, `#ts-${own + 4}`, /^Stopped/);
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
    let took = await pressTwice(`go-${own + n}`, pause);
    for (let turn = 0; turn < 6 && took > 2300; turn += 1) { // too late to be impatient, so once more
      await rest.tell({ server: n, state: "stopped" });
      await until(calmer, `#go-${own + n}`, /^Start$/);
      await calm(calmer);
      took = await pressTwice(`go-${own + n}`, pause);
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
  await calmer.click(`#go-${own + 4}`);
  ok(named("a later press stops it, in the middle of its start"), await until(calmer, `#ts-${own + 4}`, /^Stop/, 3000), await tile(4));

  // A picked map that is not saved belongs to its server, whichever one is open.
  await click(calmer, `#srv-${own}`);
  await isRead(calmer);
  await pick(calmer, PADDY);
  await click(calmer, `#srv-${own + 4}`);
  ok(named("a tile with unsaved changes says so, and its button says Save and start"), await until(calmer, `#go-${own}`, /^Save and start$/) && /Not saved/.test(await text(calmer, `#srv-${own}`)));
  await calmer.evaluate(() => scrollTo(0, 0)); // on a phone the tiles are out of sight at the wall
  await calmer.click(`#go-${own}`);
  const where = () => calmer.evaluate(() => document.getElementById("dock-save").getBoundingClientRect().left);
  await until(calmer, `#ts-${own}`, /^Starting/);
  ok(named("and that starts the new map"), await until(calmer, `#ts-${own}`, /^Starting.*Opening/, 15000) && (await state(rest, 0)).running.map === PADDY && await calmer.locator("#dock").isHidden());
  await click(calmer, `#srv-${own}`);
  await pick(calmer, HESSE);
  await calmer.waitForTimeout(100);
  const [before, off] = [await where(), await calmer.locator("#dock-go").isDisabled()];
  ok(named("the buttons of the save bar keep their place when the lobby opens"), off && await until(calmer, `#ts-${own}`, /^In lobby/, 15000) && await where() === before && await calmer.locator("#dock-go").isEnabled());
  if (screen === "desk") {
    await click(calmer, "#dock-undo");
    await rest.tell({ server: 0, state: "stopped" });
    await until(calmer, `#go-${own}`, /^Start$/);
    // Scrolled until the upper part of the button is gone.
    await calmer.evaluate((port) => {
      scrollTo({ top: 0, behavior: "instant" });
      scrollTo({ top: document.getElementById("go-" + port).getBoundingClientRect().top + 10, behavior: "instant" });
    }, own);
    const box = await calmer.locator(`#go-${own}`).boundingBox(), down = await calmer.evaluate(() => scrollY);
    await calmer.waitForTimeout(700); // after Undo the page takes no presses for a moment
    await calmer.mouse.click(box.x + 20, box.y + box.height - 5, { delay: 60 });
    ok("a tile that is half out of sight: its button works, and the page does not jump under the mouse", box.y < 0 && await until(calmer, `#ts-${own}`, /^Starting/, 4000) && Math.abs(await calmer.evaluate(() => scrollY) - down) < 2, `${box.y}, ${down}`);
  }
  await close(calmer);
  await rest.end();
};

// ---------- every state has its own look and words ----------

groups.states = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["failed", "off", "older", "locked", "silent"], password: "secret", step: 60 });
  const page = await open(host, "desk", { ready: "#gate:not([hidden])" }), foot = (n) => text(page, `#ts-${own + n}`);
  await page.fill("#pw", "secret");
  await page.keyboard.press("Enter");
  await isRead(page);
  ok("another page whose server was never seen is not made up", !(await page.locator(`#srv-${own + 1}`).count()));
  ok("an older WARHOST: says so and links to its own page", await until(page, `#ts-${own + 2}`, /Older WARHOST.*Update it in Unraid/) && await page.locator(`.tile:has(#srv-${own + 2}) a`).getAttribute("href") === `http://${address}:${own + 2}/` && await page.locator(`#go-${own + 2}`).isHidden());
  await page.click(`#srv-${own + 2}`);
  ok("opened, it says what to do, and offers nothing that cannot work", /has an older WARHOST/.test(await text(page, "#shut")) && await page.locator("#table").isHidden() && await page.locator("#go-big").count() === 0);
  ok("a server with its own password: says so", await until(page, `#ts-${own + 3}`, /Locked.*Has its own password/, 20000), await foot(3));
  await page.click(`#srv-${own + 3}`);
  ok("opened, it links to its own page", /password of its own/.test(await text(page, "#shut")) && await page.locator("#shut a").getAttribute("href") === `http://${address}:${own + 3}/`);
  ok("one whose PID 1 is silent: No answer, and no button", await until(page, `#ts-${own + 4}`, /No answer/, 25000) && await page.locator(`#go-${own + 4}`).isHidden(), await foot(4));

  await click(page, `#srv-${own}`);
  await host.tell({ server: 0, state: "failed" });
  ok("ended by itself: says when and what to do", await until(page, "#slips", /ended by itself at \d+:\d\d[\s\S]*click .* and choose Logs/) && await text(page, "#go-big") === "Start", await text(page, "#slips"));
  await host.tell({ server: 0, state: "crashed" });
  ok("a crash that is repaired by itself: says so and offers to leave it off", await until(page, "#srv-state-sub", /Starts again at \d/) && await page.locator("#stop-trying").isVisible() && /do not have to do anything/.test(await text(page, "#slips")));
  await page.click("#stop-trying");
  ok("and then it stays off", await until(page, `#ts-${own}`, /^Stopped/));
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

  // A container that goes off while the page is open, and comes back.
  const pair = await machine({ states: ["stopped", "stopped"] }), other = await open(pair);
  await until(other, `#ts-${own + 1}`, /Stopped/);
  await pair.tell({ server: 1, page: "off" });
  ok("a container that goes off: Switched off, with the setup it had", await until(other, `#ts-${own + 1}`, /Switched off.*Start it in Unraid/, 30000) && /Jungle Law/.test(await text(other, `#srv-${own + 1}`)) && await text(other, "#wh-count") === "1 switched off", await text(other, `#srv-${own + 1}`) + " | " + await text(other, `#ts-${own + 1}`) + " | " + await text(other, "#wh-count"));
  await other.click(`#srv-${own + 1}`);
  ok("opened, it says which container to start", /click WARHOST.* and choose Start/i.test(await text(other, "#shut")) && !/container/i.test(await other.locator("body").innerText()), await text(other, "#shut"));
  await pair.tell({ server: 0, state: "failed" });
  ok("the count names every kind of trouble", await until(other, "#wh-count", /^1 problem, 1 switched off$/), await text(other, "#wh-count"));
  await pair.tell({ server: 0, state: "stopped" }, { server: 1, page: "on" });
  ok("and it comes back by itself", await until(other, "#srv-state", /Stopped/, 30000) && await other.locator("#table").isVisible());
  await pair.tell({ server: 1, page: "off" });
  await until(other, `#ts-${own + 1}`, /Switched off/, 30000);
  await other.click("#forget");
  ok("one that is gone for good can be taken off the page", await other.waitForSelector(`#srv-${own + 1}`, { state: "detached" }).then(() => true, () => false));
  await close(other);
  await pair.end();
};

// ---------- an engine that is slow, wrong, or not there ----------

groups.trouble = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.5 }), page = await open(host);
  await until(page, `#ts-${own + 1}`, /Stopped/);
  await host.tell({ server: 1, mood: "slow" });
  await page.click(`#go-${own + 1}`);
  await page.waitForTimeout(200);
  ok("a slow answer: the button has answered at once", /^Starting/.test(await text(page, `#ts-${own + 1}`)));
  ok("and the lobby opens after all", await until(page, `#ts-${own + 1}`, /^In lobby/, 20000));
  await host.tell({ server: 1, mood: "good" }, { server: 1, state: "stopped" });
  await until(page, "#go-big", /^Start$/);

  await host.tell({ server: 1, mood: "refuse" });
  await page.waitForTimeout(700);
  await page.click("#go-big");
  ok("a refusal: the sentence of the server, and nothing pretends to have worked", await until(page, "#slips", /did not work[\s\S]*The disk is full/) && !/^Starting/.test(await text(page, `#ts-${own + 1}`)));
  await host.tell({ server: 1, mood: "good" });
  await page.click("#slip-close");
  ok("the notice can be closed", await page.locator("#slip-close").count() === 0);

  await pick(page, PADDY);
  for (const mood of ["cut", "nonsense"]) {
    await until(page, "#go-big", /^Save and start$/);
    await host.tell({ server: 1, mood });
    await page.evaluate(() => document.getElementById("dock-save").click());
    ok(`an answer that is ${mood}: the page does not know, says so, and offers nothing yet`, await until(page, "#slips", /did not answer in time/) && await page.locator("#go-big").isDisabled());
    await host.tell({ server: 1, mood: "good" });
    // The save did arrive, only its answer was lost.
    ok("and when it can read the server again it says what really happened", await until(page, "#slips", /saved after all/) && await page.locator("#dock").isHidden() && (await state(host, 1)).saved.map === (mood === "cut" ? PADDY : HESSE));
    await calm(page);
    if (mood === "cut") await pick(page, HESSE);
  }

  await click(page, `#srv-${own}`);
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
  await host.tell({ server: 0, page: "off" });
  ok("the page server is gone: says so within seconds, shows no old number, and offers nothing", await until(page, "#slips", /lost contact/, 12000) && !/\d of \d/.test(await text(page, "#head")) && await page.locator("#go-big, .go:visible").count() === 0 && await page.locator("#dock-save").isDisabled());
  ok("and what cannot be pressed looks like it", await page.evaluate(() => [...document.querySelectorAll(".btn:disabled")].filter((el) => el.checkVisibility()).every((el) => getComputedStyle(el).backgroundColor === "rgba(0, 0, 0, 0)")));
  ok("unsaved changes are still there", /Airport/.test(await text(page, "#dock-title")));
  await host.tell({ server: 0, page: "on" });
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

groups.save = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.4 }), page = await open(host), buttons = async () => (await page.locator("#dock .acts button").allInnerTexts()).join("|");
  await click(page, `#srv-${own + 1}`);
  await isRead(page);
  await pick(page, HESSE);
  ok("a stopped server: Save, and Save and start", await buttons() === "Undo|Save|Save and start" && await text(page, "#go-big") === "Save and start" && /Not saved/.test(await text(page, `#srv-${own + 1}`)));
  await page.click("#dock-save");
  ok("saved: nothing is waiting, and the server has it", await page.waitForSelector("#dock", { state: "hidden" }).then(() => true) && await page.locator(".slip").count() === 0 && (await state(host, 1)).saved.map === HESSE && /Hesse/.test(await text(page, `#srv-${own + 1}`)));
  await calm(page);
  await pick(page, PADDY);
  ok("the name that still says another map is offered a new one", /Also rename it to "Quick 2v2 \| Paddy Field"/.test(await text(page, "#dock")), await text(page, "#dock"));
  await page.click("#dock-go");
  ok("Save and start starts it, with the pack switched on", await until(page, `#ts-${own + 1}`, /^In lobby/) && (await state(host, 1)).running.map === PADDY && (await state(host, 1)).running.mods.join() === "3811913066" && await text(page, "#srv-name") === "Quick 2v2 | Paddy Field");

  await click(page, `#srv-${own}`);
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
    await click(page, `#srv-${own + 1}`);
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
  await click(page, `#srv-${own + 1}`);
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

groups.rules = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["stopped"] }), page = await open(host, "desk", { hash: `#${own}/rules` });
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
  await close(page);
  await host.end();
};

// ---------- fingers ----------

groups.taps = async ({ own, machine, ok, part: screen }) => {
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
      await click(page, `#srv-${own + (question ? 0 : 1)}`);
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

groups.browser = async ({ own, machine, ok }) => {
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
  ok("the right one opens the page of the server it belongs to", /Friday/.test(await text(page, "#srv-name")) && await page.locator("#signout").isVisible() && page.url().endsWith(`#${own}/maps`), page.url());
  await click(page, `#srv-${own + 1}`);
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
  await click(page, `#srv-${own}`);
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
  await visitor.emulateMedia({ colorScheme: "dark" });
  await visitor.waitForFunction(() => document.documentElement.dataset.theme === "dark", null, { timeout: 5000 }).catch(() => {});
  ok("the first visit follows the device, and changes with it", first === "signal light" && await look() === "signal dark", `${first}, then ${await look()}`);
  await visitor.click("#look-open");
  await visitor.click(".pal:has([value=chart])");
  await visitor.click("#look-light label:has([value=light])");
  await visitor.reload();
  ok("a chosen look is there at once and after a reload, with its own icon", await look() === "chart light" && await visitor.getAttribute("#icon", "href") === "/icons/chart.svg");
  await close(visitor);
  await free.end();
};

// ---------- keyboard ----------

groups.keyboard = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["lobby", "stopped", "stopped"], step: 0.4 }), page = await open(host), at = () => page.evaluate(() => document.activeElement.id || document.activeElement.className);
  await tiles(page, 3);
  await page.focus("#look-open");
  const order = [];
  for (let i = 0; i < 8; i += 1) {
    await page.keyboard.press("Tab");
    order.push(await at());
  }
  ok("Tab goes tile, its button, next tile, and then to the strip", order.join() === [0, 1, 2].flatMap((n) => [`srv-${own + n}`, `go-${own + n}`]).concat("restart", "go-big").join(), order.join());
  await page.focus(`#srv-${own + 2}`);
  await page.keyboard.press("Enter");
  await page.focus(`#go-${own + 2}`);
  await page.keyboard.press("Space");
  ok("Enter opens a server, Space starts it", /Big Team/.test(await text(page, "#srv-name")) && /^(Starting|In lobby)/.test(await text(page, `#ts-${own + 2}`)));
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
  await close(page);
  await host.end();
};

// ---------- the wall and the sheets ----------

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
  await page.waitForTimeout(600);
  const holes = await page.evaluate(() => [...document.querySelectorAll(".sheet")].filter((sheet) => { const box = sheet.getBoundingClientRect(); return box.height && box.bottom > 0 && box.top < innerHeight && !sheet.querySelector(".map path"); }).length);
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
  // Whose half a zone lies in, counted here by its corners and in the drawing by what it covers.
  const halves = (id) => {
    const { zones, spawns } = index.maps[id], near = (side, x, y) => Math.min(...spawns.filter((at) => at.side === side).map((at) => Math.hypot(at.x - x, at.y - y)));
    return zones.map(({ d }) => {
      let [x, y] = [0, 0];
      const corners = d.slice(1).replace(/z$/, "").split(/(?=[lhvLHV])/).flatMap((part, n) => {
        const kind = n ? part[0] : "L", numbers = ((n ? part.slice(1) : part).match(/-?\d*\.?\d+/g) || []).map(Number), found = [];
        for (let i = 0; i < numbers.length; i += /[hv]/i.test(kind) ? 1 : 2) {
          const own = kind === kind.toUpperCase();
          if (/h/i.test(kind)) x = own ? numbers[i] : x + numbers[i];
          else if (/v/i.test(kind)) y = own ? numbers[i] : y + numbers[i];
          else [x, y] = own ? [numbers[i], numbers[i + 1]] : [x + numbers[i], y + numbers[i + 1]];
          found.push([x, y]);
        }
        return found;
      }), closer = corners.filter(([cx, cy]) => near("nato", cx, cy) < near("pact", cx, cy)).length / corners.length;
      return closer === 1 ? "nato" : closer === 0 ? "pact" : "either";
    });
  };
  const drawnAs = await page.evaluate(() => Object.fromEntries([["nato", ".z-line.z-n"], ["pact", ".z-line.z-p"], ["middle", ".z-line:not(.z-n):not(.z-p)"]].map(([side, line]) => [side, (document.querySelector("#large " + line)?.getAttribute("d").match(/M/g) || []).length])));
  const expected = halves("_2x2_Ramstein_Conquest"), sure = (side) => expected.filter((one) => one === side).length, unsure = sure("either");
  ok("zones have the colour of the side that starts closer, and those in the middle neither", drawnAs.nato + drawnAs.pact + drawnAs.middle === expected.length && drawnAs.nato >= sure("nato") && drawnAs.pact >= sure("pact") && drawnAs.middle <= unsure && drawnAs.middle > 0, JSON.stringify({ drawnAs, expected }));
  // Ramstein has as many zones on one side as on the other, so the numbers alone would not notice swapped colours.
  const strangers = await page.evaluate((spawns) => {
    const near = (side, [x, y]) => Math.min(...spawns.filter((at) => at.side === side).map((at) => Math.hypot(at.x - x, at.y - y))), wrong = [];
    for (const [cls, own, other] of [["z-n", "nato", "pact"], ["z-p", "pact", "nato"]]) {
      for (const layer of ["z-tint", "z-line"]) {
        for (const zone of (document.querySelector(`#large .${layer}.${cls}`)?.getAttribute("d") || "").split("Z").filter(Boolean)) {
          const corners = zone.slice(1).split("L").map((pair) => pair.split(" ").map(Number)), closer = corners.filter((at) => near(own, at) < near(other, at)).length;
          if (closer * 2 <= corners.length) wrong.push(`${layer} ${own} at ${corners[0]}`);
        }
      }
    }
    return wrong;
  }, index.maps["_2x2_Ramstein_Conquest"].spawns);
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
  const large = async (id) => {
    await pick(page, id);
    await page.evaluate(() => scrollTo(0, 0));
    await page.click("#enlarge");
    await page.waitForTimeout(200);
    const seen = await page.evaluate(() => ({ words: [...document.querySelectorAll("#large .large-foot")].map((el) => el.innerText).join(" ").replace(/\s+/g, " "), flips: document.querySelectorAll("#large .seg").length, edges: document.querySelectorAll("#large .limit").length,
      starts: document.querySelectorAll("#large .sn, #large .sp").length, zones: document.querySelectorAll("#large .zones").length }));
    await page.keyboard.press("Escape");
    return seen;
  };
  ok("a map with one rule offers no flip", (await large("RDPort_JungleLaw_2v2_CONQ")).flips === 0);
  const part = lists.find(({ id }) => index.maps[id]?.area && index.maps[id].zones.length), whole = part && await large(part.id);
  ok("a setup on a part of the ground shows its edge and says so", whole && whole.edges === 1 && /dashed line is the edge of this/.test(whole.words), JSON.stringify(whole));
  const sketch = lists.find(({ id }) => !index.maps[id]);
  if (sketch) {
    const drawn = await large(sketch.id);
    ok("a sketch says that it is not the real ground, and shows no zones and no sides", /does not show the real ground, and there is no zone data/.test(drawn.words) && !drawn.starts && !drawn.zones && /No zone data for this map yet/.test(await text(page, "#plate-zones")) && await page.locator("#plate-zsw").isHidden(), JSON.stringify(drawn));
  } else note("every map has its real ground, so there is no sketch to look at");
  await click(page, "#dock-undo");
  await calm(page);

  // Two rules on one sheet: two choices, and never both at once.
  const pair = await page.evaluate(() => { const two = document.querySelector("#wall .pair"); return two && [...two.querySelectorAll("[data-id]")].map((button) => button.dataset.id); });
  if (pair) {
    await pick(page, pair[1]);
    ok("the second choice of a shared sheet picks its own rule only", /Destruction/.test(await text(page, "#plate-meta")) && await page.evaluate((ids) => document.querySelectorAll(".sheet.picked").length === 1 && ids.map((id) => document.querySelector(`[data-id="${id}"]`).getAttribute("aria-pressed")).join() === "false,true", pair));
    await page.focus(`[data-id="${pair[0]}"]`);
    await page.keyboard.press("ArrowRight");
    ok("the arrow keys walk through both choices", await page.evaluate(() => document.activeElement.dataset.id) === pair[1]);
    await click(page, "#dock-undo");
  } else note("no two maps share a sheet");
  const conquest = lists.filter(({ rule }) => rule === 2).length;
  ok("the filter for a rule leaves only its own choice on a shared sheet", await count(() => document.querySelector("#f-rule [value=Conquest]").click()) === conquest, `${conquest} maps of the lists are Conquest`);
  await close(page);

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

groups.others = async ({ own, machine, ok, note }) => {
  const host = await machine({ states: ["lobby", "stopped"], step: 0.5 }), page = await open(host), foot = () => text(page, `#ts-${own + 1}`), go = () => text(page, `#go-${own + 1}`);
  await tiles(page, 2);

  // Looked at while it was off, and left again before it came on.
  await host.tell({ server: 1, page: "off" });
  await until(page, `#ts-${own + 1}`, /Switched off/, 40000);
  await click(page, `#srv-${own + 1}`);
  await page.waitForTimeout(2500);
  await click(page, `#srv-${own}`);
  await host.tell({ server: 1, page: "on" }, { server: 1, state: "match", players: 3 });
  await until(page, `#ts-${own + 1}`, /In a match/, 30000);
  await page.waitForTimeout(6000);
  ok("a server that was off comes back on its tile, without being opened, and stays", /In a match/.test(await foot()) && await go() === "Stop" && await text(page, "#wh-count") === "2 of 2 running", await foot());
  await click(page, `#srv-${own + 1}`);
  await isRead(page);
  await host.tell({ server: 1, mood: "cut" });
  await page.waitForTimeout(2300);
  await host.tell({ server: 1, mood: "good" });
  await click(page, `#srv-${own}`);
  await page.waitForTimeout(9000);
  ok("one answer that was lost right before another server was opened does no harm", /In a match/.test(await foot()), await foot());

  // Unsaved changes of a server that is not open, after a reload.
  await host.tell({ server: 1, state: "stopped" });
  await click(page, `#srv-${own + 1}`);
  await until(page, "#srv-state", /Stopped/);
  await pick(page, PADDY);
  await click(page, `#srv-${own}`);
  await page.route(`**/api/s/${own + 1}/state`, async (route) => { await wait(1500); await route.continue(); });
  await page.reload();
  await until(page, `#ts-${own + 1}`, /Stopped/);
  ok("after a reload Start waits until the unsaved changes of that server are known", await page.locator(`#go-${own + 1}`).isDisabled());
  ok("and then its tile has them again", await until(page, `#go-${own + 1}`, /^Save and start$/) && /Not saved/.test(await text(page, `#srv-${own + 1}`)) && /Paddy Field/.test(await text(page, `#srv-${own + 1}`)), await text(page, `.tile:has(#srv-${own + 1})`));
  await page.unroute(`**/api/s/${own + 1}/state`);
  await click(page, `#go-${own + 1}`);
  ok("so that its button starts the new setup, not the old one", await until(page, `#ts-${own + 1}`, /^In lobby/) && (await state(host, 1)).running.map === PADDY);

  // The open server has unsaved changes, so it stays open.
  await click(page, `#srv-${own}`);
  await isRead(page);
  await click(page, "#tab-rules");
  await page.fill("#r-serverName", "Mine");
  await calm(page);
  const began = Date.now();
  await click(page, `#go-${own + 1}`);
  await until(page, `#ts-${own + 1}`, /^Stopped/);
  const took = (Date.now() - began) / 1000;
  ok("a server stopped on its tile is shown as stopped soon after it is", took < 5, `${took.toFixed(1)} s`);
  note(`stopped on the tile after ${took.toFixed(1)} s`);
  await page.route(`**/api/s/${own + 1}/*`, (route) => route.abort()); // the command, and the look after it
  await calm(page);
  await click(page, `#go-${own + 1}`);
  const checking = await until(page, `#go-${own + 1}`, /^Checking$/, 4000);
  await page.waitForTimeout(500);
  await page.unroute(`**/api/s/${own + 1}/*`);
  ok("an answer that got lost on another tile, and the look after it too: its button comes back by itself", checking && await until(page, `#go-${own + 1}`, /^Start$/, 6000) && !/did not answer/.test(await text(page, "#slips")), await go() + " | " + await text(page, "#slips"));
  await page.route("**/start", (route) => route.fulfill({ status: 422, json: { ok: false, error: "Port 10401 is used by another program.", error_code: "port" } }));
  await calm(page);
  await click(page, `#go-${own + 1}`);
  ok("a start that is refused on another tile: says so, with the name of that server", await until(page, "#slips", /Quick 2v2[\s\S]*did not work[\s\S]*Port 10401 is used/, 5000) && /Mine/.test(await page.inputValue("#r-serverName")), await text(page, "#slips"));
  await page.waitForTimeout(3000);
  if (await page.locator(`#slip-open-${own + 1}`).count()) await page.click(`#slip-open-${own + 1}`);
  ok("and opens it", /Quick 2v2/.test(await text(page, "#srv-name")) && /Port 10401/.test(await text(page, "#slips")));
  await close(page);
  await host.end();
};

// ---------- answers that get lost, come late, or come from somebody else ----------

groups.answers = async ({ own, machine, ok }) => {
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
  ok("a rule and a pin, and the first answer is lost: only the pin is left to save", await until(page, "#slips", /were saved after all/) && !/Somebody else/.test(await text(page, "#dock")) && /Ramstein Air Base: stays on version 14$/.test(await left()) && (await fetchState(page, own)).saved.upkeep === 7, await text(page, "#slips") + " | " + await text(page, "#dock"));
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
  ok("two new mods, and the answer to the save is lost: it was saved", await until(page, "#slips", /were saved after all/) && await page.locator("#dock").isHidden() && (await fetchState(page, own)).saved.mods.slice(-2).join() === "3388575848,3595948209", await text(page, "#slips") + " | " + await text(page, "#dock"));
  await page.unroute("**/save");
  await calm(page);
  await page.route("**/stop", (route) => route.abort());
  await click(page, "#go-big");
  await click(page, "#ask-now");
  await until(page, "#slips", /did not answer in time/);
  ok("later a Stop gets lost: nothing is said about the save before it", await until(page, "#go-big", /^Stop$/) && !/saved/.test(await text(page, "#slips")) && (await fetchState(page, own)).state === "lobby", await text(page, "#slips"));
  await page.unroute("**/stop");
  await calm(page);

  await page.route("**/api/sign-out", (route) => route.abort());
  await click(page, "#signout");
  ok("Sign out without an answer: still signed in, and the page says so", await until(page, "#slips", /still signed in/, 4000) && await page.locator("#gate").isHidden());
  await page.unroute("**/api/sign-out");

  // Back in a tab that had lost contact.
  const hide = (hidden) => page.evaluate((now) => { Object.defineProperty(document, "hidden", { configurable: true, value: now }); document.dispatchEvent(new Event("visibilitychange")); }, hidden);
  await host.tell({ server: 0, page: "off" });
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
  await host.tell({ server: 0, page: "on" });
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

  // Only the open server's PID 1 is silent. The page server and the others are well.
  page = await enter();
  await tiles(page, 2);
  await until(page, `#ts-${own + 1}`, /In a match/);
  await host.tell({ server: 0, mood: "silent" });
  const strip = [];
  for (const start = Date.now(); Date.now() - start < 14000; await page.waitForTimeout(150)) {
    const now = await text(page, "#srv-state") + ", other: " + (await text(page, `#ts-${own + 1}`)).slice(0, 10);
    if (now !== strip.at(-1)) strip.push(now);
  }
  ok("one silent server: the page goes straight to No answer, and never says that it lost contact", !strip.some((words) => /No contact/.test(words)) && /^No answer, other: In a match/.test(strip.at(-1)) && strip.length === 2, strip.join(" > "));
  await host.tell({ server: 0, mood: "good" });
  await close(page);
  await host.end();

  // A proxy that answers for a page server that is gone, with a page of its own.
  const plain = await machine({ states: ["lobby", "match"] }), visitor = await open(plain);
  await tiles(visitor, 2);
  await until(visitor, `#ts-${own + 1}`, /In a match/);
  await visitor.route("**/api/**", (route) => route.fulfill({ status: 502, contentType: "text/html", body: "<html>Bad gateway</html>" }));
  ok("a proxy that answers for a dead page server: lost contact, and no button that cannot work", await until(visitor, "#slips", /lost contact/) && await visitor.locator(".go:visible, #go-big").count() === 0 && await text(visitor, "#wh-count") === "No contact", await text(visitor, "#slips") + " | " + await text(visitor, "#tiles"));
  await close(visitor);
  await plain.end();
};

// ---------- what stands where, while things change ----------

groups.steady = async ({ own, machine, ok }) => {
  let host = await machine({ states: ["stopped", "stopped", "stopped", "stopped", "stopped"], step: 1 }), page = await open(host, "phone");
  await tiles(page, 5);
  const wrong = [];
  for (const number of [4, 2, 0]) {
    await page.evaluate(() => scrollTo(0, 0));
    await tap(page, "phone", await middle(page, `#srv-${own + number}`));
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
  await click(page, `#srv-${own}`);
  await isRead(page);
  await page.evaluate(() => scrollTo(0, 2500));
  await page.waitForTimeout(300);
  const place = () => page.evaluate(() => [...document.querySelectorAll("#wall li:not([hidden])")].map((item) => [item.querySelector("[data-id]").dataset.id, item.getBoundingClientRect().top]).find(([, top]) => top > 150));
  const [id, top] = await place(), where = () => page.evaluate((map) => document.querySelector(`[data-id="${map}"]`).closest("li").getBoundingClientRect().top, id);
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
  await tap(page, "phone", await middle(page, `#srv-${own}`));
  await page.waitForTimeout(700);
  await host.tell({ server: 0, state: "crashed" });
  await page.waitForSelector(".slip");
  await page.waitForTimeout(300);
  const seen = await page.evaluate(() => { const slip = document.querySelector(".slip").getBoundingClientRect(), strip = document.getElementById("strip").getBoundingClientRect(); return [slip.top, slip.bottom, strip.bottom].map(Math.round); });
  ok("phone: the notice about a server that ended comes into view, below the strip", seen[0] >= seen[2] - 1 && seen[1] <= 844, `notice ${seen[0]} to ${seen[1]}, strip ends at ${seen[2]}`);

  // Lettering and room on a phone.
  await host.tell({ server: 0, save: { serverName: "Gypsy Playing Grog" } }, { server: 0, state: "lobby", players: 2 }, { server: 1, state: "failed" }, { server: 2, state: "eugen" }, { server: 3, page: "off" });
  await until(page, `#ts-${own + 3}`, /Switched off/, 40000);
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
  }, own);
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
  page = await open(host, "laptop", { hash: `#${own}/rules`, look: { palette: "olive", light: "dark" } });
  await tiles(page, 5);
  await page.click("#rules .seg label:has([name=r-timeLimit][value='3600'])");
  await page.waitForTimeout(200);
  const [rules, bar] = await page.evaluate(() => [Math.max(...[...document.querySelectorAll(".rule")].filter((el) => el.checkVisibility()).map((el) => el.getBoundingClientRect().bottom)), document.getElementById("dock").getBoundingClientRect().top]);
  ok("1366x768: the save bar covers no match rule", rules <= bar, `rules end at ${rules}, the bar begins at ${bar}`);

  await host.tell({ server: 0, page: "off" });
  await until(page, "#slips", /lost contact/);
  const lost = await page.evaluate(() => ({ slips: document.getElementById("slips").innerText.replace(/\s+/g, " "), go: document.getElementById("dock-go").innerText, ink: ["dock-save", "dock-go", "dock-undo"].map((one) => getComputedStyle(document.getElementById(one)).color) }));
  ok("no contact with unsaved changes: nothing can be saved, a stopped server still gets Save and start, and what cannot be pressed is dimmed", /nothing can be saved until/.test(lost.slips) && lost.go === "Save and start" && lost.ink[0] === lost.ink[1] && lost.ink[0] !== lost.ink[2], JSON.stringify(lost));
  await close(page);
  await host.end();
};

// ---------- what the page says ----------

groups.words = async ({ own, machine, ok }) => {
  const host = await machine({ states: ["match", "crashed", "failed"], players: 4 }), page = await open(host);
  await tiles(page, 3);
  await host.tell({ server: 0, state: "match", players: 4, more: { stops_when_empty: true, players_known: false } });
  await until(page, `#ts-${own}`, /Stops when empty/);
  await page.setViewportSize({ width: 390, height: 844 });
  ok("nobody has counted yet: the page says that, and no number", /Not counted/i.test(await text(page, `#ts-${own}`)) && /Not counted/i.test(await text(page, "#drain-n")) && !/null|\b0 people/.test(await text(page, "#head")), await text(page, `#ts-${own}`) + " | " + await text(page, "#drain-n"));
  await page.setViewportSize({ width: 1440, height: 900 });

  await click(page, `#srv-${own + 1}`);
  await isRead(page);
  const again = new Date((await state(host, 1)).starts_again_at * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" });
  const crash = await text(page, "#slips");
  ok("a server that ended says when it starts again", crash.includes(again) && (await text(page, "#srv-state-sub")).includes(again) && !/in 20 seconds/.test(crash), crash + " | " + await text(page, "#srv-state-sub"));
  ok("and says once that it ended, without the words of the system", (crash.match(/ended by itself/g) || []).length === 1 && !/signal/i.test(crash), crash);
  await click(page, `#srv-${own + 2}`);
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

groups.mods = async ({ own, machine, ok }) => {
  const UNKNOWN = "3999999999", host = await machine({ states: ["lobby", "failed"], step: 0.4 }), page = await open(host), mod = (id) => text(page, `.mod:has(#mod-${id})`);
  // Its author may update the pack any day, so here it is made for an older WARNO whatever the lists say.
  const lists = JSON.parse(fs.readFileSync(new URL("../../webui/scenarios.json", import.meta.url), "utf8"));
  lists.groups.find((group) => group.modList.startsWith("3811913066")).builtFor = "201602";
  await page.route("**/scenarios.json", (route) => route.fulfill({ json: lists }));
  await page.reload();
  await page.waitForSelector("#wall[data-complete]", { state: "attached" });
  await tiles(page, 2);
  await pick(page, "RDPort_MudFight_1v1_CONQ");
  ok("a pack for an older WARNO says so when its map is picked, also on a server that never had it", await until(page, "#plate-memos", /Red Dragon is made for an older WARNO.*v201602/, 1500), await text(page, "#plate-memos"));
  await click(page, "#dock-undo");
  await calm(page);
  await page.route("**/check_mods", (route) => route.abort());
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
  await click(page, `#srv-${own + 1}`);
  await host.tell({ server: 1, save: { map: HESSE, mods: [] } }, { server: 1, write: `ModList = ${UNKNOWN}` }, { server: 1, state: "failed", more: { problem: why, problem_code: "mod", problem_mod: UNKNOWN } });
  await until(page, "#slips", /could not start/);
  const slip = await page.evaluate(() => ({ words: document.getElementById("slips").innerText.replace(/\s+/g, " "), hidden: document.querySelector(".slip details")?.textContent || "" }));
  ok("a mod that cannot be read: one plain sentence with its name, and the technical one behind Details", /could not start/.test(slip.words) && slip.words.includes(UNKNOWN) && !/DepotDownloader/.test(slip.words) && /DepotDownloader exited/.test(slip.hidden), JSON.stringify(slip));
  ok("the server's sheet does not call that ready", await text(page, "#plate-title") !== "Ready to start with", await text(page, "#plate-title"));
  ok("the Mods tab marks the mod", /kept this server from starting/.test(await mod(UNKNOWN)), await mod(UNKNOWN));
  if (await page.locator("#slip-fix").count()) await page.click("#slip-fix");
  ok("and one button switches it off and starts the server", await until(page, "#srv-state", /In lobby/, 6000) && (await state(host, 1)).running.mods.length === 0);

  // A lost map: the mod nobody can read may be the one that has the map.
  await host.tell({ server: 1, write: "Map = SM_Somewhere" }, { server: 1, write: `ModList = ${UNKNOWN}` }, { server: 1, state: "failed", more: { problem: why, problem_code: "mod", problem_mod: UNKNOWN } });
  await until(page, "#slips", /could not start/);
  ok("with a map nobody knows it does not start blindly, because the map may be in that mod", /another map/.test(await text(page, "#slips")) && !/and start/.test(await text(page, "#slips")), await text(page, "#slips"));
  await close(page);
  await host.end();
};

// ---------- the next map waits for the last player ----------

groups.later = async ({ own, machine, ok, part: screen }) => {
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
  await click(page, `#srv-${own + 1}`);
  await until(page, "#srv-name", /Beginners/);
  await click(page, "#restart");
  ok(named("with computer players nobody knows when, so it is not offered"), (await page.locator("#ask button").allInnerTexts()).join("|") === "Restart now|Cancel");
  await close(page);
  await host.end();
};

// ---------- where browsers differ ----------

groups.engines = async ({ own, machine, ok }) => {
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
  await page.unroute("**/api/sign-in");
  await page.reload();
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
  await click(page, `#srv-${own + 1}`);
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
const PARTS = { looks: ["signal", "chart", "olive", "field", "graphite"], sizes: [1, 2, 3, 5], start: ["desk", "phone"], taps: ["phone", "upright", "laptop"], later: ["desk", "phone"], controls: controlParts, walker: SEEDS };
// The two long groups are the same page in every browser, so on every push only Chromium has them. The weekly run asks for them by name.
const GROUPS = { all: Object.keys(groups), flows: Object.keys(groups).filter((name) => name !== "looks" && (isChromium || !["controls", "walker"].includes(name))) };
const names = [...new Set(asked.split(",").flatMap((name) => GROUPS[name] || [name]))];
for (const name of names) if (!groups[name]) throw new Error(`there is no group ${name}, only ${Object.keys(groups).join(", ")}`);
const jobs = names.flatMap((name) => (PARTS[name] || [""]).map((part) => ({ name, part })));

// A lane does one job after the other on ports of its own. A page looks for neighbours on ten ports, so no lane sees another.
async function lane(number) {
  const own = 21400 + 10 * number;
  for (let job = jobs.shift(); job; job = jobs.shift()) {
    const { name, part } = job, lines = [], started = [], began = Date.now(), note = (text) => lines.push("      " + text);
    const ok = (what, good, more = "") => {
      checked += 1;
      if (!good) failed += 1;
      lines.push(`${good ? "pass" : "FAIL"}  ${what}${more && !good ? "\n      " + more : ""}`);
    };
    const machine = async (options) => {
      started.push(await madeUp({ port: own, ...options }));
      return started.at(-1);
    };
    await groups[name]({ own, machine, ok, note, part }).catch((error) => ok(`${name} stopped on an error`, false, error.stack.split("\n").slice(0, 12).join("\n      ")));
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
