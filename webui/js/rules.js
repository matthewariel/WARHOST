// The Match rules tab: one title block, two columns. Label and hint share a line, and the control fills its cell.
import { byId, h, plural, radios, ruleMark, say, setText, sideMark } from "./dom.js";
import { mapOf } from "./catalog.js";
import { MONEY, NAME_LIMIT, RULES, SETUPS, againstAi, aiPlayers, choiceName, choicesOf, computerSide, differences, mostToStart, setSetup, sideName, sidesOf } from "./settings.js";
import { draft as draftOf, page, saved } from "./servers.js";

const cells = {}; // setting -> its row and the parts that change
let render = () => {};
const LARGEST = 20, LARGEST_TEAM = 10;

function change(field, value) {
  const { draft } = page.current;
  if (!draft) return;
  draft[field] = value;
  render();
}

// ---------- building ----------

// The hint gives way to "Was ..." while a change is not saved. `group` is the role of a cell with more than one control.
function cell(field, label, hint, control, size, group) {
  const was = h("span", { class: "was" }), note = h("span", { class: "hint", id: "hint-" + field }, hint || ""), mistake = h("p", { class: "err", id: "err-" + field });
  const name = group ? h("span", { class: "lab", id: "l-" + field }, label) : h("label", { class: "lab", htmlFor: "r-" + field }, label);
  const row = h("div", { class: "rule" + (size ? " " + size : ""), role: group || null, "aria-labelledby": group ? "l-" + field : null }, h("div", { class: "cap" }, name, was, note), control, mistake);
  Object.assign(cells[field] ??= {}, { row, was, note, mistake });
  return row;
}

// One choice out of a few. `choices` is filled in when the tab is drawn, because a value from a file by hand joins the list.
function choiceCell(field, label, hint, size, onPick = (value) => change(field, value)) {
  const box = h("div", { class: "seg" });
  cells[field] = { choices: box, onPick, key: "" };
  return cell(field, label, hint, box, size, "radiogroup");
}

function fillChoices(field, choices, value) {
  const { choices: box, onPick } = cells[field], key = JSON.stringify(choices.map(([one, text]) => [one, text]));
  if (cells[field].key !== key) {
    cells[field].key = key;
    box.replaceChildren(...radios("r-" + field, choices, onPick));
  }
  for (const input of box.querySelectorAll("input")) input.checked = input.value === String(value);
}

function stepCell(field, label, hint, size, limits) {
  // `typing` is a number that may not be complete: on the way to 20 there is a 2.
  const set = (value, typing) => {
    const { draft } = page.current;
    if (!draft) return;
    const [low, high] = limits(draft);
    draft[field] = Math.max(low, Math.min(high, Math.round(value) || low));
    // A match that needs more people than the lobby holds would never start.
    if (field !== "minPlayers" && !typing) draft.minPlayers = Math.min(draft.minPlayers, mostToStart(draft));
    render();
  };
  const input = h("input", { type: "number", id: "r-" + field, inputMode: "numeric", "aria-describedby": "hint-" + field, on: {
    input(e) {
      const value = +e.target.value, [low, high] = limits(draftOf(page.current));
      if (e.target.value && Number.isInteger(value) && value >= low && value <= high) set(value, true);
    },
    change(e) {
      set(+e.target.value);
      e.target.value = draftOf(page.current)[field];
    },
  } });
  const by = (step) => {
    set(draftOf(page.current)[field] + step);
    say(label + " " + draftOf(page.current)[field]);
    const [pressed, other] = step > 0 ? [more, less] : [less, more];
    if (pressed.disabled) other.focus();
  };
  const less = h("button", { type: "button", "aria-label": "Fewer: " + label, on: { click() { by(-1); } } }, "−"), more = h("button", { type: "button", "aria-label": "More: " + label, on: { click() { by(1); } } }, "+");
  cells[field] = { input, less, more, limits };
  return cell(field, label, hint, h("div", { class: "step" }, less, input, more), size);
}

