/**
 * Dynamic multi-atlas sleeve cloth lighting baker for Sophia v3-r2.
 * Generalizes bake-v2-sleeves.mjs to work cleanly regardless of which texture atlas page(s)
 * PSD2Live packs UpperArm*, ForearmSide*, Elbow*, and ElbowShadeL onto.
 * Always reads raw original.4096/texture_XX.png so re-running is 100% idempotent.
 */
import { chromium } from 'playwright';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
import utils from 'playwright-core/lib/utilsBundle';

const root = 'models/v2-anatomy/';
const json = async (f) => JSON.parse(await readFile(f, 'utf8'));
const modelPath = root + 'original.model3.json';
const model = await json(modelPath);
const files = model.FileReferences;
const idsPath = existsSync('authoring/v2-anatomy/candidate-ids.json')
  ? 'authoring/v2-anatomy/candidate-ids.json'
  : 'authoring/v2-anatomy/ids.json';
const ids = await json(idsPath);
const { anatomy } = await json('authoring/v2-anatomy/parts-spec.json');
const hash = (data) => createHash('sha256').update(data).digest('hex');
const moc = await readFile(root + files.Moc);

async function readGeometry() {
  const browser = await chromium.launch({ channel: 'msedge' });
  try {
    const page = await browser.newPage();
    await page.route('https://material.invalid/**', (r) => r.fulfill({ body: '<body></body>', contentType: 'text/html' }));
    await page.goto('https://material.invalid/');
    await page.addScriptTag({ path: 'vendor/cubism/CubismSdkForWeb-5-r.5/Core/live2dcubismcore.min.js' });
    return await page.evaluate(({ ids, bytes }) => {
      const core = window.Live2DCubismCore;
      const mocObj = core.Moc.fromArrayBuffer(Uint8Array.from(atob(bytes), (s) => s.charCodeAt(0)).buffer);
      const m = core.Model.fromMoc(mocObj);
      m.update();
      const d = m.drawables;
      const meshes = {};
      const { CanvasOriginX: cx, CanvasOriginY: cy, PixelsPerUnit: ppu } = m.canvasinfo;
      for (const [key, id] of Object.entries(ids)) {
        const i = d.ids.indexOf(id);
        if (i < 0) continue;
        meshes[key] = {
          atlas: d.textureIndices[i],
          uv: [...d.vertexUvs[i]],
          indices: [...d.indices[i]],
          xy: Array.from(d.vertexPositions[i], (v, j) => (j % 2 ? cy - v * ppu : cx + 600 + v * ppu)),
        };
      }
      m.release();
      mocObj._release();
      return meshes;
    }, { ids, bytes: moc.toString('base64') });
  } finally {
    await browser.close();
  }
}

