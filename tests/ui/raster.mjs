// Pictures as numbers: makes one small enough to be kept in the repository, compares two, and draws what is different.
import pngjs from "pngjs";

const { PNG } = pngjs;
const BLOCK = 8; // of the half-size picture, so 16 pixels of the screen
const STEP = 4; // approved pictures keep 64 steps of each colour, which makes the files a quarter smaller

// Half the size. Four pixels become one, which also takes away most of what two machines draw differently along the edges of letters.
// Also as it would be one pixel higher and lower: Chromium rounds the place of a line of words up or down, and not always the same way.
export function half(file) {
  const { width: wide, height: high, data } = PNG.sync.read(file), width = wide >> 1, height = high >> 1;
  const [middle, higher, lower] = [0, 1, -1].map((by) => {
    const out = Buffer.alloc(width * height * 3), row = (y) => Math.max(0, Math.min(high - 1, y + by)) * wide * 4;
    for (let y = 0, to = 0; y < height; y += 1) {
      const first = row(2 * y), second = row(2 * y + 1);
      for (let x = 0; x < width * 8; x += 8) for (let c = x; c < x + 3; c += 1, to += 1) out[to] = (data[first + c] + data[first + 4 + c] + data[second + c] + data[second + 4 + c] + 2) >> 2;
    }
    return out;
  });
  return { width, height, data: middle, moved: [higher, lower] };
}

export function read(file) {
  const { width, height, data } = PNG.sync.read(file), out = Buffer.alloc(width * height * 3);
  for (let i = 0; i < width * height; i += 1) data.copy(out, i * 3, i * 4, i * 4 + 3);
  return { width, height, data: out };
}

export function write({ width, height, data }, step = 1) {
  const png = new PNG({ width, height, inputHasAlpha: false, colorType: 2, inputColorType: 2 });
  png.data = step === 1 ? data : data.map((value) => Math.min(255, Math.round(value / step) * step));
  return PNG.sync.write(png, { inputHasAlpha: false, inputColorType: 2, colorType: 2, deflateLevel: 9 });
}
export const approvable = (picture) => write(picture, STEP);

// How much each block of 16 x 16 pixels of the screen has changed: the mean over its pixels, 0 to 255, of the colour that changed most.
// What only went up or down by one pixel has not changed.
// docs/TESTING.md says what a letter that moves, a line that is gone, or another ground come to.
export function blocks(before, after) {
  const { width, height } = after, across = Math.ceil(width / BLOCK), down = Math.ceil(height / BLOCK), sums = new Float64Array(across * down);
  const from = (data, i) => Math.max(Math.abs(before.data[i] - data[i]), Math.abs(before.data[i + 1] - data[i + 1]), Math.abs(before.data[i + 2] - data[i + 2]));
  for (let y = 0, i = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1, i += 3) {
      sums[Math.floor(y / BLOCK) * across + Math.floor(x / BLOCK)] += Math.min(from(after.data, i), ...after.moved.map((data) => from(data, i)));
    }
  }
  const values = [...sums].map((sum, i) => sum / (Math.min(BLOCK, width - (i % across) * BLOCK) * Math.min(BLOCK, height - Math.floor(i / across) * BLOCK)));
  return { across, down, values };
}

// Blocks over the limit that touch each other are one place: { x, y, width, height } in pixels of the screen, the largest change first.
export function places({ across, down, values }, limit) {
  const open = new Set(values.flatMap((value, i) => value > limit ? [i] : [])), found = [];
  for (const first of open) {
    const place = { left: across, right: 0, top: down, bottom: 0, size: 0, worst: 0 }, todo = [first];
    open.delete(first);
    while (todo.length) {
      const i = todo.pop(), x = i % across, y = (i - x) / across;
      Object.assign(place, { left: Math.min(place.left, x), right: Math.max(place.right, x), top: Math.min(place.top, y), bottom: Math.max(place.bottom, y), size: place.size + 1, worst: Math.max(place.worst, values[i]) });
      for (let dy = -1; dy <= 1; dy += 1) {
        for (let dx = -1; dx <= 1; dx += 1) {
          const next = (y + dy) * across + x + dx;
          if (x + dx >= 0 && x + dx < across && open.delete(next)) todo.push(next);
        }
      }
    }
    const px = 2 * BLOCK;
    found.push({ x: place.left * px, y: place.top * px, width: (place.right - place.left + 1) * px, height: (place.bottom - place.top + 1) * px, blocks: place.size, worst: place.worst });
  }
  return found.sort((a, b) => b.blocks * b.worst - a.blocks * a.worst);
}

// The approved picture, the new one, and the new one in grey with the changed places in colour and a frame around them.
export function sideBySide(before, after, found) {
  const { width, height } = after, gap = 12, wide = width * 3 + gap * 2, high = Math.max(height, before ? before.height : 0), data = Buffer.alloc(wide * high * 3, 128);
  const put = (picture, left) => { for (let y = 0; y < picture.height; y += 1) picture.data.copy(data, (y * wide + left) * 3, y * picture.width * 3, y * picture.width * 3 + Math.min(picture.width, width) * 3); };
  if (before) put(before, 0);
  put(after, width + gap);
  const left = 2 * (width + gap);
  const dot = (x, y, colour) => { if (x >= 0 && y >= 0 && x < width && y < height) data.set(colour, (y * wide + left + x) * 3); };
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const i = (y * width + x) * 3, grey = 90 + ((after.data[i] * 3 + after.data[i + 1] * 6 + after.data[i + 2]) / 10) * 0.25;
      dot(x, y, [grey, grey, grey]);
    }
  }
  for (const place of found) {
    const [x0, y0, x1, y1] = [place.x / 2, place.y / 2, (place.x + place.width) / 2 - 1, (place.y + place.height) / 2 - 1];
    for (let y = y0; y <= y1; y += 1) for (let x = x0; x <= x1; x += 1) if (x < width && y < height) dot(x, y, after.data.subarray((y * width + x) * 3, (y * width + x) * 3 + 3));
    for (let edge = 1; edge <= 2; edge += 1) {
      for (let x = x0 - edge; x <= x1 + edge; x += 1) for (const y of [y0 - edge, y1 + edge]) dot(x, y, [255, 0, 200]);
      for (let y = y0 - edge; y <= y1 + edge; y += 1) for (const x of [x0 - edge, x1 + edge]) dot(x, y, [255, 0, 200]);
    }
  }
  return write({ width: wide, height: high, data });
}
