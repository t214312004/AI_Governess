// Offline capture of the live viewer, including breathing, interruptions,
// blinks and the production mouth filter. Each simulation step is 1/24 s.
import { chromium } from 'playwright';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { tour } from '../viewer/v2-motion.mjs';

const mode = process.argv[2] || 'demo';
const fps = 24;
const base = process.env.LAB_URL || 'http://127.0.0.1:5199';
const outDir = process.env.VIDEO_FRAMES_DIR || path.resolve('.cache/v2-video-frames');
await mkdir(outDir, {recursive:true});
const snapshot = process.env.V2_SNAPSHOT;
const presets = JSON.parse(await readFile(path.join(snapshot||'','models/v2-anatomy/pose-presets.json'), 'utf8'));
const keys = Object.keys(presets);
const demo = ['idle_listen_1', 'collecting_1', 'sending_1', 'hot_listen_1',
  'speaking_1', 'speaking_3', 'speaking_7', 'speaking_3', 'speaking_1',
  'collecting_1', 'hot_listen_1', 'idle_listen_1'];
const speech = Array.from({length: 26}, (_,i) => ['speaking_1', 'speaking_3', 'speaking_7', 'speaking_3'][i % 4]);
const route = mode === 'speech' ? speech : mode === 'all' ? tour(keys, keys[0]) : demo;
const manifest = [];
const armTrack = [];
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage();
  // Replay a saved revision at exactly the same cadence as the live tour.
  if (snapshot) {
    await page.route('**/viewer/v2-motion.mjs*', r => r.fulfill({
      path:path.join(snapshot,'viewer/v2-motion.mjs'),contentType:'application/javascript'
    }));
    await page.route('**/generated/models/v2-anatomy/**', r => r.fulfill({
      path:path.join(snapshot,'models/v2-anatomy',new URL(r.request().url()).pathname.split('/v2-anatomy/')[1])
    }));
  }
  await page.goto(base + '/v2-anatomy.html'+(mode==='full'?'?view=full':''));
  await page.waitForFunction(() => !!window.v2Inspection);
  // Wait for shader compilation before freezing the live render clock.
  await page.waitForFunction(()=>{
    const gl=document.querySelector('#native').getContext('webgl2');
    const px=new Uint8Array(4);
    gl.readPixels(350,location.search.includes('full')?760:700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);
    return px[3]>200;
  });
  if(mode==='full')await page.click('#balance');
  const seconds = await page.evaluate(async key => {
    const raw = await (await fetch('/generated/audio/demo.wav')).arrayBuffer();
    const ctx = new OfflineAudioContext(1, 1, 22050);
    const clip = await ctx.decodeAudioData(raw);
    window.pcm = clip.getChannelData(0);
    window.v2Inspection.beginRecording(key);
    return clip.duration;
  }, route[0]);
  // Embed the current sample. Drive the mouth from the preceding 24 fps interval.
  let offset = mode === 'speech' ? 0 : null;
  for (let i = 0; i < route.length; i++) {
    const key = route[i];
    const from = route[i-1];
    const duration = i === 0 ? 0 : await page.evaluate(([a,b]) => {
      const v = window.v2Inspection;
      v.transitionTo(b);
      return v.duration(a,b);
    }, [from,key]);
    const frames = Math.ceil(duration * fps);
    if (['demo','full'].includes(mode) && i === 4) offset = manifest.length + Math.round(frames * .6);
    const nod = ['demo','full'].includes(mode) && key==='sending_1';
    const count = mode === 'speech' ? 60 : frames + (mode === 'all' ? 4 : nod ? 62 :
      i === 1 && key === 'collecting_1' ? 117 : i >= 4 && i <= 8 ? 32 : 21);
    for (let j = 0; j < count && (mode !== 'speech' || manifest.length < fps * 60); j++) {
      if (nod && j === frames+4) await page.click('#thought');
      const n = manifest.length;
      const start = offset === null ? -1 : (n - offset) / fps;
      const sample = start < 0 || (mode !== 'speech' && start >= seconds) ? -1 : Math.floor((start * 22050) % Math.round(seconds * 22050));
      const {data,arm} = await page.evaluate(([dt,s,track]) => {
        let pcm;
        if (s >= 0) pcm = window.pcm.subarray(Math.max(0, s - Math.ceil(22050/24)), s);
        window.v2Inspection.advance(dt, pcm);
        const arm = track ? Object.fromEntries(Object.entries(window.v2Inspection.snapshot().params)
          .filter(([id])=>/^Param(Arm|TorsoTurn)/.test(id))) : null;
        return {data:document.querySelector('#native').toDataURL().split(',')[1],arm};
      }, [1/fps,sample,mode==='all']);
      const file = 'f_' + String(n).padStart(4,'0') + '.png';
      await writeFile(path.join(outDir,file),Buffer.from(data,'base64'));
      manifest.push({ file, label: j < frames ? from + ' -> ' + key : key, sample });
      if (arm) armTrack.push({file,path:j<frames ? from+'__'+key : null,arm});
    }
    if (mode === 'speech' && manifest.length >= fps * 60) break;
  }
  await writeFile(path.join(outDir,'manifest.json'),JSON.stringify(manifest,null,2));
  if (armTrack.length) await writeFile(path.join(outDir,'arm-track.json'),JSON.stringify(armTrack));
  console.log(mode, manifest.length, 'frames at', fps, 'fps');
} finally {
  await browser.close();
}
