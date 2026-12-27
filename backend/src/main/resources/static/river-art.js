/* 山水长卷. Draw the ridges, trees and sail once per composition.
 * Only the individual planes move during navigation. No network assets or
 * continuous canvas loop on reading pages. */
const RiverArt = (() => {
  'use strict';
  const inWorker = typeof document === 'undefined';
  const W = 1440,
    H = 400,
    pi = Math.PI,
    tau = 2 * pi;
  const { sin, cos, abs, max, min, exp, round } = Math;
  const clamp = (t) => min(1, max(0, t)),
    smooth = (t) => clamp(t) ** 2 * (3 - 2 * clamp(t)),
    mix = (a, b, t) => a + (b - a) * t;
  function rng(seed) {
    let s = seed >>> 0;
    return () => (s = (Math.imul(1664525, s) + 1013904223) >>> 0) / 4294967296;
  }
  function raster(w = W, h = H, d = 1.25) {
    const width = round(w*d), height = round(h*d);
    const canvas = inWorker ? new OffscreenCanvas(width, height) : document.createElement('canvas');
    if (!inWorker) {
      canvas.width = width;
      canvas.height = height;
    }
    const g = canvas.getContext('2d', {willReadFrequently:true});
    if (!g) throw new Error('Canvas unavailable');
    g.scale(d, d);
    g.lineCap = 'round';
    g.lineJoin = 'round';
    return g;
  }
  function ink(g, fill, stroke, size = 1) {
    if (fill) {
      g.fillStyle = fill;
      g.fill();
    }
    if (stroke) {
      g.strokeStyle = stroke;
      g.lineWidth = size;
      g.stroke();
    }
  }
  function poly(g, p, f, s, w = 1) {
    g.beginPath();
    g.moveTo(p[0], p[1]);
    for (let i = 2; i < p.length; i += 2) g.lineTo(p[i], p[i + 1]);
    if (f) g.closePath();
    ink(g, f, s, w);
  }
  function path(g, d, f, s, w = 1) {
    const p = new Path2D(d);
    if (f) {
      g.fillStyle = f;
      g.fill(p);
    }
    if (s) {
      g.strokeStyle = s;
      g.lineWidth = w;
      g.stroke(p);
    }
  }
  function ellipse(g, x, y, a, b, c, s, w = 1, angle = 0) {
    g.beginPath();
    g.ellipse(x, y, a, b, angle, 0, tau);
    ink(g, c, s, w);
  }
  function circle(g, x, y, r, c, s, w = 1) {
    ellipse(g, x, y, r, r, c, s, w);
  }
  function line(g, x, y, a, b, s, w = 1) {
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(a, b);
    ink(g, null, s, w);
  }
  function block(g, x, y, w, h, f) {
    g.fillStyle = f;
    g.fillRect(x, y, w, h);
  }
  function stops(g, a) {
    a.forEach((v, i) =>
      typeof v === 'string' ? g.addColorStop(i / (a.length - 1), v) : g.addColorStop(v[0], v[1])
    );
    return g;
  }
  function linear(g, x1, y1, x2, y2, ...a) {
    return stops(g.createLinearGradient(x1, y1, x2, y2), a);
  }
  function place(g, x, y, ang, scale, draw) {
    g.save();
    g.translate(x, y);
    g.rotate(ang);
    g.scale(scale, scale);
    draw();
    g.restore();
  }
  function grain(g, w, h, seed, n, dark, light) {
    const r = rng(seed);
    for (let i = 0; i < n; i++) {
      g.fillStyle = r() > 0.55 ? dark : light;
      g.fillRect(r() * w, r() * h, r() * 1.5 + 0.2, r() + 0.3);
    }
  }
  function noise(x) {
    return (
      sin(x) * 0.36 +
      sin(2.5 * x + 2) * 0.22 +
      sin(8.9 * x) * 0.16 +
      sin(19 * x + 7) * 0.11 +
      sin(42 * x) * 0.07 +
      sin(103 * x) * 0.05 +
      sin(206 * x) * 0.03 +
      sin(371 * x) * 0.012
    );
  }
  function birds(g, x, y, k, colour, count = 5, tilt = 0) {
    for (let i = 0; i < count; i++) {
      place(
        g,
        x + [0, 51, 95, -44, 135, -75, 62][i] * k,
        y + [0, -14, -32, -23, -22, 5, 21][i] * k,
        -0.18 + sin(i * 3) * 0.21,
        k * (i === 0 ? 1.15 : 0.55 + 0.36 * cos(2 * i)),
        () => {
          const v = 5 + sin(tilt + i * 5) * 4;
          path(
            g,
            'M-15 -' +
              v +
              ' Q-5 -' +
              (v + 1) +
              ' 0 -.5 Q5 -' +
              (v + 1) +
              ' 15 -' +
              v +
              ' Q4 -' +
              (v - 1) +
              ' 0 3 Q-4 -' +
              (v - 1) +
              ' -15 -' +
              v,
            colour
          );
        }
      );
    }
  }
  // Water and mineral pigment, painted on separate planes so each moves at its own depth.
  function pine(g, x, y, height, c, r) {
    place(g, x, y, (r() - 0.5) * 0.28, height / 100, () => {
      poly(g, [-2, 0, -0.3, -99, 1.5, 0], c);
      for (let b = 0; b < 15; b++) {
        const z = b / 15,
          v = -98 + 82 * z;
        const side = b % 2 ? 1 : -1,
          len = (3 + 20 * z) * side * (r() * 0.5 + 0.65);
        poly(
          g,
          [
            0,
            v - 10,
            len * 0.6,
            v + 1,
            len,
            v - 3 + r() * 6,
            len * 0.8,
            v + 3,
            len * 0.54,
            v + 2,
            len * 0.37,
            v + 6,
            0,
            v + 3
          ],
          c
        );
      }
    });
  }
  function temple(g, x, y, k) {
    const black = '#193e35',
      gold = '#edc779',
      lit = '#efd6aa';
    place(g, x, y, 0, k, () => {
      block(g, -36, -5, 72, 6, black);
      block(g, -31, -8, 62, 4, '#426456');
      for (let i = 0; i < 5; i++) {
        let b = -i * 21 - 8,
          w = 33 - i * 3.8;
        block(g, -w * 0.63, b - 16, w * 1.26, 16, black);
        block(g, -w * 0.6, b - 12, w * 1.19, 10, '#ad4d28');
        for (let j = -2; j <= 2; j++) {
          block(g, j * w * 0.215 - 2, b - 10, 4, 8, j === 0 ? black : lit);
        }
        let tip = b - (i === 4 ? 40 : 32);
        g.beginPath();
        g.moveTo(-w - 4, b - 23);
        g.quadraticCurveTo(-w, b - 14, 0, tip);
        g.quadraticCurveTo(w, b - 14, w + 4, b - 23);
        g.quadraticCurveTo(w, b - 15, w - 7, b - 13);
        g.lineTo(-w + 7, b - 13);
        g.closePath();
        ink(g, black);
        poly(g, [-w - 3, b - 22, -w + 4, b - 17, 0, b - 17, w - 4, b - 17, w + 3, b - 22], null, gold, 0.85);
        for (const d of [-1, 1]) {
          line(g, d * (w + 2), b - 20, d * (w + 2), b - 15, black, 0.8);
          circle(g, d * (w + 2), b - 14, 1.3, gold);
        }
      }
      line(g, 0, -126, 0, -151, black, 1.35);
      for (let n = 0; n < 4; n++) circle(g, 0, -130 - n * 3.8, 3.5 - n * 0.6, black);
    });
  }
  function ridge(g, fn, base, top, foot, r, details = 1) {
    const points = [-420, base];
    for (let x = 0; x < 1450; x += 1.6) points.push(x, fn(x));
    points.push(1881, base);
    g.save();
    poly(g, points, linear(g, 0, base - 174, 0, base, top, foot));
    g.clip();
    for (let i = 0; i < 630 * details; i++) {
      const x = r() * 1110 + 360,
        y = fn(x) - 4,
        dy = (base - y) * (0.44 + r());
      g.globalAlpha = 0.035 + r() * 0.065;
      const d = -(12 + r() * 38);
      poly(
        g,
        [x, y, x + d * 0.38, y + dy * 0.42, x + d, y + dy, x + d * 1.6 - 9, y + dy, x - 12, y + dy * 0.27],
        r() > 0.36 ? '#0b352b' : '#fff6db'
      );
    }
    for (let i = 0; i < 1280 * details; i++) {
      const x = r() * 1230 + 320,
        y = fn(x) + r() * 100,
        d = r() * 40;
      g.globalAlpha = 0.07 + r() * 0.18;
      poly(
        g,
        [x, y, x + d * 0.4, y - d * 0.65, x + d * 0.45, y - d * 0.76, x + d * 0.65, y - d],
        null,
        r() > 0.66 ? '#fff0b7' : '#17382a',
        r() * 0.75 + 0.38
      );
    }
    g.restore();
  }
  function lightBoat(g, x, y, k) {
    place(g, x, y, 0, k, () => {
      for (let i = 0; i < 9; i++)
        line(g, -63 - i * 3, 5 + i * 2, 32 - i * 4, 5 + i * 2, i % 2 ? '#31564955' : '#fff4d1', 1.2);
      poly(g, [-48, -6, -25, -1, 31, -1, 50, -9, 41, -1, 28, 4, -32, 4], '#1e3a2e');
      line(g, -9, -94, -9, 0, '#382c1a', 1.9);
      line(g, -9, -92, -39, -6, '#4c3c21', 0.9);
      path(
        g,
        'M-6 -89 Q21 -61 31 -14 Q15 -10 -5 -10 Z',
        linear(g, -7, -20, 29, -35, '#943624', '#da4b22', '#e88840'),
        '#ac411e',
        0.7
      );
      path(g, 'M-12 -67 Q-18 -28 -36 -13 L-12 -10Z', '#fff1cb', '#4f4e2c', 0.8);
      for (let i = 0; i < 8; i++) line(g, -6, -80 + i * 9, 2 + i * 3.9, -80 + i * 9, '#71351ebd', 0.65);
      line(g, -9, -90, 28, -6, '#61371b', 0.8);
      path(g, 'M-9 -94 q-14 -7 -22 -2 q12 -1 22 4Z', '#ab3e27');
      circle(g, 24, -9, 2.1, '#143a2c');
      poly(g, [23, -8, 20, -2, 28, -2, 26, -8], '#17372b');
      line(g, 27, -8, 37, 7, '#17372b', 1);
    });
  }
  function mountainView(n) {
    const r = rng(826 + n * 377);
    const sky = raster(),
      mid = raster(),
      front = raster(),
      far = raster();
    const sx = [1100, 1000, 1180][n],
      sy = [124, 139, 104][n];
    for (let i = 0; i < 60; i++) {
      const x = r() * 1020 + 410,
        y = r() * 245;
      ellipse(sky, x, y, 12 + r() * 150, 0.35 + r() * 1.3, i % 3 ? '#fffbeb80' : '#dbb68149');
    }
    const z = n * 110;
    const f1 = (x) => 165 + noise(x * 0.021 + n) * 51 - 51 * cos(x * 0.014 + z) - 27 * sin(x * 0.024 + 2);
    ridge(far, f1, 293, '#90aaa2', '#f7f0dc', r, 0.5);
    const f2 = (x) =>
      186 + noise(x * 0.025 + z) * 54 - 72 * cos((x - 1232 + z) * 0.018) - 31 * sin(x * 0.024 + n * 8);
    ridge(far, f2, 302, '#587e78', '#efe8ce', r);
    for (let i = 0; i < 53; i++) {
      let x = 620 + r() * 860,
        y = 151 + r() * 108;
      ellipse(far, x, y, r() * 130 + 25, r() * 3 + 0.4, '#fffae85a');
    }
    const f3 = (x) =>
      239 +
      noise(x * 0.033 + n) * 36 -
      89 * exp(-(((x - 765 + n * 50) / 99) ** 2)) -
      99 * exp(-(((x - 1300 - z * 0.33) / 120) ** 2)) +
      24 * cos(x * 0.02);
    ridge(mid, f3, 300, '#295951', '#cbd3ba', r);
    for (let i = 0; i < 230; i++) {
      let x = r() * 1550 + 170;
      pine(mid, x, f3(x) + 2, 4 + r() * 11, '#315c508c', r);
    }
    block(mid, 0, 298, W, H - 298, linear(mid, 0, 300, 0, 400, '#e7e4c8', '#f7edd1', '#d7dcc4'));
    for (let i = 0; i < 640; i++) {
      const x = 470 + r() * 1100,
        y = 298 + r() * 110;
      line(mid, x, y, x + 4 + r() ** 3 * 95, y, r() > 0.48 ? '#4e766338' : '#fffcdfbc', r() * 1.6 + 0.2);
    }
    for (let i = 0; i < 85; i++) {
      let x = sx + (r() - 0.5) * 130,
        y = 301 + r() * 85;
      line(mid, x, y, x + 5 + r() * 30, y, i % 2 ? '#f7b55870' : '#fffbe4', r() * 2);
    }
    const prom = [1188, 1220, 1135][n];
    const f4 = (x) =>
      318 -
      85 * exp(-(((x - prom) / 104) ** 2)) -
      64 * exp(-(((x - prom - 153) / 121) ** 2)) +
      noise(x * 0.034 + 2 * n) * 21;
    for (let i = 0; i < 210; i++) {
      let x = prom - 110 + r() * 570;
      if (abs(x - prom) > 42) pine(front, x, f4(x) + 8, 9 + r() * 49, '#285646', r);
    }
    temple(front, prom, f4(prom) + 6, 0.93);
    const pts = [prom - 176, 321];
    for (let x = prom - 176; x < 1450; x++)
      pts.push(x, mix(321, min(320, f4(x)), smooth((x - prom + 176) / 68)));
    pts.push(1900, 324);
    poly(front, pts, linear(front, 0, 216, 0, 324, '#134837', '#406958', '#71907a'));
    for (let i = 0; i < 120; i++) {
      let x = prom - 119 + r() * 470;
      pine(front, x, min(317, f4(x) + r() * 44), 3 + r() * 26, '#173e30ba', r);
    }
    const f5 = (x) =>
      385 -
      103 * exp(-(((x - 1420) / 127) ** 2)) -
      41 * exp(-(((x - 1275) / 85) ** 2)) +
      noise(x * 0.029 + n) * 27;
    for (let i = 0; i < 130; i++) {
      let x = 1195 + r() * 338;
      pine(front, x, f5(x) + 5, 18 + r() * (x - 1110) * 0.59, '#1f4438', r);
    }
    for (let i = 0; i < 22; i++) {
      let x = 1260 + r() * 236;
      pine(front, x, f5(x) + 5, 35 + r() * 175, '#153b2e', r);
    }
    const shore = [1080, 378];
    for (let x = 1110; x < 1690; x += 3) shore.push(x, min(379, f5(x)));
    shore.push(1690, 405, 1250, 405);
    poly(front, shore, '#143d31');
    for (let i = 0; i < 76; i++) {
      let x = 988 + r() * 288,
        y = 325 + r() * 72;
      if (y > f5(x + 47)) continue;
      line(front, x, y, x + r() * 94 + 4, y, r() > 0.38 ? '#173f3270' : '#fff8ce91', r() * 1.6 + 0.3);
    }

    const boat = raster(128, 120),
      flock = raster(240, 88);
    lightBoat(boat, 64, 97, 0.85);
    birds(flock, 78, 56, 0.9, '#233f35', 5, 10);
    const fibre = raster(148, 136, 1);
    grain(fibre, 148, 136, 256, 2700, '#5d3f1412', '#fffceb38');
    sky.fillStyle = sky.createPattern(fibre.canvas, 'repeat');
    sky.fillRect(0, 0, W, H);
    return { sx, sy, boatX: [898, 939, 1008][n], sky, far, mid, front, boat, flock };
  }
  // The first illustration is needed synchronously. Draw the two remaining
  // compositions off the UI thread, before the user opens another page.
  // Only transferable pixels and layout numbers cross the worker boundary.
  if (inWorker) {
    self.onmessage = ({data:variants}) => {
      for (const n of variants) {
        const {sx,sy,boatX,...layers} = mountainView(n);
        const images = {};
        for (const [key,ctx] of Object.entries(layers)) images[key] = ctx.canvas.transferToImageBitmap();
        self.postMessage({n,sx,sy,boatX,images},Object.values(images));
      }
      self.close();
    };
    return;
  }
  const script = document.currentScript?.src;
  const plates = new Map();
  function prepareOthers(first) {
    if (!script || !window.Worker || !window.OffscreenCanvas ||
        !OffscreenCanvas.prototype.transferToImageBitmap || navigator.deviceMemory < 4) return;
    let worker;
    try {
      worker = new Worker(script);
    } catch {
      return; // A restricted WebView can still draw each scene on demand.
    }
    worker.onmessage = ({data:{n,sx,sy,boatX,images}}) => {
      // A fast click may already have drawn this variant on the main thread.
      if (plates.has(n)) {
        for (const image of Object.values(images)) image.close();
      } else {
        plates.set(n,{sx,sy,boatX,images});
      }
    };
    worker.onerror = () => worker.terminate();
    worker.postMessage([0,1,2].filter(n => n !== first));
  }
  function create(n) {
    if (!plates.has(n)) {
      const {sx,sy,boatX,...layers} = mountainView(n);
      const images = Object.fromEntries(Object.entries(layers).map(([key,ctx]) => [key,ctx.canvas]));
      plates.set(n,{sx,sy,boatX,images});
      if (plates.size === 1) prepareOthers(n);
    }
    const { sx, sy, boatX, images } = plates.get(n);
    const leaf = document.createElement('div');
    leaf.className = 'river-art';
    leaf.setAttribute('aria-hidden', 'true');
    leaf.style.setProperty('--sun-x', (100 * sx) / W + '%');
    leaf.style.setProperty('--sun-y', (100 * sy) / H + '%');
    leaf.style.setProperty('--boat-x', (100 * boatX) / W + '%');
    leaf.innerHTML = '<i class="river-sun"></i><i class="river-wave"></i>';
    for (const [key, image] of Object.entries(images)) {
      // Keep only the paint in the cache. A mounted canvas would also retain
      // the previous page, including its forms, when switching accounts.
      const canvas = document.createElement('canvas');
      canvas.width = image.width;
      canvas.height = image.height;
      canvas.getContext('2d').drawImage(image, 0, 0);
      canvas.className = 'river-' + key;
      leaf.append(canvas);
    }
    return leaf;
  }
  return { create };
})();
