// Rigorous visual audit: GT (2236x2024) vs v2-r25 SDK vs v3-r1 SDK side-by-side close-ups,
// raw part comparison, AND full 30 FPS multi-state animation recording (frames -> PyAV MP4).
import http from 'node:http';
import { build } from 'vite';
import { chromium } from 'playwright';
import { mkdir, readFile, readdir, writeFile, rm } from 'node:fs/promises';
import { resolve, join, extname } from 'node:path';

const LAB = resolve(import.meta.dirname, '..');
const V3_MODEL_DIR = join(LAB, 'models/v2-anatomy');
const V2_MODEL_DIR = join(LAB, '.cache/v2-r25-backup/models/v2-anatomy');
const SDK_DIR = join(LAB, 'vendor/cubism/CubismSdkForWeb-5-r.5');
const FALLBACK_DIR = resolve(LAB, '../../ai_voice_assistant/assets/states/layers');
const OUT_DIR = join(LAB, 'reports/v3-r7/forensic');
const FRAMES_DIR = join(OUT_DIR, 'frames');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.moc3': 'application/octet-stream',
  '.vert': 'text/plain',
  '.frag': 'text/plain',
};

const HARNESS_CODE = `
import { Avatar } from '${LAB.replace(/\\/g, '/')}/viewer/avatar';
import { CubismMatrix44 } from '@cubism/math/cubismmatrix44';
import { createPhysics } from '${LAB.replace(/\\/g, '/')}/viewer/v2-physics.mjs';
import { contemplateBlend, ease, eyelid, listeningArm, planMove, sampleMove } from '${LAB.replace(/\\/g, '/')}/viewer/v2-motion.mjs';

async function loadModel(prefix, canvasId) {
  const canvas = document.getElementById(canvasId);
  const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
  const avatar = await Avatar.open(prefix + '/original.model3.json', gl, canvas);
  const presets = await fetch(prefix + '/pose-presets.json').then(r => r.json());
  avatar.sourceViewport({ left: 64 - 600, top: 58, width: 2109, height: 1909 });
  const renderer = avatar.getRenderer();
  const matrix = new CubismMatrix44();
  const px = new Uint8Array(4);

  function render(params, w = 1054, h = 954) {
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    for (const [k, v] of Object.entries(params)) {
      if (Number.isFinite(v)) avatar.set(k, Number(v));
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
    return canvas.toDataURL('image/png');
  }

  async function warmup(p) {
    for (let i = 0; i < 60; i++) {
      render(p, 1054, 954);
      gl.readPixels(527, 477, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
      if (px[3] > 200) break;
      await new Promise(r => requestAnimationFrame(r));
    }
  }

  function getPose(name) {
    if (name === 'sending_5' && presets.sending_1?.thinkFace) {
      return { ...presets.sending_1.arm, ...presets.sending_1.thinkFace, ParamBreath: 0 };
    }
    const base = presets[name] || presets.sending_1;
    return { ...base.arm, ...base.face, ParamBreath: 0 };
  }

  await warmup(getPose('idle_listen_1'));
  return { avatar, presets, render, getPose, canvas };
}

async function boot() {
  const v2 = await loadModel('/v2', 'c2');
  const v3 = await loadModel('/v3', 'c3');

  // Helper to compose a crisp zoom sheet: rows x 3 columns [GT | v2-r25 | v3-r1]
  async function buildComparisonSheet() {
    // Coords in 1054x954 stage space (2109x1909 / 2)
    // GT fallback PNG is 2236x2024 centered onto 2109x1909 with left=64, top=58
    const rows = [
      { label: '1. Face/Hair/Neck/Collar (idle_listen_1)', pose: 'idle_listen_1', box: [320, 30, 410, 400] },
      { label: '2. Open Cuff & Sleeves (speaking_1)', pose: 'speaking_1', box: [250, 340, 460, 400] },
      { label: '3. Torso, Elbows & Clasp (idle_listen_1)', pose: 'idle_listen_1', box: [240, 360, 560, 430] },
      { label: '4. Listening Ear & Left Sleeve (collecting_1)', pose: 'collecting_1', box: [260, 120, 540, 520] },
      { label: '5. Chin Hands & Forearms (hot_listen_1)', pose: 'hot_listen_1', box: [280, 200, 480, 460] },
      { label: '6. Palm-Up Sleeve & Hand (speaking_7)', pose: 'speaking_7', box: [220, 290, 520, 440] },
    ];
    const cellW = 460, cellH = 420;
    const c = document.createElement('canvas');
    c.width = 3 * cellW;
    c.height = rows.length * (cellH + 28);
    const ctx = c.getContext('2d');
    ctx.fillStyle = '#ece9e3';
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.font = 'bold 14px sans-serif';

    for (let r = 0; r < rows.length; r++) {
      const row = rows[r];
      const [bx, by, bw, bh] = row.box;
      const gtImg = new Image();
      gtImg.src = '/fallback/' + row.pose + '.png';
      await gtImg.decode();
      // Map GT (2236x2024) onto same 1054x954 frame
      const gtStage = document.createElement('canvas');
      gtStage.width = 1054; gtStage.height = 954;
      const gtx = gtStage.getContext('2d');
      gtx.drawImage(gtImg, 64, 58, 2109, 1909, 0, 0, 1054, 954);

      const v2Img = new Image(); v2Img.src = v2.render(v2.getPose(row.pose), 1054, 954); await v2Img.decode();
      const v3Img = new Image(); v3Img.src = v3.render(v3.getPose(row.pose), 1054, 954); await v3Img.decode();

      const cols = [
        ['GT: ' + row.label, gtStage],
        ['v2-r25 SDK', v2Img],
        ['v3-r7 SDK', v3Img],
      ];
      const oy = r * (cellH + 28);
      for (let col = 0; col < 3; col++) {
        const ox = col * cellW;
        ctx.fillStyle = '#f8f5f0';
        ctx.fillRect(ox + 4, oy + 24, cellW - 8, cellH - 4);
        ctx.drawImage(cols[col][1], bx, by, bw, bh, ox + 4, oy + 24, cellW - 8, cellH - 4);
        ctx.fillStyle = '#1a1a1a';
        ctx.fillText(cols[col][0], ox + 8, oy + 17);
      }
    }
    return c.toDataURL('image/png');
  }

  // Simulate realistic 14s multi-state session @ 30 FPS on v3-r1 (420 frames)
  const physics = createPhysics();
  const timeline = [
    { t: 0.0,  state: 'IDLE_LISTEN', pose: 'idle_listen_1' },
    { t: 1.8,  state: 'COLLECTING',  pose: 'collecting_1' },
    { t: 3.8,  state: 'SENDING',     pose: 'sending_1' },
    { t: 6.2,  state: 'SPEAKING',    pose: 'speaking_1' },
    { t: 8.0,  state: 'SPEAKING',    pose: 'speaking_3' },
    { t: 9.8,  state: 'SPEAKING',    pose: 'speaking_7' },
    { t: 11.4, state: 'HOT_LISTEN',  pose: 'hot_listen_1' },
    { t: 13.0, state: 'IDLE_LISTEN', pose: 'idle_listen_1' },
  ];
  const fps = 30, totalFrames = 420;
  let state = 'IDLE_LISTEN', key = 'idle_listen_1';
  let current = v3.getPose(key), move = null;
  let elapsed = 0, clock = 0, tlIdx = 1, blink = 2.4;

  // Composite frame onto warm background + state caption for video review
  const bgImg = new Image();
  bgImg.src = '/fallback/background.png';
  await bgImg.decode();
  const comp = document.createElement('canvas');
  comp.width = 840; comp.height = 760;
  const cctx = comp.getContext('2d');

  function stepVideoFrame(fi) {
    const dt = 1 / fps;
    const tNow = fi * dt;
    while (tlIdx < timeline.length && tNow >= timeline[tlIdx].t) {
      const ev = timeline[tlIdx++];
      state = ev.state;
      if (ev.pose !== key) {
        key = ev.pose;
        move = planMove(current, v3.getPose(key));
        elapsed = 0;
      }
    }
    clock += dt;
    elapsed += dt;
    if (move) {
      current = sampleMove(move, elapsed);
      if (elapsed >= move.duration) { move = null; elapsed = 0; }
    } else {
      current = v3.getPose(key);
      const relaxed = v3.presets[key]?.relaxedArm;
      if (relaxed) Object.assign(current, listeningArm(current, relaxed, elapsed));
      const gain = ease(elapsed, 0, 0.42);
      const breath = gain * (0.5 - 0.5 * Math.cos(clock * 1.55));
      const chin = current.ParamArmRightHandShape === 2;
      current.ParamBreath = breath;
      current.ParamHeadTilt += gain * (chin ? 0.24 : 0.62) * Math.sin(clock * 0.91);
      current.ParamAngleX += gain * 0.52 * Math.sin(clock * 1.04);
      current.ParamAngleY += 0.68 * breath;
      if (state === 'SENDING') {
        const { head, gaze, eyeOpen } = contemplateBlend(elapsed + 1.35);
        const wHead = gain * head;
        const wGaze = gain * gaze;
        const targetOpen = 1 - gain * (1 - eyeOpen);
        const tf = v3.presets.sending_1?.thinkFace;
        if (tf) {
          for (const [id, val] of Object.entries(tf)) {
            if (!(id in current) || typeof val !== 'number') continue;
            if (id === 'ParamEyeLOpen' || id === 'ParamEyeROpen') continue;
            const w = (id.startsWith('ParamEyeBall') || id === 'ParamThoughtGaze') ? wGaze : wHead;
            current[id] += (val - current[id]) * w;
          }
        }
        current.ParamEyeBallY = (current.ParamEyeBallY ?? 0) - 0.42 * wGaze;
        current.ParamEyeLOpen = Math.min(current.ParamEyeLOpen, targetOpen);
        current.ParamEyeROpen = Math.min(current.ParamEyeROpen, targetOpen);
      }
      if (current.ParamEyeLOpen > 0.7 && current.ParamEyeROpen > 0.7) {
        blink -= dt;
        if (blink < -0.202) blink = 3.0;
        if (blink <= 0) {
          current.ParamEyeLOpen *= eyelid(-blink);
          current.ParamEyeROpen *= eyelid(-blink);
        }
      }
    }
    if (state === 'SPEAKING') {
      const speech = Math.max(0, Math.sin(clock * 11.5) * 0.45 + Math.sin(clock * 6.3) * 0.35 + 0.25);
      current.ParamMouthThink = 0;
      current.ParamMouthOpenY = speech;
    } else {
      current.ParamMouthOpenY = v3.presets.collecting_1.face.ParamMouthOpenY * ease(current.ParamTorsoTurn ?? 0, 0.72, 1);
    }
    Object.assign(current, physics.step(dt, current));
    v3.render(current, 840, 760);
    cctx.drawImage(bgImg, 0, 0, 840, 760);
    cctx.drawImage(v3.canvas, 0, 0, 840, 760);
    cctx.fillStyle = 'rgba(20, 20, 24, 0.72)';
    cctx.fillRect(10, 10, 390, 28);
    cctx.fillStyle = '#fff';
    cctx.font = 'bold 14px monospace';
    cctx.fillText(\`v3-r7 | t=\${tNow.toFixed(2)}s | \${state} (\${key}) R:\${current.ParamArmRightHandShape} L:\${current.ParamArmLeftHandShape}\`, 18, 29);
    return comp.toDataURL('image/jpeg', 0.92).split(',')[1];
  }

  window.__forensic = { buildComparisonSheet, stepVideoFrame, totalFrames };
  window.__ready = true;
}
boot().catch(e => { console.error(e); window.__err = String(e); });
`;