const smooth = (a, b, v) => {
  const t = Math.min(1, Math.max(0, (v - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

function clothLight(x, y, side, upper) {
  if (upper) {
    const t = smooth(-165, -39, y);
    const sideLight = smooth(31, 77, -x);
    const u = t * (sideLight * (side === 'L' ? 0.49 : 0.6) + 0.065);
    return [1 - 0.245 * u, 1 - 0.187 * u, 1 - 0.103 * u];
  }
  const inset = 6 + 6 * smooth(-55, 30, y) - 9 * smooth(30, 142, y);
  const crest = -59 + 0.5 * Math.hypot(x - inset, 9) + 0.002 * (x - inset) ** 2;
  const cap = 1 - smooth(crest - 8, crest + 15, y);
  const seam = smooth(27, 64, inset - x);
  const rim = smooth(45, 85, x);
  const fade = 1 - smooth(58, 205, y);
  let shade = (0.87 * (cap + seam - cap * seam) + 0.08 * seam) * fade;
  const join = side === 'L' ? 0.42 * smooth(-20, -72, x) : smooth(47, 1, x);
  const blend = smooth(-73, -6, y);
  shade *= join + (1 - join) * blend;
  if (side === 'L') {
    const tip = smooth(-78, -48, y) * smooth(2, -34, x);
    shade = Math.min(1, shade * (0.84 + 0.16 * smooth(-32, 22, y)) + 0.38 * cap * tip);
  }
  return [
    1 - 0.245 * shade + 0.087 * rim * fade,
    1 - 0.187 * shade + 0.054 * rim * fade,
    1 - 0.103 * shade + 0.033 * rim * fade,
  ];
}

const meshes = await readGeometry();
const pageCount = files.Textures.length;
const pages = [];
for (let p = 0; p < pageCount; p++) {
  const rawName = `original.4096/texture_${String(p).padStart(2, '0')}.png`;
  const rawBuf = await readFile(root + rawName);
  const decoded = utils.PNG.sync.read(rawBuf);
  pages.push({
    index: p,
    rawName,
    rawSha256: hash(rawBuf),
    w: decoded.width,
    h: decoded.height,
    data: decoded.data,
    covered: new Uint8Array(decoded.width * decoded.height),
    dirty: false,
  });
}

const counts = {};
const pageMap = {};
for (const side of ['R', 'L']) {
  const sign = side === 'R' ? 1 : -1;
  const ox = anatomy.x_mid - sign * anatomy.shoulder_half_span;
  const oy = anatomy.shoulder_y + anatomy.l_upper;
  const parts = ['UpperArm', 'ForearmSide', 'ElbowTip', 'ElbowInk', 'ElbowFold'];
  if (side === 'L') parts.push('ElbowShade');
  for (const part of parts) {
    const name = part + side;
    assert.ok(meshes[name], `Missing mesh ${name} in moc3`);
    const { atlas, uv, indices, xy } = meshes[name];
    assert.ok(atlas >= 0 && atlas < pages.length, `Invalid atlas ${atlas} for ${name}`);
    const pg = pages[atlas];
    const { w, h, data, covered } = pg;
    pg.dirty = true;
    pageMap[name] = atlas;

    const vertex = (i) => [uv[i * 2] * w, (1 - uv[i * 2 + 1]) * h, sign * (xy[i * 2] - ox), xy[i * 2 + 1] - oy];
    let pixels = 0;
    for (let i = 0; i < indices.length; i += 3) {
      const [[u, v, x, y], [u1, v1, x1, y1], [u2, v2, x2, y2]] = indices.slice(i, i + 3).map(vertex);
      const det = (u1 - u) * (v2 - v) - (u2 - u) * (v1 - v);
      if (Math.abs(det) < 1e-6) continue;
      for (let j = Math.max(0, Math.floor(Math.min(v, v1, v2))); j < Math.min(h, Math.max(v, v1, v2)); j++) {
        for (let k = Math.max(0, Math.floor(Math.min(u, u1, u2))); k < Math.min(w, Math.max(u, u1, u2)); k++) {
          const s = k + 0.5 - u;
          const t = j + 0.5 - v;
          const a = (s * (v2 - v) - t * (u2 - u)) / det;
          const b = (t * (u1 - u) - s * (v1 - v)) / det;
          if (a < 0 || b < 0 || a + b > 1) continue;
          const p = j * w + k;
          if (covered[p] || data[4 * p + 3] === 0) continue;
          covered[p] = 1;
          const lx = x + a * (x1 - x) + b * (x2 - x);
          const ly = y + a * (y1 - y) + b * (y2 - y);
          assert.ok(Math.abs(lx) < 125 && ly >= -510 && ly < 350, `${name} out of sleeve bounds: ${[lx, ly]}`);

          if (part === 'ElbowShade') {
            data[4 * p] = 52;
            data[4 * p + 1] = 98;
            data[4 * p + 2] = 151;
            pixels++;
            continue;
          }
          const light = clothLight(lx, ly, side, part === 'UpperArm');
          if (part === 'UpperArm' ? ly <= -195 : ly >= 222 && side === 'R') continue;
          if (part === 'ElbowFold') {
            const valley = smooth(24, 53, lx) * smooth(90, 63, lx);
            for (let ch = 0; ch < 3; ch++) light[ch] *= 1 - [0.31, 0.26, 0.19][ch] * valley;
          }
          if (part === 'ForearmSide' && side === 'L') {
            const fall = smooth(32, 104, ly) * smooth(226, 214, ly) * smooth(-23, -63, lx);
            const turn = smooth(215, 234, ly) * smooth(-14, -34, lx);
            for (let ch = 0; ch < 3; ch++) light[ch] *= 1 - [0.19, 0.145, 0.086][ch] * fall - [0.114, 0.142, 0.14][ch] * turn;
          }
          const spec = smooth(191, 226, data[4 * p]) * (part === 'UpperArm'
            ? smooth(-195, -66, ly)
            : smooth(0.996, 0.925, light[0]) * smooth(221, 209, ly));
          const bounce = part === 'ForearmSide'
            ? 0.79 * smooth(27, 63, lx) * smooth(11, -24, ly) * smooth(145, 183, data[p * 4 + 1])
            : 0;
          for (let ch = 0; ch < 3; ch++) {
            const value = (data[4 * p + ch] * (1 - spec) + [196, 224, 236][ch] * spec) * light[ch];
            data[4 * p + ch] = Math.round(Math.min(255, value * (1 - bounce) + [189, 215, 233][ch] * bounce));
          }
          if (side === 'L' && (part === 'ForearmSide' || part === 'UpperArm')) {
            const arm = part === 'UpperArm';
            const band = arm ? smooth(-222, -84, ly) : 1 - smooth(5, 106, ly);
            const inner = smooth(49, 70, lx);
            const outer = smooth(22, 55, -lx);
            const shade = inner * 0.64 + outer * (0.22 + 0.22 * smooth(-70, 0, ly));
            const blue = [191 - 45 * shade, 220 - 35 * shade, 233 - 20 * shade];
            const weight = (arm ? 0.84 : 0.94 - 0.44 * outer * smooth(-42, 26, ly)) * band * smooth(127, 171, data[4 * p + 1]);
            for (let ch = 0; ch < 3; ch++) {
              const current = data[4 * p + ch];
              const goal = blue[ch] + smooth(54, 65, -lx) * (ch === 2 ? 9 : 18);
              data[4 * p + ch] = Math.round(current + weight * (goal - current));
            }
          }
          if (part === 'UpperArm' || part === 'ForearmSide') {
            const g = data[4 * p + 1];
            const b = data[4 * p + 2];
            const r = data[4 * p];
            const band = part === 'UpperArm' ? smooth(-192, -75, ly) : 1 - smooth(55, 182, ly);
            const cloth = smooth(128, 181, g) * smooth(245, 227, g) * smooth(8, 28, b - r);
            const mix = band * cloth * (part === 'UpperArm' ? 0.46 : 0.40);
            const diffuse = 219 + 0.55 * (g - 219);
            const target = [diffuse - 28, diffuse, diffuse + 14];
            for (let ch = 0; ch < 3; ch++) {
              const index = 4 * p + ch;
              data[index] = Math.round(data[index] + mix * (target[ch] - data[index]));
            }
          }
          if (side === 'L' && part === 'ForearmSide' && lx > 45 && ly < 0) {
            const fade = smooth(-49, -39, ly) * smooth(-3, -19, ly);
            const edge = 1 - Math.min(data[4 * (p - 2) + 3], data[4 * (p - 1 - w) + 3]) / 255;
            for (let ch = 0; ch < 3; ch++) {
              const cur = data[4 * p + ch];
              data[4 * p + ch] = Math.round(cur + 0.90 * edge * fade * (Math.min(cur, [31, 28, 42][ch]) - cur));
            }
          }
          pixels++;
        }
      }
    }
    counts[name] = pixels;
    assert.ok(pixels > 50, name);
  }
}

const bakedPages = [];
for (const pg of pages) {
  if (!pg.dirty) {
    files.Textures[pg.index] = pg.rawName;
    continue;
  }
  const litName = `original.4096/sleeve-light-${String(pg.index).padStart(2, '0')}.png`;
  const rendered = utils.PNG.sync.write({ width: pg.w, height: pg.h, data: pg.data });
  await writeFile(root + litName, rendered);
  files.Textures[pg.index] = litName;
  bakedPages.push({
    page: pg.index,
    source: pg.rawName,
    sourceSha256: pg.rawSha256,
    material: litName,
    materialSha256: hash(rendered),
  });
}

await writeFile(modelPath, JSON.stringify(model, null, 2) + '\n');
await mkdir('reports/v3-r3', { recursive: true });
await writeFile('reports/v3-r3/sleeve-material.json', JSON.stringify({
  revision: 'v3-r3',
  moc3: hash(moc),
  pages: bakedPages,
  pageMap,
  counts,
}, null, 2) + '\n');
console.log('Baked v3-r2 sleeve lighting across pages:', bakedPages.map((x) => `${x.page}:${x.material}`), counts);
