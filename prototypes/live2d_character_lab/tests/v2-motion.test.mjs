import test from 'node:test';
import assert from 'node:assert/strict';
import {
  contemplateBlend, ease, eyelid, planMove, sampleMove, tour, listeningArm, listenPeriod, sleeveReach,
  rightHandChain, leftHandChain,
} from '../viewer/v2-motion.mjs';

test('listening relaxes elbow before fingers, stays bounded and returns to rest', () => {
  const a = { ParamArmRightUpperAngle: 25, ParamArmRightFlex: 0 };
  const b = { ParamArmRightUpperAngle: 20, ParamArmRightFlex: .2 };
  const at = (t) => listeningArm(a, b, t);
  assert.deepEqual(at(0), a);
  assert.ok(at(.5).ParamArmRightUpperAngle < 25);
  assert.equal(at(.5).ParamArmRightFlex, 0);
  assert.deepEqual(at(1.8), b);
  for (let i = 0; i <= 144; i++) {
    const s = at(i / 30);
    assert.ok(s.ParamArmRightUpperAngle >= 20 && s.ParamArmRightUpperAngle <= 25);
    assert.ok(s.ParamArmRightFlex >= 0 && s.ParamArmRightFlex <= .2);
  }
  assert.deepEqual(at(listenPeriod - .01), a);
  assert.deepEqual(at(listenPeriod), a);
});

function pose(hand, elbow, support) {
  const values = {
    ParamMouthThink: 0, ParamEyeLOpen: 1, ParamEyeROpen: 1,
    ParamAngleY: 0, ParamHeadTilt: 0, ParamArmRightIndexCurl: 0, ParamArmRightOpenCuff: +(hand !== 0),
  };
  for (const side of ['Right', 'Left']) {
    for (const joint of ['ShoulderX', 'ShoulderY', 'UpperAngle', 'UpperDepth', 'ElbowAngle',
      'ForearmDepth', 'CuffSlide', 'WristAngle', 'Flex', 'HandShape']) values['ParamArm' + side + joint] = 0;
  }
  values.ParamArmRightHandShape = hand;
  values.ParamArmRightElbowAngle = elbow;
  values.ParamArmLeftHandShape = support;
  values.ParamArmLeftElbowAngle = support === 1 ? 0 : 80;
  return values;
}

test('listening turns continuously and returns to neutral when interrupted', () => {
  const front = { ...pose(0, -60, 0), ParamTorsoTurn: 0 };
  const listen = { ...pose(1, -180, 1), ParamTorsoTurn: 1 };
  const move = planMove(front, listen);
  const mid = sampleMove(move, move.duration * .5);
  assert.ok(mid.ParamTorsoTurn > .5 && mid.ParamTorsoTurn < 1);
  for (const [a, b] of [[front, listen], [listen, front], [mid, front]]) {
    const path = planMove(a, b);
    let last = a.ParamTorsoTurn;
    for (let i = 0; i <= 60; i++) {
      const turn = sampleMove(path, path.duration * (i / 60)).ParamTorsoTurn;
      assert.ok((turn - last) * (b.ParamTorsoTurn - a.ParamTorsoTurn) >= 0);
      assert.ok(Math.abs(turn - last) < .05);
      last = turn;
    }
    assert.equal(last, b.ParamTorsoTurn);
  }
});

test('v3-r2 right and left hand bridge chains match approved choreography', () => {
  assert.deepEqual(rightHandChain(4, 5), [4, 7, 6, 5]);
  assert.deepEqual(rightHandChain(5, 4), [5, 6, 7, 4]);
  assert.deepEqual(rightHandChain(5, 2), [5, 6, 8, 9, 2]);
  assert.deepEqual(rightHandChain(2, 5), [2, 9, 8, 6, 5]);
  assert.deepEqual(rightHandChain(1, 2), [1, 6, 8, 9, 2]);
  assert.deepEqual(rightHandChain(2, 1), [2, 9, 8, 6, 1]);
  assert.deepEqual(rightHandChain(3, 4), [3, 8, 4]);
  assert.deepEqual(rightHandChain(4, 3), [4, 8, 3]);
  assert.deepEqual(rightHandChain(3, 2), [3, 8, 9, 2]);
  assert.deepEqual(rightHandChain(2, 3), [2, 9, 8, 3]);
  assert.deepEqual(rightHandChain(0, 4), [0, 7, 4]);
  assert.deepEqual(rightHandChain(4, 0), [4, 7, 0]);
  assert.deepEqual(rightHandChain(0, 1), [0, 7, 6, 1]);
  assert.deepEqual(rightHandChain(1, 0), [1, 6, 7, 0]);
  assert.deepEqual(rightHandChain(0, 3), [0, 7, 8, 3]);
  assert.deepEqual(rightHandChain(3, 0), [3, 8, 7, 0]);
  assert.deepEqual(rightHandChain(0, 2), [0, 9, 2]);
  assert.deepEqual(leftHandChain(1, 0), [1, 5, 0]);
  assert.deepEqual(leftHandChain(1, 2), [1, 5, 2]);
  assert.deepEqual(leftHandChain(3, 1), [3, 5, 1]);
  assert.deepEqual(leftHandChain(4, 1), [4, 5, 1]);
  assert.deepEqual(leftHandChain(0, 2), [0, 2]);
  // Exhaustively verify all 10x10 right and 6x6 left pairs (including mid-transition interrupts!)
  // never emit duplicate consecutive hand shapes and always start/end at exact endpoints.
  for (let a = 0; a <= 9; a++) {
    for (let b = 0; b <= 9; b++) {
      const c = rightHandChain(a, b);
      assert.equal(c[0], a);
      assert.equal(c.at(-1), b);
      for (let i = 1; i < c.length; i++) assert.notEqual(c[i], c[i - 1], `dup right chain ${a}->${b}: ${c}`);
    }
  }
  for (let a = 0; a <= 5; a++) {
    for (let b = 0; b <= 5; b++) {
      const c = leftHandChain(a, b);
      assert.equal(c[0], a);
      assert.equal(c.at(-1), b);
      for (let i = 1; i < c.length; i++) assert.notEqual(c[i], c[i - 1], `dup left chain ${a}->${b}: ${c}`);
    }
  }
});

