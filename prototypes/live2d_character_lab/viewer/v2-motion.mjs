// Sophia v3-r1 animation clock & anatomically clean transition choreography.
// Right hands: 0=Hand01, 1=Hand03, 2=Hand05, 3=Hand08, 4=Hand09, 5=Hand11,
//              6=Hand13 (3/4 semi-open), 7=Hand14 (upright relaxed open),
//              8=Hand15 (half-open curl), 9=Hand16 (soft half-closed fist).
// Left hands:  0=Hand02, 1=Hand04, 2=Hand07, 3=Hand10, 4=Hand12,
//              5=Hand17L (relaxed half-curl).

const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
export function ease(t, start = 0, end = 1) {
  const u = clamp((t - start) / (end - start));
  return u ** 3 * (10 + u * (6 * u - 15));
}

function pulse(t, start, peak, end) {
  return t < peak ? ease(t, start, peak) : 1 - ease(t, peak, end);
}

export function eyelid(seconds) {
  // Fast downstroke, brief closure, slower reopening.
  return 1 - ease(seconds, 0, .066) + ease(seconds, .085, .202);
}

// Natural human contemplation cycle for SENDING:
// Decouples gaze-down lead, calm head nod, and physiological eyelid closure
// (150ms gravity-accelerated close & 180ms crisp reopen — never lingers in 0.12..0.25!).
export const contemplatePeriod = 7.4;
export function contemplateBlend(seconds) {
  const cs = ((seconds % contemplatePeriod) + contemplatePeriod) % contemplatePeriod;
  const gaze = ease(cs, 1.56, 1.90) - ease(cs, 4.46, 4.92);
  const head = ease(cs, 1.72, 2.42) - ease(cs, 4.38, 5.18);
  let eyeOpen = 1;
  if (cs >= 1.82 && cs < 1.97) {
    // 150ms calm human close: accelerates cleanly through 0.35 -> 0.00 in < 45ms!
    const u = clamp((cs - 1.82) / 0.15);
    eyeOpen = 1 - Math.pow(u, 2.15);
  } else if (cs >= 1.97 && cs < 4.42) {
    eyeOpen = 0;
  } else if (cs >= 4.42 && cs < 4.60) {
    // 180ms natural human reopen: crisply lifts off 0.00 -> 0.45, settles softly to 1.00!
    const u = clamp((cs - 4.42) / 0.18);
    eyeOpen = 1 - Math.pow(1 - u, 2.15);
  }
  return { head, gaze, eyeOpen };
}

export const listenPeriod = 4.8;
export function listeningArm(arm, relaxed, seconds) {
  const t = seconds % listenPeriod;
  const values = {};
  for (const [id, end] of Object.entries(relaxed)) {
    const lag = id.endsWith('Flex') ? .14 : id.endsWith('WristAngle') ? .08 : 0;
    const amount = ease(t, .38 + lag, 1.39 + lag) - ease(t, 2.05 + lag, 3.27 + lag);
    values[id] = arm[id] + (end - arm[id]) * amount;
  }
  return values;
}

const sides = ['Right', 'Left'];
const prefix = (side) => 'ParamArm' + side;

const dedupChain = (arr) => arr.filter((v, i) => i === 0 || v !== arr[i - 1]);

// Determine clean ordered hand bridge sequence [from, ...inBetweens, to]
export function rightHandChain(a, b) {
  if (a === b) return [a];
  const pair = `${a}-${b}`;
  // Hand09(4) <-> Hand11(5): 4 <-> 7(Hand14 upright open) <-> 6(Hand13 outward palm) <-> 5 (100% monotonic!)
  if (pair === '4-5') return [4, 7, 6, 5];
  if (pair === '5-4') return [5, 6, 7, 4];
  // Hand11/Hand03(5/1) <-> Hand05(2): 5/1 <-> 6(Hand13) <-> 8(Hand15) <-> 9(Hand16) <-> 2
  if (pair === '5-2') return [5, 6, 8, 9, 2];
  if (pair === '2-5') return [2, 9, 8, 6, 5];
  if (pair === '1-2') return [1, 6, 8, 9, 2];
  if (pair === '2-1') return [2, 9, 8, 6, 1];
  // Hand08(3) <-> Hand09(4) / Hand05(2)
  if (pair === '3-4') return [3, 8, 4];
  if (pair === '4-3') return [4, 8, 3];
  if (pair === '3-2') return [3, 8, 9, 2];
  if (pair === '2-3') return [2, 9, 8, 3];
  // Hand01(0) <-> raised poses: keep back-of-hand upright past chest height before turning outward!
  // Never flash full palm-outward Hand16(9) at waist/lower-chest when raising from idle clasp!
  if (a === 0 && b === 2) return [0, 9, 2];
  if (a === 2 && b === 0) return [2, 9, 0];
  if (a === 0 && b === 4) return [0, 7, 4];
  if (a === 4 && b === 0) return [4, 7, 0];
  if (a === 0 && (b === 1 || b === 5)) return [0, 7, 6, b];
  if ((a === 1 || a === 5) && b === 0) return [a, 6, 7, 0];
  if (a === 0 && b === 3) return [0, 7, 8, 3];
  if (a === 3 && b === 0) return [3, 8, 7, 0];
  // Any other distinct pair involving open palm(5) or ear(1)
  if ((a === 5 && [1, 3].includes(b)) || (b === 5 && [1, 3].includes(a))) return [a, 7, 6, b];
  if ((a === 1 && [3, 4].includes(b)) || (b === 1 && [3, 4].includes(a))) return [a, 6, 8, b];
  return dedupChain([a, 8, b]);
}

