// The question before people are sent out. It is always in the same place, right under the strip.
import { byId, h, inText, people } from "./dom.js";
import { endQuestion, hush, restartNow, restartWhenEmpty } from "./actions.js";
import { changesOf, isRestarting, isUp, nameOf, page, playersIn, stateOf, stop, stopWhenEmpty } from "./servers.js";
import { focusStrip } from "./strip.js";

let key = "";

function wordsFor(server, kind) {
  const inside = playersIn(server), match = stateOf(server) === "match", name = inText(nameOf(server)), verb = kind === "stop" ? "Stopping" : "Restarting";
  const comeBack = kind === "stop" ? "" : " They can join again in about 12 seconds.";
  if (inside === null) {
    return { title: "Somebody may be in on " + name + ".", text: (server.now.counts_ai ? "WARNO counts the AI like people, so WARHOST cannot tell whether anybody is playing. " : "WARHOST does not know how many people are in. ")
      + verb + " now " + (match ? "ends the match and " : "") + "sends everyone out." + comeBack };
  }
  if (!inside) return { title: "Everyone has left " + name + ".", text: verb + " bothers nobody now." };
  const who = inside === 1 ? "them" : "everyone", title = people(inside) + (inside === 1 ? " is " : " are ") + (match ? "in a match" : "in the lobby") + " on " + name + ".";
  if (match) return { title, text: verb + " now ends the match and sends " + who + " out." };
  return { title, text: verb + " now sends " + who + " out." + comeBack + (kind === "stop" ? " If you wait instead, new people can still join until it is empty." : "") };
}

export function renderQuestion() {
  const box = byId("ask");
  if (page.question && !isUp(page.question.server)) page.question = null;
  document.body.classList.toggle("asking", Boolean(page.question));
  if (!page.question) {
    box.hidden = true;
    box.replaceChildren();
    key = "";
    return;
  }
  const { server, kind } = page.question, inside = playersIn(server), words = wordsFor(server, kind), isStop = kind === "stop";
  // The page below stays free, so another command can be on its way by now. Only Stop calls a restart off.
  const busy = Boolean(server.doing || (!isStop && (server.uncertain || isRestarting(server)))), nowOff = isStop && server.doing === "restart" ? false : busy;
  const now = [server.port, kind, words.title, words.text, busy, nowOff].join();
  if (now === key) return;
  key = now;
  const button = (id, text, cls, action, off) => h("button", { class: "btn " + cls, id, type: "button", disabled: Boolean(off), on: { click: action } }, text);
  const answer = (action) => () => {
    hush();
    page.question = null;
    action();
    focusStrip();
  };
  // Nobody knows when a server with computer players is empty, so there is nothing to wait for.
  const canWait = inside > 0;
  const acts = [
    canWait ? button("ask-later", (isStop ? "Stop" : "Restart") + " when everyone has left", "solid", answer(() => isStop ? stopWhenEmpty(server) : restartWhenEmpty(server, kind)), busy) : null,
    button("ask-now", isStop ? "Stop now" : kind === "save" ? "Save and restart now" : "Restart now", canWait ? "" : "solid", answer(() => isStop ? stop(server) : restartNow(server, kind)), nowOff)];
  const reason = kind === "plain" && changesOf(server).length ? " Your unsaved changes stay unsaved." : kind === "save" && canWait ? " Your changes are saved either way."
    : inside === null && server.now.counts_ai ? " It cannot wait until everyone has left either." : "";
  const hadFocus = box.contains(document.activeElement);
  box.hidden = false;
  box.replaceChildren(h("div", { class: "ask-in" },
    h("div", {}, h("h2", { id: "ask-title", tabIndex: -1 }, words.title), h("p", {}, words.text + reason)),
    h("div", { class: "acts" }, acts, button("ask-no", "Cancel", "", endQuestion))));
  if (hadFocus) byId("ask-title").focus({ preventScroll: true });
}
