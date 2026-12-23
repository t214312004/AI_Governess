/**
 * Package standard Cubism motions (.motion3.json) and update original.model3.json
 * for the Sophia v2 Anatomy Hierarchical Rig (models/v2-anatomy/).
 */
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { ease, planMove, sampleMove, listenPeriod, listeningArm } from '../viewer/v2-motion.mjs';

const root = new URL('../', import.meta.url);
const folder = new URL('models/v2-anatomy/', root);
const read = async (file) => JSON.parse(await readFile(file, 'utf8'));
const save = (file, data) => writeFile(file, JSON.stringify(data, null, 2) + '\n');

const bundle = await read(new URL('authoring/v2-anatomy/parts-spec.json', root));
const poses = bundle.poses;
const hands = await read(new URL('authoring/standard-hands/frame-hands.json', root));
const faces = (await read(new URL('design/expression-reference-poses.json', root))).frames;
const calibrated = await read(new URL('design/seven-pose-face-fit.json', root));
const inventory = (await read(new URL('references/inventory.json', root))).states;

const modelFile = new URL('original.model3.json', folder);
const model = await read(modelFile);
const motionDir = new URL('motions/', folder);
await mkdir(motionDir, { recursive: true });

const RIGHT_HAND_INDEX = { '01': 0, '03': 1, '05': 2, '08': 3, '09': 4, '11': 5, '13': 6, '14': 7, '15': 8, '16': 9 };
const LEFT_HAND_INDEX = { '02': 0, '04': 1, '07': 2, '10': 3, '12': 4, '17L': 5 };
const keys = Object.keys(poses);
const duration = 2.4;
const relaxedArm = {
  // Shift the elbow 10 px inward and 3 px up in collecting_4. Solve
  // both projected lengths and counter-rotate the wrist so the palm
  // still rests at its original point and angle beside the ear.
  ParamArmRightUpperDepth: .80494,
  ParamArmRightUpperAngle: 17.52166,
  ParamArmRightElbowAngle: -171.54131,
  ParamArmRightForearmDepth: .05438,
  ParamArmRightWristAngle: 1.81966,
  ParamArmRightCuffSlide: -3,
  ParamArmRightFlex: .13,
};

const parameters = (overrides) =>
  Object.fromEntries(Object.entries(overrides).map(([id, value]) => ['Param' + id, value]));

function armParamsForPose(poseKey) {
  const p = poses[poseKey];
  const r = p.right;
  const l = p.left;
  return {
    ParamTorsoTurn: p.torso_turn ?? 0,
    ParamArmRightShoulderX: r.sx ?? 0,
    ParamArmRightShoulderY: r.sy ?? 0,
    ParamArmRightUpperAngle: r.upper_deg,
    ParamArmRightUpperDepth: r.upper_depth ?? 0,
    ParamArmRightElbowAngle: r.elbow_deg,
    ParamArmRightForearmDepth: r.forearm_depth ?? 0,
    ParamArmRightCuffSlide: r.cuff_slide ?? 0,
    ParamArmRightWristAngle: r.wrist_deg ?? 0,
    ParamArmRightHandShape: RIGHT_HAND_INDEX[r.hand],
    ParamArmRightOpenCuff: r.open_cuff ? 1 : 0,
    ParamArmRightIndexCurl: 0,
    ParamArmRightFlex: r.flex ?? 0,
    ParamArmLeftFlex: 0,
    ParamArmLeftShoulderX: l.sx ?? 0,
    ParamArmLeftShoulderY: l.sy ?? 0,
    ParamArmLeftUpperAngle: l.upper_deg,
    ParamArmLeftUpperDepth: l.upper_depth ?? 0,
    ParamArmLeftElbowAngle: l.elbow_deg,
    ParamArmLeftForearmDepth: l.forearm_depth ?? 0,
    ParamArmLeftCuffSlide: l.cuff_slide ?? 0,
    ParamArmLeftWristAngle: l.wrist_deg ?? 0,
    ParamArmLeftHandShape: LEFT_HAND_INDEX[l.hand],
    // Settle the clasp lower against the jacket. Preserve both bone lengths
    // and the calibrated elbow excursion, including its transition timing.
    ...(poseKey==='idle_listen_1' ? {
      ParamArmRightShoulderX: 0, ParamArmRightUpperAngle: 5.55,
      ParamArmRightForearmDepth: .90, ParamArmRightWristAngle: -7.5,
      ParamArmRightCuffSlide: -6,
    } : {}),
  };
}

