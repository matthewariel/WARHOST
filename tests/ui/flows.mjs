// What a server owner does on the page, in a real browser, against a real container.
//
//   node tests/ui/flows.mjs FLOW URL OUTPUT-FOLDER ['{"argument": "value"}']
//
// Prints one line of JSON: status (pass, fail, known, infra), message, notes, pictures.
// tests/lab/checks/browser.py starts it and then checks what really happened to the server.
// No element ids or labels here: they live in page-object.mjs.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright";
import { ServerPage } from "./page-object.mjs";

const here = import.meta.dirname;
const axe = fs.readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const [flow, base, out, given] = process.argv.slice(2);
const asked = JSON.parse(given || "{}");
const result = { status: "pass", message: "", notes: [], pictures: [] };

class Failed extends Error {}
function expect(condition, message) { if (!condition) throw new Failed(message); }

async function picture(page, name, fullPage = false) {
  const file = path.join(out, `${name}.png`);
  await page.screenshot({ path: file, fullPage });
  result.pictures.push(file);
}

// Turns the mouse wheel until the target is really under the pointer, as a hand would. Never scrolls by script.
async function wheelTo(page, list) {
  const look = (element) => {
    const box = element.getBoundingClientRect();
    const x = box.left + Math.min(box.width / 2, 40);
    const y = box.top + box.height / 2;
    const hit = document.elementFromPoint(x, y);
    if (hit && (hit === element || element.contains(hit))) return { x, y, there: true };
    let top = 0;
    let bottom = innerHeight;
    // The pointer may rest on another list, and that one has to reach its end first.
    const moved = [scrollY, ...Array.from(document.querySelectorAll("*"), (other) => other.scrollTop).filter(Boolean)].join();
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (y > 0 && y < innerHeight && /auto|scroll|hidden|clip/.test(getComputedStyle(parent).overflowY)) {
        const clip = parent.getBoundingClientRect();
        top = Math.max(top, clip.top);
        bottom = Math.min(bottom, clip.bottom);
      }
    }
    return { there: false, up: y < top || (y <= innerHeight && bottom <= 0), moved };
  };
  // The middle of the part of an element that is on the screen, or null when it is out of sight.
  const seen = (element) => {
    const box = element.getBoundingClientRect();
    let [left, top, right, bottom] = [Math.max(box.left, 0), Math.max(box.top, 0), Math.min(box.right, innerWidth), Math.min(box.bottom, innerHeight)];
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (!/auto|scroll|hidden|clip/.test(getComputedStyle(parent).overflowY)) continue;
      const clip = parent.getBoundingClientRect();
      if (parent === document.body || parent === document.documentElement) continue;
      top = Math.max(top, clip.top);
      bottom = Math.min(bottom, clip.bottom);
    }
    return bottom - top > 24 && right - left > 24 ? { x: (left + right) / 2, y: (top + bottom) / 2 } : null;
  };
  let before = "";
  let still = 0;
  for (let turn = 0; turn < 150; turn += 1) {
    const now = await list.last.evaluate(look);
    if (now.there) return now;
    still = now.moved === before ? still + 1 : 0;
    before = now.moved;
    // At the end of an inner list the browser moves the page around it only after the wheel has paused.
    if (still === 3) await page.waitForTimeout(700);
    if (still > 5) break;
    const middle = { x: page.viewportSize().width / 2, y: page.viewportSize().height / 2 };
    const rest = await list.box.evaluate(seen) || await list.area.evaluate(seen) || middle;
    await page.mouse.move(rest.x, rest.y);
    await page.mouse.wheel(0, now.up ? -150 : 150);
    await page.waitForTimeout(40);
  }
  return null;
}

