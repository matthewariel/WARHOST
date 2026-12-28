// What every control of the page promises to whoever uses it. controls.mjs holds the page to it.
// A new control needs a name in nameOf() and a promise in PROMISES. The words on a button say what it does, so most of the
// buttons that talk to a server share one list by their words.

// Runs inside the page: what a person can see and hear of it now.
export function look() {
  const by = (id) => document.getElementById(id), seen = (el) => Boolean(el) && el.checkVisibility();
  const words = (el) => seen(el) ? el.innerText.replace(/\s+/g, " ").trim() : "";
  const inView = (el) => { const box = el.getBoundingClientRect(); return seen(el) && box.top >= -1 && box.top < innerHeight - 40; };
  const shown = [...document.querySelectorAll("#wall li:not([hidden]) [data-id]:not([hidden])")], root = document.documentElement;
  const open = document.querySelector(".tile.current .t-open"), focused = document.activeElement; // on a phone the row of all empty slots has no port
  const valuesOf = (test) => Object.fromEntries([...document.querySelectorAll("input, select, textarea")].filter(test).map((el) => [el.id || el.name + "=" + el.value, /radio|checkbox/.test(el.type) ? el.checked : el.value]));
  return {
    at: location.href, open: open && +open.id.slice(4) || +location.hash.slice(1).split("/")[0], tab: document.querySelector("[role=tab][aria-selected=true]")?.id.slice(4) || "",
    heading: words(by("srv-name")), states: Object.fromEntries([...document.querySelectorAll(".tile")].map((tile) => [tile.querySelector(".t-open").id.slice(4), words(tile.querySelector(".t-state"))])),
    state: words(by("srv-state")) + " " + words(by("srv-state-sub")), names: Object.fromEntries([...document.querySelectorAll(".tile")].map((tile) => [tile.querySelector(".t-open").id.slice(4), tile.querySelector(".t-name b").textContent])),
    ask: words(by("ask")), askKind: words(by("ask-now")), panel: seen(by("look")), large: by("large")?.open ? words(by("large")) : "", dock: words(by("dock")), list: Boolean(document.querySelector("#dock .all")),
    conflict: Boolean(by("dock-mine")), slips: words(by("slips")), memos: words(by("plate-memos")), shut: words(by("shut")), said: window.watched.heard.join(" "), gate: seen(by("gate")), wrong: words(by("pw-err")),
    sheet: words(by("plate-name")) + ", " + words(by("plate-meta")), zones: document.querySelectorAll("#plate-map .z-line").length, largeZones: document.querySelectorAll("#large .z-line").length,
    facts: seen(by("facts")), top: Math.round(scrollY), notice: Boolean(by("slips")?.firstElementChild) && inView(by("slips").firstElementChild), focus: focused === document.body ? "" : focused.id || focused.dataset.id || focused.getAttribute("aria-label") || focused.localName,
    look: { palette: root.dataset.palette, light: root.dataset.light || "dark", theme: root.dataset.theme },
    picked: shown.find((one) => one.getAttribute("aria-pressed") === "true")?.dataset.id || "", maps: shown.length, all: document.querySelectorAll("#wall [data-id]").length,
    sheets: shown.map((one) => { const item = one.closest("li"); return { id: one.dataset.id, size: item.querySelector(".m-top b").textContent, name: item.querySelector(".m-name").textContent, from: item.querySelector(".m-foot .series").textContent }; }),
    fields: valuesOf(() => true), shownFields: valuesOf(seen),
    decks: document.querySelectorAll(".deck").length, details: document.querySelectorAll("details[open]").length, busy: [...document.querySelectorAll("#go-big, .tile .go:not([hidden])")].filter((el) => el.disabled).length,
  };
}

const slip = (id) => id.replace(/-(\d{4,}|free)$/, "");
// The name of a control: the same one for all that do the same thing.
export function nameOf({ id, tag, type, name, said, words, map, inside, value }) {
  if (map) return "a map";
  if (/^(go|srv|slip-close|slip-open)-(\d+|free)$/.test(id)) return slip(id);
  if (/^mod-\d+$/.test(id)) return "mod";
  if (/^(dname|code|diff)-\d+$/.test(id)) return "deck " + id.split("-")[0];
  if (id) return id;
  if (name.startsWith("pol-")) return "updates of a mod";
  if (/^(f|look|r|large)-/.test(name) && type === "radio") return name;
  if (/^(More|Fewer): /.test(said)) return said;
  if (/^Remove deck/.test(said)) return "remove a deck";
  if (tag === "summary") return "details";
  if (type === "submit" && /Sign in/.test(words)) return "sign in";
  if (/^See its \d+ maps/.test(words)) return "maps of a mod";
  if (inside === "memo") return words.startsWith("Rename to") ? "memo rename" : words.startsWith("Switch it off") ? "memo off" : "memo " + words;
  return `${tag} ${said || words || value}`;
}

