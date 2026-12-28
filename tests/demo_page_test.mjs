// The demo in a real browser, built fresh and served from a sub folder as GitHub Pages does.
//
//   node tests/demo_page_test.mjs [folder for pictures]
//
// Prints one line per check. Exit code 1 when one failed. It uses the browser of tests/ui, see docs/TESTING.md.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repo = fileURLToPath(new URL("..", import.meta.url)), need = createRequire(new URL("ui/package.json", import.meta.url));
const { chromium } = need("playwright"), axe = fs.readFileSync(need.resolve("axe-core/axe.min.js"), "utf8");
const pictures = process.argv[2], PREFIX = "/WARHOST/";
const KINDS = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
let failed = 0;

function ok(name, good, more = "") {
  if (!good) failed += 1;
  console.log(`${good ? "pass" : "FAIL"}  ${name}${good || !more ? "" : "\n      " + more}`);
}

// ---------- the folder on a server ----------

const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "warhost-demo-")), site = path.join(temporary, "site");
const built = spawnSync("python3", [path.join(repo, "scripts/build_demo.py"), site], { encoding: "utf8" });
if (built.status) throw new Error(built.stderr);
const missing = [];
const server = http.createServer((request, response) => {
  const address = new URL(request.url, "http://localhost").pathname, inside = address.startsWith(PREFIX) ? address.slice(PREFIX.length) : null;
  const file = inside === null ? null : path.join(site, inside, address.endsWith("/") ? "index.html" : "");
  if (!file || !fs.existsSync(file) || request.method !== "GET") {
    missing.push(`${request.method} ${request.url}`);
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, { "Content-Type": KINDS[path.extname(file)] || "text/plain" }).end(fs.readFileSync(file));
});
await new Promise((ready) => { server.listen(0, "127.0.0.1", ready); });
const base = `http://127.0.0.1:${server.address().port}${PREFIX}`;

// ---------- the browser ----------

const browser = await chromium.launch(), errors = [], strangers = [];

async function open(address, phone) {
  const context = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 }, hasTouch: phone, isMobile: phone, colorScheme: "dark" });
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  page.on("request", (request) => { if (!request.url().startsWith(base)) strangers.push(request.url()); });
  await page.goto(base + address);
  return page;
}
const ready = (page) => page.waitForSelector("body:not(.unread) #strip");
const text = async (page, where) => (await page.locator(where).innerText()).replace(/\s+/g, " ").trim();
const says = (page, where, pattern) => page.waitForFunction(([selector, source]) => new RegExp(source).test(document.querySelector(selector)?.innerText.replace(/\s+/g, " ")), [where, pattern], { timeout: 40000 }).then(() => true, () => false);
const words = (page) => page.locator(".tile").allInnerTexts().then((all) => all.join(" # ").replace(/\s+/g, " "));
const quiet = (page) => page.waitForTimeout(700); // the page takes no press right after an answer

async function evening(page, name) {
  await page.locator(".demo a", { hasText: name }).click();
  await page.waitForFunction((label) => document.querySelector(".demo [aria-current]")?.textContent === label, name);
  await ready(page);
}

