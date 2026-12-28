// Draws a map as a printed sheet. Real ground, zones and starting sides come from catalog.js. A map without them gets the
// sketch drawn from its name (sketch.js), and a sketch never shows zones or sides, because they would be made up.
import { phone, plural, s } from "./dom.js";
import { groundOf, packClass, sheetOf } from "./catalog.js";
import { SKETCH, sketchNodes } from "./sketch.js";

// How large a sheet is drawn: "wall", "plate" (the server's own sheet), "large" or "mini" (on a tile).
// Box height for a width of 200, and screen pixels per box unit.
const BOX_HEIGHT = { wall: 168, plate: 140, large: 140, mini: 140 };
const PIXELS = { wall: 0.86, plate: 1.7, large: 1, mini: 0.36 };
const SLANT = Math.SQRT1_2;

const short = (value) => String(Math.round(value * 10) / 10);
const between = (value, low, high) => Math.max(low, Math.min(high, value));

// ---------- zones ----------

export const zonesOf = (map) => (sheetOf(map) || { zones: [] }).zones.filter((zone) => shapeOf(zone).points.length > 2);
export function zoneCount(map) {
  const count = zonesOf(map).length;
  return count ? plural(count, "zone", "zones") : null;
}
export function zoneWords(map) {
  const count = zoneCount(map);
  if (count) return count + (map.rule === "Conquest" ? " to hold" : "");
  return sheetOf(map) ? "No zone data for this map." : "Sketch. No zone data for this map yet.";
}

function outline(zone) {
  const points = [];
  if (!zone.d) {
    for (let i = 0; i < 24 && zone.r > 0; i++) points.push([zone.x + zone.r * Math.cos((i * Math.PI) / 12), zone.y + zone.r * Math.sin((i * Math.PI) / 12)]);
    return points;
  }
  const parts = zone.d.match(/[a-z]|-?\d*\.?\d+/gi) || [];
  let x = 0, y = 0, command = "M";
  for (let i = 0; i < parts.length;) {
    if (/[a-z]/i.test(parts[i])) {
      command = parts[i++];
      if (/z/i.test(command)) break;
      continue;
    }
    const relative = command === command.toLowerCase(), first = +parts[i++];
    if (/h/i.test(command)) x = relative ? x + first : first;
    else if (/v/i.test(command)) y = relative ? y + first : first;
    else {
      const second = +parts[i++];
      x = relative ? x + first : first;
      y = relative ? y + second : second;
    }
    points.push([x, y]);
  }
  return points;
}

// How far a point is from the nearest edge, negative outside.
function distanceToEdge(points, px, py) {
  let best = Infinity, inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [ax, ay] = points[j], [bx, by] = points[i], dx = bx - ax, dy = by - ay;
    const along = between(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy || 1), 0, 1);
    best = Math.min(best, Math.hypot(px - ax - along * dx, py - ay - along * dy));
    if (ay > py !== by > py && px < ((bx - ax) * (py - ay)) / (by - ay) + ax) inside = !inside;
  }
  return inside ? best : -best;
}

// A zone's outline, the box around it, and the point inside it that is farthest from its edge, where its mark and its value go.
const shapes = new WeakMap();
function shapeOf(zone) {
  if (shapes.has(zone)) return shapes.get(zone);
  const points = outline(zone), xs = points.map(([x]) => x), ys = points.map(([, y]) => y);
  const box = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], shape = { points, box, middle: [0, 0], room: 0, inside: [] };
  for (let i = 1; i < 14; i++) {
    for (let j = 1; j < 14; j++) {
      const x = box[0] + ((box[2] - box[0]) * i) / 14, y = box[1] + ((box[3] - box[1]) * j) / 14, room = distanceToEdge(points, x, y);
      if (room > 0) shape.inside.push([x, y]);
      if (room > shape.room) Object.assign(shape, { room, middle: [x, y] });
    }
  }
  shapes.set(zone, shape);
  return shape;
}

// ---------- whose half ----------
// The game's files say where each side starts, but not whose half a zone lies in. So it belongs to the side that starts closer, as the
// crow flies, and to nobody when the middle of the map runs through it. A start is an area, often a strip along a whole edge, and
// troops can set out from anywhere in it. From its middle, zones at the end of a long strip would seem to belong to the enemy.

// How much closer a point is to NATO's nearest start than to PACT's, negative on the other half. Null without starts on both sides.
function leadOf(spawns) {
  const starts = (wanted) => spawns.filter(({ side }) => side === wanted).map((start) => (start.d ? outline(start) : [[start.x, start.y]]));
  const nato = starts("nato"), pact = starts("pact");
  if (!nato.length || !pact.length) return null;
  const nearest = (all, x, y) => Math.min(...all.map((area) => Math.max(0, -distanceToEdge(area, x, y))));
  return (x, y) => nearest(pact, x, y) - nearest(nato, x, y);
}

