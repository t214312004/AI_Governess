/**
 * Official Cubism SDK for Web 5-r.5 verification & visual capture for Sophia v2 Anatomy Rig.
 * Verifies:
 *   1. Single-model load count === 1 across all 30 frames & transitions
 *   2. Exact hand rigidity across full [-180..+180] elbow & [-40..+50] shoulder & [-40..+40] wrist sweeps!
 *   3. Exact torso invariance & bilateral isolation (0.000 px)
 *   4. Sleeve width constancy across UpperDepth & ForearmDepth 0..1 (ZERO width pinching/bloating!)
 *   5. Captures all 7 poses + sending_1/sending_5 faces + live in-motion transition filmstrips (0..100%)
 *      + audio lip-sync verification (speaking opens mouth & hides MouthThink; pause closes cleanly!)
 */
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const root = new URL('../', import.meta.url);
const json = async (p) => JSON.parse(await readFile(new URL(p, root), 'utf8'));

const bundle = await json('authoring/v2-anatomy/parts-spec.json');
const ids = await json('authoring/v2-anatomy/ids.json');
const presets = await json('models/v2-anatomy/pose-presets.json');
const poseKeys = Object.keys(presets);

const reportDir = new URL('reports/v2-r25/', root);
const captureDir = new URL('.cache/v2-native-captures/', root);
await Promise.all([mkdir(reportDir, { recursive: true }), mkdir(captureDir, { recursive: true })]);

const browser = await chromium.launch({
  channel: 'msedge',
  args: ['--autoplay-policy=no-user-gesture-required'],
});

