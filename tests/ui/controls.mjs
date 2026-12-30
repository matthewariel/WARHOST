// Every control works. In every state the page can be in, this finds everything that can be used, uses each once, and looks whether
// it does what it promises (promises.mjs): on the page, in the words it says, and in what it asks which server.
// And the other way round: a control in the source that no scene has met fails the group, so a new button needs a scene and a promise.
import fs from "node:fs";
import path from "node:path";
import { isChromium } from "./browsers.mjs";
import { list, use, watchFromTheStart } from "./press.mjs";
import { LEFT_ALONE, PROMISES, look, nameOf } from "./promises.mjs";

const webui = path.join(import.meta.dirname, "..", "..", "webui");
const HESSE = "_2x2_Hesse_2vs2_CONQ", AIRPORT = "_3x3_Airport_3vs3_CONQ", PADDY = "RDPort_PaddyField_2v2_CONQ";
const RED_DRAGON = "3811913066", RAMSTEIN_MOD = "3705706772", UNKNOWN = "3999999999";
const TABS = ["maps", "mods", "rules"];

// ---------- the scenes ----------
// tell: what the made-up servers are told, on top of REST. `server` is 0 when it is left out. container: the same for the container.
// open: the server on show. down: how far down the page is. prepare: what somebody did before, by script. wants: what a save has to carry.
// how: mouse and finger by default. tabs: all three by default. all: every single control, not one of each kind. within: only these.
// anew: load the page before each control. lost: the page has no contact. unread: the settings of the open server never come.

const REST = [{ server: 0, state: "lobby", players: 2 }, { server: 1, state: "match", players: 4 }, { server: 2, state: "stopped" }, { server: 3, state: "failed" }, { server: 4, state: "stopped" }];
const click = async (page, selector) => {
  await page.waitForFunction((where) => [...document.querySelectorAll(where)].some((el) => !el.disabled && !el.hasAttribute("aria-disabled")), selector);
  await page.evaluate((where) => document.querySelector(where).click(), selector);
};
const pick = (map) => (page) => click(page, `[data-id="${map}"]`);
const inTurn = (...steps) => async (page, host) => { for (const step of steps) await step(page, host); };
const press = (selector) => (page) => click(page, selector);
const waitFor = (selector) => (page) => page.waitForSelector(selector);
const asked = (selector) => inTurn(press(selector), waitFor("#ask:not([hidden])"));
const typeInto = (selector) => (words) => (page) => page.locator(selector).evaluate((el, text) => {
  el.value = text;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}, words);
const typeName = typeInto("#r-serverName"), search = typeInto("#q");
const changed = inTurn(pick(AIRPORT), typeName("Typed before 2v2"), press("[aria-label='More: Max players']"));
const CHANGES = { map: AIRPORT, players: 7, serverName: "Typed before 3v3" };

const naming = inTurn(press("#name-edit"), waitFor("#name-new"));

