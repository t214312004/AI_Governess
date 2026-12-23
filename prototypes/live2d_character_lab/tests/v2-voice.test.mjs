import {test} from 'node:test';
import assert from 'node:assert/strict';
import {approachMouth, rmsToMouth, dialogueLevel} from '../viewer/v2-voice.mjs';

test('dialogue never anticipates the first syllable or a restart after silence', () => {
  for (const rate of [22050, 44100, 48000]) {
    const samples = new Float32Array(rate * 2).fill(.15, rate);
    for (const t of [-.02, 0, .97, .999, 1]) assert.equal(dialogueLevel(samples, rate, t), 0);
    assert.ok(dialogueLevel(samples, rate, 1.02) > .5);
    samples.fill(0, Math.floor(1.5 * rate));
    assert.equal(dialogueLevel(samples, rate, 1.55), 0);
  }
});

test('soft speech stays visible without opening on room noise or mute', () => {
  const level = x => rmsToMouth([x,-x]);
  assert.equal(level(.005), 0);
  assert.equal(rmsToMouth([1], 0), 0);
  assert.equal(rmsToMouth([]), 0);
  assert.equal(level(.15), 1);
  for (let i=1;i<=200;i++) assert.ok(level(i/1000) >= level((i-1)/1000));
  let mouth = 0;
  // events.mp4 frames 81–85, in dBFS RMS.
  for (const db of [-19.1,-28.4,-32.3,-30.8,-32.6]) {
    mouth = approachMouth(mouth, level(10**(db/20)), 1/24);
  }
  assert.ok(mouth > .35 && mouth < .50);
  assert.ok(approachMouth(mouth,0,.25) < .01);
});

test('voice filter is stable across frame rates', () => {
  const release = fps => {
    let y = 1;
    for(let i=0;i<fps/4;i++) y = approachMouth(y,.33,1/fps);
    return y;
  };
  assert.ok(Math.abs(release(24)-release(60)) < 1e-6);
});