// ---------- the buttons that talk to a server ----------

const isMoving = (now, port, pattern) => pattern.test(now.states[port] ?? now.state);
const GOING_UP = /^(Starting|In lobby)/, GOING_DOWN = /^Stopp/;
const start = (port) => ({ asks: [[port, "start", {}]], seen: (now) => isMoving(now, port, GOING_UP) });
const stop = (port) => ({ asks: [[port, "stop", { when: "now" }]], seen: (now) => isMoving(now, port, GOING_DOWN) && !now.ask });
const restart = (port, before) => ({ asks: [[port, "restart", {}]], seen: (now) => isMoving(now, port, /^(Stopp|Starting)/) && !now.ask || now.slips !== before.slips && isMoving(now, port, /^In lobby/) });
const question = (kind) => ({ asks: [], seen: (now) => now.ask && now.askKind === kind && now.focus === "ask-title" });
const saves = (port, more = []) => [[port, "save", "the changes"], ...more];
const toTheName = { asks: [], seen: (now) => now.focus === "name-new" };

function command(words, port, scene, before) {
  const people = scene.people[port], waits = /restarts? (once|when) everyone/i;
  switch (words) {
    // Nobody finds a server that is called like the example, so its first Start leads to the name.
    case "Start": return scene.states[port].example && !/press Start again/.test(before.slips) ? toTheName : start(port);
    case "Start again": case "Start it now": return start(port);
    case "Set up": return { asks: [[port, "create", {}]], seen: (now) => isMoving(now, port, /^Stopped/) && now.open === port && !now.shut };
    case "Save and start": return { asks: saves(port, [[port, "start", {}]]), seen: (now) => isMoving(now, port, GOING_UP) && !now.dock };
    case "Switch it off and start": case "Switch it off, save and start": return { asks: saves(port, [[port, "start", {}]]), seen: (now) => isMoving(now, port, GOING_UP) && !now.dock };
    case "Keep running": return { asks: [[port, "keep_running", {}]], seen: (now) => !/when everyone has left/.test(now.state) && isMoving(now, port, /^In /) };
    case "Call it off": return { asks: [[port, "keep_running", {}]], seen: (now) => before.slips !== now.slips && !waits.test(now.slips) };
    case "Stop": return people ? question("Stop now") : stop(port);
    case "Stop now": case "Leave it off": return stop(port);
    case "Restart": case "Restart this server": return people ? question("Restart now") : restart(port, before);
    case "Restart now": return people && !before.ask ? question("Restart now") : restart(port, before);
    case "Save and restart": return people ? question("Save and restart now") : { asks: saves(port, [[port, "restart", {}]]), seen: (now) => !now.dock };
    case "Save and restart now": return { asks: saves(port, [[port, "restart", {}]]), seen: (now) => !now.dock && !now.ask };
    case "Stop when everyone has left": return { asks: [[port, "stop", { when: "empty" }]], seen: (now) => !now.ask && /when everyone has left/.test(now.state) };
    case "Restart when everyone has left": return { asks: before.askKind.startsWith("Save") ? saves(port, [[port, "restart", { when: "empty" }]]) : [[port, "restart", { when: "empty" }]],
      seen: (now) => !now.ask && /restarts once everyone has left/.test(now.slips) };
    default: return null;
  }
}
const byWords = (control, scene, before) => command(control.words, control.port, scene, before);

// ---------- everything else ----------

const only = (seen) => ({ asks: [], seen });
const field = (control) => control.id || control.name + "=" + control.value;
const isChosen = (control, more = () => true) => only((now, used) => now.fields[field(control)] === true && more(now, used));
// The save bar names the first change, and only counts the others.
const inDock = (now, before, text) => before.dock ? Boolean(now.dock) : now.dock.includes(text);
// A match rule: the choice is marked, and the save bar says what changed.
const rule = (label) => (control, scene, before) => isChosen(control, (now) => inDock(now, before, label + ":"));
const deck = (control, scene, before) => only((now, used) => now.fields[control.id] === used && inDock(now, before, "AI decks: "));
const steps = (id) => (control, scene, before) => {
  const by = control.said.startsWith("More") ? 1 : -1;
  return only((now) => +now.fields[id] === +before.fields[id] + by && now.dock);
};
const listed = (test) => only((now) => now.maps > 0 && now.maps < now.all && now.sheets.every(test));
const allMaps = only((now) => now.maps === now.all && !now.fields.q);
const PACKS = { base: "Base game" };
const inPack = (value, scene) => value === "all" ? allMaps : listed((sheet) => sheet.from === (PACKS[value] || scene.packs[value]) || (value !== "base" && sheet.from === "Its own pack"));
const gone = (part) => only((now) => !now[part]);

