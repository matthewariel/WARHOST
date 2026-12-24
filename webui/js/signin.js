// The sign-in page. It only knows what everybody may know, and says which changes wait behind it.
import { byId, joinNames, s, say, setText } from "./dom.js";
import { Trouble, post } from "./api.js";
import { ground } from "./sketch.js";
import * as drafts from "./drafts.js";
import { comeBack, page } from "./servers.js";

// Where it runs is not told before the sign-in. This browser remembers it from the last time.
const HOST = "warhost-host";
function hostWords() {
  let host = page.host;
  try { host = host || localStorage.getItem(HOST) || ""; } catch (e) { /* no storage: then without the place */ }
  return "Your own WARNO server" + ({ unraid: " on Unraid", docker: " on Docker" }[host] || "");
}
export function rememberHost() {
  try { if (page.host && localStorage.getItem(HOST) !== page.host) localStorage.setItem(HOST, page.host); } catch (e) { /* only for the line on the sign-in page */ }
}

export function showGate() {
  if (!byId("gate").hidden) return;
  if (!byId("gate-map").firstChild) for (const [cls, d] of ground("Two hills by the river", "gate", true)) byId("gate-map").append(s("path", { class: cls, d, "fill-rule": "evenodd" }));
  const open = Object.values(drafts.kept()).map((one) => one.base && one.base.serverName).filter(Boolean);
  byId("gate-kept").hidden = !open.length;
  setText(byId("gate-kept"), open.length ? "Your changes to " + joinNames(open) + " are not saved yet. They will still be here when you sign in." : "");
  setText(byId("gate-line"), hostWords());
  byId("app").hidden = true;
  byId("gate").hidden = false;
  document.title = "Sign in, WARHOST";
  scrollTo(0, 0);
  byId("pw").value = "";
  setText(byId("pw-err"), "");
  byId("pw").focus();
}

function wrong(sentence) {
  setText(byId("pw-err"), sentence);
  byId("pw").setAttribute("aria-invalid", "true");
  byId("pw").focus();
}

export function buildGate() {
  const button = byId("gate-form").querySelector("button");
  byId("gate-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (button.disabled) return;
    if (!byId("pw").value) {
      wrong("Type your password first.");
      return;
    }
    button.disabled = true;
    button.textContent = "Checking"; // after wrong tries the answer takes up to five seconds
    setText(byId("pw-err"), "");
    try {
      await post("/api/sign-in", { password: byId("pw").value });
      byId("pw").removeAttribute("aria-invalid");
      byId("pw").value = "";
      byId("gate").hidden = true;
      byId("app").hidden = false;
      scrollTo({ top: 0, behavior: "instant" });
      say("Signed in.");
      comeBack();
    } catch (trouble) {
      if (!(trouble instanceof Trouble)) throw trouble;
      wrong(trouble.code === "wrong_password" ? "That is not the password. Try again." : trouble.message);
    } finally {
      button.disabled = false;
      button.textContent = "Sign in";
    }
  });
}
