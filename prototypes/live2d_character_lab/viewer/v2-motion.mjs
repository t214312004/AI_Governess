// The viewer, frame recorder and SDK sweep all use this clock in seconds.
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

// Relax towards collecting_4 after the raised hand settles. The elbow
// leads the wrist on the way down and the fingers finish last.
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
const prefix = side => 'ParamArm' + side;
export function planMove(from, to) {
  const travel = sides.map(side => {
    const delta = joint => Math.abs(to[prefix(side) + joint] - from[prefix(side) + joint]);
    return Math.max(delta('ElbowAngle'), 2 * delta('UpperAngle'),
      65 * delta('UpperDepth'), 45 * delta('ForearmDepth'));
  });
  const range = Math.max(...travel);
  // The back of the hand and the upturned palm have opposite thumb
  // silhouettes. Pass through the half-open pose from the full-body study.
  const a = from.ParamArmRightHandShape, b = to.ParamArmRightHandShape;
  const viaPalm = (a === 5 && [0, 2, 3, 4].includes(b)) ||
                  (b === 5 && [0, 2, 3, 4].includes(a));
  const chinRelease = (a === 2 && b === 4) || (b === 2 && a === 4);
  const release = chinRelease || (a === 3 && b === 4) || (b === 3 && a === 4);
  const chinToEar = (a===2 && b===1) || (a===1 && b===2);
  const viaEdge = viaPalm && (a === 4 || b === 4);
  // From a two-handed chin rest to the chest the forearm comes
  // towards the camera while the other hand drops below the elbow.
  // Allow the wrist to clear the cuff before the supporting arm lands.
  const chinRoll = chinRelease && from.ParamArmRightOpenCuff !== to.ParamArmRightOpenCuff;
  const minimum = chinRoll ? .825 : viaEdge ? .76 : viaPalm ? .7 : release ? .62 : .49;
  const duration = clamp(.425 + range * .00395, minimum, 1.04);
  const raise = to.ParamArmRightElbowAngle < -125;
  const lower = from.ParamArmRightElbowAngle < -125;
  // Turn the palm during the fastest part of the swing. Unfold the
  // fingers after it. The hanging hand stays loose until the elbow moves.
  const swapR = raise === lower ? .49 : raise ? .535 : .455;
  const swapL = from.ParamArmLeftHandShape === 1 ? .375 : to.ParamArmLeftHandShape === 1 ? .625 : .5;
  const blink = (range > 76 || from.ParamMouthThink !== to.ParamMouthThink) &&
    Math.min(from.ParamEyeLOpen, from.ParamEyeROpen, to.ParamEyeLOpen, to.ParamEyeROpen) > .75;
  return { from, to, duration, travel, swapR, swapL, blink, viaPalm, viaEdge, release, chinRelease, chinToEar };
}

// The views have different amounts of curl already drawn into the fingers.
// Meet at a common projected grip, keeping the short support fingers loose.
// Entries follow the hand order in the native model (08 has its own curl).
const peakRight = [.96, 1, .94, 1, .89, 1, .84, .98, 1];
const peakLeft = [1, .95, 1, .36, .31];
const bearingRight = [8, 23, 6, 5, -9, 42, 8, -10, 0];
const bearingLeft = [-6, 3, -13, 3, -5];

// Interpolate the two projections of one sleeve exactly as Cubism
// interpolates its keyforms. The rolled cuff shortens the blue cloth
// (224 -> 168) and turns the front band (77 -> 55) around the wrist.
function rimAtRest(open, depth) {
  return 301 - 78*open - .35*(224 - 56*open)*depth;
}

// Only the fully open, deep, -45 key reaches the shaft's .45 limit.
function slideGain(open, depth) {
  return 1 - open * depth * (45 - .20*168)/45;
}

export function sleeveReach(pose, side) {
  const p = prefix(side);
  const open = pose[p+'OpenCuff'] ?? 0;
  const depth = pose[p+'ForearmDepth'], slide = pose[p+'CuffSlide'];
  const rim = rimAtRest(open, depth) + slide * (slide < 0 ? slideGain(open,depth) : 1);
  return rim / (1 - .35*depth);
}

