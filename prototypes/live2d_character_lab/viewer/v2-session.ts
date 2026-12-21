import {Avatar} from './avatar';
import {bindCurl} from './v2-finger-curl.mjs';
import {CubismMatrix44} from '@cubism/math/cubismmatrix44';
import {ease, eyelid, listeningArm} from './v2-motion.mjs';
import {planMove, sampleMove} from './v2-session-hands.mjs';
import {approachMouth, rmsToMouth} from './v2-voice.mjs';

const canvas = document.querySelector('canvas')!;
const gestures = ['speaking_1', 'speaking_3', 'speaking_7', 'speaking_3'];
const poses: Record<string, string> = {
  IDLE_LISTEN: 'idle_listen_1', COLLECTING: 'collecting_1', SENDING: 'sending_1',
  HOT_LISTEN: 'hot_listen_1', SPEAKING: gestures[0],
};
const notify = (path: string) => fetch(path, {method:'POST'}).catch(() => {});
let failed = false;
function fail(reason: unknown) {
  console.error(reason);
  if (!failed) void notify('/failed');
  failed = true;
}
canvas.addEventListener('webglcontextlost', fail);
window.addEventListener('contextmenu', event => event.preventDefault());

async function start() {
  const options = await fetch('/viewport.json').then(r => r.json());
  const context = () => canvas.getContext('webgl2', {alpha:true, premultipliedAlpha:true});
  let gl = context();
  for (let retry = 0; !gl && retry < 3; retry++) {
    await new Promise(resolve => setTimeout(resolve, 400));
    gl = context();
  }
  if (!gl) throw Error('WebGL2');
  const [avatar, presets] = await Promise.all([
    Avatar.open('/model.json', gl, canvas),
    fetch('/pose-presets.json').then(r => r.json()),
  ]);
  // The old stage centers a 2236x2024 foreground on the 2109x1909 background.
  // Its x=600 is the Cubism origin. A negative UI offset moves the art down.
  avatar.sourceViewport({left:64-600, top:58+options.offset, width:2109, height:1909});
  const pose = (key: string) => ({...presets[key].arm, ...presets[key].face, ParamBreath:0});
  let key = poses.IDLE_LISTEN, current = pose(key), move: ReturnType<typeof planMove> | null = null;
  let state = '', epoch = '', rms = 0, paused = false, mouth = 0;
  let elapsed = 0, clock = 0, blink = 2.8, gesture = 0, lastEvent = 0;
  function transition(next: string) {
    key = next;
    move = planMove(current, pose(key));
    elapsed = 0;
  }
  const events = new EventSource('/events');
  events.onmessage = e => {
    const msg = JSON.parse(e.data);
    lastEvent = performance.now();
    if (epoch !== msg.epoch || msg.state !== state || msg.paused) mouth = 0;
    if (msg.state !== state && poses[msg.state]) {
      gesture = 0;
      if (poses[msg.state] !== key) transition(poses[msg.state]);
      state = msg.state;
    }
    epoch = msg.epoch;
    paused = msg.paused;
    rms = msg.rms;
  };
  events.onerror = () => { rms = mouth = 0; };
  function animate(dt: number) {
    clock += dt;
    elapsed += dt;
    const hold = key === 'speaking_7' ? 3.25 : 2.65;
    if (!move && state === 'SPEAKING' && elapsed >= hold) {
      gesture = (gesture + 1) % gestures.length;
      transition(gestures[gesture]);
    }
    if (move) {
      current = sampleMove(move, elapsed);
      if (elapsed >= move.duration) {
        if (move.blink) blink = 3.6;
        move = null;
        elapsed = 0;
      }
    } else {
      current = pose(key);
      const relaxed = presets[key].relaxedArm;
      if (relaxed) Object.assign(current, listeningArm(current, relaxed, elapsed));
      const gain = ease(elapsed, 0, .42);
      const breath = gain * (.5 - .5 * Math.cos(clock * 1.55 + .22 * Math.sin(clock * .67)));
      const chin = current.ParamArmRightHandShape === 2;
      current.ParamBreath = breath;
      current.ParamHeadTilt += gain * (chin ? .21 : .58) * Math.sin(clock * .91);
      current.ParamAngleX += gain * .48 * Math.sin(clock * 1.04);
      current.ParamAngleY += .66 * breath;
      for (const side of ['Right','Left']) current['ParamArm'+side+'ShoulderY'] -= (chin ? .65 : 1.8) * breath;
      if (key === 'speaking_1' || key === 'speaking_7') {
        current.ParamArmRightElbowAngle -= .84 * breath;
        current.ParamArmRightWristAngle += gain * 1.25 * Math.sin(clock * 1.64);
        current[key === 'speaking_1' ? 'ParamArmRightIndexCurl' : 'ParamArmRightFlex'] += .25 * breath;
      }
      const cycle = clock % 5.9;
      const glance = gain * (ease(cycle,1.1,1.24) - ease(cycle,1.97,2.16));
      current.ParamEyeBallX -= .11 * glance;
      current.ParamEyeBallY -= .042 * glance;
      if (current.ParamEyeLOpen > .7 && current.ParamEyeROpen > .7) {
        blink -= dt;
        if (blink < -.202) blink = 3.2 + (Math.sin(clock * 7.3) + 1) * 1.1;
        if (blink <= 0) {
          current.ParamEyeLOpen *= eyelid(-blink);
          current.ParamEyeROpen *= eyelid(-blink);
        }
      }
    }
    if (state === 'SPEAKING') {
      mouth = approachMouth(mouth, rmsToMouth([rms]), dt);
      current.ParamMouthThink = 0;
      current.ParamMouthOpenY = mouth;
    } else {
      current.ParamMouthOpenY = presets.collecting_1.face.ParamMouthOpenY * ease(current.ParamTorsoTurn, .72, 1);
    }
    for (const [id, value] of Object.entries(current)) avatar.set(id, Number(value));
    avatar.getModel().update();
  }

  const fingers = bindCurl(avatar.getModel());
  const renderer = avatar.getRenderer();
  const matrix = new CubismMatrix44();
  let last = 0, nextFrame = 0, heartbeat = 0, ready = false;
  const pixel = new Uint8Array(4);
  function frame(now: number) {
    if (failed) return;
    if ((paused && ready) || !state || now + 1 < nextFrame) return void requestAnimationFrame(frame);
    try {
      // Keep a 30 Hz clock across monitor refresh rates. After a stall skip
      // missed deadlines instead of drawing several catch-up frames.
      const period = 1000 / 30;
      nextFrame = nextFrame && now - nextFrame < period / 2 ? nextFrame + period : now + period;
      if (now - lastEvent > 1400) rms = mouth = 0;
      const w = Math.min(2109, Math.max(1, Math.round(canvas.clientWidth * devicePixelRatio)));
      const h = Math.max(1, Math.round(w * 1909 / 2109));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      animate(Math.min(.1, (now - last) / 1000));
      last = now;
      gl!.viewport(0,0,w,h);
      gl!.clearColor(0,0,0,0);
      gl!.clear(gl!.COLOR_BUFFER_BIT | gl!.DEPTH_BUFFER_BIT);
      matrix.loadIdentity();
      matrix.scale(h/w, 1);
      matrix.multiplyByMatrix(avatar.getModelMatrix());
      renderer.setMvpMatrix(matrix);
      renderer.setRenderState(null, [0,0,w,h]);
      const restore = fingers(current, current.fingerBend);
      try { renderer.drawModel('/shaders/'); } finally { restore?.(); }
      if (!ready) {
        // Cubism loads its shaders asynchronously. Wait for an opaque torso.
        gl!.readPixels(w >> 1, h >> 1, 1, 1, gl!.RGBA, gl!.UNSIGNED_BYTE, pixel);
        ready = pixel[3] > 0;
      }
      if (ready && (!heartbeat || now - heartbeat >= 1000) && now - lastEvent < 2500) {
        heartbeat = now;
        void notify('/ready');
      }
      requestAnimationFrame(frame);
    } catch (error) { fail(error); }
  }
  requestAnimationFrame(frame);
}
start().catch(fail);