const MOST = 0.9; // of a zone has to lie in one half to count as that side's
function sideOf(zone, lead) {
  const { inside } = shapeOf(zone);
  if (!lead || !inside.length) return "";
  const share = inside.filter(([x, y]) => lead(x, y) > 0).length / inside.length;
  return share >= MOST ? "nato" : share <= 1 - MOST ? "pact" : "";
}

// { nato, middle, pact }: how many zones each side has, or null when nobody can say.
export function halvesOf(map) {
  const zones = zonesOf(map), lead = zones.length ? leadOf(sheetOf(map).spawns) : null;
  if (!lead) return null;
  const sides = zones.map((zone) => sideOf(zone, lead)), count = (side) => sides.filter((one) => one === side).length;
  return { nato: count("nato"), middle: count(""), pact: count("pact") };
}

// The line on which `lead` has one value, in short pieces: 0 is the middle of the map.
const STEPS = 28;
function levelLine(lead, { x, y, w, h }, level) {
  const at = (i, j) => [x + (w * i) / STEPS, y + (h * j) / STEPS], value = [];
  for (let j = 0; j <= STEPS; j++) for (let i = 0; i <= STEPS; i++) value.push(lead(...at(i, j)) - level);
  let path = "";
  for (let j = 0; j < STEPS; j++) {
    for (let i = 0; i < STEPS; i++) {
      const corners = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]], found = [];
      corners.forEach((from, n) => {
        const to = corners[(n + 1) % 4], a = value[from[1] * (STEPS + 1) + from[0]], b = value[to[1] * (STEPS + 1) + to[0]];
        if (a > 0 === b > 0) return;
        const [p, q] = [at(...from), at(...to)], part = a / (a - b);
        found.push(short(p[0] + (q[0] - p[0]) * part) + " " + short(p[1] + (q[1] - p[1]) * part));
      });
      for (let n = 0; n + 1 < found.length; n += 2) path += "M" + found[n] + "L" + found[n + 1];
    }
  }
  return path;
}

// The middle as a front line: blue on NATO's side, red on PACT's.
function middleNodes(lead, area, unit, how) {
  const apart = { wall: 0.9, plate: 1.2, large: 2 }[how] * unit * 2; // `lead` changes twice as fast as the way across the middle
  return [["m-case", 0], ["m-n", apart], ["m-p", -apart]].map(([cls, level]) => s("path", { class: cls, d: levelLine(lead, area, level) }));
}

// ---------- marks ----------

// Where the line x*nx + y*ny = c runs inside the outline, as pairs of points.
function cuts(points, nx, ny, c) {
  const found = [];
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const a = points[j][0] * nx + points[j][1] * ny - c, b = points[i][0] * nx + points[i][1] * ny - c;
    if (a > 0 === b > 0) continue;
    const part = a / (a - b);
    found.push([points[j][0] + (points[i][0] - points[j][0]) * part, points[j][1] + (points[i][1] - points[j][1]) * part]);
  }
  return found.sort((p, q) => (p[0] - q[0]) * ny - (p[1] - q[1]) * nx);
}

function hatch({ points, box }, gap) {
  const low = (box[0] + box[1]) * SLANT, high = (box[2] + box[3]) * SLANT;
  let path = "";
  for (let c = Math.ceil(low / gap) * gap; c < high; c += gap) {
    const at = cuts(points, SLANT, SLANT, c);
    for (let i = 0; i + 1 < at.length; i += 2) path += "M" + short(at[i][0]) + " " + short(at[i][1]) + "L" + short(at[i + 1][0]) + " " + short(at[i + 1][1]);
  }
  return path;
}

function cross({ points, middle }, reach) {
  const [mx, my] = middle, shortened = ([x, y]) => {
    const part = Math.min(1, reach / Math.hypot(x - mx, y - my));
    return short(mx + (x - mx) * part) + " " + short(my + (y - my) * part);
  };
  let path = "";
  for (const ny of [SLANT, -SLANT]) {
    const at = cuts(points, SLANT, ny, mx * SLANT + my * ny);
    for (let i = 0; i + 1 < at.length; i += 2) {
      if ((at[i][0] - mx) * (at[i + 1][0] - mx) <= 0) path += "M" + shortened(at[i]) + "L" + shortened(at[i + 1]);
    }
  }
  return path;
}

