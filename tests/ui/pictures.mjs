// What the page looks like: photographs the views in views.mjs and compares them with the approved pictures in tests/ui/approved/.
// Then it opens every view in all sizes of window, and with words of double size, and looks for what is misplaced (measure.mjs).
//
//   sh scripts/check_page.sh pictures                   compares and measures everything
//   sh scripts/check_page.sh pictures --approve         what the page looks like now is right. Says what has changed
//   sh scripts/check_page.sh pictures "lobby,large map" only these views, also with --approve
//
// Each picture that differs is in build/pictures/: the approved one, the new one, and where they differ. docs/TESTING.md has the rest.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
import { misplaced } from "./measure.mjs";
import { approvable, blocks, half, places, read, sideBySide } from "./raster.mjs";
import { FLAGS, VIEWS, open, photograph, start } from "./views.mjs";

const LIMIT = 5; // see blocks() in raster.mjs. docs/TESTING.md says what was measured
const WINDOWS = [[360, 740], [390, 844], [768, 1024], [1024, 768], [1366, 768], [1920, 1080], [2560, 1440]];
const SMALLEST = 320; // with letters of double size a window has room for half as much. Nothing is promised below this, as in WCAG 1.4.10
const APPROVED = path.join(import.meta.dirname, "approved"), OUT = path.join(import.meta.dirname, "..", "..", "build", "pictures");
const words = process.argv.slice(2), approve = words.includes("--approve"), asked = words.filter((word) => !word.startsWith("--")).flatMap((word) => word.split(",")).filter(Boolean);
for (const word of words) if (word.startsWith("--") && word !== "--approve") throw new Error(`there is no ${word}, only --approve`);
for (const name of asked) if (!VIEWS[name]) throw new Error(`there is no view "${name}", only ${Object.keys(VIEWS).join(", ")}`);
const names = Object.keys(VIEWS).filter((name) => !asked.length || asked.includes(name)), fileOf = (name, screen) => `${name.replaceAll(" ", "-")}-${screen}.png`;

fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(APPROVED, { recursive: true });
const browser = await chromium.launch({ args: FLAGS });
let failed = 0, checked = 0;
const differing = [], renewed = [];
const ok = (what, good, more = []) => {
  checked += 1;
  if (!good) failed += 1;
  console.log(`${good ? "pass" : "FAIL"}  ${what}${good ? "" : more.map((line) => "\n      " + line).join("")}`);
};

// ---------- pictures ----------

function compare(file, picture) {
  const place = path.join(APPROVED, file), before = fs.existsSync(place) ? read(fs.readFileSync(place)) : null;
  if (!before || before.width !== picture.width || before.height !== picture.height) return { before, found: [{ x: 0, y: 0, width: picture.width * 2, height: picture.height * 2, blocks: 1, worst: 255 }] };
  return { before, found: places(blocks(before, picture), LIMIT) };
}

// What stands in a place that has changed, so that the log says more than numbers.
const contents = (page, found) => page.evaluate((all) => all.map(({ x, y, width, height }) => {
  const el = document.elementFromPoint(Math.min(x + width / 2, innerWidth - 1), Math.min(y + height / 2, innerHeight - 1)), near = el?.closest("[id]");
  return `${near ? "#" + near.id : "the page"}, ${width} x ${height} px at ${x}, ${y}`;
}), found.slice(0, 5));

