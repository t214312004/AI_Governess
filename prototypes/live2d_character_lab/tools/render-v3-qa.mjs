// Stage 3 Official Cubism Web SDK 5-r.5 Visual QA Pack for Sophia v3-r1.
// Spins up an ephemeral in-process HTTP server + in-memory Vite bundle (no dev server required!)
// and drives the REAL Cubism Web SDK 5-r.5 WebGL2 renderer in headless Edge via Playwright.
// Outputs under reports/v3-r1/stage3-qa/:
//   - endpoints-v3.png       (7 poses + sending_5 side-by-side vs ground-truth fallback PNGs)
//   - closeups-v3.png        (3x close-ups: face/hair/earrings, open cuff, straight/bent elbows, chin hand)
//   - transitions-key-v3.png (key mid-transition frames proving crisp hands & zero wrist detachment)
//   - physics-sway-v3.png    (5-frame head impulse showing HairFront/Side/Back + Earring spring sway)
//   - qa-metrics.json        (metrics, WebGL errors, zero-NaN check)
import http from 'node:http';
import { build } from 'vite';
import { chromium } from 'playwright';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { resolve, join, extname } from 'node:path';

const LAB = resolve(import.meta.dirname, '..');
const MODEL_DIR = join(LAB, 'models/v2-anatomy');
const SDK_DIR = join(LAB, 'vendor/cubism/CubismSdkForWeb-5-r.5');
const FALLBACK_DIR = resolve(LAB, '../../ai_voice_assistant/assets/states/layers');
const OUT_DIR = join(LAB, 'reports/v3-r3/stage3-qa');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.moc3': 'application/octet-stream',
  '.vert': 'text/plain',
  '.frag': 'text/plain',
};

