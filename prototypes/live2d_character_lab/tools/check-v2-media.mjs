// Exercise the shipped media controls, including switching audio drivers.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {preview} from 'vite';
import {writeFile} from 'node:fs/promises';

const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
const server=await preview({configFile:false,build:{outDir:process.env.LAB_DIST||'dist'},preview:{host:'127.0.0.1',port:0,open:false}});
try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/v2-anatomy.html');
  await page.waitForFunction(()=>window.v2Inspection);
  await page.selectOption('#fps','30');
  await page.selectOption('#scenario','fast');
  await page.click('#pose-buttons button:nth-of-type(5)');
  const result=await page.evaluate(async()=>{
    const audio=document.querySelector('#audio'), v=window.v2Inspection;
    const next=()=>new Promise(ok=>requestAnimationFrame(ok));
    const state=()=>v.dialogueStatus();
    async function waitFor(condition){
      const deadline=performance.now()+6000;
      while(!condition()){
        if(performance.now()>deadline)throw Error('Timeout '+condition.toString());
        await next();
      }
    }
    const closures=[], openings=[];
    const speak=async label=>{
      await audio.play();
      await waitFor(()=>state().mouth>.45);
      openings.push({label,position:audio.currentTime,mouth:state().mouth});
    };
    const close=async(label,action)=>{
      const before=state().mouth;
      const t=performance.now();
      action();
      await waitFor(()=>state().mouth<.03);
      const elapsedMs=performance.now()-t;
      let peak=0;
      for(let i=0;i<12;i++){await next();peak=Math.max(peak,state().mouth)}
      closures.push({label,before,elapsedMs,peak});
    };
    let silentPeak=0;
    const start=performance.now();
    while(performance.now()-start<1400){await next();silentPeak=Math.max(silentPeak,state().mouth)}
    await speak('play');
    await close('pause',()=>audio.pause());
    const pausedAt=audio.currentTime;
    await speak('resume');
    await close('mute',()=>{audio.muted=true});
    audio.muted=false;
    await speak('unmute');
    await close('volume zero',()=>{audio.volume=0});
    audio.volume=1;
    await speak('restore volume');
    await close('seek to trailing silence',()=>{audio.currentTime=audio.duration-.25});
    await waitFor(()=>audio.ended);
    await speak('replay');
    await close('replace source',()=>{
      audio.src='/generated/audio/demo.wav?old';
      audio.load();
      audio.src='/generated/audio/demo.wav?latest';
      audio.load();
    });
    await speak('replacement');
    const button=document.querySelector('#dialogue-start');
    await close('player to dialogue',()=>button.click());
    const pausedDuringDialogue=audio.paused;
    await waitFor(()=>state().active && state().speech>.1 && state().mouth>.45);
    await speak('dialogue to player');
    await waitFor(()=>!state().active && !state().scheduled && state().mouth>.45);
    await close('stop',()=>{audio.pause();audio.currentTime=0});
    document.querySelector('#pose-buttons button:nth-of-type(3)').click();
    await waitFor(()=>state().thought>.99);
    await speak('thinking pose');
    const talking=state();
    audio.pause();
    await waitFor(()=>state().mouth<.03 && state().thought>.99);
    return {silentPeak,pausedAt,pausedDuringDialogue,closures,openings,talking,final:state(),
      bundle:document.querySelector('script[type=module]').src.split('/').pop()};
  });
  const report={...result,errors,browser:browser.version()};
  await writeFile('reports/v2-r25/media-controls.json',JSON.stringify(report,null,2)+'\n');
  console.log(result.closures.map(c=>[c.label,Math.round(c.elapsedMs),c.peak.toFixed(3)]));
  assert.ok(result.silentPeak<.01 && result.pausedDuringDialogue && !result.final.active);
  assert.ok(result.openings[1].position>=result.pausedAt);
  assert.ok(result.final.loads===1 && !result.final.scheduled);
  assert.deepEqual(errors,[]);
  assert.ok(result.talking.thought===0,'Thinking mouth covers player speech');
  for(const c of result.closures)assert.ok(c.before>.4 && c.elapsedMs<=150 && c.peak<.03,c.label);
}finally{
  await server.close();
  await browser.close();
}
