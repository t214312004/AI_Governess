// Validate the packaged viewer with only its loopback origin available.
// Use the real animation clock for idle, then drive the same model at 30 fps
// for repeatable re-entry and redirection tests.
import {chromium} from 'playwright';
import {preview} from 'vite';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const server=await preview({configFile:false,build:{outDir:process.env.LAB_DIST||'dist'},
  preview:{host:'127.0.0.1',port:0,open:false}});
const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
const origin='http://127.0.0.1:'+server.httpServer.address().port;
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
try{
  const p=await browser.newPage({serviceWorkers:'block'});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin===origin || ['data:','blob:'].includes(url.protocol))return route.continue();
    errors.push('External request: '+url.origin);
    return route.abort();
  });
  await p.goto(origin+'/v2-anatomy.html');
  await p.waitForFunction(()=>!!window.v2Inspection);
  await p.selectOption('#fps','30');
  const idle=await p.evaluate(async ids=>{
    const v=window.v2Inspection;
    const start=performance.now(),first=v.frameCount();
    const samples=[];
    let last=-500,closed=false,blinks=0;
    while(performance.now()-start<60000){
      await new Promise(r=>requestAnimationFrame(r));
      const s=v.dialogueStatus(),ms=performance.now()-start;
      if(!closed && s.eye<.1){closed=true;blinks++}
      if(s.eye>.8)closed=false;
      if(ms-last<240)continue;
      last=ms;
      const shot=v.snapshot(),torso=shot.meshes[ids.Torso];
      const xs=torso.vertices.filter((_,i)=>i%2===0),ys=torso.vertices.filter((_,i)=>i%2===1);
      samples.push({ms,loads:s.loads,breath:shot.params.ParamBreath,mouth:s.mouth,
        width:Math.max(...xs)-Math.min(...xs),height:Math.max(...ys)-Math.min(...ys)});
    }
    const span=key=>{
      const a=samples.map(s=>s[key]);
      return {min:Math.min(...a),max:Math.max(...a)};
    };
    return {elapsedMs:performance.now()-start,frames:v.frameCount()-first,blinks,
      breath:span('breath'),width:span('width'),height:span('height'),samples};
  },ids);
  await p.click('#pose-buttons button:first-of-type');
  await p.evaluate(()=>document.querySelector('#audio').play());
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().mouth>.3);
  await p.evaluate(()=>document.querySelector('#audio').pause());
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().mouth<.01);
  const stress=await p.evaluate(ids=>{
    const v=window.v2Inspection, buttons=document.querySelectorAll('#pose-buttons button');
    const shape=[['01','03','05','08','09','11','13','14','15'],['02','04','07','10','12']];
    const elapsed=[], redirects=[];
    v.beginRecording('idle_listen_1');
    for(let j=0;j<10;j++){
      buttons[4].click();
      v.advance(1/30);
      elapsed.push(v.snapshot().elapsed);
    }
    const sequence=[1,2,5,3,0,4,6];
    let checked=0;
    for(let i=0;i<240;i++){
      if(i<150 && i%6===0){
        buttons[sequence[(i/6)%sequence.length]].click();
        redirects.push(v.dialogueStatus().currentPoseKey);
      }
      v.advance(1/30);
      const s=v.snapshot(),torso=s.meshes[ids.Torso];
      if(s.loads!==1 || Math.abs(torso.opacity-1)>1e-6)throw Error('Torso missing on '+i);
      for(const side of shape){
        const hands=side.map(n=>s.meshes[ids['Hand'+n]]).filter(m=>m.opacity>.001);
        if(hands.length!==1 || hands[0].opacity<.999)throw Error('Hand visibility on '+i);
      }
      if(i>=150 && s.currentPoseKey!==redirects.at(-1))throw Error('Old callback resumed');
      checked++;
    }
    return {elapsed,redirects,checked,settled:v.snapshot().elapsed==null,last:v.dialogueStatus(),
      bundle:document.querySelector('script[type=module]').src.split('/').pop()};
  },ids);
  await writeFile('reports/v2-anatomy/idle-redirects.json',JSON.stringify({idle,stress,errors})+'\n');
  console.log(idle.frames,idle.blinks,idle.breath,idle.width,idle.height,stress.checked,stress.settled);
  assert.ok(idle.blinks>5 && idle.breath.min<.05 && idle.breath.max>.95);
  assert.ok(idle.samples.every(s=>s.loads===1 && s.mouth<.01));
  for(const extent of [idle.width,idle.height])assert.ok(extent.max/extent.min<1.02);
  assert.ok(stress.elapsed.every((t,i)=>Math.abs(t-(i+1)/30)<1e-6));
  assert.ok(stress.settled && stress.redirects.length===25);
  assert.deepEqual(errors,[]);
}finally{
  await browser.close();
  await server.close();
}
