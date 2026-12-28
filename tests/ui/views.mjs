// The views of the page that tests/ui/pictures.mjs looks at: together they show every part of it.
//
// A picture has to be the same on every machine and on every day. So the browser draws without the graphics card and without the
// machine's own font settings, the clock stands at NOW, and every time a server speaks of is counted from there.
import { machine } from "./machine.mjs";

const NOW = Date.parse("2026-12-18T20:39:00-05:00"), PASSWORD = "secret";
const DESK = [1440, 900], PHONE = [390, 844];

// Baseline drawing code and no hinting: what is left of the difference between two machines is a rounding error here and there.
export const FLAGS = ["--disable-gpu", "--disable-skia-runtime-opts", "--disable-lcd-text", "--font-render-hinting=none", "--force-color-profile=srgb"];

// ---------- the made-up machines ----------
// Each has ports of its own, because the page shows them.

const MACHINES = {
  evening: { port: 21600, states: ["lobby", "match", "starting", "stopping", "ai"] },
  quiet: { port: 21610, states: ["stopped", "stopped", "stopped", "stopped", "stopped"] },
  trouble: { port: 21620, states: ["crashed", "eugen", "held", "taken", "stopped"] },
  alone: { port: 21630, states: ["lobby"] },
  new: { port: 21640, states: ["example"] },
  old: { port: 21650, states: ["lobby"], layout: "one" }, // the Settings Folder of a container from before 1.30
};
export async function start(name) {
  const host = await machine({ ...MACHINES[name], password: PASSWORD, step: 3600 }); // a server that starts stays at its first step
  if (name === "evening") {
    await host.tell({ server: 0, more: { stops_when_empty: true } }, { server: 1, state: "match", players: 3 },
      { server: 1, do: { command: "about", nickname: "Thursday crew" } }, { server: 2, do: { command: "about", nickname: "The large one for when everybody is here" } });
  }
  if (name === "alone") await host.tell({ server: 0, mod: { id: "3705706772", latest: 15 } });
  return host;
}

// ---------- what a visitor does ----------

const until = (page, selector, pattern) => page.waitForFunction(([where, source]) => new RegExp(source).test(document.querySelector(where)?.innerText.replace(/\s+/g, " ")), [selector, pattern.source])
  .catch(() => { throw new Error(`${selector} never said ${pattern}`); });
const click = (page, selector) => page.locator(selector).first().evaluate((el) => el.click());
const letGo = (page) => page.evaluate(() => document.activeElement.blur());
const toTop = (page) => page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
async function server(page, host, number, name) {
  await click(page, `#srv-${host.id(number)}`);
  await until(page, "#srv-name", name);
  await page.waitForSelector("body:not(.unread)");
  await toTop(page);
}
async function signIn(page, host) {
  await page.fill("#pw", PASSWORD);
  await page.keyboard.press("Enter");
  await page.waitForSelector("body:not(.unread) #strip");
  await page.waitForSelector("#wall[data-complete]", { state: "attached" });
  for (const [number, state] of host.states.entries()) {
    if (state === "taken") continue; // on a phone it has no row of its own
    await until(page, `#ts-${host.id(number)}`, { lobby: /In lobby|Stops when empty/, match: /3 of/, starting: /Starting/, stopping: /Stopping/, ai: /with AI/, stopped: /Stopped/, example: /Example/, crashed: /Problem/, eugen: /Problem/, held: /Problem/ }[state]);
  }
}

// ---------- the views ----------
//
//   on      the machine                              shots   a screen, a look, light or dark
//   go      what a visitor does to get there         tall    a longer window, so that the whole tab is in the picture
//   wall    the maps on the wall are drawn. In the other views they are blank, so that a new map drawing changes few pictures
//   again   what has to be done anew when the window has another size
//
// Every one of the ten looks is in here at least once, the first one with most of the page.