const crowd = [
  { name: "people in the lobby", all: true, how: ["mouse", "finger", "keys"] },
  { name: "nobody in the lobby", tell: [{ state: "lobby" }] },
  { name: "a match", tell: [{ state: "match", players: 4 }] },
  { name: "starting", tell: [{ state: "stopped", more: { state: "starting", step: "opening" } }] },
  { name: "stopping", tell: [{ state: "stopped", more: { state: "stopping" } }] },
  { name: "stopped", tell: [{ state: "stopped" }], how: ["mouse", "finger", "keys"] },
  { name: "could not start", tell: [{ state: "failed", more: { problem: "The port 10400 is taken.", problem_code: "port" } }] },
  { name: "ended by itself, starts again", tell: [{ state: "crashed" }] },
  { name: "could not start because of a mod", tell: [{ save: { map: HESSE, mods: [] }, write: `ModList = ${UNKNOWN}`, state: "failed", more: { problem: "DepotDownloader exited with status 1.", problem_code: "mod", problem_mod: UNKNOWN } }], wants: { mods: [] } },
  { name: "the same with a change", within: "#slips", tell: [{ save: { map: HESSE, mods: [] }, write: `ModList = ${UNKNOWN}`, state: "failed", more: { problem: "DepotDownloader exited with status 1.", problem_code: "mod", problem_mod: UNKNOWN } }],
    prepare: typeName("Typed before"), wants: { mods: [], serverName: "Typed before" } },
  { name: "stops when everyone has left", tell: [{ state: "lobby", players: 2 }, { do: { command: "stop", when: "empty" } }] },
  { name: "restarts when everyone has left", tell: [{ state: "lobby", players: 2 }, { do: { command: "restart", when: "empty" } }] },
  { name: "a newer mod", tell: [{ state: "lobby", players: 2, mod: { id: RAMSTEIN_MOD } }, { mod: { id: RAMSTEIN_MOD, latest: 15 } }], how: ["mouse", "finger", "keys"], tabs: ["mods"] },
  { name: "a newer mod nobody waits for", tell: [{ state: "lobby" }, { mod: { id: RAMSTEIN_MOD, latest: 15 } }], within: "#slips" },
  { name: "saved for the next start", tell: [{ state: "match", players: 4 }, { save: { map: AIRPORT } }], within: "#slips", tabs: ["maps"], how: ["mouse", "finger", "keys"] },
  { name: "a mod that stays on its version", tell: [{ do: { command: "mod", id: RAMSTEIN_MOD, mode: "pin", version: 14 } }], within: "#view-mods", tabs: ["mods"] },
  { name: "changes on a server with people", prepare: changed, wants: CHANGES, how: ["mouse", "finger", "keys"] },
  { name: "changes on an empty server", tell: [{ state: "lobby" }], prepare: changed, wants: CHANGES, within: "#head, #dock", tabs: ["maps"] },
  { name: "the name at the top, opened", prepare: naming, within: "#strip", tabs: ["maps"], how: ["mouse", "finger", "keys"] },
  { name: "the name at the top, typed", prepare: inTurn(naming, typeInto("#name-new")("Typed at the top")), wants: { serverName: "Typed at the top" }, within: "#strip", tabs: ["maps"], how: ["mouse", "finger", "keys"] },
  { name: "the name at the top, on a stopped server", tell: [{ state: "stopped" }], prepare: inTurn(naming, typeInto("#name-new")("Typed at the top")), wants: { serverName: "Typed at the top" }, within: "#strip", tabs: ["maps"] },
  { name: "changes on a stopped server", tell: [{ state: "stopped" }], prepare: changed, wants: CHANGES, within: "#head, #slips, #plate, #dock", tabs: ["maps"] },
  { name: "changes while it starts", tell: [{ state: "stopped", more: { state: "starting" } }], prepare: changed, wants: CHANGES, within: "#dock", tabs: ["maps"] },
  { name: "somebody else saved, too", tabs: ["rules"], within: "#dock", anew: true, prepare: async (page, host) => {
    await typeName("Typed before")(page);
    await host.tell({ server: 0, save: { serverName: "Theirs", map: PADDY, mods: [RED_DRAGON], players: 4, team: 2 } });
    await waitFor("#dock-theirs")(page);
  } },
  { name: "players against AI", all: true, tabs: ["rules"], within: "#head, #rules, #plate", tell: [{ state: "ai" }] },
  { name: "nobody can find it", tell: [{ state: "eugen", players: 2 }], tabs: ["maps"] },
  { name: "the restart was not made", tell: [{ state: "lobby", players: 2, more: { problem: "DepotDownloader exited with status 1.", problem_code: "mod", problem_mod: RAMSTEIN_MOD } }], within: "#slips, #head", tabs: ["mods"] },
  { name: "the settings folder is broken", tell: [{ state: "stopped", more: { problem: "The settings cannot be written.", problem_code: "settings" } }], within: "#slips, #head", tabs: ["maps"] },
  { name: "a refused start", tell: [{ state: "stopped" }], within: "#slips", tabs: ["maps"], prepare: async (page, host) => {
    await host.tell({ server: 0, mood: "refuse" });
    await click(page, "#go-big");
    await waitFor("#slip-close")(page);
    await host.tell({ server: 0, mood: "good" });
  } },
  { name: "a refused restart", tell: [{ state: "lobby" }], within: "#slips", tabs: ["maps"], prepare: async (page, host) => {
    await host.tell({ server: 0, mood: "no_mod" });
    await click(page, "#restart, #restart-plain");
    await waitFor("#slips details")(page);
    await host.tell({ server: 0, mood: "good" });
  } },
  { name: "a refused start on another server", within: "#slips", tabs: ["maps"], prepare: async (page, host) => {
    await typeName("Typed before")(page);
    await host.tell({ server: 2, mood: "refuse" });
    await click(page, `#go-${host.id(2)}`);
    await page.waitForSelector(`#slip-close-${host.id(2)}`);
    await host.tell({ server: 2, mood: "good" });
  } },
  { name: "WARHOST was updated", within: "#slips", tabs: ["rules"], prepare: async (page, host) => {
    await typeName("Typed before")(page);
    await host.tell({ more: { versions: { warhost: "99.0", game: 217301, game_name: "Nemesis #9" } } });
    await waitFor("#slip-reload")(page);
  } },
  { name: "stop, asked", within: "#ask", tabs: ["maps"], prepare: asked("#go-big"), how: ["mouse", "finger", "keys"] },
  { name: "restart, asked", within: "#ask", tabs: ["maps"], prepare: asked("#restart, #restart-plain") },
  { name: "save and restart, asked", within: "#ask", tabs: ["maps"], prepare: inTurn(changed, asked("#dock-go")), wants: CHANGES },
  { name: "a question about computer players", within: "#ask", tabs: ["maps"], tell: [{ state: "ai" }], prepare: asked("#go-big") },
  { name: "the large map", tabs: ["maps"], tell: [{ state: "stopped" }], how: ["mouse", "finger", "keys"], all: true, within: "#large",
    prepare: inTurn(press("#enlarge"), press("[name=large-rule][value=Destruction]")) },
  { name: "Appearance", all: true, within: "#look, #look-open", tabs: ["maps"], prepare: press("#look-open"), how: ["mouse", "finger", "keys"] },
  { name: "More is open", how: ["finger"], within: "#plate", tabs: ["maps"], prepare: press("#facts-toggle") },
  { name: "a search", tabs: ["maps"], within: "#found", prepare: search("jungle") },
  { name: "no map found", tabs: ["maps"], within: "#none", prepare: search("zzzz") },
  { name: "a pack nobody needs and a name that is wrong", within: "#plate", tabs: ["maps"], tell: [{ save: { serverName: "Friday 10v10", map: HESSE, mods: [RED_DRAGON] }, state: "stopped" }], how: ["mouse", "finger", "keys"] },
  { name: "far down among the maps", within: "#head", tabs: ["maps"], tell: [{ state: "crashed" }], down: 1500 },
  { name: "no contact", tabs: ["maps"], within: "#head, #plate, #wall, #dock", lost: true, prepare: async (page) => {
    await page.route("**/api/**", (route) => route.abort());
    await page.waitForFunction(() => /lost contact/.test(document.getElementById("slips").innerText), null, { timeout: 15000 });
  } },
];
// Its slots: a server, an example, one that is free, one whose port is taken, and a server that another container has.
const says = (words) => (page) => page.waitForFunction((text) => new RegExp(text).test(document.getElementById("shut").innerText), words);
const slots = [
  { name: "an empty slot", open: 2, within: "#head, #slips, #shut", tabs: ["maps"], prepare: says("This slot is free"), how: ["mouse", "finger", "keys"] },
  { name: "a slot whose port is taken", open: 3, within: "#head, #slips, #shut", tabs: ["maps"], prepare: says("cannot be used now") },
  { name: "a server that another container has", open: 4, within: "#head, #slips, #shut", tabs: ["maps"], prepare: says("Another container") },
  { name: "the example", open: 1, within: "#head, #slips, #plate", tabs: ["maps"], prepare: waitFor("#slip-name"), how: ["mouse", "finger", "keys"] },
  { name: "the example, after a first Start", open: 1, within: "#go-big", tabs: ["maps"], prepare: inTurn(waitFor("#slip-name"), press("#go-big"), (page) => page.waitForFunction(() => document.activeElement.id === "name-new")) },
  { name: "WARHOST is silent", within: "#head, #slips", tabs: ["maps"], container: [{ mood: "silent" }], unread: true, prepare: (page) => page.waitForFunction(() => /WARHOST does not answer/.test(document.getElementById("slips").innerText), null, { timeout: 20000 }) },
];
const folders = { left_out: [{ port: 20410, folder: "20410/settings" }], strays: [{ folder: "warno-pve", why: "name" }] };
const single = [{ name: "one server", tabs: ["maps"] }, { name: "one server, stopped", tell: [{ state: "stopped" }], within: "#head", tabs: ["maps"] },
  { name: "folders that are not used", container: [{ more: folders }], within: "#slips", tabs: ["maps"], prepare: waitFor("#slip-unused") }];
