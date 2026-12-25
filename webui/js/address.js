// The browser's own buttons. The address names the open server and tab, so a reload comes back to them. Back first closes what
// lies on top: the question, the large view or the Appearance panel.
import { page, serverAt } from "./servers.js";

let isOnTop = () => false, closeTop = () => {}, render = () => {};
let layerOn = false, goingBack = false;

export function buildAddress(options) {
  ({ isOnTop, closeTop, render } = options);
  history.scrollRestoration = "manual";
  addEventListener("popstate", () => {
    if (goingBack) {
      goingBack = false;
      writeAddress();
      trackLayers();
    } else if (layerOn) {
      layerOn = false;
      closeTop();
      writeAddress();
    } else {
      readAddress();
      render();
    }
  });
}

// Something on top gets a step of its own in the browser's history.
export function trackLayers() {
  const on = isOnTop();
  if (goingBack || on === layerOn) return;
  layerOn = on;
  if (on) history.pushState({ layer: 1 }, "");
  else {
    goingBack = true;
    history.back();
  }
}

export function writeAddress() {
  if (!page.current) return; // before the first answer there is no server to name
  const want = "#" + page.current.port + "/" + page.tab;
  if (!goingBack && location.hash !== want) history.replaceState(history.state, "", want);
}

export function readAddress() {
  const found = /^#(\d+)(?:\/(maps|mods|rules))?$/.exec(location.hash), server = found && serverAt(+found[1]);
  if (!server) return;
  page.current = server;
  page.tab = found[2] || page.tab;
}