export function buildRules(rerender) {
  render = rerender;
  const name = h("input", { class: "text", id: "r-serverName", type: "text", maxLength: NAME_LIMIT, autocomplete: "off", "aria-describedby": "hint-serverName err-serverName", on: { input(e) {
    delete page.current.mistakes.serverName;
    change("serverName", e.target.value);
  } } });
  cells.serverName = { input: name };
  // Eugen's server takes any number, but the game offers only these, so the ruler has one mark for each.
  const money = h("input", { type: "range", id: "r-initMoney", min: 0, step: 1, on: { input(e) { change("initMoney", cells.initMoney.steps[+e.target.value]); } } }), amount = h("output", { htmlFor: "r-initMoney" });
  cells.initMoney = { input: money, amount, steps: MONEY };
  const combat = h("p", { class: "fixed" }), computers = h("p", { class: "fixed" });
  cells.combat = { value: combat };
  cells.ai = { value: computers };
  const choice = (field) => choiceCell(field, RULES[field].label, RULES[field].hint);
  const block = h("div", { class: "block" },
    cell("serverName", "Server name", "", name),
    choiceCell("setup", "Who plays", "", "", (setup) => {
      const server = page.current;
      if (!server.draft) return;
      setSetup(server.draft, setup, server.full.saved.other);
      render();
    }),
    choice("gameType"), choice("incomeRate"),
    cell("initMoney", "Starting points", "500 to 3000", h("div", { class: "ruler" }, amount, money)),
    choice("scoreLimit"), choice("timeLimit"), choice("upkeep"),
    cell("combat", "Combat rule", "Set by the map", combat, "w3", "group"),
    stepCell("players", "Max players", "", "w3", () => [2, LARGEST]),
    stepCell("team", "Team size", "", "w3", () => [1, LARGEST_TEAM]),
    stepCell("minPlayers", "Min players", "To start", "w3", (draft) => [1, Math.max(1, mostToStart(draft))]));

  const decks = h("div", { class: "decks", id: "decks" });
  cells.decks = { list: decks, key: "" };
  const add = h("button", { class: "btn", type: "button", id: "add-deck", on: { click: addDeck } }, "Add a deck");
  const ai = h("section", { id: "ai", "aria-labelledby": "ai-h" }, h("h3", { class: "block-name", id: "ai-h" }, "Players vs AI"), h("div", { class: "block" },
    choiceCell("humanSide", "People play", "", ""),
    cell("ai", "AI players", "They fill the whole lobby", computers, "", "group"),
    cell("decks", "AI decks", "Difficulty 1 is easiest, 6 hardest", [decks, add], "w12", "group")));
  byId("rules").append(h("h2", { class: "sr" }, "Match rules"), block, ai);
  byId("rules").addEventListener("submit", (e) => e.preventDefault());
}

// ---------- decks for the AI ----------

const decksOf = (draft) => draft.decks[computerSide(draft)];

function addDeck() {
  const server = page.current;
  if (!server.draft) return;
  const deck = { id: Math.max(0, ...server.draft.decks[0].concat(server.draft.decks[1]).map(({ id }) => id)) + 1, name: "", deckContent: "", iaLevel: 3 };
  decksOf(server.draft).push(deck);
  delete server.mistakes.decks;
  render();
  byId("dname-" + deck.id).focus();
}

// Rows find their deck by its number, because a save or an undo replaces the draft under them.
function deckRow({ id }, place) {
  const find = () => decksOf(page.current.draft).find((deck) => deck.id === id);
  const set = (field, value) => {
    const deck = find();
    if (!deck) return;
    deck[field] = value;
    render();
  };
  const field = (kind, label, control) => h("div", { class: "d-" + kind }, h("label", { class: "field-label", htmlFor: control.id }, label), control);
  const name = h("input", { class: "text", id: "dname-" + id, autocomplete: "off", maxLength: 64, on: { input(e) { set("name", e.target.value); } } });
  const code = h("input", { class: "text", id: "code-" + id, autocomplete: "off", "aria-describedby": "derr-" + id, on: { input(e) {
    delete page.current.mistakes["deck-" + id];
    set("deckContent", e.target.value);
  } } });
  code.spellcheck = false;
  // Eugen documents 1 to 6. His server also plays 0, so a deck written by hand keeps it.
  const levels = decksOf(page.current.draft)[place]?.iaLevel === 0 ? [0, 1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6];
  const level = h("select", { class: "text", id: "diff-" + id, on: { change(e) { set("iaLevel", +e.target.value); } } }, levels.map((n) => h("option", { value: n }, String(n))));
  const remove = h("button", { class: "btn", type: "button", "aria-label": "Remove deck " + (place + 1), on: { click() {
    const { draft } = page.current, side = computerSide(draft);
    draft.decks[side] = draft.decks[side].filter((deck) => deck.id !== id);
    say("Deck removed. Not saved yet.");
    render();
    byId("add-deck").focus();
  } } }, "Remove");
  return h("div", { class: "deck", role: "group", "aria-label": "Deck " + (place + 1) },
    field("name", "Deck name", name), field("code", "Deck code", code), field("level", "Difficulty", level), remove, h("p", { class: "err", id: "derr-" + id }));
}