const old = [{ name: "the folder of one server", container: [{ layout: "one" }], within: "#head, #slips", tabs: ["maps"], prepare: waitFor("#slip-five"), how: ["mouse", "finger", "keys"] }];
const more = [{ name: "another WARHOST container", container: [{ others: ["older"] }], within: "#slips", tabs: ["maps"], prepare: (page) => page.waitForSelector("#slip-others", { timeout: 40000 }) }];
const undrawn = [{ name: "a map that is not drawn yet", within: "#wall li:has(.pair)", tabs: ["maps"], how: ["mouse", "finger", "keys"] }];
const pair = [{ name: "two servers", within: "#head", tabs: ["maps"] }];
const locked = [
  { name: "with a password", within: ".top", tabs: ["maps"] },
  { name: "the sign-in page", gate: true, within: "#gate", tabs: ["maps"], how: ["mouse", "finger", "keys"], prepare: inTurn(press("#signout"), waitFor("#gate:not([hidden])")) },
  { name: "the sign-in page with the password", gate: true, within: "#gate", tabs: ["maps"], how: ["mouse", "finger", "keys"], prepare: inTurn(press("#signout"), waitFor("#gate:not([hidden])"), (page) => page.fill("#pw", "secret")) },
];

// ---------- machines ----------

const SLOTS = [0, 1, 2, 3, 4]; // of a container
const five = { states: ["lobby", "match", "stopped", "failed", "stopped"], step: 0.1 };
// What to start, its scenes, and what they begin with when that is not REST.
const MACHINES = [
  [five, crowd],
  [{ states: ["lobby", "example", "empty", "taken", "held"], step: 0.1 }, slots, ["lobby", "example", "empty", "taken", "held"].map((state, server) => ({ server, state }))],
  [{ states: ["lobby"], step: 0.1 }, single],
  [{ states: ["lobby"], step: 0.1 }, old],
  [{ states: ["lobby"], step: 0.1 }, more],
  [{ states: ["lobby"], step: 0.1 }, undrawn, REST, { gaps: { undrawn: "_3x3_Volcano" } }],
  [{ states: ["lobby", "match"], step: 0.1 }, pair],
  [{ states: ["lobby", "stopped"], password: "secret", step: 0.1 }, locked],
];

