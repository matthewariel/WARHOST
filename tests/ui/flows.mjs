// What a server owner does on the page, in a real browser, against a real container.
//
//   node tests/ui/flows.mjs FLOW URL OUTPUT-FOLDER ['{"argument": "value"}']
//
// Its last line is JSON: status (pass, fail, infra), message, notes, pictures. A line {"do": NAME} before that asks browser.py to do
// something no owner does on a page, such as sending players in. It answers with one line when that is done.
// tests/lab/checks/browser.py starts it and then checks what really happened to the server.
// No element ids or labels here: they live in page-object.mjs.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import readline from "node:readline";
import { chromium } from "playwright";
import { byFinger, byWheel, handTo, tabTo } from "./hands.mjs";
import { ServerPage } from "./page-object.mjs";

const axe = fs.readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const [flow, base, out, given] = process.argv.slice(2);
const asked = JSON.parse(given || "{}");
const result = { status: "pass", message: "", notes: [], pictures: [] };

class Failed extends Error {}
function expect(condition, message) { if (!condition) throw new Failed(message); }

const answers = readline.createInterface({ input: process.stdin })[Symbol.asyncIterator]();
async function lab(name) {
  console.log(JSON.stringify({ do: name }));
  if ((await answers.next()).done) throw new Error(`the lab went away instead of "${name}"`);
}

async function picture(page, name, fullPage = false) {
  const file = path.join(out, `${name}.png`);
  await page.screenshot({ path: file, fullPage });
  result.pictures.push(file);
}

// Adds what axe-core finds to `found`, and returns how many of its rules were satisfied. The sheets on the wall are all built the same
// way, so the first eight of each size are enough.
async function scan(page, found, where = "") {
  await page.evaluate(axe);
  const report = await page.evaluate(() => window.axe.run({ include: [["html"]], exclude: [[".wall li:nth-child(n+9)"]] }, { resultTypes: ["violations"] }));
  for (const rule of report.violations) for (const node of rule.nodes) (found[rule.id] ??= new Set()).add(where + node.target.join(" "));
  return report.passes.length;
}
function expectNothing(found) {
  const all = Object.entries(found).map(([rule, places]) => `${rule} at ${[...places].join(", ")}`);
  expect(all.length === 0, all.join("; "));
}