function faceParams(frame) {
  let base = {};
  if (faces[frame]) base = { ...faces[frame] };
  else if (frame.startsWith('speaking')) {
    base = {
      ...faces.speaking_1,
      ParamMouthOpenY: 1,
      ...(frame === 'speaking_7' ? parameters({ HeadTilt: 1.5, EyeBallX: 0.12 }) : {}),
    };
  } else if (frame.startsWith('collecting')) {
    base = parameters({
      AngleX: 3, HeadTilt: 1.5,
      EyeBallX: frame === 'collecting_4' ? 0.1 : 0.23,
      MouthOpenY: frame === 'collecting_2' ? 0.16 : 0,
    });
  } else if (frame.startsWith('hot')) {
    base = parameters({
      EyeBallX: frame === 'hot_listen_2' ? -0.14 : 0.04,
      MouthWidth: 0.07,
      HeadTilt: frame === 'hot_listen_3' ? 1.2 : 0,
    });
  } else if (frame.startsWith('sending')) {
    base = parameters({
      EyeBallX: frame === 'sending_2' ? 0.14 : 0.36,
      EyeLOpen: frame === 'sending_5' ? 0 : 1,
      EyeROpen: frame === 'sending_5' ? 0 : 1,
      BrowLAngle: 0.23, BrowRAngle: 0.23,
      MouthForm: 0, MouthWidth: 0,
    });
  } else {
    base = parameters({ EyeBallX: 0.35, HeadTilt: 1.3 });
  }

  const merged = { ...base, ...(calibrated[frame]?.parameters || {}) };
  // Keep the listening gaze near the viewer and let the brows lead the gesture.
  if (frame === 'collecting_1') Object.assign(merged, parameters({
    HeadTilt: -1.15, EyeBallX: .24, BrowLY: .13, BrowRY: .17, MouthWidth: .08,
  }));
  if (frame === 'sending_1') Object.assign(merged, parameters({
    HeadTilt: -.65, EyeBallX: .78, EyeBallY: .14, BrowLY: .08, BrowRY: -.08,
  }));
  if (frame === 'hot_listen_1') Object.assign(merged, parameters({
    HeadTilt: .45, BrowLY: .12, BrowRY: .12, EyeBallX: .13,
  }));

  // Use our clean MouthThink drawable on all sending (thinking) frames — eliminates mustache warp!
  // Also refine sending_5 head pitch slightly downward to match original closed-eye contemplation!
  if (frame.startsWith('sending')) {
    merged.ParamMouthThink = 1;
    merged.ParamMouthForm = 0;
    merged.ParamMouthWidth = -0.95; // Fully tucks underlying v11 smile corners under opaque MouthThinkMask center!
    merged.ParamMouthOpenY = 0;
    if (frame === 'sending_5') {
      merged.ParamAngleY = -3.5;
      merged.ParamHeadTilt = -3.2;
      merged.ParamEyeLOpen = 0;
      merged.ParamEyeROpen = 0;
    }
  } else {
    merged.ParamMouthThink = 0;
  }
  // v2 calibration per unique artwork. Bound eyebrow/gaze changes to
  // avoid driving the expression to a limit to compensate for head pose.
  const adjustments = {
    idle_listen_8: {AngleZ:-1.2,BodyAngleZ:3.2,BodyAngleY:1,HeadTilt:-2,AngleX:6,EyeBallX:1,EyeBallY:.4,BrowLY:.4,BrowRY:-.21},
    collecting_1: {AngleZ:-1.4,BodyAngleZ:.7,BodyAngleY:-.8,HeadTilt:.42,EyeBallX:.1,EyeBallY:-.38,BrowLY:.58,BrowRY:0,BrowLAngle:-.44,BrowRAngle:-.45,MouthWidth:-.12,MouthForm:-.65,MouthOpenY:.5},
    collecting_2: {HeadTilt:3,BodyAngleY:-2,BodyAngleZ:.35,EyeBallX:-.2,EyeBallY:0,BrowLY:.68,BrowRY:-.16,BrowLAngle:-.6,BrowRAngle:-.65,MouthWidth:-.32,MouthForm:-.35,MouthOpenY:.51},
    collecting_4: {AngleX:.6,BodyAngleY:1.2,EyeBallX:.1,EyeBallY:-.29,BrowLY:.56,BrowRY:.56,MouthWidth:.18,MouthOpenY:0},
    sending_1: {ThoughtGaze:1,HeadTilt:1.5,AngleX:-1.3,EyeBallX:1,EyeBallY:0,BrowLY:.59,BrowRY:-.24,BrowLAngle:.09,BrowRAngle:-.58},
    sending_2: {AngleX:-3,AngleY:-1.15,EyeBallX:.6,EyeBallY:.16,BrowLY:-.4,BrowRY:-.25,BrowLAngle:-.52,BrowRAngle:.46},
    sending_5: {Proportion:-2.2,BodyAngleY:-3,AngleZ:-2.4,AngleX:-3,AngleY:-4,HeadTilt:-1.4,BrowLY:-.39,BrowRY:-.52,BrowLAngle:-.76,BrowRAngle:-.94},
    speaking_3: {AngleZ:-.6,BodyAngleY:-2,EyeBallX:.75,EyeBallY:.5,BrowLY:.44,BrowLAngle:.32,BrowRAngle:0},
    speaking_5: {BodyAngleZ:.6,EyeBallX:.2,EyeBallY:-.25,BrowLY:.3,BrowLAngle:-.48,MouthWidth:.12},
    speaking_7: {HeadTilt:1.12,AngleZ:-4.2,BodyAngleZ:1,BodyAngleY:2,AngleX:6,EyeBallX:.9,EyeBallY:.4,BrowLY:-.4,BrowLAngle:-.45,BrowRAngle:-.58},
    hot_listen_1: {HeadTilt:0,BodyAngleY:-1,EyeBallX:.31,EyeBallY:-.62,BrowRY:0,BrowLAngle:-.44,BrowRAngle:-.44,MouthWidth:.35},
    hot_listen_2: {AngleX:6,EyeBallX:.4,EyeBallY:-.6,BrowLY:.52,BrowRY:.16,BrowLAngle:-.49,BrowRAngle:-.49,MouthWidth:.2},
    hot_listen_3: {AngleX:0,EyeBallX:-.21,EyeBallY:-.6,BrowLY:.48,BrowRY:.16,BrowRAngle:-.5,MouthWidth:.2},
  };
  return {...merged, ...parameters(adjustments[frame] || {})};
}