// ---------- using one control ----------

const isUp = (state) => ["lobby", "match"].includes(state.state);
// Whether somebody may be in, so that the page has to ask first. As docs/CONTROL.md says.
const hasPeople = (state) => isUp(state) && (state.counts_ai || !state.players_known || state.players > 0);
// On a phone all empty slots share one row. It is about the open one, or else about the first that can be set up.
function portOf(control, open, states) {
  if (!/-free$/.test(control.id)) return +(control.id.match(/-(\d{5})$/)?.[1] || control.tile || open);
  const slots = Object.entries(states).filter(([, { state }]) => state === "empty"), [port] = slots.find(([one]) => +one === open) || slots.find(([, { problem }]) => !problem) || slots[0];
  return +port;
}

// Whether `lobby` has everything `wants` has.
const carries = (lobby, wants) => Object.entries(wants).filter(([field, value]) => JSON.stringify(lobby?.[field]) !== JSON.stringify(value)).map(([field]) => `${field} is ${JSON.stringify(lobby?.[field])}`);

// `asks` has [port, name, body]. A body can be a function of what was typed. With "the changes" the save has to carry what the scene
// wants, or what a fourth entry makes of the words that were typed.
function wrongAsk(asked, asks, scene, used) {
  const said = asked.map(({ port, name, body }) => `${name} to ${port ?? "the page"} ${JSON.stringify(body).slice(0, 90)}`).join(", ") || "nothing";
  if (asked.length !== asks.length) return `it asked ${said}, and not ${asks.map(([port, name]) => `${name} to ${port ?? "the page"}`).join(", ") || "nothing"}`;
  for (const [i, [port, name, wanted, typed]] of asks.entries()) {
    const body = typeof wanted === "function" ? wanted(used) : wanted;
    if (asked[i].port !== port || asked[i].name !== name) return `it asked ${said}, and not ${name} to ${port}`;
    if (body !== "the changes" && JSON.stringify(asked[i].body) !== JSON.stringify(body)) return `${name} said ${JSON.stringify(asked[i].body)}`;
    if (body === "the changes") {
      const missing = carries(asked[i].body.lobby, typed ? typed(used) : scene.wants || {});
      if (asked[i].body.revision !== scene.states[port].revision) return "it did not save on top of the settings it had read";
      if (missing.length) return "the save does not carry the changes: " + missing.join(", ");
    }
  }
  return "";
}