export function leftHandChain(a, b) {
  if (a === b) return [a];
  // Left Hand04(1) <-> Hand02/10/12/07: always bridge cleanly through Hand17L(5)
  if (a === 1 || b === 1) return dedupChain([a, 5, b]);
  return [a, b];
}

function pickFromChain(chain, t, swap) {
  const n = chain.length;
  if (n <= 1) return chain[0];
  if (n === 2) return t < swap ? chain[0] : chain[1];
  // Spread intermediate transition frames cleanly centered around swap (allow late above-chest flips up to 0.88!)
  const span = n === 3 ? 0.22 : n === 4 ? 0.30 : 0.44;
  const start = clamp(swap - span * 0.5, 0.14, 0.62);
  const end = clamp(swap + span * 0.5, start + 0.1, 0.88);
  if (t < start) return chain[0];
  if (t >= end) return chain[n - 1];
  const inner = n - 2;
  const u = (t - start) / (end - start);
  const idx = 1 + Math.min(inner - 1, Math.floor(u * inner));
  return chain[idx];
}

export function planMove(from, to) {
  const travel = sides.map((side) => {
    const delta = (joint) => Math.abs((to[prefix(side) + joint] ?? 0) - (from[prefix(side) + joint] ?? 0));
    return Math.max(delta('ElbowAngle'), 2 * delta('UpperAngle'),
      65 * delta('UpperDepth'), 45 * delta('ForearmDepth'));
  });
  const range = Math.max(...travel);
  const a = from.ParamArmRightHandShape, b = to.ParamArmRightHandShape;
  const chainR = rightHandChain(a, b);
  const chainL = leftHandChain(from.ParamArmLeftHandShape, to.ParamArmLeftHandShape);
  const chinRelease = (a === 2 && b === 4) || (b === 2 && a === 4);
  const chinToEar = (a === 2 && b === 1) || (a === 1 && b === 2);
  const release = chinRelease || (a === 3 && b === 4) || (b === 3 && a === 4);
  const viaPalm = chainR.includes(6) || chainR.includes(7);
  const viaEdge = chainR.includes(8);
  const minDur = chainR.length >= 5 ? 0.78 : chainR.length === 4 ? 0.70 : chainR.length === 3 ? 0.58 : 0.48;
  const duration = clamp(0.42 + range * 0.0038, minDur, 1.04);
  const raise = to.ParamArmRightElbowAngle < -125;
  const lower = from.ParamArmRightElbowAngle < -125;
  // Delay 180-deg outward hand flip when raising from waist clasp Hand01(0) until hand passes chest height (t >= 0.53)!
  // Symmetrically turn inward early while still above chest when lowering back to clasp.
  const claspRaiseFlip = a === 0 && [1, 3, 5].includes(b);
  const claspLowerFlip = b === 0 && [1, 3, 5].includes(a);
  const swapR = claspRaiseFlip ? 0.68 : claspLowerFlip ? 0.34 : (raise === lower ? 0.49 : raise ? 0.525 : 0.465);
  const swapL = from.ParamArmLeftHandShape === 1 ? 0.40 : to.ParamArmLeftHandShape === 1 ? 0.60 : 0.5;
  const blink = (range > 76 || from.ParamMouthThink !== to.ParamMouthThink) &&
    Math.min(from.ParamEyeLOpen, from.ParamEyeROpen, to.ParamEyeLOpen, to.ParamEyeROpen) > 0.75;
  return {
    from, to, duration, travel, swapR, swapL, blink,
    chainR, chainL, viaPalm, viaEdge, release, chinRelease, chinToEar,
  };
}