const faceDefaults = parameters({
  AngleX: 0, AngleY: 0, AngleZ: 0, HeadTilt: 0, BodyAngleY: 0, BodyAngleZ: 0, Proportion: 0,
  EyeBallX: 0, EyeBallY: 0, ThoughtGaze: 0, EyeLOpen: 1, EyeROpen: 1,
  BrowLY: 0, BrowRY: 0, BrowLAngle: 0, BrowRAngle: 0,
  EyeLForm: 0, EyeRForm: 0, BrowLForm: 0, BrowRForm: 0,
  MouthForm: 0, MouthWidth: 0, MouthOpenY: 0, MouthThink: 0,
});

function buildMotion(poseKey, expression = {}) {
  const arm = armParamsForPose(poseKey);
  const freeRight = ['collecting_1', 'speaking_1', 'speaking_3', 'speaking_7'].includes(poseKey);
  const values = { ...arm, ...expression };
  const curves = [];

  for (const [Id, v] of Object.entries(values)) {
    // Gentle authentic anatomical micro-sway ONLY on free raised right elbow/wrist Rotation Deformers!
    if (freeRight && Id === 'ParamArmRightElbowAngle') {
      const Segments = [0, v];
      for (let i = 1; i <= 24; i++) {
        const phase = 1 - Math.cos((i * Math.PI) / 12);
        Segments.push(0, i / 10, Number((v - 0.36 * phase).toFixed(3)));
      }
      curves.push({ Target: 'Parameter', Id, Segments });
    } else if (freeRight && Id === 'ParamArmRightWristAngle') {
      const Segments = [0, v];
      for (let i = 1; i <= 24; i++) {
        const phase = 1 - Math.cos((i * Math.PI) / 12);
        Segments.push(0, i / 10, Number((v + 0.48 * phase).toFixed(3)));
      }
      curves.push({ Target: 'Parameter', Id, Segments });
    } else if (freeRight && Id === (poseKey === 'speaking_1' ? 'ParamArmRightIndexCurl' : 'ParamArmRightFlex')) {
      const Segments = [0, v];
      for (let i = 1; i <= 24; i++) {
        Segments.push(0, i / 10, Number((v + .11 * (1 - Math.cos(Math.PI * i / 12))).toFixed(4)));
      }
      curves.push({ Target: 'Parameter', Id, Segments });
    } else {
      curves.push({ Target: 'Parameter', Id, Segments: [0, v, 0, duration, v] });
    }
  }

  // Subtle breathing curve
  const breathSegs = [0, 0];
  for (let i = 1; i <= 24; i++) {
    breathSegs.push(0, i / 10, Number((0.5 - 0.5 * Math.cos((i * Math.PI) / 12)).toFixed(4)));
  }
  curves.push({ Target: 'Parameter', Id: 'ParamBreath', Segments: breathSegs });

  const segments = curves.reduce((n, c) => n + (c.Segments.length - 2) / 3, 0);
  return {
    Version: 3,
    Meta: {
      Duration: duration,
      Fps: 30,
      Loop: true,
      AreBeziersRestricted: true,
      CurveCount: curves.length,
      TotalSegmentCount: segments,
      TotalPointCount: segments + curves.length,
      UserDataCount: 0,
      TotalUserDataSize: 0,
      FadeInTime: 0,
      FadeOutTime: 0,
    },
    Curves: curves,
  };
}

