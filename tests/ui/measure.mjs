// Runs inside the page. Measures the contrast of what is really on the screen: text 4.5 to 1, edges of controls, symbols and
// zones 3 to 1. The sheets on the wall are all built the same way, so eight of each size are enough.
export function contrast() {
  const parse = (color) => {
    let found = /^rgba?\(([\d.]+),? ([\d.]+),? ([\d.]+)(?:[,/ ]+([\d.]+))?\)$/.exec(color.replace(/,\s*/g, ", "));
    if (found) return [+found[1], +found[2], +found[3], found[4] == null ? 1 : +found[4]];
    found = /^color\(srgb ([\d.e-]+) ([\d.e-]+) ([\d.e-]+)(?: \/ ([\d.]+))?\)$/.exec(color);
    return found ? [found[1] * 255, found[2] * 255, found[3] * 255, found[4] == null ? 1 : +found[4]] : null;
  };
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const luminance = (color) => {
    const [r, g, b] = [0, 1, 2].map((i) => { const v = color[i] / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  // Everything that is painted behind an element, down to the first solid colour.
  const behind = (el) => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      if (getComputedStyle(e).display === "contents") continue;
      const color = parse(getComputedStyle(e).backgroundColor);
      if (color && color[3] > 0) layers.push(color);
      if (color && color[3] === 1) break;
    }
    let out = layers.length && layers.at(-1)[3] === 1 ? layers.pop() : [255, 0, 255, 1];
    while (layers.length) out = over(layers.pop(), out);
    return out;
  };
  const seen = (el) => el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && !el.closest(".sr, .defs") && el.getClientRects().length;
  const low = [], best = { text: 99, edge: 99, symbol: 99, zone: 99 };
  const note = (kind, el, value, want) => {
    best[kind] = Math.min(best[kind], value);
    if (value < want) low.push(`${kind} ${value.toFixed(2)} ${el.id ? "#" + el.id : el.tagName.toLowerCase() + "." + (el.getAttribute("class") || "")} ${(el.textContent || "").trim().slice(0, 24)}`);
  };

  for (const el of document.querySelectorAll("body *")) {
    if (el.closest(".wall li:nth-child(n+9):not(:has(.picked, .live))") || el.closest("svg") || !seen(el)) continue;
    const isField = el.matches("input:not([type=radio]):not([type=checkbox]):not([type=range]), select");
    if (!isField && ![...el.childNodes].some((node) => node.nodeType === 3 && node.data.trim())) continue;
    if (el.tagName === "OPTION" || el.closest(".step button:disabled, .radio:has(input:disabled)")) continue;
    const ground = behind(el);
    note("text", el, ratio(over(parse(getComputedStyle(el).color), ground), ground), 4.5);
  }
  for (const el of document.querySelectorAll(".btn, .go, .big, .quiet, .text, .seg, .packs label, .step, .sl, .pal, .all-five")) {
    if (!seen(el) || (!el.offsetParent && !el.closest("dialog, .dock, .ask"))) continue;
    const outside = behind(el.parentElement);
    note("edge", el, Math.max(ratio(over(parse(getComputedStyle(el).borderTopColor), outside), outside), ratio(behind(el), outside)), 3);
  }
  for (const el of document.querySelectorAll(".glyph, .mk, .flag, .new i, .scale, .rise li, .wordmark")) {
    if (!seen(el)) continue;
    const style = getComputedStyle(el), ground = behind(el.matches(".flag, i") ? el.parentElement : el);
    const color = el.matches("svg") ? (style.stroke !== "none" ? style.stroke : style.fill) : el.matches(".scale, .rise li") ? style.borderTopColor : style.backgroundColor;
    note("symbol", el, ratio(parse(color), ground), 3);
  }
  for (const el of document.querySelectorAll(".map:not(.mini):not(.real) .idx, .map:not(.mini) .sn, .map:not(.mini) .sp, .map:not(.mini) .wat, .side")) {
    if (el.closest(".wall li:nth-child(n+9)") || !seen(el)) continue;
    const style = getComputedStyle(el), svg = el.closest("svg"), land = svg.querySelector(".ground"), ground = land ? parse(getComputedStyle(land).fill) : behind(svg), line = parse(style.stroke);
    note("symbol", el, Math.max(ratio(parse(el.matches(".idx, .wat") ? style.stroke : style.fill), ground), el.matches(".side") && line ? ratio(line, ground) : 0), 3);
  }

  // Zones are the strongest thing on a sheet: their lines against every fill they can lie on. And water, woods and towns must stand apart.
  const real = new Set([...document.querySelectorAll(".picked .map.real, #large .map.real"), ...document.querySelectorAll(".map.real:not(.mini)")]);
  for (const svg of [...real].slice(0, 16)) {
    const lines = [...svg.querySelectorAll(".z-line")], fill = (cls) => { const el = svg.querySelector("." + cls); return el && parse(getComputedStyle(el).fill); };
    if (!lines.length || !seen(svg)) continue;
    const land = fill("ground"), [water, woods, built] = [fill("wat"), fill("woods"), fill("blk")];
    // Each side's zones have their own colour, and so has the front line in the middle of the map.
    for (const line of lines) {
      const side = ["z-n", "z-p"].find((cls) => line.classList.contains(cls)), under = getComputedStyle(svg.querySelector(".z-tint" + (side ? "." + side : ":not(.z-n):not(.z-p)")));
      const tint = [...parse(under.fill).slice(0, 3), +under.fillOpacity], ink = parse(getComputedStyle(line).stroke);
      for (const below of [land, water, woods, built]) if (below) note("zone", svg, ratio(ink, over(tint, below)), 3);
    }
    for (const line of svg.querySelectorAll(".m-n, .m-p")) note("zone", svg, ratio(parse(getComputedStyle(line).stroke), land), 3);
    const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
    for (const [name, a, b] of [["water and ground", water, land], ["woods and ground", woods, land], ["towns and ground", built, land], ["water and woods", water, woods], ["woods and towns", woods, built]]) {
      if (a && b && apart(a, b) < 32) low.push(`${name} look alike, distance ${apart(a, b).toFixed(0)}`);
    }
  }

  // The focus ring, the line round the map in use and the violet round a picked one, against the table they lie on.
  const root = getComputedStyle(document.documentElement), token = (name) => { const hex = root.getPropertyValue(name).trim(); return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).concat(1); };
  for (const [ink, grounds] of [["--focus", ["--table", "--drawer", "--paper", "--tint", "--bad-tint"]], ["--on-bar", ["--bar"]], ["--rule", ["--table", "--paper"]], ["--rev", ["--table", "--paper"]], ["--s-ink", ["--sheet"]]]) {
    for (const ground of grounds) {
      const value = ratio(token(ink), token(ground));
      best.symbol = Math.min(best.symbol, value);
      if (value < 3) low.push(`${ink} on ${ground} ${value.toFixed(2)}`);
    }
  }
  return { low: [...new Set(low)], best };
}

