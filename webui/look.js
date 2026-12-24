/* Sets the chosen look before the first paint, so the page never flashes in the wrong one. js/appearance.js changes it later. */
(() => {
  let look = {};
  try { look = JSON.parse(localStorage.getItem("warhost-look")) || {}; } catch (e) { look = {}; }
  const root = document.documentElement, night = matchMedia("(prefers-color-scheme: dark)");
  if (["signal", "chart", "olive", "field", "graphite"].includes(look.palette)) root.dataset.palette = look.palette;
  root.dataset.light = ["light", "dark"].includes(look.light) ? look.light : "device";
  root.dataset.theme = root.dataset.light === "device" ? (night.matches ? "dark" : "light") : root.dataset.light;
  if (root.dataset.palette === "chart") document.getElementById("icon").href = "/icons/chart.svg";
})();

// One script or stylesheet that is lost on the way, as on a phone that changes its network, would leave the page empty or bare. So it loads itself again.
addEventListener("error", (e) => { if (e.target.tagName === "SCRIPT" || e.target.rel === "stylesheet") setTimeout(() => location.reload(), 2000); }, true);