await mkdir(OUT_DIR, { recursive: true });
await rm(FRAMES_DIR, { recursive: true, force: true });
await mkdir(FRAMES_DIR, { recursive: true });

const entryDir = join(LAB, '.cache/v3-forensic-entry');
await mkdir(entryDir, { recursive: true });
const entryPath = join(entryDir, 'harness.ts');
await writeFile(entryPath, HARNESS_CODE);

const [bundle] = await build({
  configFile: false, publicDir: false,
  resolve: { alias: { '@cubism': join(SDK_DIR, 'Framework/src') } },
  build: { write: false, lib: { entry: entryPath, name: 'Forensic', formats: ['iife'] } },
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
    const p = decodeURIComponent(new URL(req.url, 'http://127.0.0.1').pathname);
    if (p === '/favicon.ico') { res.writeHead(204); res.end(); return; }
    if (p === '/') {
      res.writeHead(200, { 'Content-Type': MIME['.html'] });
      res.end('<!doctype html><meta charset="utf-8"><canvas id="c2"></canvas><canvas id="c3"></canvas><script src="/core.js"></script><script src="/harness.js"></script>');
      return;
    }
    if (p === '/core.js') { res.writeHead(200, { 'Content-Type': MIME['.js'] }); res.end(coreJs); return; }
    if (p === '/harness.js') { res.writeHead(200, { 'Content-Type': MIME['.js'] }); res.end(harnessJs); return; }
    if (shaderFiles[p]) { res.writeHead(200, { 'Content-Type': 'text/plain' }); res.end(shaderFiles[p]); return; }
    if (p.startsWith('/v2/')) {
      const f = join(V2_MODEL_DIR, p.slice(4));
      res.writeHead(200, { 'Content-Type': MIME[extname(f)] || 'application/octet-stream' });
      res.end(await readFile(f)); return;
    }
    if (p.startsWith('/v3/')) {
      const f = join(V3_MODEL_DIR, p.slice(4));
      res.writeHead(200, { 'Content-Type': MIME[extname(f)] || 'application/octet-stream' });
      res.end(await readFile(f)); return;
    }
    if (p.startsWith('/fallback/')) {
      const f = join(FALLBACK_DIR, p.slice(10));
      res.writeHead(200, { 'Content-Type': MIME['.png'] });
      res.end(await readFile(f)); return;
    }
    res.writeHead(404); res.end('404 ' + p);
  } catch (err) { res.writeHead(500); res.end(String(err)); }
});

await new Promise(r => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage({ viewport: { width: 1200, height: 1000 } });
  page.on('pageerror', e => console.error('PAGEERR:', e));
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => window.__ready === true || window.__err, null, { timeout: 30000 });
  const err = await page.evaluate(() => window.__err);
  if (err) throw new Error(err);

  const sheetUrl = await page.evaluate(() => window.__forensic.buildComparisonSheet());
  await writeFile(join(OUT_DIR, 'forensic-v2-vs-v3r7-vs-gt.png'), Buffer.from(sheetUrl.split(',')[1], 'base64'));
  console.log('Saved forensic-v2-vs-v3r7-vs-gt.png');

  const n = await page.evaluate(() => window.__forensic.totalFrames);
  for (let i = 0; i < n; i++) {
    const b64 = await page.evaluate((fi) => window.__forensic.stepVideoFrame(fi), i);
    await writeFile(join(FRAMES_DIR, `f${String(i).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64'));
  }
  console.log(`Captured ${n} frames to ${FRAMES_DIR}`);
} finally {
  await browser.close();
  server.close();
}