// The seated clasp has a longer projected sleeve. Distribute that extra
// travel over the swing, leaving the start of the cuff roll undisturbed.
// Integral of a smoothstep acceleration, cruise and a smooth brake.
function claspTravel(t) {
  const ramp = (x, width) => {
    const u = clamp(x / width);
    return width * u**3 * (1 - .5*u);
  };
  // The cuff is half turned at 1-sqrt(.5). Let the lip clear first.
  if(t < .41) return ramp(t-.28,.13)/.605;
  if(t > .90) return 1-ramp(1-t,.10)/.605;
  return (t-.345)/.605;
}

function drape(next, move, side, t) {
  const p = prefix(side), depth = next[p+'ForearmDepth'];
  const a = move.from, b = move.to;
  const cuff = p+'OpenCuff';
  const start = a[cuff] ?? 0, end = b[cuff] ?? 0;
  // The lip turns first on lifting. The fabric then settles along
  // the forearm. Reverse both phases on lowering. Preserve a partial
  // opening when the user interrupts the gesture.
  const opening = end > start;
  const phase = opening ? t*(2-t) : t*t;
  const roll = phase*phase*(3-2*phase);
  const clasp = side==='Right' && (a[p+'HandShape']===0 || b[p+'HandShape']===0);
  const u = start===end ? ease(t,.04,.96) :
    clasp ? (opening ? claspTravel(t) : 1-claspTravel(1-t)) :
    opening ? ease(t,.24,.99) : ease(t,.01,.76);
  const open = start + (end-start)*roll;
  if (side==='Right') next[cuff] = open;
  const reach = sleeveReach(a,side)*(1-u) + sleeveReach(b,side)*u;
  const slide = reach*(1-.35*depth) - rimAtRest(open,depth);
  next[p+'CuffSlide'] = clamp(slide < 0 ? slide/slideGain(open,depth) : slide,-45,70);
}

