import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import utils from 'playwright-core/lib/utilsBundle';

const { PNG } = utils;
const spec = JSON.parse(await readFile('design/gesture-g2a.json', 'utf8'));
const folder = 'authoring/gesture-g2a';
const sources = resolve('../../ai_voice_assistant/assets/states/layers');
await mkdir(folder, { recursive: true });
const readPng = async path => PNG.sync.read(await readFile(path));
const idle = await readPng(resolve(sources, 'idle_listen_1.png'));
const bodySource = await readPng(resolve(sources, 'speaking_1.png'));
const chinSource = await readPng(resolve(sources, 'sending_1.png'));
const unobstructedBody = await readPng(resolve(sources, 'collecting_1.png'));
const originalUpper = await readPng('authoring/polish-v11/SharedSkinContinuous-hair-v11.png');
const [skinLeft, skinTop] = [753, 123];
const skins = {};
for (const pose of ['chin', 'index']) {
  skins[pose] = await readPng(`authoring/source-parts/${pose}-hand-v2.png`);
}

function contains(polygon, x, y) {
  let inside = false;
  for (let i = 0, prev = polygon.length - 1; i < polygon.length; prev = i++) {
    const [a, b] = polygon[i], [c, d] = polygon[prev];
    if ((b > y) !== (d > y) && x < (c - a) * (y - b) / (d - b) + a) inside = !inside;
  }
  return inside;
}

function getBounds(image) {
  let left = image.width, top = image.height, right = 0, bottom = 0;
  for (let y = 0; y < image.height; y++) for (let x = 0; x < image.width; x++) {
    if (!image.data[(y * image.width + x) * 4 + 3]) continue;
    left = Math.min(left, x); top = Math.min(top, y);
    right = Math.max(right, x + 1); bottom = Math.max(bottom, y + 1);
  }
  if (right <= left || bottom <= top) throw new Error('Empty part');
  return [left, top, right, bottom];
}

function polygonBounds(points) {
  return [Math.floor(Math.min(...points.map(p => p[0]))), Math.floor(Math.min(...points.map(p => p[1]))),
    Math.ceil(Math.max(...points.map(p => p[0]))), Math.ceil(Math.max(...points.map(p => p[1])))];
}

const manifest = {};
async function part(name, rect, pixelAt) {
  const [left, top, right, bottom] = rect;
  const result = new PNG({ width: right - left, height: bottom - top });
  for (let y = top; y < bottom; y++) for (let x = left; x < right; x++) {
    const pixel = pixelAt(x, y);
    if (pixel[3]) result.data.set(pixel, ((y - top) * result.width + x - left) * 4);
  }
  const [insideLeft, insideTop, insideRight, insideBottom] = getBounds(result);
  const trimmed = new PNG({width:insideRight-insideLeft,height:insideBottom-insideTop});
  PNG.bitblt(result,trimmed,insideLeft,insideTop,trimmed.width,trimmed.height,0,0);
  await writeFile(`${folder}/${name}.png`,PNG.sync.write(trimmed));
  manifest[name] = {left:left+insideLeft-spec.coordinateOrigin[0],top:top+insideTop,
    width:trimmed.width,height:trimmed.height};

}

function pixel(image, x, y) {
  const offset = (y * image.width + x) * 4;
  return image.data.subarray(offset, offset + 4);
}
function maskPixel(image, polygon, x, y) {
  let weight = 0;
  for (const ox of [.25, .75]) for (const oy of [.25, .75]) weight += Number(contains(polygon, x + ox, y + oy));
  const p = pixel(image, x, y);
  return [p[0], p[1], p[2], Math.round(p[3] * weight / 4)];
}

function palmWidth(wrist, axis, across, length, sample, sections = [.43, .5, .57]) {
  const widths = sections.map(step => {
    const center = wrist.map((value, index) => value + axis[index] * length * step);
    return [1, -1].reduce((span, direction) => {
      let distance = 0;
      for (; distance < 150; distance += .5) {
        const x = Math.round(center[0] + direction * distance * across[0]);
        const y = Math.round(center[1] + direction * distance * across[1]);
        if (sample(x, y)[3] < 128) break;
      }
      return span + distance;
    }, 0);
  });
  return widths.reduce((a, b) => a + b) / widths.length;
}