// Sample the same settling motion as the viewer. Reference_* clips keep
// the individual artwork poses and their original 2.4 second clock.
function listeningGesture() {
  const motion = buildMotion('collecting_1');
  const start = armParamsForPose('collecting_1');
  const count = Math.round(listenPeriod * motion.Meta.Fps);
  for (const { Id, Segments } of motion.Curves) {
    Segments.length = 2;
    for (let i=1; i<=count; i++) {
      const time = i / motion.Meta.Fps;
      const value = Id === 'ParamBreath' ? .5 - .5 * Math.cos(2*Math.PI*time/listenPeriod)
        : listeningArm(start,relaxedArm,time)[Id] ?? start[Id];
      Segments.push(0,+time.toFixed(6),+value.toFixed(6));
    }
  }
  Object.assign(motion.Meta, {Duration:listenPeriod, TotalSegmentCount:count*motion.Curves.length,
    TotalPointCount:(count+1)*motion.Curves.length});
  return motion;
}

// Write Gesture_* motions (7 poses, body only)
for (const poseKey of keys) {
  const file = `motions/${poseKey}.motion3.json`;
  await save(new URL(file, folder), poseKey==='collecting_1' ? listeningGesture() : buildMotion(poseKey));
  model.FileReferences.Motions[`Gesture_${poseKey}`] = [{ File: file, FadeInTime: 0, FadeOutTime: 0 }];
}

// Write Reference_* motions (30 frames across 5 states, body + calibrated face!)
const seen = new Map();
for (const state of Object.values(inventory)) {
  for (const row of state.frames) {
    const frame = row.path.split('/').pop().slice(0, -4);
    let file = seen.get(row.sha256);
    if (!file) {
      const poseKey = keys.find(
        (k) => hands[k].left === hands[frame].left && hands[k].right === hands[frame].right
      );
      if (!poseKey) throw new Error(`No pose mapping for ${frame}`);
      file = `motions/ref-${frame}.motion3.json`;
      const offset = frame === 'collecting_4' ? relaxedArm : {};
      await save(new URL(file, folder), buildMotion(poseKey, { ...faceDefaults, ...faceParams(frame), ...offset }));
      seen.set(row.sha256, file);
    }
    model.FileReferences.Motions[`Reference_${frame}`] = [{ File: file, FadeInTime: 0, FadeOutTime: 0 }];
  }
}

// Also save a clean pose-presets.json inside models/v2-anatomy/ for smooth kinematic viewer transitions!
const presets = {};
for (const poseKey of keys) {
  presets[poseKey] = {
    label: poses[poseKey].label,
    arm: armParamsForPose(poseKey),
    ...(poseKey === 'collecting_1' ? { relaxedArm } : {}),
    ...(poseKey === 'idle_listen_1' ? { altFace: { ...faceDefaults, ...faceParams('idle_listen_8') } } : {}),
    ...(poseKey === 'sending_1' ? { thinkFace: { ...faceDefaults, ...faceParams('sending_5') } } : {}),
    face: { ...faceDefaults, ...faceParams(poseKey) },
  };
}
await save(new URL('pose-presets.json', folder), presets);