function arm(next, move, side, t, i) {
  const { from, to, travel } = move;
  const p = prefix(side);
  const right = i === 0;
  const lag = travel[i] < travel[1-i] ? .055 : 0;
  const swap = right ? move.swapR : move.swapL;
  const hand = p + 'HandShape';
  const change = from[hand] !== to[hand];
  const elbow = p + 'ElbowAngle';
  const da = to[elbow] - from[elbow];
  const shoulder = ease(t, lag, .84 + lag);
  const forearm = ease(t, .046 + lag, .935 + lag * .5);
  const wrist = ease(t, .115 + lag, 1);
  for (const joint of ['ShoulderX', 'ShoulderY', 'UpperAngle', 'UpperDepth',
                       'ElbowAngle', 'ForearmDepth', 'WristAngle', 'Flex']) {
    const k = p + joint;
    const u = /^(Shoulder|Upper)/.test(joint) ? shoulder : /^(Wrist|Flex)/.test(joint) ? wrist : forearm;
    next[k] = from[k] + (to[k] - from[k]) * u;
  }
  next[hand] = t < swap ? from[hand] : to[hand];
  const unlace = right && move.viaPalm && (from[hand] === 0 || to[hand] === 0);
  const plateau = right ? (move.viaEdge ? .142 : unlace ? .108 : move.viaPalm ? .078 : move.release ? .096 : 0) / move.duration : 0;
  if (Math.abs(t - swap) < plateau) {
    // Hide the thumb behind the fingers before revealing the palm.
    const roll = to[hand] === 5 ? t - swap : swap - t;
    next[hand] = move.release ? 7 : move.viaEdge && roll < -.1 * plateau ? 8 : 6;
  }
  const swing = pulse(t, lag, .46 + lag, .91);
  const settle = pulse(t, .65, .82, 1);
  // Softly brake the wrist after the forearm. Both ends have zero velocity.
  next[p + 'WristAngle'] += clamp(-da * .052, -4.3, 4.3) * (swing - .19 * settle);
  const fold = change ? ease(t, .035, swap - plateau) * (1 - ease(t, swap + plateau, .956)) : 0;
  const view = next[hand];
  let peak = (right ? peakRight : peakLeft)[view];
  if (right && change) {
    const other = view === from[hand] ? to[hand] : from[hand];
    // Start opening the fist before meeting a longer finger silhouette.
    if ((view === 0 || view === 2) && (other === 4 || other === 5)) peak = .76;
    if (view === 2 && move.chinRelease) peak = .57;
    if (view === 1 && other === 4) peak = .89;
    if (view === 4 && move.viaEdge) peak = 1;
    if (view === 4 && move.release) peak = .73;
    if (view === 4 && (other === 0 || other === 1)) peak = .81;
    if (view === 5 && move.viaPalm) peak = .78;
  }
  // Hand09 and Hand04 retain almost all their area until Flex = .5.
  // Lead into that key so the narrowing spans the roll in either direction.
  let grip = fold;
  if (right && view === 4 && !move.release) grip = .5 * (ease(fold, 0, .13) + fold);
  if (!right && view === 1) grip = .46 * ease(fold, 0, .24) + .54 * fold;
  next[p + 'Flex'] += (peak - next[p + 'Flex']) * grip;
  // Align the palm axes on either side of a direct change of view.
  // Split the correction across the swing so neither wrist takes it all.
  if (change && !plateau && !(right && move.chinToEar)) {
    const axis = right ? bearingRight : bearingLeft;
    const middle = (axis[from[hand]] + axis[to[hand]]) / 2;
    // At the ear the thumb is behind the cheek. Align the metacarpals
    // of the two views before the forearm finishes its swing.
    const limit = right && [from[hand],to[hand]].includes(1) ? 16 : 10;
    // The dorsal views sit on opposite sides of the thumb axis. Split
    // their residual angle equally across the two sides of the cut.
    const supportTurn = !right && Math.min(from[hand],to[hand]) <= 1 &&
      Math.max(from[hand],to[hand]) >= 3;
    const correction = supportTurn ? (view <= 1 ? 2.45 : -2.45) : 0;
    next[p + 'WristAngle'] += (clamp(axis[view] - middle, -limit, limit) + correction) * fold;
  }
  // Roll through depth on the way to a new palm view. Keep the elbow
  // lifted until the supporting hand has moved underneath it.
  // The wrist can rotate without pulling the whole forearm towards
  // the camera, especially when the other arm is resting on it.
  next[p + 'ForearmDepth'] += (1 - next[p + 'ForearmDepth']) * (right ? .13 : .07) * fold;
  if (right) {
    // Hand03 is registered further out at the carpus than the chin grip.
    // Align the opening palm to the knuckles at the swap in either direction.
    // Keep the bare forearm inside the cuff, including interrupted gestures.
    if (next[hand] === 1 && move.chinToEar) {
      const align = 1 - ease(Math.abs(t - swap), 0, .22);
      const angle = next[p + 'WristAngle'];
      next[p + 'WristAngle'] += Math.max(0, Math.min(8, 6.5 - angle)) * align;
    }
    if (view === 2 && move.chinToEar) next[p + 'WristAngle'] -= 7.4 * fold;
    const index = p + 'IndexCurl';
    next[index] = from[index] + (to[index] - from[index]) * wrist;
    if (from[hand] === 3 || to[hand] === 3) {
      const curl = move.release ? .718 : move.viaPalm ? .80 : .89;
      next[index] += (curl - next[index]) * fold;
    }
    if (plateau) {
      // The same fingertip has a different local bearing in each view.
      // Lead with the wrist before changing view and unwind it afterwards.
      // Keep the correction small enough to stay inside the open cuff.
      const opening = move.release ? to[hand] === 4 : to[hand] === 5;
      const progress = opening ? t-swap : swap-t;
      const phase = ease(progress, -plateau, plateau);
      let offset;
      if (view === 7) {
        // The index leads. Open the remaining fingers towards the chest
        // instead of holding the same silhouette throughout the handoff.
        next[p + 'Flex'] = (move.chinRelease ? .95 : .99) - (move.chinRelease ? .15 : .19)*phase;
      }
      if (view === 8) {
        // Enter and leave the edge on an oblique angle. Only the middle
        // of the roll presents the true edge of the palm to the camera.
        const edge = (progress/plateau + 1) / .9;
        // The thumb vanishes for a short arc. Ease out before the next
        // drawing rather than pinching the whole hand for a full frame.
        next[p + 'Flex'] = .52 + .27*Math.sin(Math.PI*edge)**4;
      }
      if (view === 6) {
        // The three-quarter palm is narrowest at the edge-on contact,
        // and opens before the fingers come into full view.
        const start = move.viaEdge ? 1 : unlace ? .796 : .85;
        const end = .83;
        next[p + 'Flex'] = start + (end - start) * ease(progress, move.viaEdge ? -.1*plateau : -plateau, plateau);
      }
      if (move.chinRelease) {
        offset = view === 2 ? 5 : view === 7 ? -11 + 10*phase : 0;
      } else if (move.release) {
        offset = view === 3 ? 8 : view === 7 ? -7 + 6*phase : 0;
      } else if (move.viaEdge) {
        offset = view === 4 ? -5 : view === 5 ? 21
          : view === 8 ? 3 - 6 * ease(progress, -plateau, -.1 * plateau)
          : 4 - 18 * ease(progress, -.1 * plateau, plateau);
      } else if (unlace) {
        // Complete the wrist roll on the visible half-open hand, without
        // snapping the palm sideways as the thumb emerges.
        offset = view === 5 ? 21 : view === 6 ? -1 - 13*phase : -1;
      } else {
        offset = view === 5 ? 21 : view === 6 ? 1 - 15*phase : -1;
      }
      next[p + 'WristAngle'] += offset * fold;
    }
    const clasp = change && (from[hand] === 0 || to[hand] === 0);
    const support = from.ParamArmLeftHandShape === 3 || to.ParamArmLeftHandShape === 3;
    const clearance = support ? clamp(Math.max(...travel) / 75) : 0;
    const lift = (clasp ? .095 : 0) + .13 * clearance;
    next[p + 'UpperDepth'] += (1 - next[p + 'UpperDepth']) * lift * swing;
    next[p + 'UpperAngle'] += ((clasp ? 3 : 0) + 2.2 * clearance) * swing;
    if (clasp) next[elbow] -= 4 * swing;
  } else if (change) {
    // Keep the off hand below the chin until the right hand has cleared.
    next[p + 'UpperAngle'] -= 3.4 * swing;
  }
  // Core evaluates values within .001 of the depth key as that key.
  // Send the actual projection to avoid subpixel discrepancies at rest.
  for (const joint of ['UpperDepth', 'ForearmDepth']) {
    if (next[p + joint] < .001) next[p + joint] = 0;
    if (next[p + joint] > .999) next[p + joint] = 1;
  }
  drape(next,move,side,t);
}