export const VIEWS = {
  "sign-in": { on: "evening", gate: true, shots: [["desk", "signal", "dark"], ["phone", "chart", "light"]], go() {} },
  lobby: { on: "alone", wall: true, shots: [["desk", "signal", "light"], ["phone", "signal", "dark"]],
    go: (page) => until(page, "#slips", /is out/) },
  evening: { on: "evening", shots: [["desk", "signal", "dark"], ["phone", "signal", "light"]],
    go: (page, host) => server(page, host, 1, /Thursday crew/) },
  stopped: { on: "quiet", shots: [["desk", "olive", "light"], ["phone", "field", "dark"]], go() {} },
  trouble: { on: "trouble", shots: [["desk", "field", "light"], ["phone", "olive", "dark"]],
    async go(page, host) {
      await click(page, `#srv-${host.id(0)}`); // a first visit opens the one that runs
      await until(page, "#slips", /ended by itself/);
      await toTop(page);
    } },
  "another container has it": { on: "trouble", shots: [["desk", "graphite", "dark"], ["phone", "signal", "light"]],
    async go(page, host) {
      await click(page, `#srv-${host.id(2)}`);
      await page.waitForSelector("#shut:not([hidden])");
      await toTop(page);
    } },
  "new install": { on: "new", shots: [["desk", "signal", "dark"], ["phone", "chart", "light"]],
    go: (page) => until(page, "#slips", /example server/) },
  "empty slot": { on: "new", shots: [["desk", "chart", "light"], ["phone", "field", "dark"]],
    async go(page, host) {
      await click(page, `#srv-${host.id(1)}, #srv-free`);
      await until(page, "#shut", /This slot is free/);
      await toTop(page);
    } },
  "folder of one server": { on: "old", shots: [["desk", "olive", "light"], ["phone", "graphite", "dark"]],
    async go(page) {
      await until(page, "#slips", /room for five/);
      await click(page, "#slips summary");
      await letGo(page);
    } },
  question: { on: "evening", shots: [["desk", "chart", "dark"], ["phone", "graphite", "light"]],
    async go(page, host) {
      await server(page, host, 1, /Thursday crew/);
      await click(page, "#go-big");
      await page.waitForSelector("#ask-now");
      await toTop(page);
    } },
  unsaved: { on: "quiet", shots: [["desk", "chart", "light"], ["phone", "signal", "light"]],
    async go(page) {
      await click(page, '[data-id="RDPort_PaddyField_2v2_CONQ"]');
      await page.waitForSelector("#dock:not([hidden])");
      await toTop(page);
    } },
  "changed twice": { on: "trouble", shots: [["desk", "signal", "light"]],
    async go(page, host) {
      await host.tell({ server: 4, save: { serverName: "Beginners | Hesse 2v2", scoreLimit: 1000 } });
      await server(page, host, 4, /Beginners/);
      await click(page, "#tab-rules");
      await page.waitForSelector("[name=r-scoreLimit][value='1000']:checked");
      await click(page, "[name=r-upkeep][value='7']");
      await host.tell({ server: 4, save: { serverName: "Theirs", scoreLimit: 4000 } });
      await page.waitForSelector("#dock-theirs");
      await toTop(page);
    } },
  search: { on: "alone", wall: true, shots: [["desk", "chart", "dark"]],
    async go(page) {
      await page.fill("#q", "air");
      await page.waitForSelector("#clear:not([hidden])");
      await letGo(page);
    } },
  "among the maps": { on: "evening", wall: true, shots: [["phone", "field", "light"]], // the strip has a way back to the servers, and a row of its own while the server waits
    async go(page, host) {
      await server(page, host, 0, /Friday/);
      await page.evaluate(() => scrollTo({ top: 1000, behavior: "instant" }));
      await page.waitForSelector("#head.stuck");
    } },
  mods: { on: "alone", tall: { desk: 1230, phone: 1960 }, shots: [["desk", "graphite", "light"], ["phone", "signal", "dark"]],
    async go(page) {
      await click(page, "#tab-mods");
      await until(page, "#view-mods", /^(?!.*Not checked yet).*Last looked/);
    } },
  rules: { on: "evening", tall: { desk: 1240, phone: 2440 }, shots: [["desk", "olive", "dark"], ["phone", "graphite", "dark"]],
    async go(page, host) {
      await server(page, host, 4, /Beginners/);
      await click(page, "#tab-rules");
      await click(page, "#add-deck");
      await letGo(page);
      await toTop(page);
    } },
  "large map": { on: "alone", shots: [["desk", "signal", "light"], ["phone", "chart", "dark"]],
    go: (page) => VIEWS["large map"].again(page),
    async again(page) {
      await page.evaluate(() => document.getElementById("large").close());
      await click(page, "#enlarge");
      await page.waitForSelector("#large[open]");
    } },
  appearance: { on: "quiet", shots: [["desk", "field", "dark"], ["phone", "olive", "light"]],
    async go(page) {
      await click(page, "#look-open");
      await page.waitForSelector("#look:not([hidden])");
    } },
};

