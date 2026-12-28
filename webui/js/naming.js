// The server name in the bar at the top, where it can be changed on the spot. The pencil or a double click opens a field with a tick and a
// cross. What is typed there is a change that is not saved yet, the same as on the Match rules tab, so it survives when another server is
// opened. The tick saves the name and nothing else. The cross brings back the name from before.
// The nickname is another matter, see about.js. It stands here in large letters when there is one, with the server name below it.
import { byId, h, say, setText } from "./dom.js";
import { hush, hushHere } from "./actions.js";
import { aboutOf, facing, isClosed, isEmpty, isUp, page, reachable, saveName, saved } from "./servers.js";
import { NAME_LIMIT, mistakesIn } from "./settings.js";

// { server, was, saved, isTyped }: the server whose field is open, the name in the field and the saved one before somebody typed, and
// whether somebody has.
let open = null, belowKey = "", render = () => {};

const inForm = () => byId("naming").contains(document.activeElement);
// Not while a command is on its way, nobody answers, or the save bar asks whose changes count.
const canSave = (server) => reachable(server) && !server.doing && !server.uncertain && !server.conflict;

export function buildNaming(rerender) {
  render = rerender;
  const field = byId("name-new"), want = () => {
    page.naming = page.current;
    render();
  };
  field.maxLength = NAME_LIMIT;
  // The cross opens where the pencil was, and the second click of a double click must not press it.
  byId("name-edit").addEventListener("click", () => {
    hushHere();
    want();
  });
  // A press takes the focus from the nickname. That is saved then, and the pencil moves to the line below before the button is let go.
  // So the focus only leaves once this field takes it.
  byId("name-edit").addEventListener("mousedown", (e) => e.preventDefault());
  byId("named").addEventListener("dblclick", want);
  field.addEventListener("input", () => {
    open.isTyped = true;
    delete open.server.mistakes.serverName;
    open.server.draft.serverName = field.value;
    render();
  });
  byId("naming").addEventListener("submit", (e) => {
    e.preventDefault();
    keep();
  });
  byId("name-drop").addEventListener("click", drop);
  byId("naming").addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing || e.keyCode === 229) return; // in Chinese, Japanese and Korean it only drops a word, see about.js
    e.stopPropagation(); // it would close a question as well
    drop();
  });
}

async function keep() {
  const { server } = open, wrong = mistakesIn(server.draft, server.base).serverName;
  if (wrong) {
    server.mistakes.serverName = wrong;
    render();
    say(wrong);
    byId("name-new").focus();
    return;
  }
  if (!canSave(server)) return;
  server.draft.serverName = server.draft.serverName.trim();
  const isNew = server.draft.serverName !== server.base.serverName;
  close();
  if (isNew && await saveName(server)) say("Server name saved.");
}

function drop() {
  const { server } = open;
  delete server.mistakes.serverName;
  // When somebody else has saved another name in the meantime, that is the one to go back to.
  if (open.isTyped) server.draft.serverName = server.base.serverName === open.saved ? open.was : server.base.serverName;
  close();
  say("The server name stays as it was.");
}

// The field makes room for the name again, and a second tap would land on whatever is there then.
function close() {
  hush();
  open = null;
  render();
  byId("name-edit").focus({ preventScroll: true });
}

// Under the name: what players see when the large one is a nickname, and the name that waits for the next start of a server that runs.
function below(server) {
  if (isEmpty(server) || isClosed(server)) return ["", ""];
  const now = facing(server).serverName, next = saved(server).serverName;
  if (isUp(server) && next !== now) return ["From the next start: ", next];
  return aboutOf(server).nickname ? ["Players see: ", now] : ["", ""];
}

export function renderNaming() {
  const server = page.current, field = byId("name-new"), usable = Boolean(server.base) && !isEmpty(server) && !isClosed(server);
  let isFresh = false;
  // Asked for by the pencil, by a notice, or by the first Start of the example. A server that was not open yet has its name a moment later.
  if (page.naming && (page.naming !== server || isEmpty(server) || isClosed(server))) page.naming = null;
  if (page.naming && usable) {
    isFresh = !open || open.server !== server;
    if (isFresh) open = { server, isTyped: false };
    page.naming = null;
    if (!isFresh) field.focus({ preventScroll: true });
  }
  if (open && open.server === server && usable && !open.isTyped) Object.assign(open, { was: server.draft.serverName, saved: server.base.serverName });
  // Also closed by the save bar: its Save and its Undo leave nothing to change here. Who types the old name again is still at it.
  const isSettled = open && open.isTyped && server.base && server.draft.serverName.trim() === server.base.serverName && (server.base.serverName !== open.saved || !inForm());
  if (open && (open.server !== server || !usable || isSettled)) open = null;

  byId("naming").hidden = !open;
  byId("named").classList.toggle("sr", Boolean(open)); // it is the heading of the page, so a screen reader keeps it
  byId("strip").classList.toggle("renaming", Boolean(open));
  byId("name-edit").hidden = !usable || Boolean(open);
  const [says, name] = below(server), key = says + name;
  if (key !== belowKey) {
    belowKey = key;
    byId("srv-below").hidden = !name;
    byId("srv-below").classList.toggle("waits", says.startsWith("From")); // the only one that a phone has room for
    byId("srv-below").replaceChildren(says, h("bdi", {}, name));
  }
  // The pencil stands beside the name that it changes.
  byId("named").classList.toggle("below", Boolean(name));
  if (!open) return;
  const wrong = server.mistakes.serverName || "";
  if (field.value !== server.draft.serverName) field.value = server.draft.serverName;
  field.setAttribute("aria-invalid", String(Boolean(wrong)));
  setText(byId("name-note"), wrong || "Players see this in WARNO");
  byId("name-note").classList.toggle("wrong", Boolean(wrong));
  byId("name-keep").disabled = !canSave(server);
  if (!isFresh) return;
  field.focus({ preventScroll: true });
  field.select();
}