const HARNESS_CODE = `
import { Avatar } from './viewer/avatar';
import { CubismMatrix44 } from '@cubism/math/cubismmatrix44';
import { createPhysics } from './viewer/v2-physics.mjs';
import { planMove, sampleMove } from './viewer/v2-motion.mjs';

async function boot() {
const canvas = document.getElementById('stage');
const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
if (!gl) throw new Error('WebGL2 unavailable');
const avatar = await Avatar.open('/model/original.model3.json', gl, canvas);
const presets = await fetch('/model/pose-presets.json').then(r => r.json());
avatar.sourceViewport({ left: 64 - 600, top: 58, width: 2109, height: 1909 });
const renderer = avatar.getRenderer();
const matrix = new CubismMatrix44();
const physics = createPhysics();

function renderParams(params, w = 840, h = 760) {
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w; canvas.height = h;
  }
  const nanKeys = [];
  for (const [k, v] of Object.entries(params)) {
    if (!Number.isFinite(v)) nanKeys.push(k);
    else avatar.set(k, Number(v));
  }
  avatar.getModel().update();
  gl.viewport(0, 0, w, h);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  matrix.loadIdentity();
  matrix.scale(h / w, 1);
  matrix.multiplyByMatrix(avatar.getModelMatrix());
  renderer.setMvpMatrix(matrix);
  renderer.setRenderState(null, [0, 0, w, h]);
  renderer.drawModel('/shaders/');
  return { dataUrl: canvas.toDataURL('image/png'), nanKeys };
}

function getPose(name) {
  if (name === 'sending_5') {
    return { ...presets.sending_1.arm, ...presets.sending_1.thinkFace, ParamBreath: 0 };
  }
  return { ...presets[name].arm, ...presets[name].face, ParamBreath: 0 };
}

function composeSideBySide(items, cols, cellW, cellH, titleBg = '#f0eeea') {
  const rows = Math.ceil(items.length / cols);
  const c = document.createElement('canvas');
  c.width = cols * cellW;
  c.height = rows * (cellH + 26);
  const ctx = c.getContext('2d');
  ctx.fillStyle = titleBg;
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.font = 'bold 13px sans-serif';
  return Promise.all(items.map(async (it, idx) => {
    const r = Math.floor(idx / cols), col = idx % cols;
    const ox = col * cellW, oy = r * (cellH + 26);
    ctx.fillStyle = it.bg || '#f6f3ee';
    ctx.fillRect(ox + 4, oy + 22, cellW - 8, cellH - 4);
    const img = new Image();
    img.src = it.src;
    await img.decode();
    if (it.crop) {
      const [sx, sy, sw, sh] = it.crop;
      ctx.drawImage(img, sx, sy, sw, sh, ox + 4, oy + 22, cellW - 8, cellH - 4);
    } else {
      const sc = Math.min((cellW - 8) / img.width, (cellH - 4) / img.height);
      const dw = img.width * sc, dh = img.height * sc;
      ctx.drawImage(img, ox + (cellW - dw) / 2, oy + 22 + ((cellH - 4) - dh) / 2, dw, dh);
    }
    ctx.fillStyle = '#222';
    ctx.fillText(it.label, ox + 8, oy + 16);
  })).then(() => c.toDataURL('image/png'));
}

window.__qa = {
  presets,
  modelInfo() {
    const m = avatar.getModel();
    const params = {};
    for (let i = 0; i < m.getParameterCount(); i++) {
      const id = m.getParameterId(i).getString();
      params[id] = { min: m.getParameterMinimumValue(i), max: m.getParameterMaximumValue(i), def: m.getParameterDefaultValue(i) };
    }
    return {
      drawableCount: m.getDrawableCount(),
      paramCount: m.getParameterCount(),
      params,
    };
  },
  async renderAll() {
    const errors = [];
    const w = 840, h = 760;

    // Warm up async Cubism WebGL shaders until an opaque torso pixel is drawn!
    const px = new Uint8Array(4);
    for (let i = 0; i < 60; i++) {
      renderParams(getPose('idle_listen_1'), w, h);
      gl.readPixels(w >> 1, h >> 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
      if (px[3] > 200) break;
      await new Promise(r => requestAnimationFrame(r));
    }

    // 1. endpoints-v3.png (8 poses x 2: live SDK vs ground-truth fallback PNG)
    const poseList = ['idle_listen_1', 'collecting_1', 'sending_1', 'sending_5', 'speaking_1', 'speaking_3', 'speaking_7', 'hot_listen_1'];
    const endItems = [];
    for (const pName of poseList) {
      const p = getPose(pName);
      const r = renderParams(p, w, h);
      if (r.nanKeys.length) errors.push(\`NaN in \${pName}: \${r.nanKeys.join(',')}\`);
      endItems.push({ label: \`v3 SDK: \${pName}\`, src: r.dataUrl });
      endItems.push({ label: \`GT fallback: \${pName}\`, src: \`/fallback/\${pName}.png\` });
    }
    const endpointsUrl = await composeSideBySide(endItems, 4, 340, 310);

    // 2. closeups-v3.png (3x close-ups)
    const closeupSpecs = [
      { label: 'Face & Hair (idle_listen_1)', p: getPose('idle_listen_1'), crop: [265, 25, 310, 290] },
      { label: 'Open Cuff (speaking_1)', p: getPose('speaking_1'), crop: [215, 330, 220, 230] },
      { label: 'Straight Elbow (idle_listen_1)', p: { ...getPose('idle_listen_1'), ParamArmRightElbowAngle: 0, ParamArmRightUpperAngle: 0, ParamArmRightHandShape: 4, ParamArmRightOpenCuff: 0 }, crop: [160, 290, 210, 270] },
      { label: 'Bent Elbow 90 (speaking_3)', p: { ...getPose('speaking_3'), ParamArmRightElbowAngle: -90 }, crop: [170, 330, 260, 260] },
      { label: 'Chin Hand (hot_listen_1)', p: getPose('hot_listen_1'), crop: [240, 180, 260, 260] },
      { label: 'Thinking Eyes (sending_5)', p: getPose('sending_5'), crop: [265, 45, 310, 270] },
    ];
    const cuItems = [];
    for (const cs of closeupSpecs) {
      const r = renderParams(cs.p, w, h);
      cuItems.push({ label: cs.label, src: r.dataUrl, crop: cs.crop });
    }
    const closeupsUrl = await composeSideBySide(cuItems, 3, 380, 350);

    // 3. transitions-key-v3.png (mid-transition hands!)
    const transPairs = [
      ['speaking_3', 'speaking_7'],
      ['speaking_7', 'hot_listen_1'],
      ['speaking_1', 'speaking_3'],
      ['idle_listen_1', 'collecting_1'],
      ['idle_listen_1', 'speaking_1'],
    ];
    const trItems = [];
    for (const [a, b] of transPairs) {
      const mv = planMove(getPose(a), getPose(b));
      for (const frac of [0.28, 0.44, 0.56, 0.72]) {
        const s = sampleMove(mv, mv.duration * frac);
        const r = renderParams(s, w, h);
        trItems.push({
          label: \`\${a.slice(0,4)}->\${b.slice(0,4)} \${Math.round(frac*100)}% R:\${s.ParamArmRightHandShape} L:\${s.ParamArmLeftHandShape} f:\${s.ParamArmRightFlex.toFixed(2)}\`,
          src: r.dataUrl,
          crop: [160, 190, 440, 420],
        });
      }
    }
    const transitionsUrl = await composeSideBySide(trItems, 4, 310, 295);

    // 4. physics-sway-v3.png (5-frame head tilt/turn impulse)
    physics.reset();
    const base = getPose('idle_listen_1');
    const physItems = [];
    const physMetrics = [];
    for (let i = 0; i < 65; i++) {
      const p = { ...base };
      if (i >= 5 && i < 28) {
        p.ParamAngleX = 6;
        p.ParamHeadTilt = 5;
        p.ParamBodyAngleZ = 2.5;
      } else if (i >= 28 && i < 48) {
        p.ParamAngleX = -6;
        p.ParamHeadTilt = -5;
        p.ParamBodyAngleZ = -2.5;
      }
      const sec = physics.step(1 / 60, p);
      Object.assign(p, sec);
      if ([0, 14, 24, 38, 56].includes(i)) {
        const r = renderParams(p, w, h);
        physItems.push({
          label: \`f\${i} Tilt:\${p.ParamHeadTilt.toFixed(1)} SideR:\${sec.ParamHairSideR.toFixed(2)} Ear:\${sec.ParamEarringSwing.toFixed(2)}\`,
          src: r.dataUrl,
          crop: [240, 15, 360, 320],
        });
        physMetrics.push({ frame: i, ...sec });
      }
    }
    const physicsUrl = await composeSideBySide(physItems, 5, 290, 270);

    return { endpointsUrl, closeupsUrl, transitionsUrl, physicsUrl, errors, physMetrics };
  },
};
window.__qaReady = true;
}
boot().catch(e => { console.error(e); window.__qaError = String(e); });
`;

