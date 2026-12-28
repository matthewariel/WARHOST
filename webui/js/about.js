// The first row under the server's own sheet: its nickname, Auto start, and in words what that means for the next time the container starts.
// WARHOST keeps both at once, so they have nothing to do with the bar for changes that are not saved. servers.js sends them.
import { byId, setText } from "./dom.js";
import { aboutOf, change, facing, isUp, page, publicName, reachable } from "./servers.js";
import { autoWords } from "./words.js";

const HINT = "Only on this page", SHOWN_FOR = 4000; // milliseconds

// The field belongs to the server that was open when it got the focus, because the tap that leaves it may open another one.
let owner = null, drawn = null, isTyped = false, hintTimer = 0;

export function buildAbout() {
  const field = byId("nickname"), tick = byId("auto-start");
  field.addEventListener("focus", () => { owner = page.current; });
  field.addEventListener("input", () => {
    isTyped = true;
    hintOnly();
  });
  field.addEventListener("blur", () => {
    if (isTyped) keep();
    owner = null;
    if (page.current) renderAbout(page.current);
  });
  field.addEventListener("keydown", (e) => {
    // Enter also picks a word in Japanese, Chinese and Korean. Safari says so only with the old number.
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Enter") keep();
    if (e.key === "Escape") {
      isTyped = false;
      field.value = aboutOf(owner).nickname;
    }
  });
  tick.addEventListener("change", () => change(page.current, "auto_start", tick.checked));
}

// "Saved" was about the words that stood there before.
function hintOnly() {
  clearTimeout(hintTimer);
  setText(byId("hint-nickname"), HINT);
}

function keep() {
  const value = byId("nickname").value.trim();
  isTyped = false;
  if (value === aboutOf(owner).nickname) return;
  hintOnly();
  change(owner, "nickname", value);
}

export function renderAbout(server) {
  const field = byId("nickname"), { nickname, auto_start: auto } = aboutOf(server);
  if (owner && owner !== server) { // Back or Forward opened another server under the field
    if (isTyped) keep();
    owner = server;
    field.value = nickname;
  }
  if (!owner && field.value !== nickname) field.value = nickname;
  // Nothing can be kept while WARHOST is silent. Whoever is typing already keeps the field, and hears about it afterwards.
  field.disabled = !owner && !reachable(server);
  Object.assign(byId("auto-start"), { checked: auto, disabled: !reachable(server) });
  setText(byId("auto-words"), autoWords(server));
  setText(byId("nick-public"), isUp(server) ? facing(server).serverName : publicName(server)); // a new name waits for the next start
  if (drawn !== server) hintOnly();
  drawn = server;
  if (server.justSaved !== "nickname") return;
  clearTimeout(hintTimer);
  setText(byId("hint-nickname"), "Saved");
  hintTimer = setTimeout(hintOnly, SHOWN_FOR);
}
