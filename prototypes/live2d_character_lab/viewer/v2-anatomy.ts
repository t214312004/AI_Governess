import { ease, eyelid, planMove, sampleMove, tour, listeningArm } from './v2-motion.mjs';
import { DialogueSession, expressionCue, phases } from './v2-dialogue.mjs';
import { explanation, FaceLayer } from './v2-expression.mjs';
import { Avatar } from './avatar';
import { CubismMotion } from '@cubism/motion/cubismmotion';
import { CubismMotionQueueManager } from '@cubism/motion/cubismmotionqueuemanager';
import { CubismMatrix44 } from '@cubism/math/cubismmatrix44';
import { rmsToMouth, approachMouth, dialogueLevel } from './v2-voice.mjs';

type Preset = {
  label: string;
  arm: Record<string, number>;
  relaxedArm?: Record<string, number>;
  face: Record<string, number>;
};

const canvas = document.querySelector<HTMLCanvasElement>('#native')!;
const reference = document.querySelector<HTMLCanvasElement>('#reference')!;
const ref = reference.getContext('2d')!;
const magnify = document.querySelector<HTMLDetailsElement>('#magnify')!;
const zoomNative = document.querySelector<HTMLCanvasElement>('#zoom-native')!.getContext('2d')!;
const zoomSource = document.querySelector<HTMLCanvasElement>('#zoom-source')!.getContext('2d')!;
const select = document.querySelector<HTMLSelectElement>('#frame')!;
const pauseBtn = document.querySelector<HTMLButtonElement>('#pause')!;
const speedSel = document.querySelector<HTMLSelectElement>('#speed')!;
const bgSel = document.querySelector<HTMLSelectElement>('#bg')!;
const mirror = document.querySelector<HTMLInputElement>('#mirror')!;
const overlay = document.querySelector<HTMLInputElement>('#overlay')!;
const opacity = document.querySelector<HTMLInputElement>('#opacity')!;
const voice = document.querySelector<HTMLInputElement>('#voice')!;
const audio = document.querySelector<HTMLAudioElement>('#audio')!;
const tourBtn = document.querySelector<HTMLButtonElement>('#demo-tour')!;
const handLoops = [
  { id: 'hands', button: document.querySelector<HTMLButtonElement>('#hand-loop')!,
    poses: ['speaking_1','speaking_3','speaking_7','speaking_3'] },
  { id: 'clasp', button: document.querySelector<HTMLButtonElement>('#clasp-loop')!,
    poses: ['idle_listen_1','speaking_7'] },
  { id: 'elbows', button: document.querySelector<HTMLButtonElement>('#elbow-loop')!,
    poses: ['speaking_1','speaking_7','speaking_3','sending_1','hot_listen_1','collecting_1','idle_listen_1'] },
  { id: 'sleeves', button: document.querySelector<HTMLButtonElement>('#sleeve-loop')!,
    poses: ['hot_listen_1','sending_1','hot_listen_1','collecting_1','idle_listen_1','speaking_1'] },
];
const status = document.querySelector('#status')!;

let followElbow = false;
let focusX = 0.37, focusY = 0.52;
magnify.ontoggle = () => {
  for (const c of [canvas, reference]) {
    c.width = magnify.open ? 1540 : 700;
    c.height = magnify.open ? 1980 : 900;
  }
};
for (const target of [canvas, reference]) {
  target.onpointerdown = (e) => {
    const rect = target.getBoundingClientRect();
    followElbow = false;
    focusX = (e.clientX - rect.left) / rect.width;
    focusY = (e.clientY - rect.top) / rect.height;
    magnify.open = true;
  };
}

function alignReference() {
  document.querySelector('main')!.classList.toggle('overlay', overlay.checked);
  opacity.disabled = !overlay.checked;
  reference.style.opacity = overlay.checked ? String(Number(opacity.value) / 100) : '1';
}
overlay.onchange = alignReference;
opacity.oninput = alignReference;

bgSel.onchange = () => {
  for (const id of ['#native', '#reference', '#zoom-native', '#zoom-source']) {
    const el = document.querySelector<HTMLCanvasElement>(id)!;
    el.className = bgSel.value;
  }
};

const directory = '/generated/models/v2-anatomy/';
// The offline file supplies blob URLs for media. The ordinary lab uses HTTP.
function mediaUrl(path:string):string {
  return (window as any).sophiaAsset?.(path) ?? path;
}
const alertBox=document.querySelector<HTMLElement>('#viewer-error')!;
alertBox.querySelector('button')!.onclick=()=>location.reload();
let unavailable=false;
function showFailure(message:string, fatal=false) {
  if (unavailable) return;
  unavailable=fatal;
  alertBox.querySelector('span')!.textContent=message;
  alertBox.hidden=false;
  if (fatal) {
    audio.pause();
    for(const el of document.querySelectorAll<HTMLElement>('section,details')) el.inert=true;
    status.textContent='展示已停止';
  }
}
audio.addEventListener('error',()=>showFailure('無法播放示範音檔，請確認音檔完整且格式受支援。'));
async function asset(path:string) {
  const response=await fetch(path);
  if(!response.ok) throw Error(path+' ('+response.status+')');
  return response;
}
const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true })!;
const framing = document.querySelector<HTMLSelectElement>('#framing')!;
const balance = document.querySelector<HTMLButtonElement>('#balance')!;
const originalLabel = document.querySelector('#source-label')!.textContent;
const frames = {
  portrait: { left: -258, top: 38, width: 1540, height: 1980 },
  full: { left: -874, top: -25, width: 2772, height: 3564 },
  legs: { left: -182, top: 1735, width: 1386, height: 1782 },
};
let view = frames.portrait;
const stateLabels: Record<string, string> = {
  idle_listen: '待機交握',
  collecting: '靠耳收音',
  sending: '托腮',
  speaking: '說話',
  hot_listen: '雙手靠下巴',
};

