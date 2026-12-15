// Synthetic-image checks for sim_ui_v2/docscan.js.  Run: node eval/docscan_check.js
const assert = require('assert');
const D = require('../sim_ui_v2/docscan.js');

function inside(q, x, y) {
  let sign = 0;
  for (let i = 0; i < 4; i++) {
    const a = q[i], b = q[(i + 1) % 4], c = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]);
    if (c !== 0) { if (sign && Math.sign(c) !== sign) return false; sign = Math.sign(c); }
  }
  return true;
}
// a light sheet with dark "text" lines on a darker, noisy table
function scene(q, table = 60, paper = 225) {
  const width = 320, height = 420, data = new Uint8ClampedArray(width * height * 4);
  let seed = 7;
  const noise = () => { seed = (seed * 16807) % 2147483647; return (seed % 21) - 10; };
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    let v = table;
    if (q && inside(q, x, y)) v = (y % 30 < 4 && inside(q, x - 25, y) && inside(q, x + 25, y)) ? 40 : paper;
    const o = (y * width + x) * 4;
    data[o] = data[o + 1] = data[o + 2] = v + noise(); data[o + 3] = 255;
  }
  return { data, width, height };
}
const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

const cases = {
  straight: [[40, 50], [280, 50], [280, 370], [40, 370]],
  rotated: [[70, 40], [290, 80], [245, 385], [25, 345]],
  perspective: [[80, 60], [240, 70], [295, 380], [30, 365]],
};
for (const [name, q] of Object.entries(cases)) {
  const img = scene(q), r = D.detect(img);
  assert(r, name + ': sheet not found');
  const worst = Math.max(...q.map((p, i) => far(p, r.corners[i])));
  assert(worst <= 6, name + ': corner off by ' + worst.toFixed(1) + ' px');
  const out = D.warp(img, r.corners, 1600);
  let light = 0;
  for (let i = 0; i < out.data.length; i += 4) light += out.data[i] > 150 ? 1 : 0;
  const share = light / (out.width * out.height);
  assert(share > 0.8, name + ': flattened page is only ' + (share * 100).toFixed(0) + '% paper');
  console.log('ok', name, 'worst corner', worst.toFixed(1), 'px, output', out.width + 'x' + out.height);
}
assert.strictEqual(D.detect(scene(null)), null, 'empty table must not be detected');
assert.strictEqual(D.detect(scene(cases.straight, 215, 225)), null, 'no contrast must not be detected');
console.log('ok rejects empty table and no-contrast scene');