class Visitor {
  constructor(page, host, how) {
    Object.assign(this, { page, host, how, asked: [], trouble: [] });
    page.on("pageerror", (error) => this.trouble.push("script error: " + error.message));
    page.on("request", (request) => {
      const { pathname, port } = new URL(request.url()), found = /^\/api\/(?:s\/(\d+)\/)?([\w-]+)$/.exec(pathname);
      if (request.method() !== "POST" || !found) return;
      const one = { port: found[1] ? +found[1] : null, name: found[2], body: request.postDataJSON() };
      if (+port !== host.port) this.trouble.push(`a request to another page, ${request.url()}`);
      if (one.name === "check_mods") { // the page asks this by itself, about the open server
        if (![this.open, this.pressed].includes(one.port)) this.trouble.push(`check_mods for ${one.port} while ${this.open} is open`);
      } else this.asked.push(one);
    });
  }

  // The scene from its beginning: the servers, a page that knows nothing of before, and what somebody did there.
  async begin(scene, tab) {
    const { page, host } = this;
    this.loads = (this.loads || 0) + 1;
    if (scene.lost) await page.unroute("**/api/**");
    await host.tell({ fresh: true }, ...SLOTS.map((server) => ({ server, fresh: true, ...(server < scene.servers ? scene.rest[server] : { state: "empty" }) })), ...(scene.tell || []).map((wish) => ({ server: 0, ...wish })), ...(scene.container || []));
    this.open = host.id(scene.open || 0);
    const hash = `#${this.open}/${tab}`;
    if (!page.url().startsWith(host.base)) await page.goto(host.base + hash);
    await page.evaluate((to) => {
      const clear = () => { sessionStorage.clear(); localStorage.clear(); };
      clear();
      addEventListener("pagehide", clear); // the old page may still write down its changes
      history.replaceState(null, "", to);
      history.replaceState = () => {}; // and its address
    }, hash);
    await page.reload();
    await page.waitForSelector("#strip, #gate:not([hidden])");
    if (scene.gate || scene.password) {
      if (await page.locator("#gate").isVisible()) {
        await page.fill("#pw", "secret");
        await page.keyboard.press("Enter");
      }
    }
    if (!scene.unread) await page.waitForSelector("body:not(.unread) #strip");
    await page.waitForSelector("#wall[data-complete]", { state: "attached" });
    await this.prepare(scene);
    scene.states = {};
    for (const i of SLOTS) scene.states[host.id(i)] = await host.state(i);
    scene.people = Object.fromEntries(Object.entries(scene.states).map(([port, state]) => [port, hasPeople(state)]));
    this.asked.length = 0;
    this.start = await this.fingerprint();
  }
  async prepare(scene) {
    if (scene.prepare) await scene.prepare(this.page, this.host);
    await this.page.evaluate(async (top) => {
      // What came before is no double tap: neither a press of a script, nor one on the control before this.
      (await import(location.origin + "/js/actions.js")).unhush();
      for (const server of (await import(location.origin + "/js/servers.js")).servers) server.pressedAt = 0;
      scrollTo({ top, behavior: "instant" });
      await new Promise((resolve) => { requestAnimationFrame(() => requestAnimationFrame(resolve)); });
    }, scene.down || 0);
  }
  look() { return this.page.evaluate(look); }
  // What has to be the same again before the next control.
  async fingerprint() {
    const { state, states, names, askKind, picked, said, notice, top, focus, sheets, wrong, largeZones, fields, shownFields, ...rest } = await this.look();
    return Object.entries({ ...rest, ...shownFields }).map(([part, value]) => part + " " + JSON.stringify(value));
  }
  // The quick way back to the beginning, without loading the page again. Only good when the page then looks the same as before.
  async back(scene, tab) {
    await this.page.evaluate(async ([to, port]) => {
      const [actions, { page, servers }, { closePanel }] = await Promise.all([import(location.origin + "/js/actions.js"), import(location.origin + "/js/servers.js"), import(location.origin + "/js/appearance.js")]), by = (id) => document.getElementById(id);
      if (document.activeElement) document.activeElement.blur(); // a number that was typed counts from here on
      by("pw").value = "";
      for (const input of document.querySelectorAll("[name=look-pal][value=signal], [name=look-light][value=device]")) if (!input.checked) input.click();
      if (by("large").open) by("large").close();
      if (page.question) actions.endQuestion();
      closePanel();
      for (const details of document.querySelectorAll("details[open]")) details.open = false;
      if (by("facts").classList.contains("open")) by("facts-toggle").click();
      if (!page.zones) by("zones-on").click();
      by("clear").click();
      for (const server of servers) {
        server.toldExample = false;
        if (server.base) actions.undo(server);
      }
      if (page.current.port !== port) actions.openServer(servers.find((server) => server.port === port));
      by("tab-" + to).click();
      actions.unhush();
      const began = performance.now();
      while (history.state && history.state.layer && performance.now() - began < 500) await new Promise((resolve) => { setTimeout(resolve, 5); });
    }, [tab, this.open]);
    await this.prepare(scene);
    const now = await this.fingerprint();
    if (!this.start) {
      this.start = now;
      return;
    }
    const other = now.filter((part, i) => part !== this.start[i]);
    if (other.length || now.length !== this.start.length) throw new Error("not the same: " + other.join().slice(0, 200) + " | before: " + this.start.filter((part, i) => part !== now[i]).join().slice(0, 200));
  }