function renderDecks(server, draft) {
  const decks = decksOf(draft), key = server.port + ":" + decks.map(({ id }) => id).join();
  if (cells.decks.key !== key) {
    cells.decks.key = key;
    cells.decks.list.replaceChildren(...decks.map(deckRow));
  }
  for (const { id, name, deckContent, iaLevel } of decks) {
    for (const [field, value] of [["dname-", name], ["code-", deckContent], ["diff-", String(iaLevel)]]) if (byId(field + id).value !== value) byId(field + id).value = value;
    const mistake = server.mistakes["deck-" + id] || "";
    setText(byId("derr-" + id), mistake);
    byId("code-" + id).setAttribute("aria-invalid", String(Boolean(mistake)));
  }
}

// ---------- drawing ----------

function sideChoices(gameType) {
  const [first, second] = sidesOf(gameType), same = first === second;
  return [[1, same ? "First side" : first.toUpperCase(), sideMark(first)], [2, same ? "Second side" : second.toUpperCase(), sideMark(second)]];
}

export function renderRules() {
  const server = page.current, draft = draftOf(server), old = saved(server), map = mapOf(draft.map, draft.combatRule);
  const changed = new Set(server.base ? differences(old, draft).map(({ key }) => key) : []);
  const was = (field, text) => {
    setText(cells[field].was, changed.has(field) ? "Was " + text : "");
    cells[field].was.title = cells[field].was.textContent;
  };
  const note = (field, text, over) => {
    setText(cells[field].note, text);
    cells[field].note.classList.toggle("over", Boolean(over));
  };

  const { input: name, mistake } = cells.serverName;
  if (name.value !== draft.serverName) name.value = draft.serverName;
  note("serverName", draft.serverName.length + " of " + NAME_LIMIT);
  was("serverName", old.serverName);
  name.setAttribute("aria-invalid", String(Boolean(server.mistakes.serverName)));
  setText(mistake, server.mistakes.serverName || "");

  fillChoices("setup", Object.entries(SETUPS), draft.setup);
  was("setup", SETUPS[old.setup]);
  for (const rule of Object.keys(RULES)) {
    fillChoices(rule, choicesOf(rule, old[rule], draft[rule]), draft[rule]);
    was(rule, choiceName(rule, old[rule]));
  }

  const { input: money, amount } = cells.initMoney, steps = [...new Set([...MONEY, old.initMoney, draft.initMoney])].sort((a, b) => a - b);
  cells.initMoney.steps = steps;
  money.max = steps.length - 1;
  money.value = steps.indexOf(draft.initMoney);
  money.style.setProperty("--gaps", steps.length - 1);
  money.setAttribute("aria-valuetext", draft.initMoney + " points");
  setText(amount, String(draft.initMoney));
  was("initMoney", old.initMoney);

  if (cells.combat.value.dataset.rule !== map.rule) {
    cells.combat.value.dataset.rule = map.rule;
    cells.combat.value.replaceChildren(ruleMark(map.rule, "glyph"), map.rule);
  }
  for (const field of ["players", "team", "minPlayers"]) {
    const { input, less, more, limits } = cells[field], [low, high] = limits(draft);
    if (document.activeElement !== input) input.value = draft[field];
    Object.assign(input, { min: low, max: high });
    less.disabled = draft[field] <= low;
    more.disabled = draft[field] >= high;
    was(field, old[field]);
  }
  note("players", map.unknown ? "" : "Map fits " + map.players, draft.players > map.players);
  note("team", map.unknown ? "" : "Map fits " + map.team, draft.team > map.team);

  const ai = againstAi(draft);
  byId("ai").hidden = !ai;
  if (!ai) return;
  fillChoices("humanSide", sideChoices(draft.gameType), draft.humanSide);
  was("humanSide", sideName(old.gameType, old.humanSide));
  setText(cells.ai.value, aiPlayers(draft) + (aiPlayers(draft) < draft.players ? ", one place stays free" : ", as many as Max players"));
  was("decks", plural(decksOf(old).length, "deck", "decks"));
  setText(cells.decks.mistake, server.mistakes.decks || "");
  renderDecks(server, draft);
}