await mkdir(OUT_DIR, { recursive: true });

// Write ephemeral entry file inside .cache for Vite bundling
const entryDir = join(LAB, '.cache/v3-qa-entry');
await mkdir(entryDir, { recursive: true });
const entryPath = join(entryDir, 'harness.ts');
await writeFile(entryPath, HARNESS_CODE.replace("'./viewer/", `'${LAB.replace(/\\/g, '/')}/viewer/`).replace("'./viewer/", `'${LAB.replace(/\\/g, '/')}/viewer/`).replace("'./viewer/", `'${LAB.replace(/\\/g, '/')}/viewer/`).replace("'./viewer/", `'${LAB.replace(/\\/g, '/')}/viewer/`));

const [bundle] = await build({
  configFile: false,
  publicDir: false,
  resolve: { alias: { '@cubism': join(SDK_DIR, 'Framework/src') } },
  build: {
    write: false,
    lib: { entry: entryPath, name: 'SophiaQA', formats: ['iife'] },
  },
});
const harnessJs = bundle.output[0].code;
const coreJs = await readFile(join(SDK_DIR, 'Core/live2dcubismcore.min.js'));
const shaderFiles = {};
for (const name of await readdir(join(SDK_DIR, 'Framework/Shaders/WebGL'))) {
  if (/\.(vert|frag)$/.test(name)) {
    shaderFiles['/shaders/' + name] = await readFile(join(SDK_DIR, 'Framework/Shaders/WebGL', name));
  }
}