  // Uses the control. Returns what is wrong with it, or "".
  async try(control, scene) {
    const { page } = this, name = nameOf(control), promise = PROMISES[name];
    if (!promise) return `nobody has said what "${name}" should do, see promises.mjs`;
    await page.evaluate((isLow) => {
      window.watched.heard.length = 0;
      if (isLow) scrollTo({ top: 1500, behavior: "instant" }); // it leads up to the notices
    }, name === "to-slips");
    this.asked.length = this.trouble.length = 0;
    const before = await this.look(), known = { ...control, port: portOf(control, before.open, scene.states) };
    this.pressed = known.port;
    const { asks, seen, loads } = promise(known, scene, before);
    if (seen(before) && !loads) return "what it should do is there before it is used, so nothing can be seen. Give it a scene in which it matters";
    const loaded = loads && page.waitForEvent("load", { timeout: 5000 }).then(() => "", () => "the page did not load again");
    let used;
    try { used = await use(page, control, this.how); } catch (error) { return "nobody can use it: " + error.message.split("\n").slice(0, 14).join(" ").replace(/\s+/g, " ").slice(0, 500); }
    if (loads && await loaded) return loaded;
    let now;
    const isDone = async () => {
      now = await this.look().catch(() => null); // while another page loads there is nothing to look at
      return now && seen(now, used) && this.asked.length >= asks.length;
    };
    const well = await until(isDone, 5000);
    if (this.trouble.length) return this.trouble.join("; ");
    const wrong = wrongAsk(this.asked, asks, scene, used);
    if (wrong) return wrong;
    if (!well) return `nothing came of it${used == null ? "" : ` (used with ${used})`}. The page has ${JSON.stringify({ ...now, sheets: undefined, fields: undefined })}`;
    // Not stuck: the servers' own buttons work again, and nothing lies over the page that was not there before.
    if (asks.length && !now.gate && !await until(async () => { now = await this.look(); return now.busy <= before.busy; }, 8000)) return "afterwards a Start or Stop button stays off";
    // And the page comes to agree with the server, which takes a look or two. Once for each kind of command is enough.
    const kind = this.how + asks.map(([, what, body]) => what + JSON.stringify(body)).join();
    if (asks.some(([port]) => port) && !agreed.has(kind)) {
      agreed.add(kind);
      const [[port]] = asks, words = { lobby: /^(In lobby|Stops when)/, match: /^(In a match|Stops when)/, stopped: /^Stopped/ };
      const agrees = async () => {
        const { state } = await this.host.state(port - this.host.id(0));
        now = await this.look();
        return words[state]?.test(now.states[port] ?? now.state);
      };
      if (!await until(agrees, 12000)) return `the page never says what the server does. It says ${now.states[port] ?? now.state}`;
    }
    // The name field closes at once, while the save is still on its way. Until its answer is there, "not saved" is true.
    if (asks.some(([, what]) => what === "save") && !await until(async () => { now = await this.look(); return !now.dock; }, 5000)) return "the changes are still called not saved: " + now.dock;
    for (const [port, what, , typed] of asks) {
      const missing = what === "save" ? carries((await this.host.state(port - this.host.id(0))).saved, typed ? typed(used) : scene.wants || {}) : [];
      if (missing.length) return "the server did not get the changes: " + missing.join(", ");
    }
    return this.trouble.concat(this.asked.length > asks.length ? [wrongAsk(this.asked, asks, scene, used)] : []).join("; ");
  }
}

async function until(isDone, patience) {
  for (const began = Date.now(); Date.now() - began < patience;) {
    if (await isDone()) return true;
    await new Promise((resolve) => { setTimeout(resolve, 25); });
  }
  return false;
}

// ---------- which ones ----------

const met = { names: new Set(), ids: new Set(), places: new Set() };
const agreed = new Set();
const isAlone = (control) => LEFT_ALONE.some(([test]) => test(control));