const flows = {
  async load({ page, server }) {
    expect(await server.name() === asked.name, `the page shows the name ${JSON.stringify(await server.name())}, not ${JSON.stringify(asked.name)}`);
    expect(await server.chosenMap() === asked.map, `the page shows the map ${await server.chosenMap()}, not ${asked.map}`);
    expect((await server.shownMaps()).length > 100, `only ${(await server.shownMaps()).length} maps are listed`);
    expect(await server.canSave(), "saving is off although the settings could be read");
    expect(await page.title(), "the page has no title");
  },

  async "find-map"({ server }) {
    const all = (await server.shownMaps()).length;
    await server.search("ripple");
    let maps = await server.shownMaps();
    expect(maps.length > 0 && maps.length < all && maps.every((map) => /ripple/i.test(map.name + map.id)), `the search for ripple shows ${JSON.stringify(maps)}`);
    await server.search("");
    for (const [size, rule] of [["2v2", ""], ["", "Destruction"], ["10v10", "Conquest"]]) {
      await server.filter(size, rule);
      maps = await server.shownMaps();
      expect(maps.length > 0 && maps.length < all, `the filter ${size} ${rule} shows ${maps.length} of ${all} maps`);
      expect(maps.every((map) => map.size.startsWith(size) && map.rule.includes(rule)), `the filter ${size} ${rule} shows other maps: ${JSON.stringify(maps[0])}`);
    }
    await server.search("no map has this name");
    expect((await server.shownMaps()).length === 0, "a senseless search still shows maps");
    await server.search("");
    await server.filter("", "");
    expect((await server.shownMaps()).length === all, "clearing search and filters does not bring all maps back");
  },

  async save({ server }) {
    await server.search(asked.map);
    await server.pickMap(asked.map);
    expect(await server.chosenMap() === asked.map, `after a click on ${asked.map} the page shows ${await server.chosenMap()}`);
    await server.setName(asked.name);
    for (const [name, value] of Object.entries(asked.settings)) await server.set(name, value);
    await server.setOpposition(asked.opposition);
    await server.save();
    result.notes.push(await server.waitForMessage("saved"));
    await server.open();
    expect(await server.name() === asked.name && await server.chosenMap() === asked.map, "a reload shows another name or map");
    for (const [name, value] of Object.entries(asked.settings)) {
      expect(await server.setting(name) === String(value), `after a reload ${name} is ${await server.setting(name)}, not ${value}`);
    }
    expect(await server.opposition() === asked.opposition, `after a reload the opposition is ${await server.opposition()}`);
  },

  async "map-pack"({ server }) {
    expect(!(await server.isOn(asked.pack)), `${asked.pack} is already on`);
    await server.turnOn(asked.pack);
    const maps = await server.shownMaps("mod");
    expect(maps.length > 0, `turning ${asked.pack} on shows no maps of it`);
    const last = maps.at(-1);
    await server.pickMap(last.id);
    expect(await server.chosenMap() === last.id, `after a click on ${last.id} the page shows ${await server.chosenMap()}`);
    await server.save();
    await server.waitForMessage("saved");
    await server.open();
    expect(await server.isOn(asked.pack), `after a reload ${asked.pack} is off`);
    expect(await server.chosenMap() === last.id, `after a reload the page shows ${await server.chosenMap()}`);
    result.chosen = last.id;
  },

  async restart({ page, server }) {
    await server.setName(asked.name);
    await server.saveAndRestart();
    await server.asks();
    expect(/restart/i.test(await server.question()), `the question is: ${await server.question()}`);
    await picture(page, "question");
    await server.confirm();
    result.notes.push(await server.waitForMessage("restart"));
    expect(!/cannot|failed|not restarted/i.test(await server.message()), `the page says: ${await server.message()}`);
    expect(await server.question() === "", "the question stays open after the restart");
    expect(await server.name() === asked.name, "the page shows another name after the restart");
  },

  async cancel({ server }) {
    await server.setName(asked.name);
    await server.saveAndRestart();
    await server.asks();
    await server.cancel();
    expect(await server.question() === "", "Cancel leaves the question open");
    expect(!/^saved/i.test(await server.message()), `after Cancel the page says: ${await server.message()}`);
  },

  async unreadable({ page, server }) {
    const text = await server.message();
    expect(/could not read|cannot|unreadable/i.test(text), `the page does not say that it cannot read the settings: ${JSON.stringify(text)}`);
    expect(!(await server.canSave()), "saving stays on although the settings could not be read");
    result.notes.push(text);
    await picture(page, "unreadable");
  },

  async lists({ page, server }) {
    await server.turnOn(asked.pack);
    await server.save();
    await server.waitForMessage("saved");
    const missed = [];
    for (const [width, height] of [[1366, 650], [1280, 600], [844, 390], [390, 844]]) {
      await page.setViewportSize({ width, height });
      for (let number = 0; number < server.lists().length; number += 1) {
        await server.open();
        const list = server.lists()[number];
        const place = await wheelTo(page, list);
        if (!place) {
          missed.push(`${list.name} at ${width}x${height}`);
          await picture(page, `out-of-reach-${width}-${number}`);
          continue;
        }
        const key = await list.key();
        await page.mouse.click(place.x, place.y);
        if (!(await list.chosen(key))) missed.push(`${list.name} at ${width}x${height} (a click did nothing)`);
      }
    }
    expect(missed.length === 0, `the last entry is out of reach: ${missed.join("; ")}`);
  },

  async accessibility({ page, server }) {
    const known = JSON.parse(fs.readFileSync(path.join(here, "known-accessibility.json"), "utf8"));
    const found = {};
    const add = (rule, place) => (found[rule] ??= new Set()).add(place);
    const scan = async () => {
      await page.evaluate(axe);
      const report = await page.evaluate(() => window.axe.run(document, { resultTypes: ["violations"] }));
      for (const rule of report.violations) for (const node of rule.nodes) add(rule.id, node.target.join(" "));
      return report.passes.length;
    };
    for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      await server.open();
      expect(await scan() > 5, "axe-core checked next to nothing");
      await server.turnOn(asked.pack);
      await server.saveAndRestart();
      await server.asks();
      await scan();
      await server.cancel();
      await server.showAiSetup();
      await scan();
    }
    if (!(await server.reachesMapsByKeyboard())) add("map-list-by-keyboard", "the map list");
    const surprises = [];
    for (const rule of new Set([...Object.keys(found), ...Object.keys(known)])) {
      const [now, listed] = [found[rule]?.size || 0, known[rule]?.places || 0];
      if (now > listed) surprises.push(`new: ${rule} at ${[...found[rule]].join(", ")}${listed ? ` (${listed} known)` : ""}`);
      if (now < listed) surprises.push(`fixed: ${rule} is at ${now} places and known-accessibility.json says ${listed}, so update that file`);
    }
    fs.writeFileSync(path.join(out, "accessibility.json"), JSON.stringify(Object.fromEntries(Object.entries(found).map(([rule, places]) => [rule, [...places]])), null, 2));
    expect(surprises.length === 0, surprises.join("; "));
    for (const [rule, entry] of Object.entries(known)) result.notes.push(`known accessibility failure ${rule}, ${entry.places} places: ${entry.why}`);
    if (Object.keys(known).length) {
      result.status = "known";
      result.message = `${Object.keys(known).length} known accessibility failures: ${Object.keys(known).join(", ")}`;
    }
  },

  async pictures({ page, server }) {
    for (const [width, height] of [[1440, 900], [390, 844]]) {
      await page.setViewportSize({ width, height });
      await server.open();
      await picture(page, `page-${width}`, true);
      await server.turnOn(asked.pack);
      await picture(page, `map-pack-${width}`, true);
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      expect(wide <= 0, `at ${width} px the page is ${wide} px wider than the screen`);
    }
  },
};