async function run() {
  if(!gl) throw Error('需要 WebGL 2，請確認瀏覽器支援並已啟用圖形加速。');
  const file = directory + 'original.model3.json';
  const spec = await (await asset(file)).json();
  const presets: Record<string, Preset> = await (await asset(directory + 'pose-presets.json')).json();
  const poseKeys = Object.keys(presets);

  const avatar = await Avatar.open(file, gl, canvas);
  avatar.sourceViewport(view);
  const model = avatar.getModel();
  const fullArt = new Image();
  fullArt.onerror=()=>showFailure('全身對照圖載入失敗。');
  fullArt.src = mediaUrl('/generated/references/full-figure.png');
  let balanceTime = 0;
  function setBalance(active: boolean) {
    balance.classList.toggle('active',active);
    balance.setAttribute('aria-pressed',String(active));
    balance.textContent = active ? '停止重心移動' : '試播重心移動';
    balanceTime = 0;
  }
  function frameView() {
    view = frames[framing.value as keyof typeof frames];
    avatar.sourceViewport(view);
    if (view === frames.portrait) setBalance(false);
    document.querySelector('#source-label')!.textContent = view === frames.portrait ? originalLabel :
      '全身母圖 · 用於下半身比例對照，手勢固定';
    focusX = .5;
    focusY = view === frames.portrait ? .52 : .76;
  }
  framing.onchange = frameView;
  if (new URLSearchParams(location.search).get('view') === 'full') {
    framing.value = 'full';
    frameView();
  }
  balance.onclick = () => {
    if (view === frames.portrait) {framing.value='full';frameView();}
    overrides.delete('ParamWeightShift');
    setBalance(!balance.classList.contains('active'));
  };

  const overrides = new Map<string, number>();
  const sliders = new Map<string, HTMLInputElement>();
  const sliderSpecs: [string, string, number, number, number][] = [
    ['ParamTorsoTurn', '靠耳側轉', 0, 1, .01],
    ['ParamArmRightUpperAngle', '右肩角度', -45, 60, 1],
    ['ParamArmRightUpperDepth', '右上臂深度', 0, 1, 0.02],
    ['ParamArmRightElbowAngle', '右肘彎曲', -195, 195, 1],
    ['ParamArmRightForearmDepth', '右前臂深度', 0, 1, 0.02],
    ['ParamArmRightCuffSlide', '右袖口位置', -45, 70, 1],
    ['ParamArmRightWristAngle', '右腕旋轉', -45, 45, 1],
    ['ParamArmRightHandShape', '右手型 (0-8)', 0, 8, 1],
    ['ParamArmRightOpenCuff', '右袖口開合', 0, 1, .01],
    ['ParamArmRightIndexCurl', '右食指彎曲', 0, 1, 0.02],
    ['ParamArmLeftUpperAngle', '左肩角度', -45, 60, 1],
    ['ParamArmLeftUpperDepth', '左上臂深度', 0, 1, 0.02],
    ['ParamArmLeftElbowAngle', '左肘彎曲', -195, 195, 1],
    ['ParamArmLeftForearmDepth', '左前臂深度', 0, 1, 0.02],
    ['ParamArmLeftCuffSlide', '左袖口位置', -45, 70, 1],
    ['ParamArmLeftWristAngle', '左腕旋轉', -45, 45, 1],
    ['ParamArmLeftHandShape', '左手型 (0-4)', 0, 4, 1],
    ['ParamArmRightFlex', '右手收指', 0, 1, .01],
    ['ParamArmLeftFlex', '左手收指', 0, 1, .01],
    ['ParamMouthThink', '思考閉嘴 (0/1)', 0, 1, 1],
    ['ParamWeightShift','站姿重心',-1,1,.01],
    ['ParamLegRightHip','右髖外展',0,5,.1],
    ['ParamLegRightKnee','右膝外轉',0,8,.1],
    ['ParamLegRightAnkle','右踝外轉',0,10,.1],
    ['ParamLegLeftHip','左髖外展',0,5,.1],
    ['ParamLegLeftKnee','左膝外轉',0,8,.1],
    ['ParamLegLeftAnkle','左踝外轉',0,10,.1],
  ];
  for (const [id, labelTxt, min, max, step] of sliderSpecs) {
    if (!avatar.ids.has(id)) continue;
    const label = document.createElement('label');
    const span = document.createElement('span');
    span.textContent = labelTxt;
    const input = document.createElement('input');
    input.type = 'range';
    input.min = String(min);
    input.max = String(max);
    input.step = String(step);
    input.value = '0';
    input.id = id;
    input.oninput = () => {
      endDemo();
      if (id === 'ParamWeightShift') setBalance(false);
      if ((id.startsWith('ParamLeg') || id === 'ParamWeightShift') && view === frames.portrait) {
        framing.value='full';
        frameView();
      }
      overrides.set(id, Number(input.value));
    };
    label.append(span, input);
    document.querySelector('#joints')!.append(label);
    sliders.set(id, input);
  }

  function clearOverrides() {
    overrides.clear();
  }
  document.querySelector<HTMLButtonElement>('#reset')!.onclick = () => {clearOverrides(); setBalance(false);};

  // Load Reference_* motions
  const motions = new Map<string, CubismMotion>();
  const entries = Object.entries(spec.FileReferences.Motions).filter(([k]) => k.startsWith('Reference_'));
  const groups = entries.map(([k, v]) => [k.slice(10), (v as { File: string }[])[0].File]);
  const thought = document.querySelector<HTMLButtonElement>('#thought')!;
  const thoughtPath = spec.FileReferences.Motions.Contemplate[0].File;
  function setThought(active: boolean) {
    thought.classList.toggle('active',active);
    thought.setAttribute('aria-pressed',String(active));
    thought.textContent = active ? '停止低頭思考' : '試播低頭思考';
  }
  const expressions = new Map<string, Record<string,number>>();
  for (const path of new Set([...groups.map((x) => x[1]), thoughtPath])) {
    const data = await (await asset(directory + path)).arrayBuffer();
    for (const [frame,file] of groups) {
      if (file !== path || !['collecting_4','sending_5','hot_listen_2','hot_listen_3'].includes(frame)) continue;
      const face: Record<string,number> = {};
      for (const {Id,Segments} of JSON.parse(new TextDecoder().decode(data)).Curves) {
        if (Id in presets.idle_listen_1.face && avatar.ids.has(Id)) face[Id]=Segments[1];
      }
      expressions.set(frame,face);
    }
    const motion = CubismMotion.create(data, data.byteLength, undefined, undefined, true);
    if (!motion) throw Error('Cubism motion 讀取失敗 ' + path);
    motion.setEffectIds([], []);
    motions.set(path, motion);
  }
  const pathFor = new Map(groups.map(([frame, path]) => [frame, path] as const));
  for (const frame of pathFor.keys()) {
    const state = frame.slice(0, frame.lastIndexOf('_'));
    select.add(new Option(stateLabels[state] + ' ' + frame.split('_').at(-1), frame));
  }

  // Smooth Biomechanical Kinematic Transition state (covers all 42 directed transitions + mid-flight interruption!)
  let mode: 'reference' | 'transition' = 'reference';
  let currentPoseKey = 'idle_listen_1';
  let currentState: Record<string, number> = { ...presets.idle_listen_1.arm, ...presets.idle_listen_1.face };
  let deterministicFreeze = false;
  let blinkClock = 1.6;
  let transition: (ReturnType<typeof planMove> & { targetKey: string, elapsed: number }) | null = null;
  let settled = 0;
  let route: string[] = [];
  const pose = (key: string) => ({ ...presets[key].arm, ...presets[key].face, ParamBreath: 0 });

  const buttons = new Map<string, HTMLButtonElement>();
  const btnRow = document.querySelector('#pose-buttons')!;
  const img = new Image();
  img.onerror=()=>showFailure('原畫載入失敗，請重新載入後再對照。');

  function setActivePoseButton(key: string) {
    for (const [k, b] of buttons) b.classList.toggle('active', k === key);
  }

  const expression = document.querySelector<HTMLSelectElement>('#expression')!;
  const faceLayer = new FaceLayer();
  const unstyled = new Map<string,number>();
  expression.onchange = () => {
    if (mode === 'reference') transitionTo(currentPoseKey);
    if (study) study.manual = true;
    faceLayer.select(expression.value);
  };
  function snapshotLiveParams(): Record<string, number> {
    const snap: Record<string, number> = {};
    for (const key of Object.keys(currentState)) {
      const id = avatar.ids.get(key);
      // A gesture interrupted mid-expression must not bake that expression
      // into the new starting pose and apply the same offsets twice.
      snap[key] = unstyled.get(key) ?? (id ? model.getParameterValueById(id) : currentState[key]);
    }
    return snap;
  }

  function transitionTo(targetKey: string) {
    if (!presets[targetKey]) return;
    if (mode === 'transition' && currentPoseKey === targetKey && !overrides.size && !deterministicFreeze) return;
    const from = { ...snapshotLiveParams(), ParamBreath: model.getParameterValueById(avatar.ids.get('ParamBreath')) };
    clearOverrides();
    const to = pose(targetKey);
    setThought(false);
    const move = planMove(from, to);
    if (blinkClock > 2.8) move.blink = false;
    mode = 'transition';
    deterministicFreeze = false;
    currentPoseKey = targetKey;
    transition = { ...move, targetKey, elapsed: 0 };
    // Leave every reference frame selectable, including the active gesture.
    select.value = '';
    setActivePoseButton(targetKey);
    delete reference.dataset.frame;
    img.src = mediaUrl('/generated/references/' + targetKey + '.png');
    canvas.dataset.frame = targetKey;
    status.textContent = `剛體轉場中 → ${presets[targetKey].label} (${move.duration.toFixed(2)}s)`;
  }

  for (const key of poseKeys) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = presets[key].label;
    btn.onclick = () => {
      stopRoute();
      transitionTo(key);
    };
    btnRow.append(btn);
    buttons.set(key, btn);
  }

  let tourActive = false;
  let handLoop: typeof handLoops[number] | undefined;
  let tourHold = 0;

  const explain = document.querySelector<HTMLButtonElement>('#explain')!;
  let study: {time:number, next:number, manual:boolean} | undefined;
  function stopStudy() {
    if (!study) return;
    if (!study.manual) faceLayer.select(expression.value='auto');
    study = undefined;
    explain.setAttribute('aria-pressed','false');
    explain.classList.remove('active');
    explain.textContent = '試播思考與說明';
  }
  function advanceStudy(dt: number) {
    if (!study) return;
    study.time += dt * Number(speedSel.value);
    while (study.next < explanation.length && explanation[study.next].at <= study.time + 1e-7) {
      const cue = explanation[study.next++];
      if (cue.done) { stopStudy(); return; }
      if (cue.style && !study.manual) faceLayer.select(expression.value=cue.style);
      if (cue.pose) transitionTo(cue.pose);
    }
  }
  explain.onclick = () => {
    const stopping = !!study;
    stopRoute();
    if (stopping) { transitionTo('idle_listen_1'); return; }
    if (view === frames.legs) { framing.value='portrait'; frameView(); }
    study = {time:0,next:0,manual:false};
    explain.classList.add('active');
    explain.setAttribute('aria-pressed','true');
    explain.textContent = '停止思考與說明';
    advanceStudy(0);
  };

  function stopRoute() {
    stopStudy();
    endDemo();
    followElbow = false;
    tourActive = false;
    route = [];
    tourHold = 0;
    tourBtn.classList.remove('active');
    if (handLoop) {
      handLoop.button.classList.remove('active');
      handLoop.button.setAttribute('aria-pressed','false');
      handLoop.button.textContent = handLoop.button.textContent!.replace(/^停止/, '循環試播');
      handLoop = undefined;
    }
  }

  for (const loop of handLoops) loop.button.onclick = () => {
    const start = handLoop !== loop;
    stopRoute();
    if (!start) return;
    handLoop = loop;
    loop.button.classList.add('active');
    loop.button.setAttribute('aria-pressed','true');
    loop.button.textContent = loop.button.textContent!.replace(/^循環試播/, '停止');
    if (view === frames.legs) { framing.value='portrait'; frameView(); }
    if (loop.id === 'elbows') {
      if (view !== frames.portrait) { framing.value='portrait'; frameView(); }
      followElbow = true;
      magnify.open = true;
    }
    route = loop.poses.slice(1);
    transitionTo(loop.poses[0]);
  };

  tourBtn.onclick = () => {
    if (study || handLoop || dialogue || loadingDemo) stopRoute();
    tourActive = !tourActive;
    tourBtn.classList.toggle('active', tourActive);
    if (tourActive) {
      route = tour(poseKeys, currentPoseKey).slice(1);
      tourHold = 0;
      transitionTo(route.shift()!);
    }
  };

  const queue = new CubismMotionQueueManager();
  let t = 0;
  let playing = true;
  let last = performance.now();
  let audioContext: AudioContext | undefined;
  let analyser: AnalyserNode | undefined;
  const samples = new Float32Array(1024);
  let mouth = 0;

  // A seek or source swap invalidates both the old envelope and the analyser
  // window. Never clear the separate dialogue driver's current syllable.
  const resetPlayerMouth = () => {
    if (!dialogue) mouth = 0;
  };
  for (const event of ['seeking','emptied','pause','ended']) {
    audio.addEventListener(event, resetPlayerMouth);
  }
  audio.addEventListener('volumechange', () => {
    if (audio.muted || !audio.volume) resetPlayerMouth();
  });
  audio.onplay = async () => {
    endDemo();
    voice.checked = true;
    audioContext ??= new AudioContext();
    if (!analyser) {
      analyser = audioContext.createAnalyser();
      analyser.fftSize = samples.length;
      audioContext.createMediaElementSource(audio).connect(analyser);
      analyser.connect(audioContext.destination);
    }
    await audioContext.resume();
  };

  const startDemo = document.querySelector<HTMLButtonElement>('#dialogue-start')!;
  const interrupt = document.querySelector<HTMLButtonElement>('#interrupt')!;
  const note = document.querySelector<HTMLElement>('#dialogue-note')!;
  const reply = document.querySelector<HTMLButtonElement>('#reply-now')!;
  const scenario = document.querySelector<HTMLSelectElement>('#scenario')!;
  const fps = document.querySelector<HTMLSelectElement>('#fps')!;
  const steps = phases.map(label => {
    const li = document.createElement('li');
    li.textContent = label;
    document.querySelector('#dialogue-steps')!.append(li);
    return li;
  });
  type Dialogue = {
    clip: AudioBuffer, start: number, clock: number, session: DialogueSession,
    frame: ReturnType<DialogueSession['at']>, source?: AudioBufferSourceNode,
  };
  let dialogue: Dialogue | undefined;
  let loadingDemo = false;
  let generation = 0;
  let demoClip: AudioBuffer | undefined;
  let restorePlaying = true;

  function releaseVoice() {
    const source = dialogue?.source;
    if (source) {
      source.stop();
      source.disconnect();
      dialogue!.source = undefined;
    }
    mouth = 0;
  }
  function endDemo(message = '已停止對話') {
    if (!dialogue && !loadingDemo) return;
    generation++;
    releaseVoice();
    dialogue = undefined;
    loadingDemo = false;
    playing = restorePlaying;
    pauseBtn.disabled = speedSel.disabled = false;
    interrupt.disabled = reply.disabled = true;
    scenario.disabled = false;
    startDemo.textContent = '試播五狀態對話';
    for (const step of steps) step.removeAttribute('aria-current');
    note.textContent = message;
    delete note.dataset.state;
  }
  function scheduleVoice(demo: Dialogue) {
    const source = audioContext!.createBufferSource();
    source.buffer = demo.clip;
    source.connect(audioContext!.destination);
    demo.source = source;
    source.start(demo.start + demo.session.cues.start);
  }
  function beginDemo(clip: AudioBuffer, live: boolean) {
    loadingDemo = false;
    clearOverrides();
    setBalance(false);
    if (view === frames.legs) { framing.value='portrait'; frameView(); }
    playing = true;
    pauseBtn.disabled = speedSel.disabled = true;
    startDemo.textContent = '停止對話';
    mouth = 0;
    const start = live ? audioContext!.currentTime : 0;
    const session = new DialogueSession(clip.duration, scenario.value);
    scenario.disabled = true;
    dialogue = { clip, start, clock:0, session, frame:session.at(0) };
    if (live) scheduleVoice(dialogue);
    transitionTo('idle_listen_1');
    updateDemo(0);
  }
  function updateDemo(now: number) {
    const demo = dialogue!;
    const frame = demo.session.at(now);
    // The audio clock may have advanced several gestures while the tab was
    // suspended. Resolve once at its current time, without replaying missed poses.
    const resumed = !recording && now-demo.clock > .5;
    demo.clock = now;
    demo.frame = frame;
    if (currentPoseKey !== frame.pose) transitionTo(frame.pose);
    if (resumed) {
      mouth = 0;
      if (transition) transition.elapsed = transition.duration;
    }
    if (frame.done) { endDemo('對話結束，已回到待機'); return; }
    if (frame.phase===4 && demo.source) releaseVoice();
    if (interrupt.disabled === frame.canInterrupt) interrupt.disabled = !frame.canInterrupt;
    if (reply.disabled === frame.canReply) reply.disabled = !frame.canReply;
    if (note.dataset.state !== frame.state || note.dataset.canReply !== String(frame.canReply)) {
      note.dataset.canReply = String(frame.canReply);
      note.dataset.state = frame.state;
      steps.forEach((step,i) => {
        if (i === frame.phase) step.setAttribute('aria-current','step');
        else step.removeAttribute('aria-current');
      });
      note.textContent = frame.cut && frame.phase===1 ? '重新聆聽中，可按「立即回覆」接續對話'
        : ['等待喚醒','模擬使用者說話',frame.canReply ? '整理回覆，可提前回覆' : '準備開口','播放示範音檔，可插話','等待下一句'][frame.phase];
    }
  }
  function demoEvent(action: 'interrupt' | 'reply') {
    if (!dialogue) return;
    const now = recording ? dialogue.clock : audioContext!.currentTime - dialogue.start;
    if (!dialogue.session[action](now)) return;
    releaseVoice();
    if (action==='reply' && !recording) scheduleVoice(dialogue);
    updateDemo(now);
  }
  interrupt.onclick = () => demoEvent('interrupt');
  reply.onclick = () => demoEvent('reply');
  startDemo.disabled = false;
  startDemo.onclick = async () => {
    if (dialogue || loadingDemo) {
      endDemo();
      transitionTo('idle_listen_1');
      return;
    }
    stopRoute();
    audio.pause();
    restorePlaying = playing;
    const token = ++generation;
    loadingDemo = true;
    scenario.disabled = true;
    note.textContent = '準備示範音檔…';
    startDemo.textContent = '取消載入';
    try {
      audioContext ??= new AudioContext();
      await audioContext.resume();
      if (!demoClip) {
        const response = await fetch('/generated/audio/demo.wav');
        if (!response.ok) throw Error('demo.wav ' + response.status);
        const clip = await audioContext.decodeAudioData(await response.arrayBuffer());
        if (generation !== token) return;
        demoClip = clip;
      }
      if (generation === token) beginDemo(demoClip,true);
    } catch (error) {
      if (generation === token) endDemo('音檔載入失敗，請重試');
      console.error(error);
    }
  };
  voice.addEventListener('change',()=>endDemo());
  window.addEventListener('pagehide',()=>endDemo());
  canvas.addEventListener('webglcontextlost',event=>{
    event.preventDefault();
    endDemo();
    showFailure('WebGL 繪圖已中斷，請重新載入以恢復展示。',true);
  });

  function applyDemoFace(demo: Dialogue, dt: number) {
    const {speech,phase} = demo.frame;
    if (phase === 3) {
      // Sample the scheduled clip at the actual audio clock, never by frame count.
      const {clip} = demo;
      const level = speech == null ? 0 : dialogueLevel(clip.getChannelData(0), clip.sampleRate, speech);
      mouth = approachMouth(mouth,level,dt);
      if (speech != null) avatar.set('ParamMouthThink',0);
      avatar.set('ParamMouthOpenY',mouth);
      return;
    }
    // A pre-roll interruption can occur while already facing the listener.
    // Close the lips first, then ease the listening smile back in.
    const sinceCut = demo.session.cut == null ? 1 : demo.clock - demo.session.cut;
    const smile = phase===1 ? presets.collecting_1.face.ParamMouthOpenY *
      ease(currentState.ParamTorsoTurn,.72,1) * ease(sinceCut,.22,.65) : 0;
    avatar.set('ParamMouthOpenY',smile);
    if (transition) return;
    // Revisit the thoughtful nod during a long wait without restarting the arm.
    const holdTime = currentPoseKey==='sending_1' ? settled % 12 : settled;
    const [key,amount] = expressionCue(currentPoseKey,holdTime) as [string,number];
    if (!amount) return;
    const target = expressions.get(key)!;
    for (const [id,value] of Object.entries(target)) {
      const live = model.getParameterValueById(avatar.ids.get(id));
      // Preserve an ongoing blink when the reference has open eyes.
      if (/^ParamEye[LR]Open$/.test(id) && value > .95) continue;
      avatar.set(id, live+(value-live)*amount);
    }
  }

  function restartMotion() {
    queue.stopAllMotions();
    const file = thought.classList.contains('active') ? thoughtPath : pathFor.get(select.value)!;
    queue.startMotion(motions.get(file)!, false);
    queue.doUpdateMotion(model, 0);
  }

  function selectReferenceFrame() {
    stopRoute();
    expression.value = 'auto';
    faceLayer.reset();
    unstyled.clear();
    mode = 'reference';
    deterministicFreeze = false;
    transition = null;
    t = 0;
    clearOverrides();
    restartMotion();
    const frame = select.value;
    delete reference.dataset.frame;
    img.src = mediaUrl('/generated/references/' + frame + '.png');
    canvas.dataset.frame = frame;
    const poseKey = poseKeys.find(k => {
      const arm = presets[k].arm;
      return ['ParamArmLeftHandShape', 'ParamArmRightHandShape'].every(id =>
        model.getParameterValueById(avatar.ids.get(id)) === arm[id]);
    }) || 'idle_listen_1';
    currentPoseKey = poseKey;
    setActivePoseButton('');
    status.textContent = `已載入單一 v2 模型 · 原畫對照 ${frame}`;
  }

  select.onchange = () => {setThought(false); selectReferenceFrame();};
  thought.onclick = () => {
    if (thought.classList.contains('active')) { transitionTo('sending_1'); return; }
    if (view === frames.legs) { framing.value='portrait'; frameView(); }
    setThought(true);
    select.value='sending_5';
    selectReferenceFrame();
    select.value='';
    status.textContent='低頭思考循環　對照閉眼原畫 sending_5';
  };
  pauseBtn.onclick = () => {
    playing = !playing;
    pauseBtn.textContent = playing ? '暫停微動' : '繼續微動';
  };

  function applyTransition(dt: number) {
    if (study) advanceStudy(dt);
    if (playing && !deterministicFreeze) t += dt;
    if (transition) {
      transition.elapsed += dt * (dialogue ? 1 : Number(speedSel.value));
      currentState = sampleMove(transition, transition.elapsed);
      if (transition.elapsed >= transition.duration) {
        if (transition.blink) blinkClock = 3.6;
        status.textContent = `已到位　${presets[transition.targetKey].label}　${tourActive ? (42 - route.length) + ' / 42' : ''}`;
        transition = null;
        settled = tourHold = 0;
      }
    } else if ((tourActive || handLoop) && (tourHold += dt) >= (handLoop ? .72 : 1.05)) {
      if (handLoop && !route.length) route = [...handLoop.poses];
      if (route.length) transitionTo(route.shift()!);
      else stopRoute();
    }
    for (const [k, v] of Object.entries(currentState)) avatar.set(k, v);
    if (transition || deterministicFreeze) return;

    if (playing) settled += dt;
    const relaxed = presets[currentPoseKey].relaxedArm;
    if (relaxed) {
      for (const [id,value] of Object.entries(listeningArm(currentState, relaxed, settled))) {
        avatar.set(id, Number(value));
      }
    }
    if (!playing) return;
    const gain = ease(settled, 0, .42);
    const drift = (id: string, delta: number) => avatar.set(id, (currentState[id] ?? 0) + gain * delta);
    const breath = .5 - .5 * Math.cos(t * 1.55 + .22 * Math.sin(t * .67));
    const chin = currentState.ParamArmRightHandShape === 2;
    const free = currentPoseKey === 'speaking_1' || currentPoseKey === 'speaking_7';
    drift('ParamBreath', breath);
    drift('ParamHeadTilt', (chin ? .21 : .58) * Math.sin(t * .91));
    drift('ParamAngleY', .66 * breath);
    drift('ParamAngleX', .48 * Math.sin(t * 1.04));
    for (const side of ['Right', 'Left']) drift('ParamArm' + side + 'ShoulderY', -(chin ? .65 : 1.8) * breath);
    if (free) {
      drift('ParamArmRightElbowAngle', -.84 * breath);
      drift('ParamArmRightWristAngle', 1.25 * Math.sin(t * 1.64));
      drift(currentPoseKey === 'speaking_1' ? 'ParamArmRightIndexCurl' : 'ParamArmRightFlex', .25 * breath);
    }
    // Brief fixation changes with a long still interval, independent of breathing.
    const cycle = t % 5.9;
    const glance = ease(cycle, 1.1, 1.24) - ease(cycle, 1.97, 2.16);
    drift('ParamEyeBallX', -.11 * glance);
    drift('ParamEyeBallY', -.042 * glance);
    if (currentState.ParamEyeLOpen > .7 && currentState.ParamEyeROpen > .7) {
      blinkClock -= dt;
      if (blinkClock < -.202) blinkClock = 3.2 + (Math.sin(t * 7.3) + 1) * 1.1;
      if (blinkClock <= 0) {
        const open = eyelid(-blinkClock);
        for (const id of ['ParamEyeLOpen', 'ParamEyeROpen']) avatar.set(id, currentState[id] * open);
      }
    }
  }

  select.value = currentPoseKey;
  selectReferenceFrame();
  const initialPose = new URLSearchParams(location.search).get('pose');
  const loopId = new URLSearchParams(location.search).get('loop');
  const initialLoop = handLoops.find(loop => loop.id === loopId);
  if (initialLoop) initialLoop.button.click();
  else transitionTo(initialPose && poseKeys.includes(initialPose) ? initialPose : currentPoseKey);

  let recording = false;
  let nextFrame = 0, renders = 0;
  const period = 1000/30;
  function draw(now: number) {
    // The context may already be invalid before webglcontextlost is dispatched.
    if (unavailable || gl.isContextLost()) return;
    if (!recording && (fps.value !== '30' || now >= nextFrame-1)) {
      // Keep deadlines on a fixed grid, skipping missed slots instead of
      // rescheduling from a late callback and accumulating phase error.
      nextFrame = fps.value !== '30' ? 0 :
        (now-nextFrame >= period ? now : nextFrame) + period;
      const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
      last = now;
      if (dialogue) updateDemo(audioContext!.currentTime - dialogue.start);
      render(dt);
      renders++;
    }
    requestAnimationFrame(draw);
  }

  function render(dt: number, audioLevel?: number) {

    if (mode === 'reference') {
      if (playing) {
        t += dt;
        if (t >= 2.4) {
          t %= 2.4;
          restartMotion();
        }
      }
      queue.doUpdateMotion(model, t);
    } else {
      if (!deterministicFreeze) applyTransition(dt);
      else for (const [k,v] of Object.entries(currentState)) avatar.set(k,v);
    }

    if (playing) balanceTime += dt;
    const weight = balance.classList.contains('active') ? Math.sin(balanceTime*Math.PI/3) : 0;
    avatar.set('ParamWeightShift', weight);
    for (const [id] of sliders) if (id.startsWith('ParamLeg')) avatar.set(id, 0);
    for (const [id, value] of overrides) avatar.set(id, value);

    if (dialogue) {
      applyDemoFace(dialogue,dt);
    } else if (audioLevel !== undefined) {
      avatar.set('ParamMouthThink',0);
      mouth = approachMouth(mouth, audioLevel, dt);
      avatar.set('ParamMouthOpenY', mouth);
    } else if (voice.checked && !deterministicFreeze) {
      if (analyser && !audio.paused && !audio.ended && !audio.seeking && !audio.muted && audio.volume > 0) {
        avatar.set('ParamMouthThink',0);
        analyser.getFloatTimeDomainData(samples);
        mouth = approachMouth(mouth, rmsToMouth(samples, audio.volume), dt);
      } else {
        mouth = 0;
      }
      avatar.set('ParamMouthOpenY', mouth);
    } else if (mode === 'transition' && !deterministicFreeze) {
      // Keep the listening smile only after the hand has approached the
      // ear. An active speech driver always owns the mouth instead.
      const smile = presets.collecting_1.face.ParamMouthOpenY;
      avatar.set('ParamMouthOpenY', smile * ease(currentState.ParamTorsoTurn, .72, 1));
    }

    unstyled.clear();
    if (mode === 'transition' && !deterministicFreeze) {
      const contact = ['collecting_1','sending_1','hot_listen_1'].includes(currentPoseKey);
      faceLayer.apply(dt, (key: string) => {
        const value = model.getParameterValueById(avatar.ids.get(key));
        unstyled.set(key,value);
        return value;
      }, (key: string, value: number) => {
        // During the scripted explanation let the pose own eyelid opening,
        // including blinks. Manual expressions retain their full range.
        if (study && !study.manual && /^ParamEye[LR]Open$/.test(key)) return;
        if (!overrides.has(key)) avatar.set(key,value);
      }, contact, audioLevel !== undefined || dialogue?.frame.phase===3 ||
        (voice.checked && !audio.paused && !audio.ended));
    }

    // Sync sliders visually when not actively dragged
    for (const [id, input] of sliders) {
      if (document.activeElement !== input && !overrides.has(id)) {
        const pid = avatar.ids.get(id);
        if (pid) input.value = String(Number(model.getParameterValueById(pid).toFixed(2)));
      }
    }

    model.update();
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const m = new CubismMatrix44();
    m.scale((mirror.checked ? -1 : 1) * (canvas.height / canvas.width), 1);
    m.multiplyByMatrix(avatar.getModelMatrix());
    const renderer = avatar.getRenderer();
    renderer.setMvpMatrix(m);
    renderer.setRenderState(null, [0, 0, canvas.width, canvas.height]);
    renderer.drawModel('/generated/shaders/');

    ref.setTransform(reference.width / 700, 0, 0, reference.height / 900, 0, 0);
    ref.clearRect(0, 0, 700, 900);
    ref.save();
    if (mirror.checked) {
      ref.translate(700, 0);
      ref.scale(-1, 1);
    }
    if (view !== frames.portrait && fullArt.complete && fullArt.naturalWidth) {
      ref.drawImage(fullArt, (1121-470*1.93-view.left-600)*700/view.width,
        (1870-900*1.93-view.top)*900/view.height,916*1.93*700/view.width,1717*1.93*900/view.height);
      reference.dataset.frame = 'full-figure';
    } else if (view === frames.portrait && img.complete && img.naturalWidth) {
      ref.drawImage(img, view.left + 600, view.top, view.width, view.height, 0, 0, 700, 900);
      reference.dataset.frame = canvas.dataset.frame;
    }
    ref.restore();

    if (magnify.open) {
      if (followElbow && view === frames.portrait) {
        // Track the shared 416 px upper arm. Centre both crops on the
        // same point just below the joint, including when mirrored.
        const arm = snapshotLiveParams();
        const angle = arm.ParamArmRightUpperAngle * Math.PI / 180;
        const length = 416 * (1 - .38 * arm.ParamArmRightUpperDepth);
        const x = 856 + arm.ParamArmRightShoulderX - length*Math.sin(angle);
        const y = 824 + arm.ParamArmRightShoulderY + length*Math.cos(angle);
        focusX = (x - 600 - view.left) / view.width;
        if (mirror.checked) focusX = 1 - focusX;
        focusY = (y + 47 - view.top) / view.height;
      }
      const x = Math.max(0, Math.min(view.width-240, focusX * view.width - 120));
      const y = Math.max(0, Math.min(view.height-180, focusY * view.height - 90));
      for (const [src, ctx] of [
        [canvas, zoomNative],
        [reference, zoomSource],
      ] as const) {
        const scale = src.width / view.width;
        ctx.clearRect(0, 0, 480, 360);
        ctx.drawImage(src, x * scale, y * scale, 240 * scale, 180 * scale, 0, 0, 480, 360);
      }
      document.querySelector('#point')!.textContent =
        `模型座標 (${Math.round(view.left + 600 + view.width * (mirror.checked ? 1 - focusX : focusX))}, ${Math.round(view.top + view.height * focusY)})`;
    }
  }

  // Drive the same render path one frame at a time for offline capture.
  (window as any).v2Inspection = {
    loadBaked: async (a: string, b?: string) => {
      const entry = spec.FileReferences.Motions[b ? 'Transition_' + a + '__' + b : 'Gesture_' + a][0];
      const bytes = await (await fetch(directory + entry.File)).arrayBuffer();
      const motion = CubismMotion.create(bytes, bytes.byteLength, undefined, undefined, true);
      if (!motion) throw Error('Cubism motion 讀取失敗 ' + entry.File);
      motion.setEffectIds([], []);
      const playback = new CubismMotionQueueManager();
      playback.startMotion(motion, false);
      playback.doUpdateMotion(model, 0);
      return (seconds: number) => {
        playback.doUpdateMotion(model, seconds);
        model.update();
      };
    },
    beginRecording: (key: string) => {
      recording = true;
      mode = 'transition';
      deterministicFreeze = false;
      transition = null;
      stopRoute();
      currentPoseKey = key;
      currentState = pose(key);
      settled = t = mouth = 0;
      blinkClock = 1.6;
      clearOverrides();
      render(0);
    },
    beginDialogueRecording: (pcm: Float32Array, rate: number) => {
      if(!recording) throw Error('Call beginRecording first');
      const clip = new AudioBuffer({numberOfChannels:1,length:pcm.length,sampleRate:rate});
      clip.getChannelData(0).set(pcm);
      restorePlaying = playing;
      beginDemo(clip,false);
    },
    dialogueTick: (seconds: number, cut = false) => {
      if (!recording || !dialogue) throw Error('No dialogue recording');
      const delta = seconds-dialogue.clock;
      if (delta<0 || !Number.isFinite(delta)) throw Error('Invalid dialogue time');
      updateDemo(seconds);
      if (cut) demoEvent('interrupt');
      render(delta);
    },
    frameCount: () => renders,
    dialogueStatus: () => {
      const param=(id:string)=>model.getParameterValueById(avatar.ids.get(id));
      return { ...dialogue?.frame, active:!!dialogue, currentPoseKey, loads:Avatar.loads,
        turnNumber:dialogue?.session.turn, scheduled:!!dialogue?.source,
        mouth:param('ParamMouthOpenY'), thought:param('ParamMouthThink'),
        eye:param('ParamEyeLOpen'), tilt:param('ParamHeadTilt'),
        turn:param('ParamTorsoTurn'), flex:param('ParamArmRightFlex'),
        brow:param('ParamBrowLY'), gaze:param('ParamEyeBallX') };
    },
    advance: (dt: number, pcm?: Float32Array) => {
      if (!recording) throw new Error('Call beginRecording first');
      render(dt, pcm && rmsToMouth(pcm));
    },
    setPoseInstant: (poseKey: string) => {
      mode = 'transition';
      deterministicFreeze = true;
      transition = null;
      clearOverrides();
      currentPoseKey = poseKey;
      currentState = pose(poseKey);
      for (const [k, v] of Object.entries(currentState)) avatar.set(k, v);
      model.update();
    },
    setParams: (map: Record<string, number>) => {
      deterministicFreeze = true;
      for (const [k, v] of Object.entries(map)) overrides.set(k, v);
    },
    clearOverrides,
    transitionTo,
    duration: (a: string, b: string) => planMove(pose(a), pose(b)).duration,
    setTransitionProgress: (fromKey: string, toKey: string, rawT: number) => {
      mode = 'transition';
      deterministicFreeze = true;
      transition = null;
      clearOverrides();
      const move = planMove(pose(fromKey), pose(toKey));
      currentState = sampleMove(move, rawT * move.duration);
      for (const [k,v] of Object.entries(currentState)) avatar.set(k,v);
      model.update();
    },
    snapshot: (topology = false) => {
      const renderOrders = model.getRenderOrders();
      return {
        currentPoseKey, elapsed: transition?.elapsed,
        loads: Avatar.loads,
        canvasInfo: model.getModel().canvasinfo,
        params: Object.fromEntries([...avatar.ids].map(([k, id]) => [k, model.getParameterValueById(id)])),
        meshes: Object.fromEntries(
          Array.from({ length: model.getDrawableCount() }, (_, i) => [
            model.getDrawableId(i).getString(),
            {
              opacity: model.getDrawableOpacity(i),
              indices: topology ? Array.from(model.getDrawableVertexIndices(i)) : undefined,
              drawOrder: model.getModel().drawables.drawOrders[i],
              renderOrder: renderOrders[i],
              maskIds: Array.from(model.getModel().drawables.masks[i] || [], (j:number) => model.getDrawableId(j).getString()),
              vertices: Array.from(model.getDrawableVertices(i)),
            },
          ])
        ),
      };
    },
  };

  requestAnimationFrame(draw);
}

run().catch((e) => {
  showFailure('模型載入失敗。'+String(e),true);
  console.error(e);
});
