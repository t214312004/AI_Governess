import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { planMove, sampleMove } from '../viewer/v2-session-hands.mjs';

const data = JSON.parse(readFileSync(new URL('../models/v2-anatomy/pose-presets.json', import.meta.url)));
const pose = (k) => ({ ...data[k].arm, ...data[k].face, ParamBreath: 0 });
const samples = (m) => Array.from({ length: 101 }, (_, i) => sampleMove(m, i * m.duration / 100));
const sequence = (m) => [...new Set(samples(m).map((p) => p.ParamArmRightHandShape))];

test('v3-r1 session retains exactly 7 canonical pose keys plus altFace/thinkFace extras', () => {
  assert.equal(Object.keys(data).length, 7);
  assert.ok(data.idle_listen_1.altFace, 'missing idle_listen_1.altFace');
  assert.ok(data.sending_1.thinkFace, 'missing sending_1.thinkFace');
  assert.equal(data.sending_1.thinkFace.ParamEyeLOpen, 0);
  assert.equal(data.sending_1.thinkFace.ParamEyeROpen, 0);
});

test('v3-r1 session keeps exact endpoints and never injects legacy fingerBend claw warp', () => {
  for (const a of Object.keys(data)) {
    for (const b of Object.keys(data)) {
      const from = pose(a), to = pose(b);
      const move = planMove(from, to);
      assert.deepEqual(sampleMove(move, 0), from);
      assert.deepEqual(sampleMove(move, move.duration), to);
      for (const s of samples(move)) {
        assert.equal(s.fingerBend, undefined);
        assert.ok(s.ParamArmRightFlex <= 0.45 + 1e-9);
        assert.ok(s.ParamArmLeftFlex <= 0.45 + 1e-9);
      }
    }
  }
});

test('speaking_3 -> speaking_7 rolls monotonically through Hand14(7) and Hand13(6)', () => {
  const move = planMove(pose('speaking_3'), pose('speaking_7'));
  assert.deepEqual(sequence(move), [4, 7, 6, 5]);
});

test('speaking_7 -> hot_listen_1 transitions smoothly through Hand13(6), Hand15(8), Hand16(9)', () => {
  const move = planMove(pose('speaking_7'), pose('hot_listen_1'));
  assert.deepEqual(sequence(move), [5, 6, 8, 9, 2]);
});