export function sampleMove(move, seconds) {
  const { from, to, duration } = move;
  const t = clamp(seconds / duration);
  if (t === 0 || t === 1) return { ...(t ? to : from) };
  const next = {};
  for (const k of Object.keys(to)) {
    if (k.startsWith('ParamArm')) continue;
    // Turn under the raised hand after the gaze shifts. Let the hand
    // leave the ear before the rib cage squares up again.
    const u = move.chinRelease && (k.startsWith('ParamEyeBall') || k==='ParamThoughtGaze') ? ease(t,0,.32)
      : move.chinRelease && k.startsWith('ParamBrow') ? ease(t,.015,.55)
      : k === 'ParamTorsoTurn' ? (to[k]>from[k] ? ease(t,.04,.84) : ease(t,.14,.97))
      : (k.startsWith('ParamEyeBall') || k==='ParamThoughtGaze') ? ease(t, 0, .43)
      : k.startsWith('ParamBrow') ? ease(t, .03, .63)
      : k.startsWith('ParamMouth') ? ease(t, .18, .8) : ease(t, .085, .96);
    next[k] = from[k] + (to[k] - from[k]) * u;
  }
  sides.forEach((side, i) => arm(next, move, side, t, i));
  // A small nod connects gaze, gesture and the return to eye contact.
  next.ParamAngleY = clamp(next.ParamAngleY - 1.5 * pulse(t, .06, .42, .92), -4, 4);
  next.ParamHeadTilt += .48 * Math.sign(to.ParamArmRightUpperAngle - from.ParamArmRightUpperAngle)
    * pulse(t, .13, .57, 1);
  if (move.blink) {
    const open = eyelid(seconds - .34 * duration + .066);
    for (const k of ['ParamEyeLOpen', 'ParamEyeROpen']) next[k] = Math.min(next[k], open);
  }
  // Never superimpose a second lip line on the closing smile.
  if (from.ParamMouthThink !== to.ParamMouthThink) {
    next.ParamMouthThink = from.ParamMouthThink + (to.ParamMouthThink - from.ParamMouthThink) * ease(t, .415, .54);
  }
  return next;
}

// Euler circuit through the complete directed graph, including the return.
export function tour(keys, start) {
  const edges = new Map(keys.map(a => [a, keys.filter(b => a !== b).reverse()]));
  const stack = [start], route = [];
  while (stack.length) {
    const remaining = edges.get(stack.at(-1));
    if (remaining.length) stack.push(remaining.pop());
    else route.push(stack.pop());
  }
  return route.reverse();
}