// ---------- the camera ----------

export async function open(browser, host, name, [screen, palette, light] = ["desk", "signal", "dark"]) {
  const view = VIEWS[name], [width, height] = screen === "phone" ? PHONE : DESK, touch = screen === "phone";
  const context = await browser.newContext({ viewport: { width, height: view.tall ? view.tall[screen] || height : height }, hasTouch: touch, isMobile: touch, reducedMotion: "reduce", colorScheme: light, timezoneId: "America/New_York", locale: "en-US" });
  const page = await context.newPage(), under = new Set();
  page.setDefaultTimeout(30000);
  page.under = under;
  page.on("request", (request) => { if (/\/maps\//.test(request.url())) under.add(request); }); // the ground of the maps, which comes a moment later
  for (const end of ["requestfinished", "requestfailed"]) page.on(end, (request) => under.delete(request));
  await page.addInitScript(([now, look]) => {
    localStorage.setItem("warhost-look", JSON.stringify(look));
    const ahead = now - Date.now();
    window.Date = class extends Date {
      constructor(...parts) { super(...(parts.length ? parts : [Date.now()])); }
      static now() { return super.now() + ahead; }
    };
  }, [NOW, { palette, light }]);
  // The servers live in the present. What they say is moved to NOW, so that "23 min in" and "at 8:39:20 PM" stay the same.
  await page.route("**/api/**", async (route) => {
    const seconds = NOW / 1000, times = { since: seconds - 23 * 60 - 5, starts_again_at: seconds + 20, last_mod_check: seconds - 600, checked: seconds - 600 };
    try {
      const reply = await route.fetch(), body = (await reply.text()).replace(/"(since|starts_again_at|last_mod_check|checked)": ?\d+/g, (_, field) => `"${field}": ${times[field]}`);
      await route.fulfill({ response: reply, headers: { ...reply.headers(), date: new Date(NOW).toUTCString() }, body });
    } catch (e) { await route.abort().catch(() => {}); /* the page was closed in the meantime */ }
  });
  await page.goto(host.base);
  await page.waitForSelector("#gate:not([hidden]) #gate-line:not(:empty)");
  if (!view.gate) await signIn(page, { ...host, ...MACHINES[view.on] });
  await view.go(page, host);
  await page.evaluate(() => document.fonts.ready);
  if (!view.wall) await page.evaluate(() => document.styleSheets[0].insertRule("#wall .m-map .map { visibility: hidden; }", 0));
  return page;
}

// The page draws maps a few at a time, and only near the screen. On a busy machine one can still be empty when nothing else moves any more.
const emptyMaps = (page) => page.evaluate(() => [...document.querySelectorAll("#wall .map:not(:has(path))")].filter((map) => {
  const { top, bottom, height } = map.getBoundingClientRect();
  return height && bottom > 0 && top < innerHeight;
}).length);

// A picture of the page once it stands still: every map on the screen is drawn, and two pictures in a row are the same.
export async function photograph(page) {
  for (let last = null, tries = 0; tries < 100; tries += 1) {
    const waiting = page.under.size + await emptyMaps(page), now = await page.screenshot({ caret: "hide", animations: "disabled" });
    if (!waiting && !page.under.size && last && now.equals(last)) return now;
    last = now;
    await page.waitForTimeout(150);
  }
  throw new Error("the page never stood still");
}
