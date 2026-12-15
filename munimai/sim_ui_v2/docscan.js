/* Document detection and de-skew in plain JavaScript. Works on {data, width, height} RGBA images, so it runs in the
   browser and under Node for tests. Assumes a light sheet on a darker surface, tilted less than 45 degrees. */
(function (root) {
  'use strict';

  function gray(img) {
    var n = img.width * img.height, g = new Uint8Array(n), d = img.data;
    for (var i = 0, j = 0; i < n; i++, j += 4) g[i] = (d[j] * 77 + d[j + 1] * 150 + d[j + 2] * 29) >> 8;
    return g;
  }

  function otsu(g) {
    var hist = new Array(256).fill(0), i, sum = 0, wB = 0, sumB = 0, best = 0, cut = 127;
    for (i = 0; i < g.length; i++) hist[g[i]]++;
    for (i = 0; i < 256; i++) sum += i * hist[i];
    for (i = 0; i < 256; i++) {
      wB += hist[i];
      if (!wB) continue;
      var wF = g.length - wB;
      if (!wF) break;
      sumB += i * hist[i];
      var diff = sumB / wB - (sum - sumB) / wF, v = wB * wF * diff * diff;
      if (v > best) { best = v; cut = i; }
    }
    return cut;
  }

  // 3x3 erode (keep = all set) or dilate (keep = any set)
  function morph(m, w, h, erode) {
    var out = new Uint8Array(m.length);
    for (var y = 1; y < h - 1; y++) for (var x = 1; x < w - 1; x++) {
      var i = y * w + x, s = m[i - w - 1] + m[i - w] + m[i - w + 1] + m[i - 1] + m[i] + m[i + 1] + m[i + w - 1] + m[i + w] + m[i + w + 1];
      out[i] = erode ? (s === 9 ? 1 : 0) : (s > 0 ? 1 : 0);
    }
    return out;
  }

  function largestBlob(m, w, h) {
    var seen = new Uint8Array(m.length), stack = new Int32Array(m.length), best = null;
    for (var start = 0; start < m.length; start++) {
      if (!m[start] || seen[start]) continue;
      var top = 0, size = 0, c = [null, null, null, null], v = [Infinity, -Infinity, -Infinity, Infinity];
      stack[top++] = start; seen[start] = 1;
      while (top) {
        var p = stack[--top], x = p % w, y = (p - x) / w, a = x + y, b = x - y;
        size++;
        if (a < v[0]) { v[0] = a; c[0] = [x, y]; }   // top-left
        if (b > v[1]) { v[1] = b; c[1] = [x, y]; }   // top-right
        if (a > v[2]) { v[2] = a; c[2] = [x, y]; }   // bottom-right
        if (b < v[3]) { v[3] = b; c[3] = [x, y]; }   // bottom-left
        var nb = [x > 0 ? p - 1 : -1, x < w - 1 ? p + 1 : -1, y > 0 ? p - w : -1, y < h - 1 ? p + w : -1];
        for (var k = 0; k < 4; k++) { var q = nb[k]; if (q >= 0 && m[q] && !seen[q]) { seen[q] = 1; stack[top++] = q; } }
      }
      if (!best || size > best.size) best = { size: size, corners: c };
    }
    return best;
  }

  function area(q) {
    var s = 0;
    for (var i = 0; i < 4; i++) { var a = q[i], b = q[(i + 1) % 4]; s += a[0] * b[1] - b[0] * a[1]; }
    return Math.abs(s) / 2;
  }

  /* Returns {corners:[tl,tr,br,bl] in image pixels, confidence 0..1} or null when no sheet is clear. */
  function detect(img) {
    var w = img.width, h = img.height, g = gray(img), cut = otsu(g), m = new Uint8Array(g.length), i, lo = 0, nl = 0, hi = 0, nh = 0;
    for (i = 0; i < g.length; i++) {
      if (g[i] > cut) { m[i] = 1; hi += g[i]; nh++; } else { lo += g[i]; nl++; }
    }
    if (!nl || !nh || hi / nh - lo / nl < 30) return null;   // no real contrast
    var blob = largestBlob(morph(morph(m, w, h, true), w, h, false), w, h);
    if (!blob) return null;
    var q = blob.corners, qa = area(q), frame = w * h;
    if (qa < frame * 0.15 || qa > frame * 0.97) return null;
    var fill = blob.size / qa;   // near 1 when the blob really is a four-sided sheet (text holes lower it a little)
    if (fill < 0.6 || fill > 1.2) return null;
    return { corners: q, confidence: Math.max(0, 1 - Math.abs(1 - fill) * 2) };
  }

  function solve(A, b) {
    var n = b.length, i, j, k;
    for (i = 0; i < n; i++) {
      var p = i;
      for (k = i + 1; k < n; k++) if (Math.abs(A[k][i]) > Math.abs(A[p][i])) p = k;
      var t = A[i]; A[i] = A[p]; A[p] = t; var tb = b[i]; b[i] = b[p]; b[p] = tb;
      if (Math.abs(A[i][i]) < 1e-10) return null;
      for (k = i + 1; k < n; k++) {
        var f = A[k][i] / A[i][i];
        for (j = i; j < n; j++) A[k][j] -= f * A[i][j];
        b[k] -= f * b[i];
      }
    }
    var x = new Array(n);
    for (i = n - 1; i >= 0; i--) {
      var s = b[i];
      for (j = i + 1; j < n; j++) s -= A[i][j] * x[j];
      x[i] = s / A[i][i];
    }
    return x;
  }

  // 3x3 transform (h33 = 1) that maps each from[i] to to[i]
  function homography(from, to) {
    var A = [], b = [];
    for (var i = 0; i < 4; i++) {
      var x = from[i][0], y = from[i][1], u = to[i][0], v = to[i][1];
      A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.push(u);
      A.push([0, 0, 0, x, y, 1, -v * x, -v * y]); b.push(v);
    }
    return solve(A, b);
  }

  function outputSize(q, maxSide) {
    var d = function (a, b) { return Math.hypot(a[0] - b[0], a[1] - b[1]); };
    var w = Math.max(d(q[0], q[1]), d(q[3], q[2])), h = Math.max(d(q[0], q[3]), d(q[1], q[2]));
    var k = Math.min(1, (maxSide || 1600) / Math.max(w, h));
    return { width: Math.max(1, Math.round(w * k)), height: Math.max(1, Math.round(h * k)) };
  }

  /* Cut the quad out of img and flatten it. Returns {data, width, height} or null for a degenerate quad. */
  function warp(img, q, maxSide) {
    var size = outputSize(q, maxSide), W = size.width, H = size.height;
    var m = homography([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], q);
    if (!m) return null;
    var out = new Uint8ClampedArray(W * H * 4), d = img.data, sw = img.width, sh = img.height, o = 0;
    for (var y = 0; y < H; y++) for (var x = 0; x < W; x++, o += 4) {
      var z = m[6] * x + m[7] * y + 1;
      var sx = Math.min(sw - 1, Math.max(0, (m[0] * x + m[1] * y + m[2]) / z));
      var sy = Math.min(sh - 1, Math.max(0, (m[3] * x + m[4] * y + m[5]) / z));
      var x0 = sx | 0, y0 = sy | 0, x1 = Math.min(sw - 1, x0 + 1), y1 = Math.min(sh - 1, y0 + 1), fx = sx - x0, fy = sy - y0;
      var a = (y0 * sw + x0) * 4, b = (y0 * sw + x1) * 4, c = (y1 * sw + x0) * 4, e = (y1 * sw + x1) * 4;
      for (var k = 0; k < 3; k++) {
        out[o + k] = (d[a + k] * (1 - fx) + d[b + k] * fx) * (1 - fy) + (d[c + k] * (1 - fx) + d[e + k] * fx) * fy;
      }
      out[o + 3] = 255;
    }
    return { data: out, width: W, height: H };
  }

  var api = { detect: detect, warp: warp, homography: homography, outputSize: outputSize };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.DocScan = api;
})(this);