const server = http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url, 'http://127.0.0.1');
    const p = decodeURIComponent(u.pathname);
    if (p === '/favicon.ico') {
      res.writeHead(204);
      res.end();
      return;
    }
    if (p === '/') {
      res.writeHead(200, { 'Content-Type': MIME['.html'] });
      res.end('<!doctype html><meta charset="utf-8"><canvas id="stage"></canvas><script src="/core.js"></script><script src="/harness.js"></script>');
      return;
    }
    if (p === '/core.js') {
      res.writeHead(200, { 'Content-Type': MIME['.js'] });
      res.end(coreJs);
      return;
    }
    if (p === '/harness.js') {
      res.writeHead(200, { 'Content-Type': MIME['.js'] });
      res.end(harnessJs);
      return;
    }
    if (shaderFiles[p]) {
      res.writeHead(200, { 'Content-Type': MIME[extname(p)] || 'text/plain' });
      res.end(shaderFiles[p]);
      return;
    }
    if (p.startsWith('/model/')) {
      const f = join(MODEL_DIR, p.slice(7));
      const data = await readFile(f);
      res.writeHead(200, { 'Content-Type': MIME[extname(f)] || 'application/octet-stream' });
      res.end(data);
      return;
    }
    if (p.startsWith('/fallback/')) {
      const f = join(FALLBACK_DIR, p.slice(10));
      const data = await readFile(f);
      res.writeHead(200, { 'Content-Type': MIME['.png'] });
      res.end(data);
      return;
    }
    res.writeHead(404);
    res.end('Not found: ' + p);
  } catch (err) {
    res.writeHead(500);
    res.end(String(err));
  }
});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const browser = await chromium.launch({ channel: 'msedge' });
const consoleErrors = [];
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => window.__qaReady === true, null, { timeout: 30000 });
  const modelInfo = await page.evaluate(() => window.__qa.modelInfo());
  const out = await page.evaluate(() => window.__qa.renderAll());
  const saveDataUrl = async (name, url) => {
    const b64 = url.split(',')[1];
    await writeFile(join(OUT_DIR, name), Buffer.from(b64, 'base64'));
  };
  await saveDataUrl('endpoints-v3.png', out.endpointsUrl);
  await saveDataUrl('closeups-v3.png', out.closeupsUrl);
  await saveDataUrl('transitions-key-v3.png', out.transitionsUrl);
  await saveDataUrl('physics-sway-v3.png', out.physicsUrl);

  const keyParams = ['ParamHairFront', 'ParamHairBack', 'ParamHairSideR', 'ParamHairSideL', 'ParamEarringSwing', 'ParamArmRightHandShape', 'ParamArmLeftHandShape'];
  const summaryParams = Object.fromEntries(keyParams.map((k) => [k, modelInfo.params[k] ?? null]));
  const metrics = {
    revision: 'v3-r1',
    drawableCount: modelInfo.drawableCount,
    paramCount: modelInfo.paramCount,
    keyParams: summaryParams,
    physicsSamples: out.physMetrics,
    nanErrors: out.errors,
    consoleErrors,
  };
  await writeFile(join(OUT_DIR, 'qa-metrics.json'), JSON.stringify(metrics, null, 2) + '\n');
  console.log('Stage 3 QA pack saved to', OUT_DIR);
  console.log(JSON.stringify(metrics, null, 2));
} finally {
  await browser.close();
  server.close();
}