let browser;
try {
  browser = await chromium.launch({ args: [`--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE ${new URL(base).hostname}`] });
} catch (error) {
  result.status = "infra";
  result.message = `the browser did not start: ${error.message.split("\n")[0]}`;
}
if (browser) {
  try {
    const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
    context.setDefaultTimeout(20000 * Number(process.env.LAB_PATIENCE || 1));
    const page = await context.newPage();
    const [errors, strangers] = [[], []];
    page.on("pageerror", (error) => errors.push(String(error)));
    page.on("response", (reply) => { if (reply.status() >= 500) errors.push(`${reply.url()} answered ${reply.status()}`); });
    // The page is for a home network. It may not call anything but its own server.
    await context.route("**/*", (route) => {
      if (new URL(route.request().url()).origin === new URL(base).origin) return route.continue();
      strangers.push(route.request().url());
      return route.abort();
    });
    const server = new ServerPage(page, base);
    try {
      await server.open();
      await flows[flow]({ page, server });
      expect(errors.length === 0, `errors in the page: ${errors.join("; ")}`);
      expect(strangers.length === 0, `the page called other servers: ${strangers.join(", ")}`);
    } catch (error) {
      result.status = "fail";
      result.message = (error instanceof Failed ? "" : "the browser stopped on: ") + error.message.split("\n").slice(0, 4).join(" ");
      if (errors.length) result.message += ` Errors in the page: ${errors.join("; ")}`;
      await picture(page, "failed").catch(() => {});
    }
  } finally {
    await browser.close();
  }
}
console.log(JSON.stringify(result));