// All of them, or one of each kind. The maps are 120 buttons made in one place: two of each size will do, and pickEvery() looks at all.
// The settings do not ask what the server does. So a scene that is not about them takes a third of them, and the next one another third.
// The same with the tiles: that of the open server and one other.
function choose(controls, scene) {
  const counts = {}, kinds = [], isTurn = (control) => {
    if (control.tile && !scene.all && !scene.within && ![0, 1 + scene.turn % 4].includes(control.tile - scene.first)) return false;
    if (scene.all || scene.within || control.map || !control.pane) return true;
    if (!kinds.includes(nameOf(control))) kinds.push(nameOf(control));
    return (kinds.indexOf(nameOf(control)) + scene.turn) % 3 === 0;
  };
  const most = (control) => control.map ? scene.all ? 2 : 1 : scene.all ? 999 : 1;
  return controls.filter((control) => {
    if (isAlone(control) || !isTurn(control)) return false;
    const kind = nameOf(control) + (control.map && scene.all ? control.words.slice(0, 3) : "") + (/^(go|srv|slip-\w+)-(\d|free)/.test(control.id) ? control.id : "");
    counts[kind] = (counts[kind] || 0) + 1;
    return counts[kind] <= most(control);
  });
}

// Every button of the wall picks its own map. By script, because a hand has used some of each size.
async function pickEvery() {
  const { page } = await import(location.origin + "/js/servers.js"), { mapOf } = await import(location.origin + "/js/catalog.js"), wrong = [], buttons = [...document.querySelectorAll("#wall [data-id]")];
  for (const button of buttons) {
    button.click();
    const map = mapOf(button.dataset.id), marked = document.querySelectorAll("#wall [aria-pressed=true]"), said = button.getAttribute("aria-label") || button.innerText;
    if (page.current.draft.map !== map.id || marked.length !== 1 || marked[0] !== button || !said.includes(map.name) || document.getElementById("plate-name").textContent !== map.name) wrong.push(`the map ${button.dataset.id} on the wall picks ${page.current.draft.map}`);
  }
  return buttons.length < 100 ? ["the wall has only " + buttons.length + " maps"] : wrong;
}

async function play(visitor, scene, tabs, faults, note) {
  const { page } = visitor;
  let count = 0;
  const again = async (tab, isStale) => {
    if (!isStale && !scene.anew) {
      try { return await visitor.back(scene, tab); } catch (error) { if (process.env.CONTROLS_WHY) console.log(`      ${scene.name}, ${tab}: ${error.message}`); }
    }
    return visitor.begin(scene, tab);
  };
  await visitor.begin(scene, tabs[0]);
  let isStale = false, isUntouched = true;
  for (const tab of tabs) {
    if (tab !== tabs[0]) {
      visitor.start = null; // another tab has another beginning
      await again(tab, isStale);
    }
    isUntouched = true;
    isStale = false;
    const within = scene.within || (tab === tabs[0] ? "body" : "#table");
    const find = async () => choose(await list(page, within), scene);
    let controls = await find();
    if (!controls.length && scene.within) { // on a busy machine the server can seem silent, and then a question goes away
      const { state, slips } = await visitor.look();
      note(`${scene.name}, ${tab}: prepared twice, because the page said ${state} ${slips}`);
      await visitor.begin(scene, tab);
      controls = await find();
    }
    for (const control of controls) {
      if (!isUntouched) await again(tab, isStale);
      const wrong = await visitor.try(control, scene).catch((error) => error.message);
      if (wrong) faults.push(`${scene.name}, ${tab}, ${control.key} "${control.words.slice(0, 50)}": ${wrong}`);
      // Whatever a server was told, and any other surprise, needs a new page. Everything else is undone in place.
      isUntouched = false;
      isStale = Boolean(wrong || visitor.asked.length || !page.url().startsWith(visitor.host.base));
      count += 1;
      met.names.add(nameOf(control));
      met.ids.add(control.id);
      for (const place of control.born) met.places.add(place);
    }
  }
  if (!count) faults.push(`${scene.name}: there was nothing to use`);
  if (scene.all && !scene.within) {
    visitor.start = null;
    await again("maps", isStale);
    faults.push(...await page.evaluate(pickEvery));
  }
  return count;
}

// ---------- the other way round ----------

