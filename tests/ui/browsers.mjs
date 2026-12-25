// The browser that the page is tested in, and what differs from one to the next. scripts/check_page.sh sets the last two.
//
//   PAGE_BROWSER     chromium when it is not set, firefox, or webkit, which is the engine of Safari and of every browser on an iPhone
//   PAGE_PLAYWRIGHT  the folder whose Playwright is used. Without it, the pinned one beside this file
//   PAGE_SERVER      where a Playwright in a container listens, for a machine that cannot run the browser itself
import { createRequire } from "node:module";
import path from "node:path";

export const name = process.env.PAGE_BROWSER || "chromium";
const folder = process.env.PAGE_PLAYWRIGHT || import.meta.dirname;
const playwright = createRequire(path.join(folder, "package.json"))("playwright");
if (!["chromium", "firefox", "webkit"].includes(name)) throw new Error(`PAGE_BROWSER is ${name}. It can be chromium, firefox or webkit`);

export const isChromium = name === "chromium";
const isWebkit = name === "webkit";
const isOld = Boolean(process.env.PAGE_VERSION); // an old Playwright cannot wait for anything where a page forbids eval()

export async function launch() {
  const where = process.env.PAGE_SERVER, kind = playwright[name];
  if (!where) return kind.launch();
  for (const began = Date.now(); ;) {
    try {
      return await kind.connect(where);
    } catch (error) {
      if (Date.now() - began > 60000) throw error;
      await new Promise((resolve) => { setTimeout(resolve, 250); }); // the container is still starting
    }
  }
}

const IPHONE = playwright.devices["iPhone 13"], IPAD = playwright.devices["iPad (gen 7)"];
// Safari leaves less room for a page on an iPhone than the screen has, and shows three pixels for one. Everybody else gets the sizes of an Android phone.
export const SCREENS = { desk: [1440, 900], laptop: [1366, 768], tablet: [1024, 768], upright: [820, 1180],
  phone: isWebkit ? [IPHONE.viewport.width, IPHONE.viewport.height] : [390, 844] };
export const isTouch = (screen) => ["phone", "upright"].includes(screen);

// What a new window of this size is like.
export function deviceFor(screen) {
  const [width, height] = SCREENS[screen], viewport = { width, height };
  // Without this a browser in a container tells the time of the container.
  const here = { viewport, timezoneId: Intl.DateTimeFormat().resolvedOptions().timeZone, bypassCSP: isOld };
  if (!isTouch(screen)) return here;
  if (isWebkit) {
    const { userAgent, deviceScaleFactor } = screen === "phone" ? IPHONE : IPAD;
    return { ...here, userAgent, deviceScaleFactor, hasTouch: true, isMobile: true };
  }
  return { ...here, hasTouch: true, ...(isChromium ? { isMobile: true } : {}) }; // Playwright has no isMobile for Firefox
}
