// A map without real ground gets a sketch drawn from its name: always the same one, and never a real place.
// It is a height field with random numbers seeded by the name, cut into height lines. The words in the name decide what lies on it.
import { s } from "./dom.js";

export const SKETCH = { width: 192, height: 132 };
const { width: VW, height: VH } = SKETCH;

// Random numbers from 0 to 1 that are the same for the same text.
function rng(str) {
  let a = 1779033703 ^ str.length;
  for (let i = 0; i < str.length; i++) {
    a = Math.imul(a ^ str.charCodeAt(i), 3432918353);
    a = (a << 13) | (a >>> 19);
  }
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// The height field: f(x, y) with x from 0 to 1.4545 and y from 0 to 1, and what is on the ground.
function place(name, salt) {
  const r = rng(name + "|" + salt),
    n = " " + name.toLowerCase() + " ";
  const bias = r(),
    biasA = r() * 6.28,
    biasK = bias < 0.5 ? r() * 1.3 : 0;
  const count = /\b(two|twin)\b/.test(n) ? 2 : /\btriple\b/.test(n) ? 3 : 1;
  // the words in the name decide what is on the ground
  const sea = /\bsea\b|harbour|gunboat|d-day|inchon|bahia|chromite|arsenal of sea/.test(n);
  const strait = /strait/.test(n);
  const lake = /lake|reservoir|represa/.test(n);
  const wet = /flood|paddy|waters|moor|ripple|mud/.test(n);
  const river = /river|stream|loop|schondra|kreide/.test(n);
  const high = /mount|cliff|rocks|hill|hochland|vertigo|volcano|pass\b|rift|crown/.test(n);
  const peak = /volcano|crown/.test(n);
  const valley = /valley|pass\b|rift|death row/.test(n);
  const town = /urban|cities|factory|chemical|base|stoneware|tension/.test(n);
  const air = /airport|air base|ramstein/.test(n);
  const rail = /railway|highway|two ways/.test(n);
  const wood = /forest|jungle|eiche|tropic|hop and|fulda|bimbach|malkes/.test(n);

  const perm = Array.from({ length: 256 }, () => r() * Math.PI * 2);
  const g = (ix, iy, dx, dy) => {
    const a = perm[(ix * 57 + iy * 131 + 1024) & 255];
    return Math.cos(a) * dx + Math.sin(a) * dy;
  };
  const fade = (t) => t * t * t * (t * (t * 6 - 15) + 10);
  const noise = (x, y) => {
    const ix = Math.floor(x),
      iy = Math.floor(y),
      fx = x - ix,
      fy = y - iy,
      u = fade(fx),
      v = fade(fy);
    const a = g(ix, iy, fx, fy),
      b = g(ix + 1, iy, fx - 1, fy),
      c = g(ix, iy + 1, fx, fy - 1),
      d = g(ix + 1, iy + 1, fx - 1, fy - 1);
    return (a + (b - a) * u + (c + (d - c) * u - a - (b - a) * u) * v) * 1.5;
  };
  const freq = (wet ? 3.2 : 1.1) + r() * r() * 2.6,
    ang = r() * Math.PI,
    stretch = 1 + r() * r() * 2.6,
    ridged = r() < 0.4 ? 0.8 : 0,
    warp = r() * 0.8;
  const ca = Math.cos(ang),
    sa = Math.sin(ang),
    ox = r() * 40,
    oy = r() * 40;
  const centers = Array.from({ length: count }, (_, i) => ({ x: ((i + 0.5) / count) * 1.1 + 0.17 + (r() - 0.5) * 0.2, y: 0.28 + r() * 0.42 }));
  const dirA = r() * Math.PI * 2,
    dx = Math.cos(dirA),
    dy = Math.sin(dirA);
  const rivX = (t) => 0.5 * 1.45 + noise(t * 2.1 + 9, 3.3) * (/loop/.test(n) ? 0.7 : 0.34) + (t - 0.5) * (r0 - 0.5) * 0.9;
  const r0 = r();
  const f = (x, y) => {
    // x 0..1.45, y 0..1
    let px = ((x * ca - y * sa) * freq) / stretch + ox,
      py = (x * sa + y * ca) * freq + oy;
    if (warp) {
      const w = noise(px * 0.8 + 7, py * 0.8);
      px += w * warp;
      py -= w * warp;
    }
    let v = noise(px, py) + 0.38 * noise(px * 2.1 + 5, py * 2.1 + 5);
    if (ridged) v = v * (1 - ridged) + (0.5 - Math.abs(v) * 1.5) * ridged;
    const cx = x - 0.725,
      cy = y - 0.5,
      along = cx * dx + cy * dy;
    if (biasK) v += (cx * Math.cos(biasA) + cy * Math.sin(biasA)) * biasK;
    if (sea) v += along * 1.5;
    if (strait) v += Math.abs(along) * 2.6 - 0.5;
    if (valley) v += Math.abs(along) * 1.9 - 0.4;
    if (lake)
      for (const c of centers) {
        const d = ((x - c.x) ** 2 + (y - c.y) ** 2) / 0.032;
        v -= 1.5 * Math.exp(-d);
      }
    if (high && !peak)
      for (const c of centers) {
        const d = ((x - c.x) ** 2 + (y - c.y) ** 2) / 0.05;
        v += 1.1 * Math.exp(-d);
      }
    if (peak) {
      const c = centers[0],
        d = Math.hypot(x - c.x * 0.6 - 0.3, y - 0.5);
      v = v * 0.35 + 1.9 * Math.exp((-d * d) / 0.11) - 1.5 * Math.exp((-d * d) / 0.008);
    }
    if (river) {
      const d = x - rivX(y);
      v -= 0.8 * Math.exp((-d * d) / 0.012);
    }
    return v;
  };
  return {
    f,
    r,
    noise,
    rivX,
    centers,
    ang,
    flags: { sea, strait, lake, wet, river, high, town, air, rail, wood },
    steps: (high || peak ? 14 : 8) + Math.floor(r() * 4),
  };
}

// Height lines at one level, by marching squares, joined into smooth paths
function contour(grid, nx, ny, level, pad) {
  const at = (i, j) => (pad != null && (i === 0 || j === 0 || i === nx - 1 || j === ny - 1) ? pad : grid[j * nx + i]);
  const pts = new Map(),
    link = new Map();
  const sx = VW / (nx - 3),
    sy = VH / (ny - 3);
  const put = (key, x, y) => {
    if (!pts.has(key)) pts.set(key, [(x - 1) * sx, (y - 1) * sy]);
    return key;
  };
  const join = (a, b) => {
    (link.get(a) || link.set(a, []).get(a)).push(b);
    (link.get(b) || link.set(b, []).get(b)).push(a);
  };
  const mix = (a, b) => Math.max(0.02, Math.min(0.98, (level - a) / (b - a)));
  for (let j = 0; j < ny - 1; j++)
    for (let i = 0; i < nx - 1; i++) {
      const a = at(i, j),
        b = at(i + 1, j),
        c = at(i + 1, j + 1),
        d = at(i, j + 1);
      const k = (a > level ? 1 : 0) | (b > level ? 2 : 0) | (c > level ? 4 : 0) | (d > level ? 8 : 0);
      if (k === 0 || k === 15) continue;
      const T = () => put("h" + i + "," + j, i + mix(a, b), j),
        B = () => put("h" + i + "," + (j + 1), i + mix(d, c), j + 1);
      const L = () => put("v" + i + "," + j, i, j + mix(a, d)),
        R = () => put("v" + (i + 1) + "," + j, i + 1, j + mix(b, c));
      if (k === 1 || k === 14) join(L(), T());
      else if (k === 2 || k === 13) join(T(), R());
      else if (k === 3 || k === 12) join(L(), R());
      else if (k === 4 || k === 11) join(R(), B());
      else if (k === 6 || k === 9) join(T(), B());
      else if (k === 7 || k === 8) join(L(), B());
      else if (k === 5) {
        join(L(), B());
        join(T(), R());
      } else {
        join(L(), T());
        join(R(), B());
      }
    }
  let out = "";
  const seen = new Set();
  const walk = (start) => {
    const line = [start];
    seen.add(start);
    let cur = start,
      closed = false;
    for (;;) {
      const nb = link.get(cur).find((k) => !seen.has(k));
      if (!nb) {
        closed = line.length > 2 && link.get(cur).includes(start);
        break;
      }
      seen.add(nb);
      line.push(nb);
      cur = nb;
    }
    if (line.length < 3) return;
    const P = line.map((k) => pts.get(k)),
      F = (v) => v.toFixed(1);
    if (closed) {
      const m = (p, q) => F((p[0] + q[0]) / 2) + " " + F((p[1] + q[1]) / 2);
      out += "M" + m(P[P.length - 1], P[0]);
      P.forEach((p, i) => {
        out += "Q" + F(p[0]) + " " + F(p[1]) + " " + m(p, P[(i + 1) % P.length]);
      });
      out += "Z";
    } else {
      out += "M" + F(P[0][0]) + " " + F(P[0][1]);
      for (let i = 1; i < P.length - 1; i++)
        out += "Q" + F(P[i][0]) + " " + F(P[i][1]) + " " + F((P[i][0] + P[i + 1][0]) / 2) + " " + F((P[i][1] + P[i + 1][1]) / 2);
      out += "L" + F(P[P.length - 1][0]) + " " + F(P[P.length - 1][1]);
    }
  };
  for (const [k, l] of link) if (l.length === 1 && !seen.has(k)) walk(k);
  for (const k of link.keys()) if (!seen.has(k)) walk(k);
  return out;
}

// [[class, path], ...] of a sketch. "fine" is the large one.
const groundCache = new Map();
export function ground(name, salt, fine) {
  const key = name + salt + fine;
  if (groundCache.has(key)) return groundCache.get(key);
  const p = place(name, salt),
    nx = (fine ? 84 : 52) + 3,
    ny = (fine ? 58 : 36) + 3,
    grid = new Float32Array(nx * ny);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) grid[j * nx + i] = p.f(((i - 1) / (nx - 3)) * 1.4545, (j - 1) / (ny - 3));
  const sorted = Float32Array.from(grid).sort(),
    q = (t) => sorted[Math.floor(t * (sorted.length - 1))];
  const F = p.flags,
    out = [],
    add = (cls, d) => {
      if (d) out.push([cls, d]);
    };
  const wet = F.sea ? 0.34 : F.strait ? 0.3 : F.lake ? 0.13 : F.wet ? 0.24 : 0,
    wl = wet ? q(wet) : -Infinity;
  add("hyp", contour(grid, nx, ny, q(0.62), -99));
  add("hyp", contour(grid, nx, ny, q(0.84), -99));
  const lo = q(0.01),
    hi = q(0.995),
    step = (hi - lo) / p.steps;
  let con = "",
    idx = "";
  for (let i = 1; i < p.steps; i++) {
    const l = lo + step * i;
    if (l <= wl + step * 0.2) continue;
    const d = contour(grid, nx, ny, l);
    if (i % 4 === 0) idx += d;
    else con += d;
  }
  add("con", con);
  add("idx", idx);
  if (wet) {
    add("wat", contour(grid, nx, ny, wl, 99));
    add("lin", contour(grid, nx, ny, q(wet * 0.72)) + contour(grid, nx, ny, q(wet * 0.46)));
  }
  if (F.river) {
    let d = "";
    for (let i = 0; i <= 60; i++) d += (i ? "L" : "M") + ((p.rivX(i / 60) / 1.4545) * VW).toFixed(1) + " " + ((i / 60) * VH).toFixed(1);
    add("riv", d);
    add("riv2", d);
  }
  const wetAt = (x, y) => p.f((x / VW) * 1.4545, y / VH) < wl,
    r = p.r,
    dot = (x, y, a) =>
      "M" + (x - a).toFixed(1) + " " + y.toFixed(1) + "a" + a + " " + a + " 0 1 0 " + 2 * a + " 0a" + a + " " + a + " 0 1 0 " + -2 * a + " 0";
  if (F.wood) {
    let d = "";
    for (let i = 0; i < 520; i++) {
      const x = r() * VW,
        y = r() * VH;
      if (p.noise(x / 42 + 3, y / 42 + 8) > 0.08 && !wetAt(x, y)) d += dot(x, y, 1.15);
    }
    add("tre", d);
  }
  const rot = (cx, cy, x, y, a) => (cx + x * Math.cos(a) - y * Math.sin(a)).toFixed(1) + " " + (cy + x * Math.sin(a) + y * Math.cos(a)).toFixed(1);
  if (F.town) {
    let d = "";
    for (const c of p.centers) {
      const cx = Math.max(38, Math.min(154, (c.x / 1.45) * VW)),
        cy = c.y * VH,
        a = p.ang;
      for (let i = -4; i <= 4; i++)
        for (let j = -3; j <= 3; j++) {
          if (r() < 0.16 + Math.hypot(i / 4.5, j / 3.4) * 0.62) continue;
          const x = i * 7.4,
            y = j * 6.2,
            w = 2 + r() * 1.1,
            b = 1.5 + r() * 0.9;
          d +=
            "M" +
            rot(cx, cy, x - w, y - b, a) +
            "L" +
            rot(cx, cy, x + w, y - b, a) +
            "L" +
            rot(cx, cy, x + w, y + b, a) +
            "L" +
            rot(cx, cy, x - w, y + b, a) +
            "Z";
        }
    }
    add("blk", d);
  }
  if (F.air) {
    const a = p.ang * 0.5 - 0.7,
      cx = 96 + (r() - 0.5) * 40,
      cy = 66 + (r() - 0.5) * 26,
      d = "M" + rot(cx, cy, -46, 0, a) + "L" + rot(cx, cy, 46, 0, a);
    add(
      "rail",
      "M" +
        rot(cx, cy, -34, 11, a) +
        "L" +
        rot(cx, cy, 34, 11, a) +
        "M" +
        rot(cx, cy, -34, 11, a) +
        "L" +
        rot(cx, cy, -40, 0, a) +
        "M" +
        rot(cx, cy, 34, 11, a) +
        "L" +
        rot(cx, cy, 40, 0, a) +
        "M" +
        rot(cx, cy, 0, 11, a) +
        "L" +
        rot(cx, cy, 0, 0, a),
    );
    add("run", d);
    add("run2", d);
    add("run3", d);
  }
  if (F.rail)
    for (let k = 0; k < (/two/i.test(name) ? 2 : 1); k++) {
      const x0 = 40 + r() * 100,
        x1 = 40 + r() * 100,
        d =
          "M" + x0.toFixed(1) + " -2C" + (x0 + 30 - r() * 60).toFixed(1) + " 45 " + (x1 + 30 - r() * 60).toFixed(1) + " 88 " + x1.toFixed(1) + " 134";
      if (/highway|two ways/i.test(name)) {
        add("run", d);
        add("run2", d);
      } else {
        add("rail", d);
        add("rail2", d);
      }
    }
  groundCache.set(key, out);
  return out;
}

export function sketchNodes(m, fine) {
  const out = ground(m.name, m.mod || "base", fine).slice();
  let g = "";
  for (let i = 1; i < m.cols; i++) g += `M${((VW * i) / m.cols).toFixed(1)} 0V${VH}`;
  for (let i = 1; i < m.rows; i++) g += `M0 ${((VH * i) / m.rows).toFixed(1)}H${VW}`;
  if (g) out.push(["grd", g]);
  return out.map(([cls, d]) => s("path", { class: cls, d, "fill-rule": "evenodd" }));
}
