// Puts the page together: builds every part once, and draws again whenever there is news. Each part only touches the page
// where something is different, so an idle page costs next to nothing.
import { byId, calmMotion, h, phone, say } from "./dom.js";
import { file, get } from "./api.js";
import { mapLine, mapOf, onGround, readCatalog, readSheets } from "./catalog.js";
import { endQuestion, goToName, onChange, openServer, press, stopNow, unhush, wantRestart } from "./actions.js";
import { buildAddress, readAddress, trackLayers, writeAddress } from "./address.js";
import { buildAppearance, closePanel, isPanelOpen } from "./appearance.js";
import { buildLarge, openLarge } from "./large.js";
import { buildMods, renderMods } from "./mods.js";
import { buildNaming, renderNaming } from "./naming.js";
import { renderNotices } from "./notices.js";
import { buildPlate, redrawPlate, renderPlate } from "./plate.js";
import { renderQuestion } from "./question.js";
import { buildRules, renderRules } from "./rules.js";
import { buildSaveBar, renderSaveBar } from "./savebar.js";
import { aboutOf, begin, changesOf, isClosed, isEmpty, isUp, keepDrafts, lookAt, nameOf, onNews, page, saved, servers, setUp, signOut } from "./servers.js";
import { pickMap } from "./settings.js";
import { buildGate, rememberHost, showGate } from "./signin.js";
import { buildStrip, renderStrip } from "./strip.js";
import { buildTiles, renderTiles, tileOf } from "./tiles.js";
import { buildWall, heldStill, renderWall, showPack } from "./wall.js";
import { wordsOf } from "./words.js";

const TABS = { maps: "Maps", mods: "Mods", rules: "Match rules" };

// ---------- drawing ----------

let listsAreRead = false, listsFailed = false;
function render() {
  if (page.signedOut) {
    showGate();
    return;
  }
  if (!servers.length || !listsAreRead) {
    showWaiting();
    return;
  }
  if (!page.current) {
    // Unless the address names one, a server that runs is on show, or the first that is set up.
    page.current = servers.find(isUp) || setUp().find((server) => !isClosed(server)) || setUp()[0] || servers[0];
    readAddress();
    lookAt(page.current);
  }
  byId("waiting").hidden = true;
  if (byId("head").hidden) {
    // The servers and their buttons first, everything else one frame later. On a phone that is a good part of a second.
    byId("head").hidden = false;
    document.body.classList.add("unread");
    renderTiles();
    renderStrip();
    requestAnimationFrame(() => setTimeout(render));
    return;
  }
  byId("room").hidden = false;
  holdStill(draw);
  announce();
  hangWall();
  trackLayers();
  writeAddress();
  keepDrafts();
  rememberHost();
}

function draw() {
  byId("signout").hidden = !page.password;
  document.body.classList.toggle("waking", page.waking);
  document.body.classList.toggle("unread", !page.current.base && !isEmpty(page.current) && !isClosed(page.current)); // its settings are still on their way
  renderTiles();
  renderStrip();
  renderNaming();
  renderNotices();
  renderPlate();
  renderTabs();
  if (page.tab === "maps") renderWall();
  if (page.tab === "mods") renderMods();
  if (page.tab === "rules") renderRules();
  renderSaveBar();
  renderQuestion();
}

// Notices and notes come and go above the maps. For somebody who is down among them, nothing may move. Whoever sees the
// beginning of the tabs still sees the notice come. The browser's own way (overflow-anchor) hides it, so that is off in app.css.
let heldServer = null;
function holdStill(change) {
  const table = byId("table"), before = table.getBoundingClientRect().top, isAmong = !table.hidden && before < byId("strip").getBoundingClientRect().bottom - 60;
  change();
  if (isAmong && heldServer === page.current && !table.hidden) {
    const by = table.getBoundingClientRect().top - before;
    if (Math.abs(by) > 1) scrollBy({ top: by, behavior: "instant" });
  }
  heldServer = page.current;
}

// Before the very first answer. Said only when it takes long enough to wonder.
function showWaiting() {
  byId("waiting").hidden = !page.lost && !listsFailed;
}

function renderTabs() {
  const changes = changesOf(page.current);
  for (const [tab, name] of Object.entries(TABS)) {
    const button = byId("tab-" + tab), count = changes.filter((change) => change.tab === tab).length, now = name + count;
    button.setAttribute("aria-selected", String(tab === page.tab));
    button.tabIndex = tab === page.tab ? 0 : -1;
    byId("view-" + tab).hidden = tab !== page.tab;
    if (button.dataset.now === now) continue;
    button.dataset.now = now;
    button.replaceChildren(name, ...(count ? [h("span", { class: "new" }, h("i"), String(count), h("span", { class: "sr" }, " not saved"))] : []));
  }
}