// Conquest zones are hatched, Destruction zones carry a strike cross: the same two marks as in the filters.
// In the large view the cross is pale, so that the number on it stays easy to read. `unit` is one screen pixel in the sheet's own units.
function zoneNodes(map, lead, unit, how) {
  const zones = zonesOf(map), destruction = map.rule === "Destruction", colours = { "": "", nato: " z-n", pact: " z-p" };
  if (!zones.length) return [];
  const shape = { "": "", nato: "", pact: "" }, mark = { "": "", nato: "", pact: "" };
  for (const zone of zones) {
    const found = shapeOf(zone), side = sideOf(zone, lead);
    shape[side] += "M" + found.points.map(([x, y]) => short(x) + " " + short(y)).join("L") + "Z";
    mark[side] += destruction ? cross(found, { wall: 9, plate: 9, large: 22 }[how] * unit) : hatch(found, { wall: 3.6, plate: 5, large: 8 }[how] * unit);
  }
  const layers = [["z-case", shape], ["z-tint", shape], [destruction ? "z-cross" : "z-hatch", mark], ["z-line", shape]];
  const nodes = layers.flatMap(([cls, parts]) => Object.entries(parts).filter(([, d]) => d).map(([side, d]) => s("path", { class: cls + colours[side], d })));
  for (const zone of how === "large" ? zones.filter(({ points }) => points > 0) : []) {
    const { middle, room } = shapeOf(zone), size = between((room / unit) * 1.5, 11, 17) * unit;
    nodes.push(s("text", { class: "z-worth" + colours[sideOf(zone, lead)], x: short(middle[0]), y: short(middle[1] + size * 0.36), "font-size": short(size), "stroke-width": short(3.6 * unit) }, String(zone.points)));
  }
  return nodes;
}

// ---------- ground ----------

function groundNodes(ground) {
  const nodes = [], add = (cls, parts) => {
    const d = (parts || []).map((part) => typeof part === "string" ? part : part.d || "").join("");
    if (d) nodes.push(s("path", { class: cls, d, "fill-rule": "evenodd" }));
  };
  const major = (parts) => (parts || []).filter((part) => part.major), minor = (parts) => (parts || []).filter((part) => !part.major);
  add("wat", ground.water);
  add("woods", ground.woods);
  add("blk", ground.built);
  add("con", minor(ground.contours));
  add("idx", major(ground.contours));
  add("way", minor(ground.roads));
  add("way-m", major(ground.roads));
  add("way-m2", major(ground.roads));
  add("rwy", ground.runways);
  return nodes;
}

function spawnNodes(spawns, view, unit, how) {
  const a = { wall: 3.7, plate: 5.4, large: 8.5 }[how] * unit, b = a * 1.32, edge = b + 1.5 * unit;
  let nato = "", pact = "";
  for (const { side, x: atX, y: atY } of spawns) {
    const x = between(atX, view.x + edge, view.x + view.w - edge), y = between(atY, view.y + edge, view.y + view.h - edge);
    if (side === "nato") nato += `M${short(x - a)} ${short(y - a)}h${short(2 * a)}v${short(2 * a)}h${short(-2 * a)}Z`;
    else pact += `M${short(x - b)} ${short(y)}l${short(b)} ${short(-b)}l${short(b)} ${short(b)}l${short(-b)} ${short(b)}Z`;
  }
  return [["sn", nato], ["sp", pact]].filter(([, d]) => d).map(([cls, d]) => s("path", { class: cls, d }));
}

function sheetNodes(map, sheet, view, unit, how, zones) {
  const box = (a) => `M${a.x} ${a.y}h${a.w}v${a.h}h${-a.w}Z`, ground = groundOf(sheet.sheet), nodes = ground ? groundNodes(ground) : [];
  if (sheet.area) nodes.push(s("path", { class: "beyond", "fill-rule": "evenodd", d: box(view) + box(sheet.area) }), s("path", { class: "limit", d: box(sheet.area) })); // this map plays on a part of the ground only
  const lead = leadOf(sheet.spawns);
  if (zones) nodes.push(s("g", { class: "zones" }, ...(lead ? middleNodes(lead, sheet.area || view, unit, how) : []), ...zoneNodes(map, lead, unit, how)));
  return [...nodes, ...spawnNodes(sheet.spawns, view, unit, how)];
}

// ---------- the sheet ----------

