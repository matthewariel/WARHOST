// The page of WARHOST 1.22 without a server: this file answers what the page would ask its container.
// index.html and scenarios.json are the released files. Only the two lines marked "demo" were added to index.html.
(() => {
  const start = {
    serverName: "Friday 3v3", map: "_3x3_Airport_3vs3_CONQ", gameType: 0, combatRule: 2, initMoney: 1500, timeLimit: 2400, scoreLimit: 2000,
    incomeRate: 3, upkeep: 5, players: 6, team: 3, minPlayers: 2, gamePort: "10400", webPort: "11400", modList: "", modTags: "",
    setup: "pvp", humanSide: 1, humans: 3, ai: 3, decks: { 0: [], 1: [] }
  };
  const numbers = ["gameType", "combatRule", "initMoney", "timeLimit", "scoreLimit", "incomeRate", "upkeep", "players", "team", "minPlayers", "humanSide", "humans", "ai"];
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const answer = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const real = window.fetch.bind(window);
  let state = structuredClone(start);

  function wanted(sent) {
    const next = { ...structuredClone(state), serverName: sent.serverName.trim(), map: sent.map, setup: sent.setup, decks: sent.decks, modList: sent.mods.join("-") };
    for (const key of numbers) if (/^\d+$/.test(sent[key])) next[key] = Number(sent[key]);
    return next;
  }

  window.fetch = async (url, options = {}) => {
    if (url === "/scenarios.json") return real("scenarios.json");
    if (url !== "/api/lobby") return answer({ error: "Not found." }, 404);
    if (options.method !== "POST") return answer(state);
    const sent = JSON.parse(options.body), next = wanted(sent), changed = !same(next, state);
    if (!next.serverName) return answer({ error: "Server name is empty." }, 400);
    if (sent.action === "restart") {
      if (changed && !sent.confirmRestart) return answer({ error: "Save these settings and restart the container? The current match will stop.", confirmRestart: true }, 409);
      if (!changed && !sent.confirmUnchanged) return answer({ error: "No settings have changed, are you sure you want to restart the container?", confirmUnchanged: true }, 409);
    }
    state = next;
    return answer(sent.action === "restart" ? { ...state, changed, restarted: true } : state);
  };

  addEventListener("DOMContentLoaded", () => {
    const line = document.createElement("p");
    line.textContent = "Demo of the old page, WARHOST 1.22. There is no server behind it. A reload resets it.";
    line.style.cssText = "margin:0;padding:6px 16px;background:#000;color:#fff;font-size:.85rem;flex:none";
    document.body.prepend(line);
  });
})();