// Interpolate sleeve geometry smoothly matching Cubism keyforms
function rimAtRest(open, depth) {
  return 301 - 78 * open - 0.35 * (224 - 56 * open) * depth;
}

function slideGain(open, depth) {
  return 1 - open * depth * (45 - 0.20 * 168) / 45;
}

export function sleeveReach(pose, side) {
  const p = prefix(side);
  const open = pose[p + 'OpenCuff'] ?? 0;
  const depth = pose[p + 'ForearmDepth'], slide = pose[p + 'CuffSlide'];
  const rim = rimAtRest(open, depth) + slide * (slide < 0 ? slideGain(open, depth) : 1);
  return rim / (1 - 0.35 * depth);
}

function claspTravel(t) {
  const ramp = (x, width) => {
    const u = clamp(x / width);
    return width * u ** 3 * (1 - 0.5 * u);
  };
  if (t < 0.41) return ramp(t - 0.28, 0.13) / 0.605;
  if (t > 0.90) return 1 - ramp(1 - t, 0.10) / 0.605;
  return (t - 0.345) / 0.605;
}

function drape(next, move, side, t) {
  const p = prefix(side), depth = next[p + 'ForearmDepth'];
  const a = move.from, b = move.to;
  const cuff = p + 'OpenCuff';
  const start = a[cuff] ?? 0, end = b[cuff] ?? 0;
  const opening = end > start;
  const phase = opening ? t * (2 - t) : t * t;
  const roll = phase * phase * (3 - 2 * phase);
  const clasp = side === 'Right' && (a[p + 'HandShape'] === 0 || b[p + 'HandShape'] === 0);
  const u = start === end ? ease(t, 0.04, 0.96) :
    clasp ? (opening ? claspTravel(t) : 1 - claspTravel(1 - t)) :
      opening ? ease(t, 0.24, 0.99) : ease(t, 0.01, 0.76);
  const open = start + (end - start) * roll;
  if (side === 'Right') next[cuff] = open;
  const reach = sleeveReach(a, side) * (1 - u) + sleeveReach(b, side) * u;
  const slide = reach * (1 - 0.35 * depth) - rimAtRest(open, depth);
  next[p + 'CuffSlide'] = clamp(slide < 0 ? slide / slideGain(open, depth) : slide, -45, 70);
}

// Cap transition finger Flex cleanly at <= 0.45 in v3-r1!
const MAX_TRANS_FLEX = 0.45;

