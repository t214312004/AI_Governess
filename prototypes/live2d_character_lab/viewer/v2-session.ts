import { Avatar } from './avatar';
import { CubismMatrix44 } from '@cubism/math/cubismmatrix44';
import { contemplateBlend, ease, eyelid, listeningArm } from './v2-motion.mjs';
import { createPhysics } from './v2-physics.mjs';
import { planMove, sampleMove } from './v2-session-hands.mjs';
import { approachMouth, rmsToMouth } from './v2-voice.mjs';

const canvas = document.querySelector('canvas')!;
const gestures = ['speaking_1', 'speaking_3', 'speaking_7', 'speaking_3'];
const poses: Record<string, string> = {
  IDLE_LISTEN: 'idle_listen_1',
  COLLECTING: 'collecting_1',
  SENDING: 'sending_1',
  HOT_LISTEN: 'hot_listen_1',
  SPEAKING: gestures[0],
};
const notify = (path: string) => fetch(path, { method: 'POST' }).catch(() => {});
let failed = false;
function fail(reason: unknown) {
  console.error(reason);
  if (!failed) void notify('/failed');
  failed = true;
}
canvas.addEventListener('webglcontextlost', fail);
window.addEventListener('contextmenu', (event) => event.preventDefault());

async function start() {
  const options = await fetch('/viewport.json').then((r) => r.json());
  const context = () => canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true });
  let gl = context();
  for (let retry = 0; !gl && retry < 3; retry++) {
    await new Promise((resolve) => setTimeout(resolve, 400));
    gl = context();
  }
  if (!gl) throw Error('WebGL2');
  const [avatar, presets] = await Promise.all([
    Avatar.open('/model.json', gl, canvas),
    fetch('/pose-presets.json').then((r) => r.json()),
  ]);
  avatar.sourceViewport({ left: 64 - 600, top: 58 + options.offset, width: 2109, height: 1909 });

  const physics = createPhysics();
  const pose = (key: string) => ({ ...presets[key].arm, ...presets[key].face, ParamBreath: 0 });
  let key = poses.IDLE_LISTEN;
  let current = pose(key);
  let move: ReturnType<typeof planMove> | null = null;
  let state = '', epoch = '', rms = 0, paused = false, mouth = 0;
  let elapsed = 0, clock = 0, blink = 2.8, gesture = 0, lastEvent = 0;

  function transition(next: string) {
    key = next;
    move = planMove(current, pose(key));
    elapsed = 0;
  }

  const events = new EventSource('/events');
  events.onmessage = (e) => {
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

  function blendFace(target: Record<string, number>, face: Record<string, number> | undefined, weight: number) {
    if (!face || weight <= 0.001) return;
    for (const [id, val] of Object.entries(face)) {
      if (id in target && typeof val === 'number') {
        target[id] = target[id] + (val - target[id]) * weight;
      }
    }
  }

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
      const gain = ease(elapsed, 0, 0.42);
      const breath = gain * (0.5 - 0.5 * Math.cos(clock * 1.55 + 0.22 * Math.sin(clock * 0.67)));
      const chin = current.ParamArmRightHandShape === 2;
      current.ParamBreath = breath;
      current.ParamHeadTilt += gain * (chin ? 0.24 : 0.62) * Math.sin(clock * 0.91);
      current.ParamAngleX += gain * 0.52 * Math.sin(clock * 1.04);
      current.ParamAngleY += 0.68 * breath;
      current.ParamBodyAngleZ = (current.ParamBodyAngleZ ?? 0) + gain * 0.35 * Math.sin(clock * 0.62);
      for (const side of ['Right', 'Left']) {
        current['ParamArm' + side + 'ShoulderY'] -= (chin ? 0.65 : 1.85) * breath;
      }

      // Rich state-specific acting on top of breathing & posture
      if (state === 'IDLE_LISTEN') {
        // Occasional gentle glance matching idle_listen_8 mood
        const c8 = clock % 9.2;
        const w8 = gain * (ease(c8, 3.6, 4.15) - ease(c8, 5.4, 6.25));
        if (presets.idle_listen_1?.altFace) {
          blendFace(current, presets.idle_listen_1.altFace, w8 * 0.65);
        } else {
          current.ParamAngleX += 2.2 * w8;
          current.ParamEyeBallX += 0.42 * w8;
          current.ParamHeadTilt -= 0.9 * w8;
        }
      } else if (state === 'COLLECTING') {
        // Attentive slight listening sway
        current.ParamAngleX += gain * 0.65 * Math.sin(clock * 0.84);
        current.ParamHeadTilt += gain * 0.55 * Math.cos(clock * 0.72);
      } else if (state === 'SENDING') {
        // Physiological human contemplation nod: gaze lowers first, head nods calmly,
        // and eyelids close/reopen at crisp human speed (150ms down / 180ms up)!
        // Use per-pose elapsed (not monotonic clock) so entering SENDING never starts mid-closure!
        const { head, gaze, eyeOpen } = contemplateBlend(elapsed);
        const wHead = gain * head;
        const wGaze = gain * gaze;
        const targetOpen = 1 - gain * (1 - eyeOpen);
        if (presets.sending_1?.thinkFace) {
          for (const [id, val] of Object.entries(presets.sending_1.thinkFace)) {
            if (!(id in current) || typeof val !== 'number') continue;
            if (id === 'ParamEyeLOpen' || id === 'ParamEyeROpen') continue;
            const w = (id.startsWith('ParamEyeBall') || id === 'ParamThoughtGaze') ? wGaze : wHead;
            current[id] = current[id] + (val - current[id]) * w;
          }
        } else {
          current.ParamAngleY -= 2.4 * wHead;
          current.ParamHeadTilt -= 1.8 * wHead;
        }
        // Subtle downward gaze lead right before lid closure prevents upward-gazing lower sclera!
        current.ParamEyeBallY = (current.ParamEyeBallY ?? 0) - 0.42 * wGaze;
        current.ParamEyeLOpen = Math.min(current.ParamEyeLOpen, targetOpen);
        current.ParamEyeROpen = Math.min(current.ParamEyeROpen, targetOpen);
      } else if (state === 'SPEAKING') {
        // Expressive micro-nods & organic speaking wrist/elbow cadence
        current.ParamAngleY += gain * 0.75 * Math.sin(clock * 2.15) * (0.45 + mouth * 0.55);
        if (key === 'speaking_1' || key === 'speaking_7') {
          current.ParamArmRightElbowAngle -= 0.95 * breath;
          current.ParamArmRightWristAngle += gain * 1.45 * Math.sin(clock * 1.64);
          current[key === 'speaking_1' ? 'ParamArmRightIndexCurl' : 'ParamArmRightFlex'] =
            Math.min(0.45, (current[key === 'speaking_1' ? 'ParamArmRightIndexCurl' : 'ParamArmRightFlex'] ?? 0) + 0.16 * breath);
        }
      } else if (state === 'HOT_LISTEN') {
        // Engaged focus with gentle lift & subtle gaze shift
        const ch = clock % 5.2;
        const glance = gain * (ease(ch, 1.4, 1.72) - ease(ch, 2.9, 3.35));
        current.ParamEyeBallX += 0.28 * glance;
        current.ParamAngleY += 0.45 * gain;
        current.ParamHeadTilt += gain * 0.42 * Math.sin(clock * 1.08);
      }

      // Subtle universal eye saccade
      const cycle = clock % 5.9;
      const glance = gain * (ease(cycle, 1.1, 1.24) - ease(cycle, 1.97, 2.16));
      current.ParamEyeBallX -= 0.11 * glance;
      current.ParamEyeBallY -= 0.042 * glance;

      // Natural randomized blink when eyes are open
      if (current.ParamEyeLOpen > 0.7 && current.ParamEyeROpen > 0.7) {
        blink -= dt;
        if (blink < -0.202) blink = 3.1 + (Math.sin(clock * 7.3) + 1) * 1.15;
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
      current.ParamMouthWidth = (current.ParamMouthWidth ?? 0) + 0.08 * Math.sin(clock * 4.2) * mouth;
      current.ParamMouthForm = (current.ParamMouthForm ?? 0) + 0.06 * Math.cos(clock * 3.1) * mouth;
    } else {
      current.ParamMouthOpenY = presets.collecting_1.face.ParamMouthOpenY * ease(current.ParamTorsoTurn, 0.72, 1);
    }

    // Step 2nd-order damped spring physics for hair & earrings every frame!
    const secondary = physics.step(dt, current);
    Object.assign(current, secondary);

    for (const [id, value] of Object.entries(current)) {
      if (Number.isFinite(value)) avatar.set(id, Number(value));
    }
    avatar.getModel().update();
  }

  const renderer = avatar.getRenderer();
  const matrix = new CubismMatrix44();
  let last = 0, nextFrame = 0, heartbeat = 0, ready = false;
  const pixel = new Uint8Array(4);

  function frame(now: number) {
    if (failed) return;
    if ((paused && ready) || !state || now + 1 < nextFrame) return void requestAnimationFrame(frame);
    try {
      // Smooth 60 FPS animation loop (skips missed deadlines rather than bursting)
      const period = 1000 / 60;
      nextFrame = nextFrame && now - nextFrame < period / 2 ? nextFrame + period : now + period;
      if (now - lastEvent > 1400) rms = mouth = 0;
      const w = Math.min(2109, Math.max(1, Math.round(canvas.clientWidth * devicePixelRatio)));
      const h = Math.max(1, Math.round(w * 1909 / 2109));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      animate(Math.min(0.05, last ? (now - last) / 1000 : period / 1000));
      last = now;
      gl!.viewport(0, 0, w, h);
      gl!.clearColor(0, 0, 0, 0);
      gl!.clear(gl!.COLOR_BUFFER_BIT | gl!.DEPTH_BUFFER_BIT);
      matrix.loadIdentity();
      matrix.scale(h / w, 1);
      matrix.multiplyByMatrix(avatar.getModelMatrix());
      renderer.setMvpMatrix(matrix);
      renderer.setRenderState(null, [0, 0, w, h]);
      renderer.drawModel('/shaders/');
      if (!ready) {
        gl!.readPixels(w >> 1, h >> 1, 1, 1, gl!.RGBA, gl!.UNSIGNED_BYTE, pixel);
        ready = pixel[3] > 0;
      }
      if (ready && (!heartbeat || now - heartbeat >= 1000) && now - lastEvent < 2500) {
        heartbeat = now;
        void notify('/ready');
      }
      requestAnimationFrame(frame);
    } catch (error) {
      fail(error);
    }
  }
  requestAnimationFrame(frame);
}
start().catch(fail);
