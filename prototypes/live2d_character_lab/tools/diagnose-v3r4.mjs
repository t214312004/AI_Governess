// Forensic diagnostic for User QA Feedback #1 (speaking_3/7 right upper arm),
// #2 (idle_listen_1 elbows/seam/right forearm), and #3 (SENDING slow eye close).
import http from 'node:http';
import { build } from 'vite';
import { chromium } from 'playwright';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { resolve, join, extname } from 'node:path';

const LAB = resolve(import.meta.dirname, '..');
const MODEL_DIR = join(LAB, 'models/v2-anatomy');
const SDK_DIR = join(LAB, 'vendor/cubism/CubismSdkForWeb-5-r.5');
const FALLBACK_DIR = resolve(LAB, '../../ai_voice_assistant/assets/states/layers');
const OUT_DIR = join(LAB, 'reports/v3-r7/forensic');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.moc3': 'application/octet-stream',
  '.vert': 'text/plain',
  '.frag': 'text/plain',
};

const HARNESS = `
import { Avatar } from '${LAB.replace(/\\/g, '/')}/viewer/avatar';
import { CubismMatrix44 } from '@cubism/math/cubismmatrix44';
import { contemplateBlend } from '${LAB.replace(/\\/g, '/')}/viewer/v2-motion.mjs';

async function boot() {
  const canvas = document.getElementById('stage');
  const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
  const avatar = await Avatar.open('/model/original.model3.json', gl, canvas);
  const presets = await fetch('/model/pose-presets.json').then(r => r.json());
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

  const getPose = (k) => ({ ...presets[k].arm, ...presets[k].face, ParamBreath: 0 });
  for (let i = 0; i < 60; i++) {
    render(getPose('idle_listen_1'));
    gl.readPixels(527, 477, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    if (px[3] > 200) break;
    await new Promise(r => requestAnimationFrame(r));
  }

  // 1. Arms & Elbows Silhouette Overlay Diagnostic (GT | v3-r3 | Red=v3-r3 / Cyan=GT diff)
  async function buildArmsDiag() {
    const poses = ['speaking_3', 'speaking_7', 'idle_listen_1', 'collecting_1', 'hot_listen_1'];
    const box = [220, 320, 620, 610]; // full upper body + arms + elbows + clasp + collecting_1 hanging hand!
    const cw = 480, ch = 460;
    const out = document.createElement('canvas');
    out.width = 3 * cw;
    out.height = poses.length * (ch + 28);
    const ctx = out.getContext('2d');
    ctx.fillStyle = '#ece9e3';
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.font = 'bold 14px sans-serif';

    for (let r = 0; r < poses.length; r++) {
      const pName = poses[r];
      const gtRaw = new Image();
      gtRaw.src = '/fallback/' + pName + '.png';
      await gtRaw.decode();
      const gtC = document.createElement('canvas');
      gtC.width = 1054; gtC.height = 954;
      gtC.getContext('2d').drawImage(gtRaw, 64, 58, 2109, 1909, 0, 0, 1054, 954);

      const v3Img = new Image();
      v3Img.src = render(getPose(pName), 1054, 954);
      await v3Img.decode();
      const v3C = document.createElement('canvas');
      v3C.width = 1054; v3C.height = 954;
      v3C.getContext('2d').drawImage(v3Img, 0, 0);

      // Build silhouette diff overlay (Cyan = GT only, Red = v3-r3 only, Gray = overlap)
      const [bx, by, bw, bh] = box;
      const gtData = gtC.getContext('2d').getImageData(bx, by, bw, bh).data;
      const v3Data = v3C.getContext('2d').getImageData(bx, by, bw, bh).data;
      const diffC = document.createElement('canvas');
      diffC.width = bw; diffC.height = bh;
      const dCtx = diffC.getContext('2d');
      const dImg = dCtx.createImageData(bw, bh);
      const dd = dImg.data;
      for (let i = 0; i < bw * bh; i++) {
        const ga = gtData[i * 4 + 3] > 100;
        const va = v3Data[i * 4 + 3] > 100;
        if (ga && va) {
          // Show dimmed v3-r3 + highlight edge luminance differences
          const gl = 0.3 * gtData[i*4] + 0.59 * gtData[i*4+1] + 0.11 * gtData[i*4+2];
          const vl = 0.3 * v3Data[i*4] + 0.59 * v3Data[i*4+1] + 0.11 * v3Data[i*4+2];
          const d = Math.min(255, Math.abs(gl - vl) * 2.5);
          dd[i*4] = Math.round(v3Data[i*4] * 0.6 + d * 0.4);
          dd[i*4+1] = Math.round(v3Data[i*4+1] * 0.6);
          dd[i*4+2] = Math.round(v3Data[i*4+2] * 0.6);
          dd[i*4+3] = 255;
        } else if (va && !ga) {
          // Excess v3-r3 protrusion = BRIGHT RED!
          dd[i*4] = 235; dd[i*4+1] = 45; dd[i*4+2] = 45; dd[i*4+3] = 255;
        } else if (ga && !va) {
          // Missing GT area = BRIGHT CYAN!
          dd[i*4] = 25; dd[i*4+1] = 195; dd[i*4+2] = 225; dd[i*4+3] = 255;
        } else {
          dd[i*4] = 248; dd[i*4+1] = 246; dd[i*4+2] = 242; dd[i*4+3] = 255;
        }
      }
      dCtx.putImageData(dImg, 0, 0);

      const oy = r * (ch + 28);
      const cols = [
        ['GT: ' + pName, gtC, true],
        ['v3-r7 SDK: ' + pName, v3C, true],
        ['Diff (RED=v3-r7 excess, CYAN=GT missing)', diffC, false],
      ];
      for (let c = 0; c < 3; c++) {
        const ox = c * cw;
        ctx.fillStyle = '#f8f5f0';
        ctx.fillRect(ox + 4, oy + 24, cw - 8, ch - 4);
        if (cols[c][2]) {
          ctx.drawImage(cols[c][1], bx, by, bw, bh, ox + 4, oy + 24, cw - 8, ch - 4);
        } else {
          ctx.drawImage(cols[c][1], 0, 0, bw, bh, ox + 4, oy + 24, cw - 8, ch - 4);
        }
        ctx.fillStyle = '#181818';
        ctx.fillText(cols[c][0], ox + 8, oy + 17);
      }
    }
    return out.toDataURL('image/png');
  }

  // 2. SENDING Close-up Real-Time 30 FPS Frames (t=1.2s..5.4s = 126 frames covering gaze lead + 150ms close + dwell + 180ms reopen!)
  const faceCanvas = document.createElement('canvas');
  faceCanvas.width = 480; faceCanvas.height = 420;
  const fctx = faceCanvas.getContext('2d');
  const sendBase = getPose('sending_1');
  const sendTf = presets.sending_1.thinkFace;

  async function renderSendingFrame(fi) {
    const cs = 1.20 + fi / 30.0;
    const { head, gaze, eyeOpen } = contemplateBlend(cs);
    const p = { ...sendBase };
    for (const [id, val] of Object.entries(sendTf)) {
      if (!(id in p) || typeof val !== 'number') continue;
      if (id === 'ParamEyeLOpen' || id === 'ParamEyeROpen') continue;
      const w = (id.startsWith('ParamEyeBall') || id === 'ParamThoughtGaze') ? gaze : head;
      p[id] = p[id] + (val - p[id]) * w;
    }
    p.ParamEyeBallY = (p.ParamEyeBallY ?? 0) - 0.42 * gaze;
    p.ParamEyeLOpen = eyeOpen;
    p.ParamEyeROpen = eyeOpen;
    const im = new Image(); im.src = render(p, 1054, 954); await im.decode();
    fctx.fillStyle = '#f8f5f0';
    fctx.fillRect(0, 0, 480, 420);
    fctx.drawImage(im, 330, 55, 400, 350, 0, 0, 480, 420);
    fctx.fillStyle = 'rgba(20,20,24,0.72)';
    fctx.fillRect(8, 8, 350, 26);
    fctx.fillStyle = '#fff';
    fctx.font = 'bold 13px monospace';
    fctx.fillText(\`v3-r7 SENDING t=\${cs.toFixed(2)}s eye=\${eyeOpen.toFixed(2)} head=\${head.toFixed(2)} gaze=\${gaze.toFixed(2)}\`, 14, 25);
    return faceCanvas.toDataURL('image/jpeg', 0.92).split(',')[1];
  }

  window.__diag = { buildArmsDiag, renderSendingFrame, sendingFrames: 126 };
  window.__ready = true;
}
boot().catch(e => { console.error(e); window.__err = String(e); });
`;