function palmMeasures(pose) {
  const { wrist, knuckles } = spec[pose].palmLandmarks;
  const dx = knuckles[0] - wrist[0], dy = knuckles[1] - wrist[1];
  const length = Math.hypot(dx, dy);
  const axis = [dx / length, dy / length];
  const across = [-axis[1], axis[0]];
  const sample = (x, y) => pixel(skins[pose], x, y);
  const width = palmWidth(wrist, axis, across, length, sample);
  const knuckleWidth = palmWidth(wrist, axis, across, length, sample, [.78, .87, .96]);
  return { wrist, axis, across, length, width, knuckleWidth };
}

const chestSource = await readPng(resolve(sources, spec.chest.source + '.png'));
const chestBounds = polygonBounds(spec.chest.handPolygon);
skins.chest = new PNG({ width: chestSource.width, height: chestSource.height });
for (let y = chestBounds[1]; y < chestBounds[3]; y++) {
  for (let x = chestBounds[0]; x < chestBounds[2]; x++) {
    const [r, g, b, alpha] = maskPixel(chestSource, spec.chest.handPolygon, x, y);
    if (b <= r + 5 || b <= g + 2) skins.chest.data.set([r, g, b, alpha], (y * chestSource.width + x) * 4);
  }
}
const sourcePalms = Object.fromEntries(['chin', 'index', 'chest'].map(pose => [pose, palmMeasures(pose)]));
const anatomy = spec.handAnthropometry;
const shoulderSpan = anatomy.shoulderMarkers[1] - anatomy.shoulderMarkers[0];
const bodyScale = shoulderSpan / anatomy.ansurShoulderBreadthMm;
// Keep both endpoints close to the drawings and enforce a shared lower
// bound from the shoulder-scaled anthropometry.
const palmTarget = {
  length: Math.max((sourcePalms.chin.length + sourcePalms.index.length) / 2,
    bodyScale * anatomy.ansurHandLengthMm * anatomy.palmLengthMm / anatomy.handLengthMm),
  width: Math.max((sourcePalms.chin.width + sourcePalms.index.width) / 2,
    bodyScale * (anatomy.ansurHandBreadthMm + anatomy.palmBreadthMm) / 2),
  knuckleWidth: (sourcePalms.chin.knuckleWidth + sourcePalms.index.knuckleWidth) / 2,
};
function fittedPalm(pose, x, y) {
  const { wrist: [wx, wy], axis: [ax, ay], across: [bx, by], length, width, knuckleWidth } = sourcePalms[pose];
  const along = (x - wx) * ax + (y - wy) * ay;
  const across = (x - wx) * bx + (y - wy) * by;
  const a = along < 0 ? along : along <= palmTarget.length
    ? along * length / palmTarget.length : along - palmTarget.length + length;
  const weight = smoothstep(-45, 23, a) * (1 - smoothstep(length + 15, length + 105, a));
  const knuckles = smoothstep(.61, .78, a / length);
  const targetKnuckles = pose === 'chest' ? knuckleWidth : palmTarget.knuckleWidth;
  const acrossScale = (palmTarget.width / width) * (1 - knuckles) + (targetKnuckles / knuckleWidth) * knuckles;
  const b = across / (1 + (acrossScale - 1) * weight);
  const sx = wx + a * ax + b * bx, sy = wy + a * ay + b * by;
  const ix = Math.floor(sx), iy = Math.floor(sy);
  const u = sx - ix, v = sy - iy;
  const raster = skins[pose];
  const top = pixel(raster, ix, iy), right = pixel(raster, ix + 1, iy);
  const bottom = pixel(raster, ix, iy + 1), diagonal = pixel(raster, ix + 1, iy + 1);
  const weights = [(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v];
  const samples = [top, right, bottom, diagonal];
  const alpha = samples.reduce((sum, px, index) => sum + weights[index] * px[3], 0);
  if (alpha < .5) return [0, 0, 0, 0];
  return [...[0, 1, 2].map(channel => Math.round(samples.reduce((sum, px, index) =>
    sum + weights[index] * px[3] * px[channel], 0) / alpha)), Math.round(alpha)];
}
const measuredWidths = Object.fromEntries(Object.entries(sourcePalms).map(([pose, info]) =>
  [pose, palmWidth(info.wrist, info.axis, info.across, palmTarget.length, (x, y) => fittedPalm(pose, x, y))]));
const measuredKnuckles = Object.fromEntries(Object.entries(sourcePalms).map(([pose, info]) =>
  [pose, palmWidth(info.wrist, info.axis, info.across, palmTarget.length,
    (x, y) => fittedPalm(pose, x, y), [.78, .87, .96])]));
await writeFile(`${folder}/palm-fit.json`, JSON.stringify({
  sourcePalms, palmTarget, measuredWidths, measuredKnuckles, shoulderSpan, anatomy,
}, null, 2) + '\n');

for (const pose of ['chin', 'index']) {
  const config = spec[pose];
  const source = await readPng(resolve(sources, config.source + '.png'));
  const [left, top, right, bottom] = getBounds(skins[pose]);
  const skinBounds = [left - 40, top - 40, right + 40, bottom + 7];
  const { wrist: [wx, wy], axis: [ax, ay], across: [bx, by] } = sourcePalms[pose];
  const wristDepth = (x, y) => (x - wx) * ax + (y - wy) * ay;
  // Overlap both skin meshes inside the wrist so independent keyforms cannot expose a gap.
  await part(`Gesture${pose}Hand`, skinBounds, (x, y) => {
    const [r, g, b, alpha] = fittedPalm(pose, x, y);
    return [r, g, b, Math.round(alpha * smoothstep(-55, -37, wristDepth(x, y)))];
  });
  if (pose === 'chin') {
    await part('GestureForearm', skinBounds, (x, y) => {
      const [r, g, b, alpha] = fittedPalm(pose, x, y);
      const across = (x - wx) * bx + (y - wy) * by;
      const edge = 18 * smoothstep(18, 57, -across);
      return [r, g, b, Math.round(alpha * (1 - smoothstep(-24, -13, wristDepth(x, y) + edge)))];
    });
    const opening = [...config.cuffOpening, [1031, 1044]];
    await part('GestureCuff', polygonBounds(config.sleevePolygon), (x, y) => {
      const [r, g, b, alpha] = maskPixel(source, config.sleevePolygon, x, y);
      // The source has a thin strip of the supporting hand along the elbow.
      if (y >= 1106 && r > g + 16 && r > b + 25) return [0, 0, 0, 0];
      const right = opening.findIndex(([px]) => px > x);
      if (right <= 0) return [r, g, b, alpha];
      const [x0, y0] = opening[right - 1], [x1, y1] = opening[right];
      const boundary = y0 + (y1 - y0) * (x - x0) / (x1 - x0);
      return [r, g, b, Math.round(alpha * smoothstep(boundary - 1, boundary + 1, y))];
    });
  }
}
await part('GestureSupport', polygonBounds(spec.support.polygon),
  (x, y) => maskPixel(bodySource, spec.support.polygon, x, y));
await part('GestureSupportChin', polygonBounds(spec.supportChin),
  (x, y) => maskPixel(chinSource, spec.supportChin, x, y));

const supportBounds = polygonBounds(spec.supportChin);
// The traced source polygon includes some of the shirt above the far arm.
// Keep the arm's ink line itself, including the line around the ivory cuff.
const supportTop = [[0,0],[173,0],[186,58],[213,61],[267,62],[323,60],
  [396,52],[401,39],[454,31],[502,25],[558,11],[584,9],[620,0],[718,0]];
function chinSupport(x, y) {
  const px = x - 769, py = y - supportBounds[1];
  const i = supportTop.findIndex(([edge]) => edge > px);
  const [r, g, b, a] = maskPixel(chinSource, spec.supportChin, x, y);
  if (i <= 0) return [r, g, b, a];
  const [x0, y0] = supportTop[i - 1], [x1, y1] = supportTop[i];
  const top = y0 + (y1 - y0) * (px - x0) / (x1 - x0);
  const lowerCuff = px > 390 && px < 416 && py > 168 ? smoothstep(397, 415, px) : 1;
  return [r, g, b, Math.round(a * lowerCuff * smoothstep(top - .6, top + .6, py))];
}
await part('GestureSupportBack', supportBounds, chinSupport);
await part('GestureSupportFingers', [supportBounds[0], 1274, 842, supportBounds[3]], (x, y) => {
  const [r, g, b, a] = chinSupport(x, y);
  const weight = (1 - smoothstep(819, 841, x)) * (1 - smoothstep(1336, 1362, y));
  return [r, g, b, Math.round(a * weight)];
});

function movingBody(x, y) {
  const inRightSleeve = contains(spec.index.sleevePolygon, x + .5, y + .5);
  const raisedHand = pixel(skins.index, x, y)[3] > 0;
  const supported = contains(spec.support.polygon, x + .5, y + .5);
  if ((inRightSleeve || raisedHand) && !supported) {
    // Avoid repeating one row of the idle sleeve under the bending elbow.
    return y < 1262 ? pixel(idle, x, Math.min(y, 1210)) : pixel(bodySource, x, y);
  }
  const [from, to] = spec.body.upperJoin;
  const blend = smoothstep(from, to, y);
  const a = pixel(idle, x, y), b = pixel(bodySource, x, y);
  return Array.from(b, (v, channel) => Math.round(a[channel] + blend * (v - a[channel])));
}

const upperSleeveRect = [745, 770, 930, 1262];
function oldElbow(x, y) {
  return y >= upperSleeveRect[3] && y < 1390 &&
    (contains(spec.index.sleevePolygon, x + .5, y + .5) ||
      (x < 965 && contains(spec.support.polygon, x + .5, y + .5)));
}

await part('GestureElbowUnderlay', [745, 1262, 965, 1390],
  (x, y) => oldElbow(x, y) ? movingBody(x, y) : [0, 0, 0, 0]);
await part(spec.body.id, spec.body.rect, (x, y) => {
  const separateSleeve = x < upperSleeveRect[2] && y >= upperSleeveRect[1] && y < upperSleeveRect[3];
  return separateSleeve || oldElbow(x, y) ? [0, 0, 0, 0] : movingBody(x, y);
});

// The chest route has one independently rigged far arm. Clear its old painted
// copy from the torso using the same outfit from the unobstructed source pose.
await part('GestureChestBody', spec.body.rect, (x, y) => {
  const separateSleeve = x < upperSleeveRect[2] && y >= upperSleeveRect[1] && y < upperSleeveRect[3];
  const original = separateSleeve || oldElbow(x, y) ? [0,0,0,0] : movingBody(x, y);
  if (!original[3]) return original;
  const weight = smoothstep(1165, 1212, y) * (1 - smoothstep(1418, 1485, y)) *
    smoothstep(905, 971, x) * (1 - smoothstep(1250, 1315, x));
  if (!weight) return original;
  // Register the vertical cardigan seams before borrowing the unoccluded cloth.
  const sourceX = Math.round(x - (x < 1112 ? 62 + 6 * smoothstep(1266, 1450, y) : 63));
  const replacement = pixel(unobstructedBody, sourceX, y);
  if (!replacement[3]) return original;
  return Array.from(original, (value, channel) =>
    channel === 3 ? value : Math.round(value + weight * (replacement[channel] - value)));
});

// Cover the original cutout beneath the sleeve and contact hand, where a
// moving elbow exposes cloth that the source drawing never showed.
await part('GestureChestBacking', [838, 1140, 979, 1460], (x, y) => {
  const edge = 879 - 37 * smoothstep(1274, 1424, y);
  const a = smoothstep(edge, edge + 4, x) * smoothstep(1140, 1185, y) *
    (1 - smoothstep(1410, 1460, y));
  const [r, g, b] = pixel(unobstructedBody, Math.max(879, x - 62), Math.min(1433, y));
  return [r, g, b, Math.round(a * 255)];
});

function smoothstep(start, end, value) {
  const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
  return t * t * (3 - 2 * t);
}

// The two original outlines run around x=768 and x=781 below the shoulder.
// Keep a common mesh between them, with an almost straight middle section.
function sleeveEdge(y) {
  const shoulder = 821 - .52 * (y - 760);
  const join = smoothstep(788, 901, y);
  return shoulder + (774 - shoulder) * join + 7 * smoothstep(1172, 1262, y);
}

function originalSleeve(x, y) {
  if (y >= 1024) return pixel(idle, x, Math.min(y, 1196));
  return x < skinLeft ? [0, 0, 0, 0] : pixel(originalUpper, x - skinLeft, y - skinTop);
}

const sleeveOffsets = Array.from({ length: upperSleeveRect[3] - upperSleeveRect[1] }, (_, index) => {
  const y = upperSleeveRect[1] + index;
  let x = upperSleeveRect[0];
  while (x < 875 && originalSleeve(x, y)[3] < 128) x++;
  return sleeveEdge(y) - x;
});
function upperSleevePixel(x, y, chest) {
  const contour = sleeveEdge(y);
  const blend = 1 - smoothstep(825, 925, x);
  const sourceRow = Math.min(y, 1210);
  const shift = sleeveOffsets[Math.min(y, 1261) - upperSleeveRect[1]] * blend;
  const sample = x - shift;
  const left = Math.floor(sample);
  const a = originalSleeve(left, sourceRow);
  const b = originalSleeve(left + 1, sourceRow);
  const weight = sample - left;
  const bottom = chest ? 1324 : 1262;
  const opacity = smoothstep(773, 823, y) * (1 - smoothstep(chest ? 1301 : 1246, bottom, y));
  const rightJoin = 1 - (1 - smoothstep(987, 1024, y)) * smoothstep(874, 930, x);
  const rgb = Array.from(a, (v, channel) =>
    Math.round((v + (b[channel] - v) * weight) * (channel === 3 ? opacity * rightJoin : 1)));
  if (x > contour + 4) return rgb;
  const coverage = Math.max(0, Math.min(1, x + .5 - contour));
  const inside = smoothstep(1, 3.5, x - contour);
  const ink = [31, 41, 52];
  return [...ink.map((value, channel) => Math.round(value + (rgb[channel] - value) * inside)),
    Math.round(coverage * opacity * 255)];
}
await part('GestureUpperSleeve', upperSleeveRect, (x, y) => upperSleevePixel(x, y, false));

// Bare fabric behind the active elbow. The original underlay contains a
// painted elbow and a hand, which cannot follow the rotating front sleeve.
await part('GestureChestSleeveBridge', [745, 770, 930, 1324], (x, y) => upperSleevePixel(x, y, true));

const mirrorX = 2 * spec.mirrorAxis;
await part('GesturePassiveShoulder', [1346, 774, 1480, 1024], (x, y) => {
  const [r, g, b, a] = pixel(originalUpper, x - skinLeft, y - skinTop);
  return [r, g, b, Math.round(a * smoothstep(1346, 1358, x) * smoothstep(774, 784, y))];
});

// Every chest hand has the same continuous forearm and the same canonical wrist
// and palm axis. Only the dorsal hand and fingers change between poses.
const openingReference = await readPng(`${folder}/chest-unfold-reference.png`);
const handPoses = [
  {
    name: 'GestureChestRelease', wrist: [711,395], knuckles: [829,199],
    contour: [[607,448],[632,400],[656,353],[669,302],[682,252],[693,209],[714,156],
      [722,141],[739,122],[750,101],[760,101],[771,115],[771,132],[766,147],[805,115],
      [837,89],[886,85],[901,91],[936,128],[939,140],[933,147],[913,145],[897,135],[866,145],
      [827,160],[855,150],[893,136],[912,140],[939,163],[949,174],[949,209],[943,219],
      [936,207],[929,193],[904,182],[870,196],[916,192],[938,195],[950,213],[952,235],
      [942,274],[934,275],[927,257],[880,244],[914,252],[935,266],[931,286],[922,306],
      [899,320],[887,320],[882,307],[887,289],[875,294],[854,334],[829,371],[796,396],
      [772,409],[748,446],[726,486],[609,484]],
  },
  {
    name: 'GestureChestUnfold', wrist: [1259,395], knuckles: [1395,185],
    contour: [[1123,519],[1154,466],[1180,408],[1204,366],[1214,328],[1224,267],[1235,226],
      [1251,188],[1265,151],[1285,127],[1297,104],[1308,99],[1320,105],[1325,122],
      [1323,140],[1314,166],[1341,145],[1390,110],[1428,96],[1458,90],[1482,94],[1489,103],
      [1484,114],[1472,124],[1432,135],[1402,149],[1365,176],[1405,150],[1440,130],
      [1473,121],[1501,122],[1522,130],[1526,140],[1520,149],[1500,158],[1453,171],
      [1400,207],[1449,172],[1478,162],[1513,158],[1529,164],[1530,175],[1516,188],
      [1487,195],[1457,209],[1428,232],[1403,262],[1429,247],[1461,235],[1481,230],[1505,232],
      [1514,238],[1516,249],[1507,260],[1485,271],[1453,287],[1422,313],[1399,341],
      [1366,372],[1320,406],[1296,422],[1268,467],[1250,505],[1239,531],[1124,550]],
  },
];
const closed = sourcePalms.chin;
const closedPixel = (x, y) => fittedPalm('chin', x, y);
const handRect = [888, 578, 1295, 1052];
await part('GestureChestClosed', handRect, closedPixel);

function canonicalPoint(depth, lateral, { wrist, axis, across }) {
  return [wrist[0] + axis[0] * depth + across[0] * lateral,
    wrist[1] + axis[1] * depth + across[1] * lateral];
}

function handSection(sample, depth) {
  let left = Infinity, right = -Infinity;
  for (let x = -116; x <= 116; x += .5) {
    if (sample(depth, x)[3] < 128) continue;
    left = Math.min(left, x);
    right = Math.max(right, x);
  }
  if (!Number.isFinite(left) || left === right) throw new Error(`Empty palm section at ${depth}`);
  return [left, right];
}

const blend = (a, b, t) => a + (b - a) * t;
const closedSample = (d, x) => closedPixel(...canonicalPoint(d, x, closed));
for (const pose of handPoses) {
  const vector = pose.knuckles.map((value, i) => value - pose.wrist[i]);
  const length = Math.hypot(...vector);
  pose.axis = vector.map(value => value / length);
  pose.across = [-pose.axis[1], pose.axis[0]];
  pose.sample = (d, x) => {
    const point = canonicalPoint(d * length / palmTarget.length, x * length / palmTarget.length, pose);
    const [r, g, b, a] = maskPixel(openingReference, pose.contour, ...point.map(Math.round));
    if (b > r + 4) return [0,0,0,0];
    const skin = smoothstep(95, 230, r);
    return [r, Math.min(255, g + 7 * skin), Math.min(255, b + 10 * skin), a].map(Math.round);
  };
  const widths = [.43,.5,.57].map(t => handSection(pose.sample, t * palmTarget.length))
    .map(([a,b]) => b - a);
  pose.width = widths.reduce((sum, width) => sum + width, 0) / widths.length;
}
const open = sourcePalms.chest;
handPoses.push({
  name: 'GestureChestHand',
  width: measuredWidths.chest,
  sample: (d, x) => fittedPalm('chest', ...canonicalPoint(d, x, open)),
});

for (const pose of handPoses) {
  const next = (d, x) => pose.sample(d, x * pose.width / palmTarget.width);
  const firstDepth = 34, lastDepth = 104;
  const sections = Array.from({ length: lastDepth - firstDepth + 1 }, (_, i) => {
    const d = i + firstDepth;
    return [handSection(closedSample, d), handSection(next, d)];
  });
  await part(pose.name, handRect, (x, y) => {
    const dx = x - closed.wrist[0], dy = y - closed.wrist[1];
    const d = dx * closed.axis[0] + dy * closed.axis[1];
    const lateral = dx * closed.across[0] + dy * closed.across[1];
    if (d <= firstDepth) return closedPixel(x, y);
    if (d >= lastDepth) return next(d, lateral);
    const [before, after] = sections[Math.round(d) - firstDepth];
    const t = smoothstep(firstDepth, lastDepth, d);
    const left = blend(before[0], after[0], t), right = blend(before[1], after[1], t);
    const u = (lateral - left) / (right - left);
    const a = closedSample(d, blend(...before, u));
    const b = next(d, blend(...after, u));
    return Array.from(a, (channel, i) => Math.round(blend(channel, b[i], t)));
  });
}

// Clear the old shoulder edges only in the gesture copy of the v11 artwork.
// The continuous sleeve above supplies the same region in the new pose.
for (let y = 0; y < originalUpper.height; y++) {
  const vertical = smoothstep(784, 832, y + skinTop);
  if (!vertical) continue;
  for (let x = 0; x < originalUpper.width; x++) {
    const canonical = Math.min(x + skinLeft, mirrorX - x - skinLeft - 1);
    if (canonical >= 874) continue;
    const coverage = vertical * (1 - smoothstep(822, 874, canonical));
    const alpha = (y * originalUpper.width + x) * 4 + 3;
    originalUpper.data[alpha] = Math.round(originalUpper.data[alpha] * (1 - coverage));
  }
}
// Separate each shoulder from the shared head artwork at the garment.
const shoulderPieces = ['GestureActiveYoke', 'GesturePassiveYoke'];
for (const [i, name] of shoulderPieces.entries()) {
  const left = i ? mirrorX - 978 : skinLeft, right = i ? skinLeft + originalUpper.width : 978;
  await part(name, [left, 730, right, 1024], (x, y) => pixel(originalUpper, x - skinLeft, y - skinTop));
  for (let y = 730; y < 1024; y++) for (let x = left; x < right; x++) {
    originalUpper.data[4 * ((y - skinTop) * originalUpper.width + x - skinLeft) + 3] = 0;
  }
}
await writeFile(`${folder}/SharedSkinGesture.png`, PNG.sync.write(originalUpper));

const axis = spec.mirrorAxis - spec.coordinateOrigin[0];
for (const [name, rect] of Object.entries(manifest)) {
  const source = await readPng(`${folder}/${name}.png`);
  const mirrored = new PNG({ width: source.width, height: source.height });
  for (let y = 0; y < source.height; y++) for (let x = 0; x < source.width; x++) {
    const start = (y * source.width + x) * 4;
    const target = (y * source.width + source.width - 1 - x) * 4;
    mirrored.data.set(source.data.subarray(start, start + 4), target);
  }
  await writeFile(`${folder}/${name}Left.png`, PNG.sync.write(mirrored));
  manifest[`${name}Left`] = { ...rect, left: 2 * axis - rect.left - rect.width };
}

// Use the same shoulder/sleeve outline on both sides. At the neckline,
// register the mirrored shoulder to the original asymmetric bodice.
for (const [i, name] of shoulderPieces.entries()) {
  const other = shoulderPieces[1 - i];
  const canonical = await readPng(`${folder}/${name}.png`);
  const opposite = await readPng(`${folder}/${other}.png`);
  function sample(image, rect, x, y) {
    const u = x - rect.left - spec.coordinateOrigin[0], v = y - rect.top;
    return u >= 0 && v >= 0 && u < image.width && v < image.height ? pixel(image, u, v) : [0, 0, 0, 0];
  }
  const rect = i ? [740, 730, 978, 1024] : [mirrorX - 978, 730, mirrorX - 740, 1024];
  await part(name + 'Left', rect, (x, y) => {
    const a = sample(canonical, manifest[name], mirrorX - 1 - x, y);
    const b = sample(opposite, manifest[other], x, y);
    const t = smoothstep(930, 974, Math.min(x, mirrorX - 1 - x));
    const alpha = a[3] * (1 - t) + b[3] * t;
    if (!alpha) return [0, 0, 0, 0];
    return [...[0, 1, 2].map(k => Math.round((a[k] * a[3] * (1 - t) + b[k] * b[3] * t) / alpha)), Math.round(alpha)];
  });
}

await writeFile(`${folder}/parts.json`, JSON.stringify(manifest, null, 2) + '\n');
console.log('Prepared layered arms and mirrored them around the centerline.', palmTarget);