// Everything in the source that makes a control: h("button", ...), and the short names some files have for that.
const MAKERS = /(?<![\w.]|function )(?:h\("(?:button|a|input|select|textarea|summary)"|(?:button|link|radios|restartButton|details)\()/g;
function placesInTheSource() {
  const found = [];
  for (const file of fs.readdirSync(path.join(webui, "js"))) {
    for (const [i, line] of fs.readFileSync(path.join(webui, "js", file), "utf8").split("\n").entries()) {
      for (const { index } of line.replace(/^\s*\/\/.*| \/\/ .*/, "").matchAll(MAKERS)) {
        if (/^h\("textarea", \{[^}]*readOnly: true/.test(line.slice(index))) continue; // a text to copy
        found.push({ place: `${file}:${i + 1}:${index + 1}`, text: line.slice(index, index + 70) });
      }
    }
  }
  return found;
}
const idsInTheSource = () => [...fs.readFileSync(path.join(webui, "index.html"), "utf8").matchAll(/<(?:button|input|select|a|textarea)\b[^>]*?\bid="([^"]+)"/g)].map(([, id]) => id);

// ---------- run ----------

// CONTROLS_ONLY="a match" plays only the scenes with these words, and says how long each took.
const ONLY = process.env.CONTROLS_ONLY && new RegExp(process.env.CONTROLS_ONLY);

// Which scenes one job plays. The jobs run beside each other, so the long ones are split.
const SHARES = 3;
export const parts = ["mouse", "finger"].flatMap((how) => [...Array.from({ length: SHARES }, (_, share) => `${how} ${share + 1}`), `${how} others`]).concat("keys 1", "keys others");
const waiting = new Set(parts);
const canCome = (scene, how) => (scene.how || ["mouse", "finger"]).includes(how);

export async function controls({ machine, open, ok, note, part }) {
  const [how, share] = part.split(" "), faults = [], screen = how === "finger" ? "phone" : "desk";
  let count = 0, scenes = 0;
  for (const [options, all, rest = REST, special = {}] of share === "others" ? MACHINES.slice(1) : MACHINES.slice(0, 1)) {
    const mine = all.filter((scene) => canCome(scene, how) && (!ONLY || ONLY.test(scene.name))).filter((_, i) => share === "others" || how === "keys" || i % SHARES === share - 1);
    if (!mine.length) continue;
    const host = await machine(options), page = await open(host, screen, { ...special, ready: options.password ? "#gate:not([hidden])" : undefined });
    await page.context().addInitScript(watchFromTheStart);
    const visitor = new Visitor(page, host, how);
    for (const one of mine) {
      const scene = { ...one, turn: all.indexOf(one), first: host.id(0), servers: options.states.length, rest, password: options.password, packs: PACK_NAMES }, began = Date.now(), before = [count, visitor.loads || 0];
      // On a phone the first scene has every setting of the three tabs. The others look only at what depends on the state.
      count += await play(visitor, scene, scene.tabs || (how === "finger" && !scene.all ? ["maps"] : TABS), faults, note);
      scenes += 1;
      if (ONLY || process.env.CONTROLS_WHY) note(`${scene.name}: ${((Date.now() - began) / 1000).toFixed(1)} s, ${count - before[0]} controls, ${visitor.loads - before[1]} loads`);
    }
    await page.context().close();
    await host.end();
  }
  if (!scenes) return;
  const by = { mouse: "with a mouse", finger: "with a finger on a phone", keys: "with the keyboard" }[how];
  ok(`${by}: each of ${count} controls in ${scenes} states does what it says, and nothing else`, !faults.length, faults.join("\n      "));
  waiting.delete(part);
  if (waiting.size || ONLY || !isChromium) return; // the others write the places in the source in another way
  const unmet = [...placesInTheSource().filter(({ place }) => !met.places.has(place)).map(({ place, text }) => `webui/js/${place} ${text}`), ...idsInTheSource().filter((id) => !met.ids.has(id)).map((id) => `index.html #${id}`)];
  ok("every control in the source was used in at least one state", !unmet.length, unmet.join("\n      ") + "\n      Add a scene to tests/ui/controls.mjs in which it is on the page, and a promise to promises.mjs.");
  const unused = Object.keys(PROMISES).filter((name) => !met.names.has(name));
  ok("every promise belongs to a control that is still there", !unused.length, unused.join(", "));
}

const { groups: PACKS } = JSON.parse(fs.readFileSync(path.join(webui, "scenarios.json"), "utf8"));
const PACK_NAMES = Object.fromEntries(PACKS.filter(({ modList }) => modList).map(({ modList, name }) => [modList.split("/")[0], name.replace(/ map pack$/, "").replace(/ 1\.0$/, "")]));