const flows = {
  async load({ page, server }) {
    expect(await server.name() === asked.name, `the page shows the name ${JSON.stringify(await server.name())}, not ${JSON.stringify(asked.name)}`);
    expect(await server.chosenMap() === asked.map, `the page shows the map ${await server.chosenMap()}, not ${asked.map}`);
    expect((await server.shownMaps()).length > 100, `only ${(await server.shownMaps()).length} maps are listed`);
    expect(await page.title(), "the page has no title");
    expect(JSON.stringify(await server.servers()) === JSON.stringify(asked.places), `the page has places for ${JSON.stringify(await server.servers())}`);
    if (asked.hint) await server.waitForNotice("five servers");
    else expect(!/room for five servers/.test(await server.notices()), "the page with five places says how to get them");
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
    await server.waitUntilSaved();
    expect(/Waiting for the next start/.test(await server.notices()), `the page does not say that this waits for the next start: ${await server.notices()}`);
    await server.open();
    expect(await server.name() === asked.name && await server.chosenMap() === asked.map, "a reload shows another name or map");
    for (const [name, value] of Object.entries(asked.settings)) {
      expect(await server.setting(name) === String(value), `after a reload ${name} is ${await server.setting(name)}, not ${value}`);
    }
    expect(await server.opposition() === asked.opposition, `after a reload the opposition is ${await server.opposition()}`);
  },

  async "map-pack"({ server }) {
    expect(!(await server.isOn(asked.pack)), `${asked.pack} is already on`);
    await server.showMapsOf(asked.pack);
    const maps = await server.shownMaps();
    expect(maps.length > 0 && maps.length < 50, `the page shows ${maps.length} maps of ${asked.pack}`);
    const last = maps.at(-1);
    await server.pickMap(last.id);
    expect(await server.chosenMap() === last.id, `after a click on ${last.id} the page shows ${await server.chosenMap()}`);
    expect(await server.isOn(asked.pack), `picking a map of ${asked.pack} does not switch it on`);
    await server.save();
    await server.waitUntilSaved();
    await server.open();
    expect(await server.isOn(asked.pack), `after a reload ${asked.pack} is off`);
    expect(await server.chosenMap() === last.id, `after a reload the page shows ${await server.chosenMap()}`);
    result.chosen = last.id;
  },

  // Nobody is in, so no question is asked. Eugen's server can be back within a tenth of a second, so no flow waits for "Starting".
  async restart({ server }) {
    await server.setName(asked.name);
    await server.saveAndRestart();
    expect(await server.question() === "", `with nobody in the page asks: ${await server.question()}`);
    await server.waitForState(`^${asked.name} In lobby`); // the strip has the name of what runs
    expect(!/did not work|could not start/.test(await server.notices()), `the page says: ${await server.notices()}`);
    expect(await server.name() === asked.name, "the page shows another name after the restart");
  },

  // People are in, so the page asks first.
  async cancel({ page, server }) {
    await server.waitForState(`${asked.players} of`);
    await server.setName(asked.name);
    await server.saveAndRestart();
    const question = await server.question();
    expect(new RegExp(`${asked.players} people`).test(question) && /[Rr]estart/.test(question), `the question is: ${question}`);
    await picture(page, "question");
    await server.cancel();
    expect(await server.question() === "", "Cancel leaves the question open");
    expect(await server.canSave(), "after Cancel the change is not there any more");
  },

  async "stop-start"({ server }) {
    await server.press();
    await server.waitForState("Stopped");
    expect(await server.mainButton() === "Start", `a stopped server offers ${await server.mainButton()}`);
    await server.press();
    await server.waitForState("In lobby");
  },

  // Stop with people in, and each of the three answers.
  async "stop-with-people"({ page, server }) {
    await server.waitForState("3 of 4");
    await server.press();
    expect(/^3 people are in the lobby/.test(await server.question()), `the question is: ${await server.question()}`);
    expect((await server.answers()).join("|") === "Stop when everyone has left|Stop now|Cancel", `the answers are ${await server.answers()}`);
    await picture(page, "stop-with-people");
    await server.cancel();
    expect(await server.question() === "" && await server.mainButton() === "Stop", "Cancel did not leave everything as it was");
    await server.press();
    await server.stopWhenEveryoneHasLeft();
    await server.waitForState("Stops when everyone has left");
    expect(await server.mainButton() === "Keep running", `while it waits the button says ${await server.mainButton()}`);
    await server.press();
    await server.waitForState("People can join");
    await server.pause();
    await server.press();
    await server.stopWhenEveryoneHasLeft();
    await server.waitForState("Stops when everyone has left");
    await lab("everyone leaves");
    await server.waitForState("Stopped");
    await lab("four play a match");
    await server.press();
    await server.waitForState("In a match");
    await server.waitForState("4 of 4");
    await server.press();
    expect(/^4 people are in a match.*ends the match/.test(await server.question()), `the question is: ${await server.question()}`);
    await server.confirm();
    await server.waitForState("Stopped");
  },

  // The next map is ready while a match goes on, and comes once everyone has left.
  async "next-map"({ page, server }) {
    await server.waitForState("4 of 4");
    await server.search(asked.map);
    await server.pickMap(asked.map);
    await server.saveAndRestart();
    expect((await server.answers()).join("|") === "Restart when everyone has left|Save and restart now|Cancel", `the answers are ${await server.answers()}`);
    await picture(page, "next-map");
    await server.restartWhenEveryoneHasLeft();
    await server.waitForNotice("restarts once everyone has left.*4 people are in the match");
    expect(await server.unsaved() === "", `still not saved: ${await server.unsaved()}`);
    await server.callOffRestart();
    await server.restartLaterFromNotice();
    await server.waitForNotice("restarts once everyone has left");
    await picture(page, "next-map-waits");
    await server.waitForState("In a match");
    await lab("everyone leaves");
    await server.waitUntilNoNotice();
    await server.waitForState("In lobby");
  },

  // The usual evening: a prepared server is off, gets another map, and starts with it.
  async "prepared"({ server }) {
    await server.waitForState("Stopped");
    await server.search(asked.map);
    await server.pickMap(asked.map);
    await server.saveAndStart();
    await server.waitForState("In lobby");
    expect(await server.unsaved() === "", `still not saved: ${await server.unsaved()}`);
    expect(await server.chosenMap() === asked.map, `the page shows the map ${await server.chosenMap()}`);
  },

  // Opened while the server waits with a mod that nobody can look up. Then it runs, and its game process dies.
  async failed({ page, server }) {
    await server.waitForState("Problem");
    const why = await server.notices();
    expect(/could not start/.test(why) && why.includes(asked.mod) && !/DepotDownloader/.test(why), `the page says: ${why}`);
    await picture(page, "could-not-start");
    await server.switchItOffAndStart();
    await server.waitForState("In lobby");
    expect(!/could not start/.test(await server.notices()), "the old problem is still shown");
    await lab("the game dies");
    await server.waitForNotice("ended by itself at .*do not have to do anything");
    await picture(page, "ended-by-itself");
    await server.waitForState("In lobby");
  },

  async "mod-update"({ page, server }) {
    await server.waitForNotice(`${asked.mod} ${asked.next} is out.*restarts once everyone has left.*2 people are in the lobby`);
    const about = await server.aboutMod(asked.mod);
    expect(about.includes(`Version ${asked.now} Update waiting`) && about.includes(`Version ${asked.next}`), `the Mods tab says ${about}`);
    await picture(page, "mod-update");
    await server.restartFromNotice();
    expect(/^2 people/.test(await server.question()), `the question is: ${await server.question()}`);
    await server.confirm();
    await server.waitUntilNoNotice();
    await server.waitForState("In lobby");
    const then = await server.aboutMod(asked.mod);
    expect(then.includes(`Running Version ${asked.next}`) && !/Update waiting/.test(then), `the Mods tab says ${then}`);
  },

  async "against-ai"({ page, server }) {
    await server.showAiSetup();
    await server.fillDeck("Sample", asked.deck, 2);
    await picture(page, "against-ai");
    await server.saveAndRestart();
    await server.waitForState("In lobby.*(with AI|AI included)");
    await server.pause();
    expect(!/\d of \d/.test(await server.state()), `the page claims to know who is in: ${await server.state()}`);
    await server.press();
    expect(/^Somebody may be in/.test(await server.question()) && (await server.answers()).join("|") === "Stop now|Cancel", `the question is: ${await server.question()}`);
    await server.cancel();
  },

  // Two people have the same server open and save different things.
  async "two-owners"({ page, server, another }) {
    const other = await another();
    await server.set("upkeep", 7);
    await server.set("score", 4000);
    await other.setName(asked.name);
    await other.set("score", 1000);
    await other.save();
    await other.waitUntilSaved();
    const both = await server.waitForConflict();
    expect(both.includes(asked.name) && /They saved.*1000.*You changed.*4000/.test(both), `the page says: ${both}`);
    await picture(page, "two-owners");
    await server.keepMine();
    expect(await server.name() === asked.name && await server.setting("score") === "4000", "Keep mine lost one of the two sides");
    await server.save();
    await server.waitUntilSaved();
    await other.set("income", 5);
    await server.set("income", 0);
    await server.save();
    await server.waitUntilSaved();
    await other.waitForConflict();
    await other.takeTheirs();
    expect(await other.setting("income") === "0" && await other.unsaved() === "", "Take theirs kept something else");
  },

  // Unsaved changes outlive a reload, a machine that does not answer, and an engine that is gone.
  async "gone-and-back"({ page, server }) {
    await server.waitForState("2 of 4");
    await server.setName(asked.name);
    await server.reload();
    expect((await server.unsaved()).includes(asked.name) && await server.name() === asked.name, `after a reload the change is gone: ${await server.unsaved()}`);
    for (const [gone, back, says] of [["the machine hangs", "the machine goes on", "lost contact"], ["the engine is gone", "the engine is back", "does not answer"]]) {
      await lab(gone);
      await server.waitForNotice(says);
      expect(!/\d of \d/.test(await server.state()), `${gone}: an old number is still there: ${await server.state()}`);
      expect(!await server.canAct(), `${gone}: the page still offers something`);
      expect((await server.unsaved()).includes(asked.name), `${gone}: the unsaved change is not there`);
      await picture(page, gone.replaceAll(" ", "-"));
      await lab(back);
      await server.waitForState("2 of 4");
      expect(!new RegExp(says).test(await server.notices()) && await server.canSave(), `${back}: the page says ${await server.notices()}`);
    }
    await server.save();
    await server.waitUntilSaved();
  },

  // A new install: the example is off, and a free place gets a server with a nickname that starts by itself.
  async "set-up"({ page, server }) {
    await server.waitForState("Stopped", asked.first);
    await server.waitForNotice("example");
    await picture(page, "new-install");
    await server.setUp(asked.free);
    await server.setNickname(asked.nickname);
    await server.setAutoStart(true);
    await server.setName(asked.name);
    await server.saveAndStart();
    await server.waitForState("In lobby", asked.free);
    await server.reload();
    await server.openServer(asked.free);
    const shown = [await server.nickname(), await server.autoStart(), await server.name()];
    expect(JSON.stringify(shown) === JSON.stringify([asked.nickname, true, asked.name]), `after a reload the page shows ${JSON.stringify(shown)}`);
    await picture(page, "set-up");
  },

  // One page for all of them: started, stopped and changed on their tiles.
  async several({ page, server }) {
    expect(await server.asksForPassword(), "the page does not ask for the password");
    await server.signIn(asked.password);
    await server.waitForState("In lobby", asked.ports.at(-1));
    expect(JSON.stringify(await server.servers()) === JSON.stringify(asked.ports), `the page shows ${JSON.stringify(await server.servers())}`);
    for (const port of asked.ports) await server.waitForState("In lobby", port);
    await picture(page, "five-running");
    for (const port of [asked.again, asked.stop]) {
      await server.press(port); // on its tile, without opening it
      await server.waitForState("Stopped", port);
    }
    await server.press(asked.again);
    await server.waitForState("In lobby", asked.again);
    await server.openServer(asked.rename);
    await server.setName(asked.name);
    await server.save();
    await server.waitUntilSaved();
    await picture(page, "five-one-stopped");
  },

  async "broken-file"({ page, server }) {
    const text = await server.memos();
    expect(/line 1 cannot be read/.test(text), `the page does not name the line that stops the server: ${JSON.stringify(text)}`);
    await picture(page, "broken-file");
    await server.setName(asked.name);
    await server.save();
    await server.waitUntilSaved();
    expect(!/cannot be read/.test(await server.memos()), "a save does not mend the file");
  },

  async lists({ page, server, another }) {
    const missed = [];
    // Goes to the last entry of every list, uses it, and looks whether that worked.
    const tryAll = async (who, name, reach, use) => {
      for (let number = 0; number < who.lists().length; number += 1) {
        await who.open();
        const list = who.lists()[number], said = `${list.name} ${name}`;
        await who.tab(list.tab);
        await who.page.evaluate(() => scrollTo(0, 0));
        const place = await reach(list);
        if (!place) {
          missed.push(said);
          await picture(who.page, `out-of-reach-${missed.length}`);
          continue;
        }
        const key = await list.key();
        await use(place, list);
        await who.page.waitForTimeout(100);
        if (!(await list.chosen(key))) missed.push(`${said} (using it did nothing)`);
        await who.undo();
      }
    };
    for (const [width, height] of [[1366, 650], [1280, 600], [844, 390], [390, 844]]) {
      await page.setViewportSize({ width, height });
      await tryAll(server, `with the wheel at ${width}x${height}`, (list) => handTo(page, list, byWheel(page)), (place) => page.mouse.click(place.x, place.y));
    }
    for (const [width, height] of [[390, 844], [844, 390]]) {
      const phone = await another({ viewport: { width, height }, hasTouch: true, isMobile: true }), swipe = await byFinger(phone.page);
      await tryAll(phone, `with a finger at ${width}x${height}`, (list) => handTo(phone.page, list, swipe), (place) => phone.page.touchscreen.tap(place.x, place.y));
    }
    await page.setViewportSize({ width: 1366, height: 650 });
    await tryAll(server, "with the keyboard", (list) => tabTo(page, list), (_, list) => page.keyboard.press(list.press));
    expect(missed.length === 0, `the last entry is out of reach: ${missed.join("; ")}`);
  },

  async accessibility({ page, server }) {
    const found = {};
    for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      await server.open();
      expect(await scan(page, found) > 5, "axe-core checked next to nothing");
      await server.turnOn(asked.pack);
      await scan(page, found);
      await server.showAiSetup();
      await scan(page, found);
      await server.undo();
      expect(await server.reachesMapsByKeyboard(), "Tab never stops on a map");
    }
    expectNothing(found);
  },

  // Each of the ten looks is chosen on the page, is still there after a reload, and has nothing for axe-core to find.
  async looks({ page, server }) {
    const found = {};
    for (const look of ServerPage.looks) {
      const name = `${look.theme}-${look.light}`;
      await server.chooseLook(look);
      expect(JSON.stringify(await server.look()) === JSON.stringify(look), `${name} was chosen, and the page shows ${JSON.stringify(await server.look())}`);
      await server.reload();
      expect(JSON.stringify(await server.look()) === JSON.stringify(look), `${name} was forgotten by a reload`);
      await scan(page, found, name + ": ");
      await picture(page, name);
    }
    expectNothing(found);
  },

  async pictures({ page, server }) {
    for (const [width, height] of [[1440, 900], [390, 844]]) {
      await page.setViewportSize({ width, height });
      await server.open();
      for (const tab of ["maps", "mods", "rules"]) {
        await server.tab(tab);
        await page.waitForTimeout(400);
        await picture(page, `${tab}-${width}`);
        const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        expect(wide <= 0, `at ${width} px the page is ${wide} px wider than the screen`);
      }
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
  const [errors, strangers] = [[], []];
  // The page as one more visitor has it open, on a screen of his own.
  const visit = async (screen = { viewport: { width: 1366, height: 768 } }) => {
    const context = await browser.newContext(screen);
    context.setDefaultTimeout(20000 * Number(process.env.LAB_PATIENCE || 1));
    const page = await context.newPage();
    page.on("pageerror", (error) => errors.push(String(error)));
    // `trouble` means that this flow takes something away, and then an answer with an error is right.
    page.on("response", (reply) => { if (reply.status() >= 500 && !asked.trouble) errors.push(`${reply.url()} answered ${reply.status()}`); });
    // The page is for a home network. It may not call anything but its own server.
    await context.route("**/*", (route) => {
      if (new URL(route.request().url()).origin === new URL(base).origin) return route.continue();
      strangers.push(route.request().url());
      return route.abort();
    });
    return new ServerPage(page, base);
  };
  try {
    const server = await visit(), { page } = server;
    const another = async (screen) => {
      const other = await visit(screen);
      await other.open();
      return other;
    };
    try {
      await server.open();
      await flows[flow]({ page, server, another });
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
process.exit(0); // or the open standard input would keep it alive