async function clickThrough(phone) {
  const size = phone ? "phone: " : "desktop: ";
  const page = await open("", phone);
  await ready(page);
  ok(size + "the first page forwards to the demo", page.url().startsWith(base + "demo/"), page.url());

  for (const name of ["Usual evening", "All stopped", "Busy night", "New install", "Something is wrong"]) {
    await evening(page, name);
    await page.waitForTimeout(1200);
    if (pictures) await page.screenshot({ path: path.join(pictures, `${phone ? "phone" : "desktop"}-${name.toLowerCase().replaceAll(" ", "-")}.png`) });
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    ok(`${size}${name}: nothing is wider than the screen`, wide <= 0, wide + " px too wide");
    await page.evaluate(axe);
    const found = await page.evaluate(() => window.axe.run({ resultTypes: ["violations"] }).then(({ violations }) => violations.map(({ id, nodes }) => id + " " + nodes[0].target)));
    ok(`${size}${name}: axe-core finds nothing`, !found.length, found.join(", "));
    const seen = await words(page);
    const expected = { "Usual evening": /In lobby.*Stopped.*Stopped.*Stopped.*Stopped/, "All stopped": /(Stopped.*){5}/, "Busy night": /In lobby.*In a match.*Saturday, everybody.*20 of 20.*Stopped.*Practice.*(Starting|In lobby)/,
      "New install": phone ? /Stopped.*Example.*4 free slots.*Set up/ : /Stopped.*Example.*(10404).*Set up/,
      "Something is wrong": phone ? /Problem.*Problem.*Problem.*Stopped.*1 empty slot/ : /Problem.*Another container has it.*Problem.*Stopped.*Port in use/ }[name];
    ok(`${size}${name}: the servers are as they should be`, expected.test(seen), seen);
  }

  ok(size + "the server that runs is on show", /Saturday, everybody/.test(await text(page, "#srv-name")), await text(page, "#srv-name"));
  await page.locator("#srv-10400").click();
  await page.locator("#slip-start").click();
  ok(size + "the server that ended starts again", await says(page, "#strip", "In lobby"));
  await page.locator("#srv-10402").click();
  ok(size + "a server nobody can find says why", /can't reach WARNO/.test(await text(page, "#slips")));
  await page.locator("#slip-restart-e").click();
  ok(size + "and comes back after a restart", await says(page, "#strip", "Starting|Stopping") && await says(page, "#strip", "In lobby"));
  await page.locator("#srv-10401").click();
  ok(size + "one that another container has says so, and offers nothing", /Another container runs this server/.test(await text(page, "#shut")) && await page.locator("#go-big, #set-up").count() === 0);

  await evening(page, "New install");
  await page.locator(phone ? "#srv-free" : "#srv-10401").click();
  await page.locator("#set-up").click();
  ok(size + "Set up makes an example in an empty slot", await says(page, "#strip", "WARHOST - Default Server Name.*Stopped") && /example server/.test(await text(page, "#slips")), await text(page, "#strip"));
  await quiet(page);
  await page.locator("#nickname").fill("Snack bar");
  await page.locator("#nickname").press("Enter");
  ok(size + "it takes a nickname", await says(page, "#srv-name", "^Snack bar$") && await says(page, "#hint-nickname", "Saved"));
  await page.locator(".tick:has(#auto-start)").click();
  ok(size + "and starts with the container from now on", await page.locator("#auto-start").isChecked() && await says(page, "#srv-10401 .t-auto", "Auto"));
  await page.locator("#go-big").click();
  ok(size + "its first Start asks for a name", await page.evaluate(() => document.activeElement.id) === "name-new");
  await quiet(page);
  await page.locator("#name-new").fill("Snacks 2v2");
  await page.locator("#name-keep").click();
  ok(size + "the tick saves it", await says(page, "#nick-public", "^Snacks 2v2$") && await page.locator("#slip-name").count() === 0 && await page.locator("#dock").isHidden());
  await quiet(page);
  await page.locator("#go-big").click();
  ok(size + "with one it starts", await says(page, "#strip", "In lobby") && await page.locator("#slip-name").count() === 0);

  await evening(page, "Busy night");
  await page.locator("#srv-10401").click();
  await page.locator('#wall [data-id="RDPort_PaddyField_2v2_CONQ"]').click();
  await page.locator("#dock-go").click();
  await quiet(page);
  await page.locator("#ask-later").click();
  ok(size + "the next map waits for the end of the match", await says(page, "#slips", "Jungle Law to Paddy Field.*restarts once everyone has left"), await text(page, "#slips"));
  ok(size + "and plays once everyone has left", await says(page, "#plate-title", "Map now playing") && await says(page, "#plate-name", "Paddy Field"));

  await evening(page, "Usual evening");
  ok(size + "a mod update waits", await says(page, "#slips", "Ramstein Air Base \\d+ is out"));
  ok(size + "people come and go", await says(page, ".tile", "In lobby.*2 of 6") && await says(page, ".tile", "(1|3) of 6"), await words(page));
  await page.locator("#go-big").click();
  await quiet(page);
  await page.locator("#ask-later").click();
  ok(size + "it stops once everyone has left", await says(page, "#strip", "Stops when everyone has left") && await says(page, "#strip", "Stopped"));

  await page.locator("#tab-rules").click();
  await page.locator("#r-serverName").fill("Snacks First 3v3");
  await page.reload();
  await ready(page);
  ok(size + "a change that is not saved survives a reload", /Snacks First 3v3/.test(await text(page, "#dock")));
  ok(size + "and the server is still stopped", /Stopped/.test(await text(page, "#strip")));
  await page.locator("#dock-save").click();
  await page.locator("#dock").waitFor({ state: "hidden" });
  ok(size + "Save works", await text(page, "#srv-name") === "Snacks First 3v3");

  await quiet(page);
  await page.locator("#tab-maps").click();
  await page.locator("#q").fill("Jungle Law");
  await page.locator('#wall [data-id="RDPort_JungleLaw_2v2_CONQ"]').click();
  ok(size + "picking a map switches its pack on", /pack is now on/.test(await text(page, "#dock")), await text(page, "#dock"));
  await page.locator("#dock-go").click();
  ok(size + "Save and start works", await says(page, "#strip", "Starting") && await says(page, "#strip", "In lobby"));
  await quiet(page);

  await page.locator("#tab-mods").click();
  const pack = page.locator(".mod", { hasText: "Red Dragon" });
  await pack.locator(".mod-pol .radio").nth(1).click();
  await page.locator("#dock-save").click();
  await page.locator("#dock").waitFor({ state: "hidden" });
  ok(size + "a mod can be pinned", await pack.locator(".mod-pol input").nth(1).isChecked());

  await quiet(page);
  await page.locator("#enlarge").click();
  ok(size + "the large map opens", await page.locator("#large").isVisible());
  await page.keyboard.press("Escape");
  await page.locator("#look-open").click();
  await page.locator(".pal:has([value=chart])").click();
  await page.locator("#look-light label:has([value=light])").click();
  await page.keyboard.press("Escape");
  await page.reload();
  await ready(page);
  ok(size + "a look stays, with its icon", await page.evaluate(() => document.documentElement.dataset.palette + " " + document.getElementById("icon").getAttribute("href")) === "chart icons/chart.svg");
  if (pictures) await page.screenshot({ path: path.join(pictures, `${phone ? "phone" : "desktop"}-chart-light.png`) });
  await page.locator("#tab-maps").click();
  for (let turn = 0; turn < 40; turn += 1) {
    await page.mouse.move(phone ? 200 : 900, 500);
    await page.mouse.wheel(0, 1500);
    await page.waitForTimeout(60);
  }
  ok(size + "the ground of the sheets came", await page.evaluate(() => performance.getEntriesByType("resource").filter(({ name }) => /\/maps\/(?!index)/.test(name)).length) > 5);
  await evening(page, "Usual evening");
  ok(size + "a click on an evening begins it anew", await text(page, "#srv-name") === "Friday 3v3 and Pizza");
  await page.context().close();
}

try {
  await clickThrough(false);
  await clickThrough(true);
  for (const phone of [false, true]) {
    const page = await open("old/", phone);
    await page.waitForSelector("text=Demo of the old page");
    await page.waitForFunction(() => document.body.innerText.includes("Airport"));
    ok(`${phone ? "phone" : "desktop"}: the old page opens`, (await page.title()).startsWith("WARHOST WebUI"));
    if (pictures) await page.screenshot({ path: path.join(pictures, `${phone ? "phone" : "desktop"}-old.png`) });
    await page.context().close();
  }
  ok("no errors in the console", !errors.length, [...new Set(errors)].join("\n      "));
  ok("nothing was asked for outside the folder", !strangers.length, [...new Set(strangers)].join(" "));
  // A browser asks for this one by itself when a page names no icon.
  const gone = missing.filter((one) => one !== "GET /favicon.ico");
  ok("every file that was asked for is there", !gone.length, [...new Set(gone)].join(" "));
} finally {
  await browser.close();
  server.close();
  fs.rmSync(temporary, { recursive: true });
}
console.log(failed ? `${failed} checks failed.` : "All checks passed.");
process.exitCode = failed ? 1 : 0;
