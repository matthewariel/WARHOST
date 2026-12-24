// Asks the page's backend. docs/ARCHITECTURE.md, "WebUI backend", has the addresses and the error codes.

// What went wrong. `code` is one of the backend's codes, or "offline" when no answer came at all.
// `ours` is whether WARHOST itself said so. A proxy in front of it has error pages of its own.
export class Trouble extends Error {
  constructor(sentence, code, ours = false) {
    super(sentence);
    this.code = code;
    this.ours = ours;
  }
}

// After these nobody knows whether a change happened.
export const UNCERTAIN = ["silent", "no_answer", "offline", "nonsense"];

// The server's clock minus this device's, in milliseconds. A phone that is five minutes off must not show wrong minutes.
let clockAhead = 0;
export const serverTime = () => Date.now() + clockAhead;

async function ask(address, options, seconds) {
  const patience = new AbortController(), timer = setTimeout(() => patience.abort(), seconds * 1000);
  try {
    const reply = await fetch(address, { ...options, signal: patience.signal, cache: "no-store", credentials: "same-origin" });
    const sent = Date.parse(reply.headers.get("Date"));
    // The header has whole seconds, so smaller differences mean nothing.
    if (sent && Math.abs(sent - serverTime()) > 2000) clockAhead = sent - Date.now();
    const answer = await reply.json().catch((e) => {
      if (e.name === "AbortError") throw e;
      return null;
    });
    if (answer && answer.ok === false) throw new Trouble(String(answer.error || "That did not work."), String(answer.error_code || ""), true);
    if (!reply.ok || !answer || typeof answer !== "object") throw new Trouble("The page got an answer it cannot read.", "nonsense");
    return answer;
  } catch (problem) {
    if (problem instanceof Trouble) throw problem;
    throw new Trouble("WARHOST does not answer.", "offline");
  } finally {
    clearTimeout(timer);
  }
}

export const get = (address, seconds = 9) => ask(address, {}, seconds);

export const post = (address, body = {}, seconds = 35) =>
  ask(address, { method: "POST", headers: { "Content-Type": "application/json", "X-WARHOST-Request": "1" }, body: JSON.stringify(body) }, seconds);

// The page's own files.
export async function file(address) {
  const reply = await fetch(address, { signal: AbortSignal.timeout(20000) });
  if (!reply.ok) throw new Trouble(address + " is not there.", reply.status === 404 ? "not_found" : "nonsense");
  return reply.json();
}
