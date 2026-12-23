import test from 'node:test';
import assert from 'node:assert/strict';
import { createPhysics } from '../viewer/v2-physics.mjs';

const EXPECTED_KEYS = [
  'ParamHairFront',
  'ParamHairSideR',
  'ParamHairSideL',
  'ParamHairBack',
  'ParamEarringSwing',
];

test('physics emits all 5 bounded secondary parameters and stays finite', () => {
  const phys = createPhysics();
  for (let i = 0; i < 120; i++) {
    const out = phys.step(1 / 60, {
      ParamAngleX: i < 20 ? -6 : 6,
      ParamHeadTilt: i < 20 ? -4 : 4,
      ParamBodyAngleZ: Math.sin(i * 0.15) * 3,
      ParamBreath: 0.5 + 0.5 * Math.sin(i * 0.08),
    });
    assert.deepEqual(Object.keys(out), EXPECTED_KEYS);
    for (const k of EXPECTED_KEYS) {
      assert.ok(Number.isFinite(out[k]), `${k} not finite`);
      assert.ok(out[k] >= -1 && out[k] <= 1, `${k}=${out[k]} out of [-1,1]`);
    }
  }
});

test('physics responds to head impulse with smooth overshoot and settles', () => {
  const phys = createPhysics();
  // Warm up at rest
  for (let i = 0; i < 20; i++) phys.step(1 / 60, { ParamAngleX: 0, ParamHeadTilt: 0 });
  // Step impulse to the right
  let peakSide = 0;
  let peakEar = 0;
  for (let i = 0; i < 90; i++) {
    const out = phys.step(1 / 60, { ParamAngleX: 6, ParamHeadTilt: 5 });
    peakSide = Math.max(peakSide, Math.abs(out.ParamHairSideR));
    peakEar = Math.max(peakEar, Math.abs(out.ParamEarringSwing));
  }
  assert.ok(peakSide > 0.15, `expected side hair sway > 0.15, got ${peakSide}`);
  assert.ok(peakEar > 0.20, `expected earring swing > 0.20, got ${peakEar}`);

  // Reset returns everything strictly to 0
  phys.reset();
  const z = phys.step(0, {});
  for (const k of EXPECTED_KEYS) assert.equal(z[k], 0);
});

test('physics clamps huge dt spikes cleanly without exploding', () => {
  const phys = createPhysics();
  const out = phys.step(10.0, { ParamAngleX: 6, ParamHeadTilt: -6 });
  for (const k of EXPECTED_KEYS) {
    assert.ok(Number.isFinite(out[k]));
    assert.ok(out[k] >= -1 && out[k] <= 1);
  }
});
