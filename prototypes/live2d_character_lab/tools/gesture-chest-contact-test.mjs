import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import utils from 'playwright-core/lib/utilsBundle';

const origin = 'http://127.0.0.1:5187';
const out = 'reports/g2/g2b';
const viewport = { left: -255, top: 105, width: 1540, height: 1540 };
const pixels = 900;
const phases = [0, .15, .3, .45, .6, .7, .75, .8, .85, .9, .925, .95, 1];
const spec = JSON.parse(await readFile('design/gesture-g2a.json', 'utf8'));
const mapping = JSON.parse(await readFile('authoring/gesture-g2a/runtime-map.json', 'utf8'));
const geometry = JSON.parse(await readFile('authoring/gesture-g2a/arm-fit.json', 'utf8'));
const handNames = ['GestureChestClosed', 'GestureChestRelease', 'GestureChestUnfold', 'GestureChestHand'];
const layerNames = ['GestureCuff', 'GestureSupportBack', 'GestureSupportFingers', 'GestureChestSleeveBridge', ...handNames];
const alpha = (png, x, y) => png.data[4 * (y * pixels + x) + 3] >= 128;
const toCanvas = ([x, y]) => [
  Math.round((x - spec.coordinateOrigin[0] - viewport.left) * pixels / viewport.width),
  Math.round((y - viewport.top) * pixels / viewport.height),
];

function components(mask, width, height) {
  const labels = new Int32Array(mask.length);
  const sizes = [0];
  const queue = new Int32Array(mask.length);
  for (let i = 0; i < mask.length; i++) {
    if (!mask[i] || labels[i]) continue;
    const label = sizes.length;
    labels[i] = label;
    queue[0] = i;
    let used = 1;
    for (let read = 0; read < used; read++) {
      const at = queue[read];
      const x = at % width, y = Math.floor(at / width);
      for (const neighbor of [x > 0 ? at - 1 : -1, x < width - 1 ? at + 1 : -1,
        y > 0 ? at - width : -1, y < height - 1 ? at + width : -1]) {
        if (neighbor >= 0 && mask[neighbor] && !labels[neighbor]) {
          labels[neighbor] = label;
          queue[used++] = neighbor;
        }
      }
    }
    sizes.push(used);
  }
  const main = sizes.indexOf(Math.max(...sizes));
  return { labels, main };
}

function contactMetrics(side, progress, layers) {
  const keyframes = geometry.sides[side].chestJoints;
  const after = keyframes.findIndex(key => key.progress >= progress);
  const first = keyframes[Math.max(0, after - 1)];
  const second = keyframes[after];
  const t = first === second ? 0 : (progress - first.progress) / (second.progress - first.progress);
  const project = name => {
    const [x, y] = first[name].map((start, i) => start + t * (second[name][i] - start));
    return toCanvas([side ? 2 * spec.mirrorAxis - x : x, y]);
  };
  const [ex, ey] = project('elbow');
  const [wx, wy] = project('wrist');
  const sleeve = layers.GestureCuff;
  const upper = layers.GestureChestSleeveBridge;
  const back = layers.GestureSupportBack;
  const front = layers.GestureSupportFingers;
  const hands = handNames.map(name => layers[name]);

  const width = 240, height = 147, offset = 90;
  const visible = new Uint8Array(width * height), fingertips = [];
  const sign = side ? -1 : 1;
  let elbowOverlap = 0;
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const cx = ex + sign * (x - offset), cy = ey + y - 51;
    const over = alpha(sleeve, cx, cy);
    const tip = alpha(front, cx, cy);
    const index = y * width + x;
    if (tip && over) fingertips.push(index);
    if (over && alpha(upper, cx, cy)) elbowOverlap++;
    if (tip || (!over && alpha(back, cx, cy))) visible[index] = 1;
  }
  const { labels, main } = components(visible, width, height);
  const floatingPixels = fingertips.filter(index => labels[index] !== main).length;
  let cuffOverlap = 0;
  for (let y = Math.min(ey, wy); y <= Math.max(ey, wy); y++) {
    for (let x = Math.min(ex, wx) - 65; x <= Math.max(ex, wx) + 65; x++) {
      if (alpha(sleeve, x, y) && hands.some(png => alpha(png, x, y))) cuffOverlap++;
    }
  }
  const wristFilled = hands.some(png => alpha(png, wx, wy));
  return { side, progress, fingertipPixels: fingertips.length, floatingPixels, elbowOverlap, cuffOverlap, wristFilled };
}

