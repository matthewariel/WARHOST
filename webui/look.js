/* Sets the chosen look before the first paint, so the page never flashes in the wrong one. js/appearance.js changes it later. */
(() => {
  let look = {};
  try { look = JSON.parse(localStorage.getItem("warhost-look")) || {}; } catch (e) { look = {}; }
  const root = document.documentElement, night = matchMedia("(prefers-color-scheme: dark)");
  if (["signal", "chart", "olive", "field", "graphite"].includes(look.palette)) root.dataset.palette = look.palette;
  root.dataset.light = ["light", "dark", "device"].includes(look.light) ? look.light : "dark";
  root.dataset.theme = root.dataset.light === "device" ? (night.matches ? "dark" : "light") : root.dataset.light;
  if (root.dataset.palette === "chart") document.getElementById("icon").href = "/icons/chart.svg";

  // The two youngest things the page is built on. Whoever has both has the rest too: Safari 16.2, Firefox 121, Chrome and Edge 111.
  const isOld = !window.CSS || !CSS.supports("selector(:has(a))") || !CSS.supports("color", "color-mix(in srgb, red, blue)");
  if (isOld) addEventListener("DOMContentLoaded", () => { document.getElementById("too-old").hidden = false; });
})();

// One script or stylesheet that is lost on the way, as on a phone that changes its network, would leave the page empty or bare. So it loads itself again.
addEventListener("error", (e) => { if (e.target.tagName === "SCRIPT" || e.target.rel === "stylesheet") setTimeout(() => location.reload(), 2000); }, true);