test('v3-r2 hand transitions cap Flex <= 0.45, hit all bridge drawings, and support clean interrupts', () => {
  const cases = [
    [pose(4, -154, 3), pose(5, -184, 4), [4, 7, 6, 5]],
    [pose(5, -184, 4), pose(2, -151, 2), [5, 6, 8, 9, 2]],
    [pose(1, -178, 1), pose(2, -151, 2), [1, 6, 8, 9, 2]],
    [pose(3, -175, 3), pose(4, -154, 3), [3, 8, 4]],
    [pose(3, -175, 3), pose(2, -151, 2), [3, 8, 9, 2]],
    [pose(0, -60, 0), pose(4, -154, 3), [0, 7, 4]],
    [pose(0, -68, 0), pose(1, -178, 1), [0, 7, 6, 1]],
    [pose(0, -68, 0), pose(3, -177, 3), [0, 7, 8, 3]],
  ];
  const ear = pose(1, -178, 1);
  for (const [a, b, expected] of cases) {
    const move = planMove(a, b);
    assert.deepEqual(sampleMove(move, 0), a);
    assert.deepEqual(sampleMove(move, move.duration), b);
    const seenR = [];
    for (let i = 0; i <= 120; i++) {
      const s = sampleMove(move, i * move.duration / 120);
      if (seenR.at(-1) !== s.ParamArmRightHandShape) seenR.push(s.ParamArmRightHandShape);
      assert.ok(Object.values(s).every(Number.isFinite));
      assert.ok(s.ParamArmRightFlex >= 0 && s.ParamArmRightFlex <= 0.45 + 1e-9, `RightFlex=${s.ParamArmRightFlex}`);
      assert.ok(s.ParamArmLeftFlex >= 0 && s.ParamArmLeftFlex <= 0.45 + 1e-9, `LeftFlex=${s.ParamArmLeftFlex}`);
      assert.ok(s.ParamArmRightIndexCurl >= 0 && s.ParamArmRightIndexCurl <= 0.45 + 1e-9);
      assert.deepEqual(sampleMove(planMove(s, ear), 0), s);
    }
    assert.deepEqual(seenR, expected);
  }
  // Verify idle_listen_1 -> collecting_1 / speaking_1 keeps back-of-hand Hand01(0) past chest height (t <= 0.50)!
  for (const target of [pose(1, -178, 1), pose(3, -177, 3)]) {
    const move = planMove(pose(0, -68, 0), target);
    assert.equal(sampleMove(move, move.duration * 0.44).ParamArmRightHandShape, 0, 'Must not flip 180 deg at lower chest (44%)');
    assert.equal(sampleMove(move, move.duration * 0.50).ParamArmRightHandShape, 0, 'Must still stay back-of-hand at mid chest (50%)');
    assert.notEqual(sampleMove(move, move.duration * 0.62).ParamArmRightHandShape, 0, 'Turns outward smoothly once above chest (62%)');
  }
});

test('SENDING contemplateBlend lowers gaze first and closes/reopens eyelids at natural human speed', () => {
  const pre = contemplateBlend(1.78);
  assert.ok(pre.gaze > 0.5 && pre.eyeOpen === 1, 'gaze lowers before eyelids start closing');
  const startClose = contemplateBlend(1.82).eyeOpen;
  const midClose = contemplateBlend(1.91).eyeOpen;
  const doneClose = contemplateBlend(1.97).eyeOpen;
  assert.equal(startClose, 1);
  assert.ok(midClose > 0.35 && midClose < 0.78, `expected smooth start, got ${midClose}`);
  assert.equal(doneClose, 0);
  // Spends < 50ms in the 0.30..0.00 lash handoff zone!
  let uncannyMs = 0;
  for (let t = 1.80; t <= 2.00; t += 0.005) {
    const e = contemplateBlend(t).eyeOpen;
    if (e > 0.001 && e < 0.30) uncannyMs += 5;
  }
  assert.ok(uncannyMs <= 45, `lingered ${uncannyMs}ms in 0.00..0.30`);
  assert.equal(contemplateBlend(4.42).eyeOpen, 0);
  assert.equal(contemplateBlend(4.60).eyeOpen, 1);
});