async function look(page, name, [screen, palette, light]) {
  const file = fileOf(name, screen), what = `${name}, ${screen}, ${palette} ${light}`;
  let picture = half(await photograph(page)), { before, found } = compare(file, picture);
  // A difference has to stay. On a busy machine an answer can come after the picture.
  for (let tries = 0; before && found.length && tries < 4; tries += 1) {
    await page.waitForTimeout(700);
    picture = half(await photograph(page));
    ({ found } = compare(file, picture));
  }
  const where = found.length && before ? await contents(page, found) : [];
  if (found.length > 5) where.push(`and ${found.length - 5} more places`);
  if (found.length) {
    fs.mkdirSync(OUT, { recursive: true });
    fs.writeFileSync(path.join(OUT, file), sideBySide(before, picture, before ? found : []));
  }
  if (approve) {
    if (found.length) fs.writeFileSync(path.join(APPROVED, file), approvable(picture));
    if (found.length) renewed.push(file);
    console.log(found.length ? `${before ? "changed" : "new"}  ${what}${where.map((line) => "\n      " + line).join("")}` : `same  ${what}`);
    return;
  }
  if (found.length) differing.push(file);
  ok(`${what}: looks as approved`, !found.length, before ? where : ["there is no approved picture of it"]);
}

// ---------- every size of window ----------

async function measure(page, name, host) {
  const bad = [];
  const settings = await page.context().newCDPSession(page);
  await page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
  for (const letters of [16, 32]) {
    await settings.send("Page.setFontSizes", { fontSizes: { standard: letters } }); // as in the settings of the browser
    for (const [width, height] of WINDOWS) {
      if (width * 16 / letters < SMALLEST) continue;
      await page.setViewportSize({ width, height });
      if (VIEWS[name].again) await VIEWS[name].again(page, host);
      // The page measures itself after a change of size, so only what is still there a moment later counts.
      let last = "", now = null;
      for (let tries = 0; tries < 20 && JSON.stringify(now) !== last; tries += 1) {
        last = JSON.stringify(now);
        await page.evaluate(() => new Promise((resolve) => { requestAnimationFrame(() => requestAnimationFrame(resolve)); }));
        now = await page.evaluate(misplaced);
      }
      for (const [kind, all] of Object.entries(now)) for (const one of all) bad.push({ kind, one, size: width + (letters === 16 ? "" : " with large letters") });
    }
  }
  const sizes = (kind) => {
    const lines = new Map();
    for (const { one, size } of bad.filter((each) => each.kind === kind)) lines.set(one, [...lines.get(one) || [], size]);
    return [...lines].slice(0, 12).map(([one, all]) => `${one} (${all.join(", ")})`);
  };
  for (const [kind, sentence] of [["covered", "no words or controls lie on others"], ["cut", "no words are cut off"], ["outside", "everything is within reach"]]) ok(`${name}, 360 to 2560 px, also with large letters: ${sentence}`, !sizes(kind).length, sizes(kind));
}

// ---------- run ----------

const machines = [...new Set(names.map((name) => VIEWS[name].on))];
async function lane() {
  for (let on = machines.shift(); on; on = machines.shift()) {
    const host = await start(on);
    for (const name of names.filter((one) => VIEWS[one].on === on)) {
      for (const shot of VIEWS[name].shots) {
        const page = await open(browser, host, name, shot);
        await look(page, name, shot);
        await page.context().close();
      }
      if (approve) continue;
      const page = await open(browser, host, name);
      await measure(page, name, host);
      await page.context().close();
    }
    await host.end();
  }
}
await Promise.all(Array.from({ length: Number(process.env.PAGE_JOBS || 4) }, lane));
await browser.close();

const known = Object.entries(VIEWS).flatMap(([name, { shots }]) => shots.map(([screen]) => fileOf(name, screen))), old = fs.readdirSync(APPROVED).filter((file) => !known.includes(file));
if (approve) {
  for (const file of old) fs.rmSync(path.join(APPROVED, file));
  console.log(`\n${renewed.length ? `Approved anew: ${renewed.join(", ")}. Before and after are in build/pictures/` : "Nothing has changed"}${old.length ? `\nGone: ${old.join(", ")}` : ""}`);
} else {
  ok("every approved picture belongs to a view", !old.length, old);
  if (differing.length) console.log(`\nDifferent: ${differing.join(", ")}. Look at build/pictures/. When it is meant to look like that: sh scripts/check_page.sh pictures --approve`);
  console.log(failed ? `\n${failed} of ${checked} checks failed` : `\nAll ${checked} checks passed`);
}
process.exit(failed ? 1 : 0);
