// Ways to reach something that is out of sight, as a person has them: the wheel, a finger, and the keyboard. By script only where nothing else is there.
// `list` has: last (the entry to reach), box (its list), area (what the list lies in), and for the keyboard jump, a key that leads to the end.

export const byWheel = (page) => async (place, distance) => {
  await page.mouse.move(place.x, place.y);
  await page.mouse.wheel(0, distance);
};
export async function byFinger(page) {
  const screen = await page.context().newCDPSession(page);
  const touch = (type, x, y) => screen.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  return async ({ x, y }, distance) => {
    const end = Math.min(Math.max(y - distance, 2), page.viewportSize().height - 2);
    await touch("touchStart", x, y);
    for (let step = 1; step <= 6; step += 1) await touch("touchMove", x, y + ((end - y) * step) / 6);
    await page.waitForTimeout(80); // a finger that rests before it lifts does not throw the page further
    await touch("touchMove", x, end);
    await touch("touchEnd");
  };
}
// Playwright can swipe only in Chromium, and an iPhone's browser has no wheel. This moves the page as a finger beside every inner list
// would, so whatever lies in a list that is cut off, or under the bars, is still missed.
export const byPage = (page) => (_, distance) => page.evaluate((by) => scrollBy({ top: by, behavior: "instant" }), distance);

// Turns the wheel or swipes until the target is really under the pointer, as a hand would.
export async function handTo(page, list, move) {
  const look = (element) => {
    const box = element.getBoundingClientRect();
    const x = box.left + Math.min(box.width / 2, 40);
    const y = box.top + box.height / 2;
    const hit = document.elementFromPoint(x, y);
    if (hit && (hit === element || element.contains(hit))) return { x, y, there: true };
    let top = 0;
    let bottom = innerHeight;
    // The pointer may rest on another list, and that one has to reach its end first.
    const moved = [scrollY, ...Array.from(document.querySelectorAll("*"), (other) => other.scrollTop).filter(Boolean)].join();
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (y > 0 && y < innerHeight && /auto|scroll|hidden|clip/.test(getComputedStyle(parent).overflowY)) {
        const clip = parent.getBoundingClientRect();
        top = Math.max(top, clip.top);
        bottom = Math.min(bottom, clip.bottom);
      }
    }
    return { there: false, up: y < top || (y <= innerHeight && bottom <= 0), moved };
  };
  // The middle of the part of an element that is on the screen, or null when it is out of sight.
  const seen = (element) => {
    const box = element.getBoundingClientRect();
    let [left, top, right, bottom] = [Math.max(box.left, 0), Math.max(box.top, 0), Math.min(box.right, innerWidth), Math.min(box.bottom, innerHeight)];
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (!/auto|scroll|hidden|clip/.test(getComputedStyle(parent).overflowY)) continue;
      const clip = parent.getBoundingClientRect();
      if (parent === document.body || parent === document.documentElement) continue;
      top = Math.max(top, clip.top);
      bottom = Math.min(bottom, clip.bottom);
    }
    return bottom - top > 24 && right - left > 24 ? { x: (left + right) / 2, y: (top + bottom) / 2 } : null;
  };
  let before = "";
  let still = 0;
  for (let turn = 0; turn < 150; turn += 1) {
    const now = await list.last.evaluate(look);
    if (now.there) return now;
    still = now.moved === before ? still + 1 : 0;
    before = now.moved;
    // At the end of an inner list the browser moves the page around it only after the wheel has paused.
    if (still === 3) await page.waitForTimeout(700);
    if (still > 5) break;
    const middle = { x: page.viewportSize().width / 2, y: page.viewportSize().height / 2 };
    const rest = await list.box.evaluate(seen) || await list.area.evaluate(seen) || middle;
    await move(rest, now.up ? -150 : 350);
    await page.waitForTimeout(40);
  }
  return null;
}

// Presses Tab, and the list's own key for its end, until the last entry has the focus and can be seen.
export async function tabTo(page, list) {
  const within = (locator) => locator.evaluate((element) => element.contains(document.activeElement));
  for (let turn = 0, jumped = false; turn < 120; turn += 1) {
    await page.keyboard.press("Tab");
    if (list.jump && !jumped && await within(list.box)) {
      await page.keyboard.press(list.jump);
      jumped = true;
    }
    if (!await within(list.last)) continue;
    await page.waitForTimeout(300);
    return list.last.evaluate((element) => {
      const box = element.getBoundingClientRect(), hit = document.elementFromPoint(box.left + Math.min(box.width / 2, 40), box.top + box.height / 2);
      return Boolean(hit) && element.contains(hit);
    });
  }
  return false;
}