await mkdir(out, { recursive: true });
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage();
  if (process.env.GOVERNESS_GESTURE_MODEL_DIR) {
    await page.route('**/generated/models/gesture-face/**', route => {
      const name = new URL(route.request().url()).pathname.split('/gesture-face/')[1];
      return route.fulfill({ path: `${process.env.GOVERNESS_GESTURE_MODEL_DIR}/${name}` });
    });
  }
  await page.route('**/gesture-contact-probe.html', route => route.fulfill({
    contentType: 'text/html',
    body: '<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(`${origin}/gesture-contact-probe.html`);
  const rendered = await page.evaluate(async ({ phases, layerNames, mapping, viewport, pixels }) => {
    const { Avatar } = await import('/viewer/avatar.ts');
    const { gestureG2a } = await import('/viewer/gesture-g2a.ts');
    const canvas = document.createElement('canvas');
    canvas.width = pixels;
    canvas.height = pixels;
    const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
    const avatar = await Avatar.open('/generated/models/gesture-face/original.model3.json', gl, canvas);
    avatar.sourceViewport(viewport);
    const read = new Uint8Array(4);
    for (let attempt = 0; !read[3] && attempt < 180; attempt++) {
      await new Promise(resolve => requestAnimationFrame(resolve));
      gl.clear(gl.COLOR_BUFFER_BIT);
      avatar.frame(0, 0, { angle: 0, tilt: 0, brow: 0, smile: 0 }, 0, canvas);
      gl.readPixels(450, 500, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, read);
    }
    if (!read[3]) throw new Error('Cubism shaders did not draw the character');
    const outputs = [];
    for (const side of [0, 1]) for (const progress of phases) {
      const layers = {};
      const parameters = { ParamEyeROpen: 1, ParamEyeLOpen: 1, ParamBreath: 0, ...gestureG2a(progress, 0, side, 'chest') };
      for (const layer of ['composite', ...layerNames]) {
        const id = layer === 'composite' ? null : mapping[layer + (side ? 'Left' : '')].replace('mesh:', '');
        const draw = () => {
          gl.clearColor(0, 0, 0, 0);
          gl.clear(gl.COLOR_BUFFER_BIT);
          avatar.frame(0, 0, { angle: 0, tilt: 0, brow: 0, smile: 0, parameters, inspectDrawable: id }, 0, canvas);
        };
        draw();
        if (!id) {
          read.fill(0);
          for (let attempt = 0; !read[3] && attempt < 180; attempt++) {
            await new Promise(resolve => requestAnimationFrame(resolve));
            draw();
            gl.readPixels(450, 570, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, read);
          }
          if (!read[3]) throw new Error(`Cubism did not draw side ${side} at ${progress}`);
        }
        layers[layer] = canvas.toDataURL().split(',')[1];
      }
      outputs.push({ side, progress, layers });
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
    return outputs;
  }, { phases, layerNames, mapping, viewport, pixels });
  const metrics = [];
  for (const { side, progress, layers } of rendered) {
    const decoded = Object.fromEntries(Object.entries(layers).map(([name, data]) =>
      [name, utils.PNG.sync.read(Buffer.from(data, 'base64'))]));
    metrics.push(contactMetrics(side, progress, decoded));
    await writeFile(`${out}/aligned-${side ? 'left' : 'right'}-${Math.round(progress * 100)}.png`,
      Buffer.from(layers.composite, 'base64'));
  }
  await writeFile(`${out}/contact-checks.json`, JSON.stringify(metrics, null, 2) + '\n');
  for (const frame of metrics) {
    assert.ok(frame.elbowOverlap > 100 && frame.cuffOverlap > 12 && frame.wristFilled, JSON.stringify(frame));
    assert.ok(frame.fingertipPixels > 5 && frame.floatingPixels <= 10, JSON.stringify(frame));
  }
  console.log(`Verified ${metrics.length} rendered shoulder-sleeve, elbow, cuff and wrist contacts.`);
} finally {
  await browser.close();
}