await mkdir(OUT_DIR, { recursive: true });
const entryDir = join(LAB, '.cache/v3-diag-entry');
await mkdir(entryDir, { recursive: true });
const entryPath = join(entryDir, 'diag.ts');
await writeFile(entryPath, HARNESS);

const [bundle] = await build({
  configFile: false, publicDir: false,
  resolve: { alias: { '@cubism': join(SDK_DIR, 'Framework/src') } },
  build: { write: false, lib: { entry: entryPath, name: 'Diag', formats: ['iife'] } },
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
      res.end('<!doctype html><meta charset="utf-8"><canvas id="stage"></canvas><script src="/core.js"></script><script src="/harness.js"></script>');
      return;
    }
    if (p === '/core.js') { res.writeHead(200, { 'Content-Type': MIME['.js'] }); res.end(coreJs); return; }
    if (p === '/harness.js') { res.writeHead(200, { 'Content-Type': MIME['.js'] }); res.end(harnessJs); return; }
    if (shaderFiles[p]) { res.writeHead(200, { 'Content-Type': 'text/plain' }); res.end(shaderFiles[p]); return; }
    if (p.startsWith('/model/')) {
      const f = join(MODEL_DIR, p.slice(7));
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
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => window.__ready === true || window.__err, null, { timeout: 30000 });
  const err = await page.evaluate(() => window.__err);
  if (err) throw new Error(err);

  const armsUrl = await page.evaluate(() => window.__diag.buildArmsDiag());
  await writeFile(join(OUT_DIR, 'diagnose-arms-after.png'), Buffer.from(armsUrl.split(',')[1], 'base64'));
  const sendDir = join(OUT_DIR, 'sending-frames');
  await mkdir(sendDir, { recursive: true });
  const nSend = await page.evaluate(() => window.__diag.sendingFrames);
  for (let i = 0; i < nSend; i++) {
    const b64 = await page.evaluate((fi) => window.__diag.renderSendingFrame(fi), i);
    await writeFile(join(sendDir, `s${String(i).padStart(4, '0')}.jpg`), Buffer.from(b64, 'base64'));
  }
  console.log('Saved diagnose-arms-after.png and', nSend, 'SENDING close-up frames under', OUT_DIR);
} finally {
  await browser.close();
  server.close();
}
