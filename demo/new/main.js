// The demo of the page: runs before the page's own script and answers what it asks, so that no server is needed.
// scripts/build_demo.py puts this folder next to a copy of webui/.
import { drawBar } from "./bar.js";
import { evening, serversOf } from "./evenings.js";
import { answerFor } from "./answers.js";

const STORE = "warhost-example", version = document.querySelector('meta[name="warhost-version"]').content;
const wanted = evening(new URLSearchParams(location.search).get("evening"));
const lists = fetch("scenarios.json").then((reply) => reply.json());

// A reload comes back to the same servers. A click on an evening begins it anew, without the changes left over from before.
function servers() {
  const [how] = performance.getEntriesByType("navigation");
  try {
    const kept = JSON.parse(sessionStorage.getItem(STORE));
    if (kept && kept.evening === wanted.key && how && how.type !== "navigate") return kept.servers;
    sessionStorage.removeItem("warhost-not-saved"); // where the page keeps them, see js/drafts.js
  } catch (e) { /* no storage: every load begins anew */ }
  return serversOf(wanted, Date.now());
}

const machine = { servers: servers(), version };
addEventListener("pagehide", () => {
  try { sessionStorage.setItem(STORE, JSON.stringify({ evening: wanted.key, servers: machine.servers })); } catch (e) { /* the same */ }
});

const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const real = window.fetch.bind(window);
window.fetch = async (address, options = {}) => {
  if (!String(address).startsWith("api/")) return real(address, options);
  machine.lists = await lists;
  await pause(options.method === "POST" ? 180 : 40); // about what a home network takes
  const [status, body] = await answerFor(machine, address.slice(4), options.body ? JSON.parse(options.body) : null, pause);
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
};

drawBar(wanted.key);