export const PROMISES = {
  // The top
  "look-open": (_, scene, before) => only((now) => now.panel !== before.panel),
  "look-light": (control) => isChosen(control, (now) => now.look.light === control.value && (control.value === "device" || now.look.theme === control.value)),
  "look-pal": (control) => isChosen(control, (now) => now.look.palette === control.value),
  signout: (control) => ({ asks: [[null, "sign-out", {}]], seen: (now) => now.gate && now.focus === "pw" }),
  "sign in": (_, scene, before) => before.fields.pw ? { asks: [[null, "sign-in", { password: before.fields.pw }]], seen: (now) => before.fields.pw === "secret" ? !now.gate && now.heading : /not the password/.test(now.wrong) }
    : only((now) => /Type your password/.test(now.wrong) && now.focus === "pw"),
  pw: () => only((now, used) => now.fields.pw === used),

  // Tiles and strip
  srv: (control, scene, before) => only((now) => now.open === control.port && now.heading === (scene.states[control.port].state === "empty" ? "Empty slot" : before.names[control.port]) && /Showing /.test(now.said)),
  go: byWords, "go-big": byWords, restart: byWords, "stop-now": byWords, "stop-now-s": byWords, "stop-trying": byWords, "restart-plain": byWords, "set-up": byWords,
  "all-five": (_, scene, before) => only((now) => now.top === 0 && now.focus === (before.open in before.names ? "srv-" + before.open : "srv-free")),
  "to-slips": () => only((now) => now.notice),
  // The name at the top. The tick saves the name and leaves the other changes alone, the cross brings back the one from before.
  "name-edit": () => toTheName,
  // Typed and finished with Enter, which is the tick.
  "name-new": (control) => ({ asks: [[control.port, "save", "the changes", (used) => ({ serverName: used })]], seen: (now) => now.focus === "name-edit" && !("name-new" in now.shownFields) && now.said.includes("Server name saved.") }),
  "name-keep": (control, scene, before) => ({ asks: /Server name:/.test(before.dock) ? saves(control.port) : [], seen: (now) => now.focus === "name-edit" && !("name-new" in now.shownFields) }),
  "name-drop": () => only((now) => now.focus === "name-edit" && !("name-new" in now.shownFields) && !now.dock.includes("Server name:")),

  // Notices
  "slip-start": byWords, "slip-off": byWords, "slip-fix": byWords, "slip-restart": byWords, "slip-restart-e": byWords, "slip-later": byWords, "slip-keep": byWords,
  "slip-close": (_, scene, before) => only((now) => now.slips !== before.slips),
  "slip-open": (control) => only((now) => now.open === control.port),
  "slip-name": () => toTheName,
  // Closed for good, and only this one.
  ...Object.fromEntries([["five", "room for five"], ["others", "more WARHOST containers"], ["unused", "Not every server"]].map(([id, title]) => ["slip-" + id, () => only((now) => !now.slips.includes(title) && now.focus === "srv-name")])),
  "slip-reload": () => ({ ...only((now) => now.dock && /^Typed before/.test(now.fields["r-serverName"])), loads: true }),
  details: (_, scene, before) => only((now) => now.details === before.details + 1),

  // The question
  "ask-later": byWords, "ask-now": byWords, "ask-no": () => gone("ask"),

  // The server's own sheet. The first two are kept at once, and never touch the save bar.
  nickname: (control, scene, before) => ({ asks: [[control.port, "about", (used) => ({ nickname: used })]], seen: (now, used) => now.heading === used && now.names[control.port] === used && /Nickname saved\./.test(now.said) && now.dock === before.dock }),
  "auto-start": (control, scene, before) => ({ asks: [[control.port, "about", { auto_start: !control.checked }]], seen: (now) => now.fields["auto-start"] === !control.checked && now.said.includes("Auto start is " + (control.checked ? "off." : "on.")) && now.dock === before.dock }),
  enlarge: (_, scene, before) => only((now) => now.large.includes(before.sheet.split(",")[0])),
  "zones-on": (_, scene, before) => only((now) => Boolean(now.zones) !== Boolean(before.zones)),
  "facts-toggle": (_, scene, before) => only((now) => now.facts !== before.facts),
  "memo rename": (control) => only((now) => now.dock.includes("Server name: " + control.words.slice(11, -1))),
  "memo off": (_, scene, before) => only((now) => now.memos !== before.memos && inDock(now, before, ": off")),
  copy: () => only((now) => /Copied/.test(now.memos) || "Join instructions" === now.focus),

  // The large view
  "large-close": () => gone("large"), large: () => gone("large"),
  "large-zones": (_, scene, before) => only((now) => Boolean(now.largeZones) !== Boolean(before.largeZones)),
  "large-rule": (control) => isChosen(control, (now) => now.large.includes(", " + control.value) || now.large.includes(" " + control.value + ".")),
  "large-pick": (control) => only((now) => !now.large && /Map:/.test(now.dock) && now.sheet.includes(control.words.replace("Pick ", ""))),

  // Tabs and maps
  "tab-maps": () => only((now) => now.tab === "maps" && now.maps && /\/maps$/.test(now.at)), "tab-mods": () => only((now) => now.tab === "mods" && /\/mods$/.test(now.at)),
  "tab-rules": () => only((now) => now.tab === "rules" && /\/rules$/.test(now.at)),
  q: () => listed((sheet) => /Jungle/.test(sheet.name)),
  "f-size": (control) => control.value === "all" ? allMaps : listed((sheet) => sheet.size === control.value),
  "f-rule": (control) => control.value === "all" ? allMaps : only((now) => now.maps > 0 && now.maps < now.all && now.fields[field(control)] === true),
  "f-src": (control, scene) => control.tag === "select" ? { asks: [], seen: (now, used) => inPack(used, scene).seen(now) } : inPack(control.value, scene),
  clear: () => only((now) => allMaps.seen(now) && now.focus === "q"), "none-clear": () => only((now) => allMaps.seen(now) && now.focus === "q"),
  "a map": (control) => only((now) => now.picked === control.map && / picked\./.test(now.said) && (now.dock || /That is the saved map/.test(now.said))),

  // Mods
  mod: (control, scene, before) => only((now) => now.fields[control.id] !== before.fields[control.id] && now.dock && / is (on|off)\./.test(now.said)),
  "updates of a mod": (control) => only((now) => (control.words === "Keep up to date" ? / is kept up to date\./ : / stays on version \d+\./).test(now.said) && Boolean(now.dock)),
  "maps of a mod": (control) => only((now) => now.tab === "maps" && now.maps === +control.words.match(/\d+/)[0] && now.fields["f-src"] === control.mod && now.focus === "tab-maps"),

  // Match rules
  "r-serverName": (_, scene, before) => only((now, used) => now.fields["r-serverName"] === used && inDock(now, before, "Server name: " + used)),
  "r-setup": rule("Who plays"), "r-gameType": rule("Sides"), "r-incomeRate": rule("Income"), "r-scoreLimit": rule("Score limit"), "r-timeLimit": rule("Time limit"), "r-upkeep": rule("Command and control"),
  "r-initMoney": (_, scene, before) => only((now, used) => now.fields["r-initMoney"] === used && inDock(now, before, "Starting points: ")),
  ...Object.fromEntries([["players", "Max players"], ["team", "Team size"], ["minPlayers", "Min players"]].flatMap(([id, label]) => [
    ["More: " + label, steps("r-" + id)], ["Fewer: " + label, steps("r-" + id)], ["r-" + id, () => only((now, used) => now.fields["r-" + id] === used && now.dock)]])),
  "r-humanSide": rule("People play"),
  "add-deck": (_, scene, before) => only((now) => now.decks === before.decks + 1 && /^dname-/.test(now.focus)),
  "remove a deck": (_, scene, before) => only((now) => now.decks === before.decks - 1 && /Deck removed/.test(now.said)),
  "deck dname": deck, "deck code": deck, "deck diff": deck,

  // The save bar
  "dock-save": (control) => ({ asks: saves(control.port), seen: (now) => !now.dock }),
  "dock-go": byWords,
  "dock-undo": () => gone("dock"),
  "dock-fit": () => only((now) => !/Make it fit/.test(now.dock) && now.dock),
  "dock-all": (_, scene, before) => only((now) => now.list !== before.list),
  "dock-name": (_, scene, before) => only((now) => now.fields["dock-name"] !== before.fields["dock-name"]),
  "dock-mine": () => only((now) => !now.conflict && now.dock), "dock-theirs": () => only((now) => !now.dock && !now.conflict),
};

// Not used on purpose, each with its reason.
export const LEFT_ALONE = [
  [(control) => control.off, "it says itself that it cannot be used now"],
  [(control) => control.type === "radio" && control.checked || control.selected, "the choice or the tab that is chosen already"],
  [(control) => control.readOnly, "a text to copy, there only when the browser refuses to do it"],
];