function arm(next, move, side, t, i) {
  const { from, to, travel } = move;
  const p = prefix(side);
  const right = i === 0;
  const lag = travel[i] < travel[1 - i] ? 0.055 : 0;
  const swap = right ? move.swapR : move.swapL;
  const hand = p + 'HandShape';
  const chain = right ? move.chainR : move.chainL;
  const change = from[hand] !== to[hand];
  const elbow = p + 'ElbowAngle';
  const da = to[elbow] - from[elbow];
  const shoulder = ease(t, lag, 0.84 + lag);
  const forearm = ease(t, 0.046 + lag, 0.935 + lag * 0.5);
  const wrist = ease(t, 0.115 + lag, 1);

  for (const joint of ['ShoulderX', 'ShoulderY', 'UpperAngle', 'UpperDepth',
    'ElbowAngle', 'ForearmDepth', 'WristAngle', 'Flex']) {
    const k = p + joint;
    const u = /^(Shoulder|Upper)/.test(joint) ? shoulder : /^(Wrist|Flex)/.test(joint) ? wrist : forearm;
    next[k] = from[k] + (to[k] - from[k]) * u;
  }

  // Pick anatomically verified transition hand drawing from chain
  next[hand] = pickFromChain(chain, t, swap);

  // Subtle inertial wrist follow-through
  const swing = pulse(t, lag, 0.46 + lag, 0.91);
  const settle = pulse(t, 0.65, 0.82, 1);
  next[p + 'WristAngle'] += clamp(-da * 0.052, -4.3, 4.3) * (swing - 0.19 * settle);

  // Gentle, natural Flex accent capped strictly <= 0.45 (no vertex crushing!)
  if (change) {
    const accent = pulse(t, 0.08, swap, 0.92);
    const peak = Math.min(MAX_TRANS_FLEX, right ? 0.38 : 0.30);
    const baseFlex = next[p + 'Flex'];
    next[p + 'Flex'] = clamp(baseFlex + (peak - baseFlex) * accent * 0.85, 0, MAX_TRANS_FLEX);
  } else {
    next[p + 'Flex'] = clamp(next[p + 'Flex'], 0, 1);
  }

  if (right) {
    const index = p + 'IndexCurl';
    next[index] = from[index] + (to[index] - from[index]) * wrist;
    if (from[hand] === 3 || to[hand] === 3) {
      next[index] = clamp(next[index] + 0.25 * pulse(t, 0.1, swap, 0.9), 0, MAX_TRANS_FLEX);
    }
    const clasp = change && (from[hand] === 0 || to[hand] === 0);
    const support = from.ParamArmLeftHandShape === 3 || to.ParamArmLeftHandShape === 3;
    const clearance = support ? clamp(Math.max(...travel) / 75) : 0;
    const lift = (clasp ? 0.095 : 0) + 0.13 * clearance;
    next[p + 'UpperDepth'] += (1 - next[p + 'UpperDepth']) * lift * swing;
    next[p + 'UpperAngle'] += ((clasp ? 3 : 0) + 2.2 * clearance) * swing;
    if (clasp) next[elbow] -= 4 * swing;
  } else if (change) {
    next[p + 'UpperAngle'] -= 3.4 * swing;
  }

  for (const joint of ['UpperDepth', 'ForearmDepth']) {
    if (next[p + joint] < 0.001) next[p + joint] = 0;
    if (next[p + joint] > 0.999) next[p + joint] = 1;
  }
  drape(next, move, side, t);
}

export function sampleMove(move, seconds) {
  const { from, to, duration } = move;
  const t = clamp(seconds / duration);
  if (t <= 1e-12 || t >= 1 - 1e-12) return { ...(t >= 0.5 ? to : from) };
  const next = {};
  for (const k of Object.keys(to)) {
    if (k.startsWith('ParamArm')) continue;
    const eyeWake = (k === 'ParamEyeLOpen' || k === 'ParamEyeROpen') && to[k] > from[k] + 0.25;
    const u = eyeWake ? ease(t, 0.0, 0.22)
      : move.chinRelease && (k.startsWith('ParamEyeBall') || k === 'ParamThoughtGaze') ? ease(t, 0, 0.32)
        : move.chinRelease && k.startsWith('ParamBrow') ? ease(t, 0.015, 0.55)
          : k === 'ParamTorsoTurn' ? (to[k] > from[k] ? ease(t, 0.04, 0.84) : ease(t, 0.14, 0.97))
            : (k.startsWith('ParamEyeBall') || k === 'ParamThoughtGaze') ? ease(t, 0, 0.43)
              : k.startsWith('ParamBrow') ? ease(t, 0.03, 0.63)
                : k.startsWith('ParamMouth') ? ease(t, 0.18, 0.8) : ease(t, 0.085, 0.96);
    next[k] = from[k] + (to[k] - from[k]) * u;
  }
  sides.forEach((side, i) => arm(next, move, side, t, i));
  next.ParamAngleY = clamp(next.ParamAngleY - 1.5 * pulse(t, 0.06, 0.42, 0.92), -4, 4);
  next.ParamHeadTilt += 0.48 * Math.sign((to.ParamArmRightUpperAngle ?? 0) - (from.ParamArmRightUpperAngle ?? 0))
    * pulse(t, 0.13, 0.57, 1);
  if (move.blink) {
    const open = eyelid(seconds - 0.34 * duration + 0.066);
    for (const k of ['ParamEyeLOpen', 'ParamEyeROpen']) next[k] = Math.min(next[k], open);
  }
  if (from.ParamMouthThink !== to.ParamMouthThink) {
    next.ParamMouthThink = from.ParamMouthThink + (to.ParamMouthThink - from.ParamMouthThink) * ease(t, 0.415, 0.54);
  }
  return next;
}

export function tour(keys, start) {
  const edges = new Map(keys.map((a) => [a, keys.filter((b) => a !== b).reverse()]));
  const stack = [start], route = [];
  while (stack.length) {
    const remaining = edges.get(stack.at(-1));
    if (remaining.length) stack.push(remaining.pop());
    else route.push(stack.pop());
  }
  return route.reverse();
}