// What sticks out of the screen to the side.
export function tooWide() {
  const width = document.documentElement.clientWidth, found = document.documentElement.scrollWidth > width ? ["the page, " + document.documentElement.scrollWidth + " px"] : [];
  for (const el of document.querySelectorAll("button, a, input, select, h1, h2, h3, .map")) {
    if (!el.checkVisibility() || el.closest(".sr, .cover, .defs, [type=radio]")) continue;
    const box = el.getBoundingClientRect();
    if (box.width && (box.right > width + 1 || box.left < -1)) found.push(el.id || el.className.baseVal || el.className || el.tagName);
  }
  return [...new Set(found)];
}

// Controls that are smaller than a thumb.
export function tooSmall() {
  const found = [];
  for (const el of document.querySelectorAll("button, a, select, input:not([type=radio]):not([type=checkbox]), label:has(input)")) {
    if (!el.checkVisibility() || (el.matches("label") && !el.querySelector("input").checkVisibility()) || el.closest(".sr")) continue;
    const box = el.getBoundingClientRect();
    if (box.width && (box.height < 43.5 || box.width < 43.5)) found.push(`${el.id || el.className || el.textContent} ${Math.round(box.width)}x${Math.round(box.height)}`);
  }
  return [...new Set(found)];
}

// Words that end at an edge without a sign that there is more.
export function cutOff() {
  const found = [];
  for (const el of document.querySelectorAll("button, a, h1, h2, h3, h4, p, label, dt, dd, legend, strong, small, li, b, output")) {
    if (el.closest(".sr, .defs") || !el.checkVisibility({ visibilityProperty: true })) continue;
    for (const node of el.childNodes) {
      if (node.nodeType !== 3 || !node.data.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const box = range.getBoundingClientRect();
      for (let parent = el; parent && parent !== document.body && box.width; parent = parent.parentElement) {
        const style = getComputedStyle(parent);
        if (style.clipPath !== "none" || style.textOverflow === "ellipsis" || style.webkitLineClamp !== "none") break;
        if (!/hidden|clip/.test(style.overflowX + style.overflowY)) continue;
        const edge = parent.getBoundingClientRect();
        if (box.right > edge.right + 2 || box.left < edge.left - 2 || box.bottom > edge.bottom + 4) found.push(`"${node.data.trim().slice(0, 40)}" in ${parent.id || parent.className || parent.localName}`);
        break;
      }
    }
  }
  return [...new Set(found)];
}