// Export the same 42 torso and arm paths for native players. Stepped segments hold a
// single hand at all times, even between player samples. Leave facial
// expression and audio parameters to the host just like Gesture_*.
for (const a of keys) for (const b of keys) {
  if (a === b) continue;
  const state = k => ({...presets[k].arm, ...presets[k].face});
  const move = planMove(state(a), state(b));
  const steps = Math.ceil(60 * move.duration);
  const motion = buildMotion(a);
  const curves = Object.keys(presets[a].arm).map(Id => ({Target:'Parameter', Id, Segments:[0, move.from[Id]]}));
  let prior = move.from;
  for (let i = 1; i <= steps; i++) {
    const t = move.duration * (i / steps);
    const values = sampleMove(move, i === steps ? move.duration : t);
    for (const {Id, Segments} of curves) {
      // Only hand drawings and their matching wrist calibration step.
      // The front band and its lining follow a continuous roll.
      const side = Id.match(/^ParamArm(Right|Left)(?:WristAngle|Flex|IndexCurl)$/)?.[1];
      const shape = 'ParamArm'+side+'HandShape';
      const discrete = /HandShape$/.test(Id) ||
        (side && prior[shape] !== values[shape]);
      Segments.push(discrete ? 2 : 0, +t.toFixed(6), +values[Id].toFixed(6));
    }
    prior = values;
  }
  motion.Curves = curves;
  Object.assign(motion.Meta, {
    Fps:60, Duration:+move.duration.toFixed(6), Loop:false, CurveCount:curves.length,
    TotalSegmentCount:curves.length*steps, TotalPointCount:curves.length*(steps+1),
  });
  const file = 'motions/turn-'+a+'--'+b+'.motion3.json';
  await writeFile(new URL(file, folder), JSON.stringify(motion)+'\n');
  model.FileReferences.Motions['Transition_'+a+'__'+b] = [{ File:file, FadeInTime:0, FadeOutTime:0 }];
}
// A complete nod. Eyes lead the head, settle closed, then reopen on the return.
const thought = buildMotion('sending_1', presets.sending_1.face);
const down = {...faceDefaults, ...faceParams('sending_5')};
for (const curve of thought.Curves) {
  const {Id, Segments} = curve;
  if (!(Id in down) || Segments[1] === down[Id]) continue;
  const timing = /^ParamEye[LR]Open$/.test(Id) ? [.35,.55,1.52,1.82]
    : (Id.startsWith('ParamEyeBall') || Id==='ParamThoughtGaze') ? [.11,.49,1.4,2.03]
    : Id.startsWith('ParamBrow') ? [.23,.84,1.5,2.24] : [.26,1.06,1.27,2.21];
  const [start,closed,lift,end] = timing;
  Segments.length = 2;
  for(let i=1;i<=72;i++) {
    const t = i / 30;
    const f = ease(t,start,closed) - ease(t,lift,end);
    Segments.push(0,+t.toFixed(6),+(Segments[1]+f*(down[Id]-Segments[1])).toFixed(6));
  }
}
thought.Meta.TotalSegmentCount = thought.Curves.reduce((n,c)=>n+(c.Segments.length-2)/3,0);
thought.Meta.TotalPointCount = thought.Meta.TotalSegmentCount + thought.Curves.length;
await save(new URL('motions/contemplate.motion3.json',folder),thought);
model.FileReferences.Motions.Contemplate=[{File:'motions/contemplate.motion3.json',FadeInTime:0,FadeOutTime:0}];
// Optional balance layer. Neutral legs stay out of all seven hand motions.
const balance = buildMotion(keys[0]);
const segments = [0,0];
for (let i=1;i<=144;i++) segments.push(0,+(i/24).toFixed(6),+Math.sin(i*Math.PI/72).toFixed(6));
balance.Curves=[{Target:'Parameter',Id:'ParamWeightShift',Segments:segments}];
Object.assign(balance.Meta,{Fps:24,Duration:6,CurveCount:1,TotalSegmentCount:144,TotalPointCount:145});
await save(new URL('motions/balance.motion3.json',folder),balance);
model.FileReferences.Motions.Balance=[{File:'motions/balance.motion3.json',FadeInTime:.2,FadeOutTime:.2}];
// v3-r3: preserve baked sleeve-light textures written by bake-v3-sleeves.mjs.
await save(modelFile, model);
console.log(`Packaged ${keys.length} Gesture motions + ${seen.size} unique Reference motions into models/v2-anatomy/ (v3-r3 baked sleeves).`);