// A screen reader hears when a server goes from one state to the next. Minutes and seats alone are not news, and neither is that all
// of them are silent or back: the notice says that once.
const heard = new Map();
function announce() {
  for (const server of servers) {
    const { word, long } = wordsOf(server), now = word + (word === "In a match" ? "" : long), before = heard.get(server.port), whose = server === page.current ? "" : nameOf(server) + ": ";
    heard.set(server.port, now);
    if (before && before !== now && !/^(Asking|No contact|No answer)/.test(before) && (word !== "No answer" || !whose)) say(whose + word + (long ? ". " + long : "") + ".");
    if (server.justSaved) say(whose + (server.justSaved === "nickname" ? "Nickname saved." : "Auto start is " + (aboutOf(server).auto_start ? "on." : "off.")));
    server.justSaved = "";
  }
}

// ---------- tabs ----------

function setTab(tab, focus) {
  page.tab = tab;
  render();
  if (focus) byId("tab-" + tab).focus({ preventScroll: true });
  const top = byId("table").getBoundingClientRect().top + scrollY - byId("strip").offsetHeight - 14;
  if (scrollY > top) scrollTo({ top });
}

function buildTabs() {
  const all = Object.keys(TABS), step = { ArrowRight: 1, ArrowLeft: all.length - 1 };
  for (const tab of all) byId("tab-" + tab).addEventListener("click", () => setTab(tab));
  document.querySelector(".tabs").addEventListener("keydown", (e) => {
    if (!step[e.key]) return;
    e.preventDefault();
    setTab(all[(all.indexOf(page.tab) + step[e.key]) % all.length], true);
  });
}

// ---------- maps ----------

function pick(map) {
  const server = page.current;
  if (!server.base) return;
  heldStill(map, () => {
    const pack = pickMap(server.draft, server.base, map);
    Object.assign(server, { modSaid: null, rename: true });
    render();
    measureSaveBar();
    say(map.name + ", " + mapLine(map) + " picked." + (pack ? " The " + map.from + " is now on." : "") + (map.id === server.base.map ? " That is the saved map." : " Not saved yet."));
  });
}

// ---------- sizes other parts depend on ----------

const measureSaveBar = () => document.documentElement.style.setProperty("--dock-h", (byId("dock").hidden ? 0 : byId("dock").offsetHeight) + "px");
function watchSizes() {
  new ResizeObserver(measureSaveBar).observe(byId("dock"));
  for (const [name, id] of [["--strip-now", "strip"], ["--nav-now", "tiles"]]) {
    new ResizeObserver(() => { document.documentElement.style.setProperty(name, byId(id).offsetHeight + "px"); }).observe(byId(id));
  }
  new IntersectionObserver((entries) => byId("head").classList.toggle("stuck", !entries.at(-1).isIntersecting)).observe(byId("tiles"));
}

// ---------- begin ----------

function build() {
  buildTiles(openServer, press, goToName);
  buildStrip({ press, stopNow, restart: wantRestart });
  buildNaming(render);
  buildPlate(render, () => {
    openLarge({ onPick: pick, onZones: render });
    trackLayers();
  });
  buildLarge(trackLayers);
  buildMods(render, (pack) => {
    showPack(pack);
    setTab("maps", true);
  });
  buildRules(render);
  buildSaveBar(render);
  buildTabs();
  buildAppearance(trackLayers);
  buildGate();
  buildAddress({
    render,
    isOnTop: () => Boolean(page.question) || byId("large").open || isPanelOpen(),
    closeTop() {
      if (byId("large").open) byId("large").close();
      closePanel();
      if (page.question) endQuestion();
      unhush();
    },
  });
  byId("signout").addEventListener("click", signOut);
  byId("all-five").addEventListener("click", () => {
    scrollTo({ top: 0, behavior: calmMotion.matches ? "instant" : "smooth" });
    tileOf(page.current).focus({ preventScroll: true });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !page.question || byId("large").open) return;
    endQuestion();
    unhush();
  });
  phone.addEventListener("change", () => {
    redrawPlate();
    render();
  });
  onGround(render);
  onChange(render);
  onNews(render);
  watchSizes();
}

async function hello() {
  try {
    const answer = await get("/api/hello");
    Object.assign(page, { password: answer.password, version: answer.warhost });
    byId("wh-version").textContent = answer.warhost;
    render();
  } catch (e) {
    setTimeout(hello, 3000);
  }
}

// The wall is the largest part, so the servers and their buttons are painted first.
let wallHangs = false;
function hangWall() {
  if (wallHangs) return;
  wallHangs = true;
  const { map, combatRule } = saved(page.current);
  requestAnimationFrame(() => setTimeout(() => buildWall(pick, mapOf(map, combatRule).size)));
}

// Without maps/ every map is a sketch. A list that got lost on the way is asked for again, because nothing can be shown without it.
async function readLists() {
  const none = (trouble) => {
    if (trouble.code !== "not_found") throw trouble;
    return null;
  };
  try {
    const [catalog, sheets] = await Promise.all([file("/scenarios.json"), file("/maps/index.json").catch(none)]);
    readCatalog(catalog);
    readSheets(sheets);
    listsAreRead = true;
  } catch (e) {
    listsFailed = true;
    setTimeout(readLists, 2000);
  }
  render();
}

// The servers are asked for while the lists are on their way.
build();
hello();
begin();
readLists();

