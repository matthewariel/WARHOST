// Changes that are not saved are kept for this browser tab: over a reload, a sign-in, Back and Forward.
const STORE = "warhost-not-saved";
let written = "";

// { port: { base, revision, draft, rename } }
export function keep(drafts) {
  const text = Object.keys(drafts).length ? JSON.stringify(drafts) : "";
  if (text === written) return;
  written = text;
  try {
    if (text) sessionStorage.setItem(STORE, text);
    else sessionStorage.removeItem(STORE);
  } catch (e) { /* no storage: the changes last until the page is left */ }
}

export function kept() {
  try { return JSON.parse(sessionStorage.getItem(STORE)) || {}; } catch (e) { return {}; }
}