test('closed eyes open crisply when waking from SENDING into SPEAKING', () => {
  const asleep = { ...pose(2, -151, 2), ParamEyeLOpen: 0, ParamEyeROpen: 0, ParamMouthThink: 1 };
  const awake = { ...pose(3, -175, 3), ParamEyeLOpen: 1, ParamEyeROpen: 1, ParamMouthThink: 0 };
  const move = planMove(asleep, awake);
  const early = sampleMove(move, move.duration * 0.22);
  assert.ok(early.ParamEyeLOpen > 0.95 && early.ParamEyeROpen > 0.95);
});

test('left hanging Hand04 bridges through Hand17L in both directions', () => {
  const ear = pose(1, -180, 1);
  const chest = pose(4, -153, 3);
  for (const [a, b, expected] of [[ear, chest, [1, 5, 3]], [chest, ear, [3, 5, 1]]]) {
    const move = planMove(a, b);
    const seq = [];
    for (let i = 0; i <= 60; i++) {
      const s = sampleMove(move, move.duration * i / 60);
      if (seq.at(-1) !== s.ParamArmLeftHandShape) seq.push(s.ParamArmLeftHandShape);
    }
    assert.deepEqual(seq, expected);
  }
});

test('tour traverses every directed edge once, starting at the current gesture', () => {
  const keys = ['a', 'b', 'c', 'd', 'e', 'f', 'g'];
  for (const key of keys) {
    const route = tour(keys, key);
    assert.equal(route.length, 43);
    assert.equal(route[0], key);
    assert.equal(route.at(-1), key);
    const edges = route.slice(1).map((k, i) => route[i] + k);
    assert.equal(new Set(edges).size, 42);
    assert.ok(edges.every((e) => e[0] !== e[1]));
  }
});

test('side and open sleeves meet on the same forearm when a lift reverses', () => {
  const side = { ...pose(2, -151, 2), ParamArmRightOpenCuff: 0, ParamArmRightCuffSlide: -39 };
  const open = { ...pose(2, -155, 3), ParamArmRightOpenCuff: 1, ParamArmRightCuffSlide: 5 };
  for (const [a, b] of [[side, open], [open, side]]) {
    const move = planMove(a, b);
    let old = a, partial = 0;
    for (let i = 1; i <= 240; i++) {
      const current = sampleMove(move, move.duration * i / 240);
      const roll = current.ParamArmRightOpenCuff;
      if (roll > 0 && roll < 1) partial++;
      const delta = roll - old.ParamArmRightOpenCuff;
      assert.ok(Math.abs(delta) < .01 && delta * (b.ParamArmRightOpenCuff - a.ParamArmRightOpenCuff) >= -1e-10);
      assert.ok(Math.abs(sleeveReach(current, 'Right') - sleeveReach(old, 'Right')) < 1);
      assert.ok(current.ParamArmRightCuffSlide >= -45 && current.ParamArmRightCuffSlide <= 70);
      assert.deepEqual(sampleMove(planMove(current, a), 0), current);
      old = current;
    }
    assert.ok(partial > 200);
    assert.deepEqual(old, b);
  }
});

test('eyelids dwell closed and motion is clamped at both endpoints', () => {
  assert.deepEqual([-.1, 0, .07, .08, .21, .6].map(eyelid), [1, 1, 0, 0, 1, 1]);
  assert.deepEqual([-1, .5, 2].map((x) => ease(x)), [0, .5, 1]);
});

test('clasp cuff clears its lip before sliding in either direction at 24 fps', () => {
  const clasp = {
    ...pose(0, -60.23, 0), ParamArmRightUpperAngle: 5.55,
    ParamArmRightForearmDepth: .90, ParamArmRightCuffSlide: -6, ParamArmRightWristAngle: -7.5,
  };
  const raised = { ...pose(4, -153.6, 2), ParamArmRightCuffSlide: -3 };
  for (const [a, b] of [[clasp, raised], [raised, clasp]]) {
    const move = planMove(a, b);
    const reach = (p) => sleeveReach(p, 'Right') / 3.76;
    let last = a, rolls = 0;
    for (let i = 1; i <= Math.ceil(move.duration * 24); i++) {
      const now = sampleMove(move, i / 24);
      const delta = reach(now) - reach(last);
      assert.ok(delta * (reach(b) - reach(a)) >= -1e-6);
      assert.ok(Math.abs(delta) < 3);
      if ((now.ParamArmRightOpenCuff >= .5) !== (last.ParamArmRightOpenCuff >= .5)) {
        assert.ok(Math.abs(delta) < 1);
        rolls++;
      }
      last = now;
    }
    assert.equal(rolls, 1);
    assert.deepEqual(last, b);
  }
});