// The part of the ground that is shown: the part this map plays on, with a little around it.
function viewOf(sheet, how) {
  if (!sheet) {
    // A sketch has no shape of its own, so on the wall it fills the frame.
    const width = how === "wall" ? (SKETCH.height * SKETCH.width) / (BOX_HEIGHT.wall - 8) : SKETCH.width;
    return { x: (SKETCH.width - width) / 2, y: 0, w: width, h: SKETCH.height };
  }
  const { area, w, h } = sheet;
  if (!area) return { x: 0, y: 0, w, h };
  const around = Math.max(area.w, area.h) * 0.035, x = Math.max(0, area.x - around), y = Math.max(0, area.y - around);
  return { x, y, w: Math.min(w, area.x + area.w + around) - x, h: Math.min(h, area.y + area.h + around) - y };
}

// Whether the ground of this map is there to be drawn. Asking for it fetches it.
export function isComplete(map) {
  const sheet = sheetOf(map);
  return !sheet || Boolean(groundOf(sheet.sheet));
}

// `beside`: in the large view, whether the words stand beside the map and leave it the full height.
export function drawMap(map, how, { zones = true, beside = false } = {}) {
  const sheet = sheetOf(map), view = viewOf(sheet, how), large = how === "large", two = (value) => value.toFixed(2);
  const boxHeight = how === "plate" && sheet ? between((view.h / view.w) * SKETCH.width + 8, 110, 188) : BOX_HEIGHT[how];
  const scale = Math.min(SKETCH.width / view.w, (boxHeight - 8) / view.h), width = view.w * scale, height = view.h * scale;
  const outerWidth = large ? width + 8 : 200, outerHeight = large ? height + 8 : boxHeight, x = (outerWidth - width) / 2, y = (outerHeight - height) / 2;

  const small = how === "plate" && phone.matches; // on a phone the server's own sheet is no larger than one on the wall
  const pixels = small ? (innerWidth < 620 ? 0.68 : 1.1)
    : large && beside ? Math.min((innerHeight - 68) / outerHeight, (innerWidth - 372) / outerWidth)
    : large ? Math.min(1040 / outerWidth, Math.max(300, innerHeight - 250) / outerHeight, (innerWidth - 60) / outerWidth)
    : PIXELS[how];
  const unit = sheet ? 1 / (scale * pixels) : 1; // one screen pixel in the drawing's own units
  const inside = sheet ? sheetNodes(map, sheet, view, unit, how === "mini" || small ? "wall" : how, zones && how !== "mini") : sketchNodes(map, how === "plate" || large);

  // The frame is dashed in the map's own tiles where its name says how many there are.
  const own = !sheet || /^_\d/.test(map.id), columns = own ? map.cols : Math.max(2, Math.round(width / 40)), rows = own ? map.rows : Math.max(2, Math.round(height / 40));
  const [left, top, right, bottom] = [x - 2, y - 2, x + width + 2, y + height + 2].map(two), dashX = two((width + 4) / (columns * 2)), dashY = two((height + 4) / (rows * 2));
  const drawing = s("svg", { class: "map " + packClass(map.mod) + (how === "mini" ? " mini" : "") + (sheet ? " real" : ""), viewBox: `0 0 ${two(outerWidth)} ${two(outerHeight)}`, "aria-hidden": "true", focusable: "false" },
    s("svg", { x, y, width, height, viewBox: `${view.x} ${view.y} ${view.w} ${view.h}`, overflow: "hidden" },
      s("rect", { class: "ground", x: view.x, y: view.y, width: view.w, height: view.h }), ...inside),
    s("rect", { class: "fr", x: left, y: top, width: two(width + 4), height: two(height + 4) }),
    s("path", { class: "fr2", d: `M${left} ${top}H${right}M${left} ${bottom}H${right}`, "stroke-dasharray": dashX + " " + dashX }),
    s("path", { class: "fr2", d: `M${left} ${top}V${bottom}M${right} ${top}V${bottom}`, "stroke-dasharray": dashY + " " + dashY }));
  if (sheet) drawing.style.setProperty("--u", unit.toFixed(3) + "px");
  if (large || outerHeight !== 140) drawing.style.setProperty("aspect-ratio", two(outerWidth) + " / " + two(outerHeight));
  drawing.dataset.off = two(((outerWidth - width - 8) / 2 / outerWidth) * 100) + "%"; // the empty paper beside a narrow sheet
  return drawing;
}

// An empty frame, for a sheet on the wall that is not near the screen, and for a server whose map nobody knows.
export function blankSheet(how = "wall") {
  const height = BOX_HEIGHT[how], drawing = s("svg", { class: "map" + (how === "mini" ? " mini" : ""), viewBox: "0 0 200 " + height, "aria-hidden": "true" },
    s("rect", { class: "ground", x: 4, y: 4, width: 192, height: height - 8 }), s("rect", { class: "fr", x: 2, y: 2, width: 196, height: height - 4 }));
  drawing.style.setProperty("aspect-ratio", "200 / " + height);
  return drawing;
}