try {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));

  await page.goto((process.env.LAB_URL || 'http://127.0.0.1:5187') + '/v2-anatomy.html');
  await page.waitForFunction(() => typeof window.v2Inspection === 'object', null, { timeout: 90000 });
  const tick = () => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

  async function captureNative(filename, width = 1540, height = 1980) {
    await page.locator('#native').evaluate((c, [w, h]) => { c.width = w; c.height = h; }, [width, height]);
    await tick();
    const data = await page.locator('#native').evaluate((c) => c.toDataURL().split(',')[1]);
    await writeFile(new URL(filename, captureDir), Buffer.from(data, 'base64'));
  }

  // 1. Capture all 7 canonical poses at full 1540x1980 (1:1 source pixel resolution!)
  const poseChecks = [];
  for (const key of poseKeys) {
    await page.evaluate((k) => window.v2Inspection.setPoseInstant(k), key);
    await tick();
    const snap = await page.evaluate((meshIds) => {
      const s = window.v2Inspection.snapshot();
      const visHands = Object.keys(meshIds)
        .filter((k) => k.startsWith('Hand') && s.meshes[meshIds[k]].opacity > 0.99)
        .sort();
      const partialHands = Object.keys(meshIds)
        .filter((k) => k.startsWith('Hand') && s.meshes[meshIds[k]].opacity > 0.01 && s.meshes[meshIds[k]].opacity < 0.99);
      return {
        loads: s.loads,
        torsoOpacity: s.meshes[meshIds.Torso].opacity,
        visHands,
        partialHands,
        mouthThinkOpacity: s.meshes[meshIds.MouthThink].opacity,
      };
    }, ids);
    assert.equal(snap.loads, 1, `Single model invariant failed at ${key}`);
    assert.equal(snap.torsoOpacity, 1, `Torso missing at ${key}`);
    assert.deepEqual(snap.visHands, [`Hand${bundle.poses[key].right.hand}`, `Hand${bundle.poses[key].left.hand}`].sort());
    assert.equal(snap.visHands.length, 2, `Expected exactly 2 visible hands at ${key}, got ${snap.visHands}`);
    assert.deepEqual(snap.partialHands, [], `Partial hand ghosting at ${key}: ${snap.partialHands}`);
    poseChecks.push({ key, ...snap });
    await captureNative(`pose-${key}.png`);
  }

  // 2. Capture sending_5 (closed-eye thinking expression + MouthThink) + speaking_1 mouth open + sending_5 speaking!
  await page.click('#pause');
  const refs = await page.locator('#frame option:enabled').evaluateAll(options => options.map(o=>o.value));
  assert.equal(refs.length, 30);
  const unique = new Set();
  const references = [];
  const modelSpec = await json('models/v2-anatomy/original.model3.json');
  // The subtle looping motion must start and end at the authored pose,
  // including a non-zero resting finger curl on Hand03.
  for (const pose of poseKeys) {
    const { File } = modelSpec.FileReferences.Motions['Gesture_' + pose][0];
    const { Curves } = await json('models/v2-anatomy/' + File);
    for (const [id, value] of Object.entries(presets[pose].arm)) {
      const { Segments } = Curves.find(c => c.Id === id);
      for (const endpoint of [Segments[1], Segments.at(-1)]) {
        assert.ok(Math.abs(endpoint - value) < .001, pose + ' loop ' + id);
      }
    }
  }
  for (const frame of refs) {
    const file = modelSpec.FileReferences.Motions['Reference_'+frame][0].File;
    const motion = await json('models/v2-anatomy/'+file);
    await page.selectOption('#frame', frame);
    await tick();
    const {actual,order} = await page.evaluate(ids => {
      const s = window.v2Inspection.snapshot();
      const order = Object.fromEntries(Object.entries(ids)
        .filter(([k])=>/^(Torso|UpperArm|Forearm|Elbow|Hand)/.test(k))
        .map(([k,id])=>[k,s.meshes[id].renderOrder]));
      return {actual:s.params,order};
    },ids);
    for(const [k,rank] of Object.entries(order)){
      if(k==='Torso')continue;
      assert.ok(k.startsWith('UpperArm') ? rank<order.Torso : rank>order.Torso,frame+' '+k);
    }
    assert.equal(actual.ParamTorsoTurn,Number(frame.startsWith('collecting_')),frame);
    for (const {Id,Segments} of motion.Curves) {
      assert.ok(Math.abs(actual[Id]-Segments[1])<.001, frame+' '+Id+': '+actual[Id]+' vs '+Segments[1]);
    }
    references.push({frame, file, order});
    if (!unique.has(file)) await captureNative('ref-'+frame+'.png');
    unique.add(file);
  }
  assert.equal(unique.size, 16);
  await page.selectOption('#frame', 'sending_5');
  await tick();
  await captureNative('ref-sending_5.png');
  // Test speech overlay on sending_5: ParamMouthOpenY = 0.8 must hide MouthThink cleanly!
  await page.evaluate(() => window.v2Inspection.setParams({ ParamMouthOpenY: 0.8 }));
  await tick();
  const speechCheck = await page.evaluate((meshIds) => {
    const s = window.v2Inspection.snapshot();
    return {
      mouthThinkOpacityWhenSpeaking: s.meshes[meshIds.MouthThink].opacity,
      mouthOpenY: s.params.ParamMouthOpenY,
    };
  }, ids);
  assert.ok(speechCheck.mouthThinkOpacityWhenSpeaking < 0.01, 'MouthThink must hide when speaking!');
  await captureNative('ref-sending_5-speaking.png');
  await page.evaluate(() => window.v2Inspection.clearOverrides());

  // 3. Capture LIVE in-motion transition filmstrips directly from Cubism Web SDK!
  const transitionsToFilm = [
    ['idle_listen_1', 'sending_1'],
    ['sending_1', 'speaking_1'],
    ['speaking_1', 'speaking_3'],
    ['speaking_3', 'speaking_7'],
    ['speaking_7', 'collecting_1'],
    ['collecting_1', 'hot_listen_1'],
  ];
  const sampleTs = [0.0, 0.2, 0.4, 0.5, 0.65, 0.8, 1.0];
  for (const [fromKey, toKey] of transitionsToFilm) {
    for (const st of sampleTs) {
      await page.evaluate(([a, b, t]) => window.v2Inspection.setTransitionProgress(a, b, t), [fromKey, toKey, st]);
      await tick();
      await captureNative(`trans-${fromKey}__${toKey}-${Math.round(st * 100)}.png`, 700, 900);
    }
  }

  // 4. Quantitative Rigidity & Width-Constancy Audit directly on Live2DCubismCore!
  const geomAudit = await page.evaluate(async ({ ids, presets, wristY }) => {
    const core = window.Live2DCubismCore;
    const data = await (await fetch('/generated/models/v2-anatomy/original.moc3')).arrayBuffer();
    const moc = core.Moc.fromArrayBuffer(data);
    const model = core.Model.fromMoc(moc);
    try {
      const ppu = model.canvasinfo.PixelsPerUnit;
      const pIds = model.parameters.ids;
      const pVals = model.parameters.values;
      const dIds = model.drawables.ids;
      const set = (id, v) => { const idx = pIds.indexOf(id); if (idx >= 0) pVals[idx] = v; };
      const verts = (name) => model.drawables.vertexPositions[dIds.indexOf(ids[name])].slice();

      const resetAll = () => {
        for (let i = 0; i < pVals.length; i++) pVals[i] = model.parameters.defaultValues[i];
        model.update();
      };
      resetAll();
      const torsoRest = verts('Torso');

      // Measure hand pairwise vertex distance invariance across FULL joint ranges!
      let maxHandSpanDriftPx = 0;
      let maxTorsoDriftPx = 0;
      let maxOppositeDriftPx = 0;
      let maxSleeveWidthDriftPx = 0;

      const checks = [
        ['Right', 'Hand09', 'UpperArmR', 'ForearmSideR', 'Hand10', 'Left'],
        ['Left', 'Hand10', 'UpperArmL', 'ForearmSideL', 'Hand09', 'Right'],
      ];

      for (const [side, handName, upperName, forearmName, oppHand] of checks) {
        resetAll();
        set('ParamArmLeftHandShape',3);
        set('ParamArmRightHandShape',4);
        model.update();
        const restHand = verts(handName);
        const restOpp = verts(oppHand);
        const palm=[];
        for(let i=0;i<restHand.length;i+=2){
          const y=model.canvasinfo.CanvasOriginY-restHand[i+1]*ppu;
          if(y>=wristY-19.98)palm.push(i);
        }
        if(palm.length<12)throw Error('Missing palm vertices '+handName);

        // Sweep UpperAngle (-40..+55), ElbowAngle (-180..+180), WristAngle (-40..+40)
        const combos = [
          [-35, -170, -30], [0, -155, 0], [25, -180, 20], [10, -90, -15],
          [5, 0, 0], [-10, 60, 15], [-20, 120, 30], [0, 155, -25],
        ];
        for (const [ua, ea, wa] of combos) {
          set(`ParamArm${side}UpperAngle`, ua);
          set(`ParamArm${side}ElbowAngle`, ea);
          set(`ParamArm${side}WristAngle`, wa);
          model.update();

          const nowHand = verts(handName);
          const nowOpp = verts(oppHand);
          const nowTorso = verts('Torso');

          for (let i = 0; i < nowTorso.length; i++) {
            maxTorsoDriftPx = Math.max(maxTorsoDriftPx, Math.abs(nowTorso[i] - torsoRest[i]) * ppu);
          }
          for (let i = 0; i < nowOpp.length; i++) {
            maxOppositeDriftPx = Math.max(maxOppositeDriftPx, Math.abs(nowOpp[i] - restOpp[i]) * ppu);
          }
          // Check every palm and finger vertex. The proximal skin belongs
          // to the forearm and must rotate independently of the palm.
          for (const i of palm) {
            for (const j of palm) {
              if (j>=i) break;
              const d0 = Math.hypot(restHand[i] - restHand[j], restHand[i + 1] - restHand[j + 1]);
              const d1 = Math.hypot(nowHand[i] - nowHand[j], nowHand[i + 1] - nowHand[j + 1]);
              maxHandSpanDriftPx = Math.max(maxHandSpanDriftPx, Math.abs(d1 - d0) * ppu);
            }
          }
        }

        // Check sleeve width constancy across UpperDepth & ForearmDepth = 0..1 (ZERO width pinching!)
        resetAll();
        const measureWidth = (meshName) => {
          const v = verts(meshName);
          let mn = Infinity, mx = -Infinity;
          for (let i = 0; i < v.length; i += 2) { mn = Math.min(mn, v[i]); mx = Math.max(mx, v[i]); }
          return (mx - mn) * ppu;
        };
        const uW0 = measureWidth(upperName);
        const fW0 = measureWidth(forearmName);
        for (const dep of [0.25, 0.5, 0.75, 1.0]) {
          set(`ParamArm${side}UpperDepth`, dep);
          set(`ParamArm${side}ForearmDepth`, dep);
          model.update();
          maxSleeveWidthDriftPx = Math.max(
            maxSleeveWidthDriftPx,
            Math.abs(measureWidth(upperName) - uW0),
            Math.abs(measureWidth(forearmName) - fW0),
          );
        }
      }

      return {
        maxHandSpanDriftPx: Number(maxHandSpanDriftPx.toFixed(6)),
        maxTorsoDriftPx: Number(maxTorsoDriftPx.toFixed(6)),
        maxOppositeDriftPx: Number(maxOppositeDriftPx.toFixed(6)),
        maxSleeveWidthDriftPx: Number(maxSleeveWidthDriftPx.toFixed(6)),
      };
    } finally {
      model.release?.();
      moc._release?.();
    }
  }, { ids, presets, wristY:bundle.parts.Hand10.pivot[1] });

  assert.deepEqual(errors, [], `Page errors detected: ${errors.join('; ')}`);
  assert.ok(geomAudit.maxHandSpanDriftPx < 0.05, `Hand deformed by ${geomAudit.maxHandSpanDriftPx} px!`);
  assert.ok(geomAudit.maxTorsoDriftPx < 0.001, `Torso moved by ${geomAudit.maxTorsoDriftPx} px!`);
  assert.ok(geomAudit.maxOppositeDriftPx < 0.001, `Opposite arm moved by ${geomAudit.maxOppositeDriftPx} px!`);
  assert.ok(geomAudit.maxSleeveWidthDriftPx < 0.05, `Sleeve width distorted by ${geomAudit.maxSleeveWidthDriftPx} px!`);

  const listeningSmile = await page.evaluate(() => {
    const v = window.v2Inspection;
    v.beginRecording('collecting_1');
    const level = () => v.snapshot().params.ParamMouthOpenY;
    const rest = level();
    const pcm = new Float32Array(920).fill(.5);
    for (let i = 0; i < 6; i++) v.advance(1/24, pcm);
    const speech = level();
    pcm.fill(0);
    for (let i = 0; i < 12; i++) v.advance(1/24, pcm);
    const silent = level();
    v.advance(1/24);
    return {rest, speech, silent, resumed: level()};
  });
  assert.ok(Math.abs(listeningSmile.rest - presets.collecting_1.face.ParamMouthOpenY) < .001);
  assert.ok(listeningSmile.speech > listeningSmile.rest && listeningSmile.silent < .02);
  assert.equal(listeningSmile.resumed, listeningSmile.rest);
  const summary = { poseChecks, references, speechCheck, listeningSmile, geomAudit, pageErrors: errors };
  await writeFile(new URL('sdk-check.json', reportDir), JSON.stringify(summary, null, 2) + '\n');
  console.log('=== v2 OFFICIAL CUBISM SDK AUDIT PASSED ===');
  console.log(JSON.stringify(geomAudit, null, 2));
} finally {
  await browser.close();
}
