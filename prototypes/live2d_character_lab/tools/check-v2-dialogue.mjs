import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';

const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try {
  const p=await browser.newPage({viewport:{width:1280,height:1024}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await p.waitForFunction(()=>!!window.v2Inspection);
  const play=()=>p.click('#dialogue-start');
  const snap=()=>p.evaluate(()=>window.v2Inspection.dialogueStatus());
  const wait=state=>p.waitForFunction(state=>window.v2Inspection.dialogueStatus().state===state,state,{timeout:16000});
  // Superseding a pending decode must not start an obsolete voice later.
  await p.evaluate(()=>{
    document.querySelector('#dialogue-start').click();
    document.querySelector('#dialogue-start').click();
    document.querySelector('#pose-buttons button:nth-of-type(2)').click();
  });
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().turn>.99);
  assert.equal((await snap()).active,false);
  await play();
  const trace=[];
  for(const state of ['IDLE_LISTEN','COLLECTING','SENDING','SPEAKING','HOT_LISTEN','IDLE_LISTEN']){
    await wait(state);
    trace.push(await snap());
    if(state==='SPEAKING'){
      await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().mouth>.2);
      assert.ok(await p.isEnabled('#interrupt'));
      trace.push(await snap());
    }
  }
  await p.waitForFunction(()=>!window.v2Inspection.dialogueStatus().active);
  assert.ok(await p.isDisabled('#interrupt'));
  await play();
  await p.waitForFunction(()=>{
    const f=window.v2Inspection.dialogueStatus();
    return f.speech>=3 && f.mouth>.2;
  },null,{timeout:19000});
  const before=await snap();
  const measurement=await p.evaluate(async ()=>{
    const start=performance.now();
    document.querySelector('#interrupt').click();
    const v=window.v2Inspection;
    let seen=v.dialogueStatus();
    while(seen.mouth>.01 && performance.now()-start<1500){
      await new Promise(resolve=>requestAnimationFrame(resolve));
      seen=v.dialogueStatus();
    }
    return {elapsedMs:performance.now()-start,seen};
  });
  assert.equal(measurement.seen.state,'COLLECTING');
  assert.ok(measurement.seen.mouth<=.01);
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().turn>.99);
  const after=await snap();
  assert.ok(after.cut && after.speech===null && after.loads===1);
  await p.click('#pose-buttons button');
  assert.equal((await snap()).active,false);
  await play();
  await wait('IDLE_LISTEN');
  await p.click('#hand-loop');
  assert.equal((await snap()).active,false);
  assert.equal(await p.getAttribute('#hand-loop','aria-pressed'),'true');
  await p.click('#hand-loop');
  assert.deepEqual(errors,[]);
  const report={trace,before,measurement,after,errors};
  await writeFile('reports/v2-r25/dialogue-live.json',JSON.stringify(report,null,2)+'\n');
  console.log('Web Audio clock, interruption, cancel and restart passed',measurement.elapsedMs,'ms to closed mouth');
} finally {await browser.close()}
