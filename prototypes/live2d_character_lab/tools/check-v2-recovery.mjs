// Exercise real loading failures in an isolated local preview, then restore
// the missing files and prove that the retry brings the viewer back.
import {chromium} from 'playwright';
import {preview} from 'vite';
import {writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const server=await preview({configFile:false,preview:{host:'127.0.0.1',port:0,open:false}});
const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
  const p=await browser.newPage(), errors=[], failures=[];
  p.on('pageerror',err=>{console.error('Fault after',failures.length,err.stack);errors.push(err.message)});
  const url='http://127.0.0.1:'+server.httpServer.address().port+'/v2-anatomy.html';
  const ready=async()=>{
    await p.waitForFunction(()=>window.v2Inspection && window.v2Inspection.frameCount()>10);
    assert.equal(await p.locator('#viewer-error').isVisible(),false);
  };
  const recover=async cause=>{
    await p.locator('#viewer-error').waitFor({state:'visible',timeout:8000});
    const message=await p.locator('#viewer-error span').innerText();
    failures.push({cause,message});
    await p.unrouteAll();
    await Promise.all([p.waitForEvent('load'),p.click('#viewer-error button')]);
    await ready();
  };
  for(const key of ['original.moc3','pose-presets.json']){
    await p.route('**/'+key,r=>r.fulfill({status:404,body:'missing'}));
    await p.goto(url);
    await recover(key);
  }
  await p.evaluate(()=>{
    const a=document.querySelector('#audio');
    a.src=URL.createObjectURL(new Blob(['broken'],{type:'audio/wav'}));
    a.play().catch(()=>{});
  });
  await recover('corrupt audio');
  await p.route('**/demo.wav',r=>r.fulfill({status:404,body:'missing'}));
  await p.click('#dialogue-start');
  await p.waitForFunction(()=>document.querySelector('#dialogue-note').textContent.includes('失敗'));
  assert.ok(await p.isEnabled('#dialogue-start'));
  await p.unrouteAll();
  await p.selectOption('#scenario','fast');
  await p.click('#dialogue-start');
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().scheduled);
  await p.evaluate(()=>document.querySelector('#native').getContext('webgl2')
    .getExtension('WEBGL_lose_context').loseContext());
  await p.locator('#viewer-error').waitFor();
  const lost=await p.evaluate(()=>window.v2Inspection.dialogueStatus());
  assert.ok(!lost.active && !lost.scheduled);
  await recover('context loss');

  // The actual browser controls whether its audio graph also suspends in
  // the background. Test the harder case with real audio and no render loop.
  await p.addInitScript(()=>{
    const raf=window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame=fn=>window.holdFrames
      ? window.held.push(fn) : raf(fn);
    window.held=[];
    window.resumeFrames=()=>{
      window.holdFrames=false;
      for(const fn of window.held.splice(0))raf(fn);
    };
  });
  await p.reload();
  await ready();
  await p.selectOption('#scenario','fast');
  await p.click('#dialogue-start');
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().speech>.5);
  const resume=await p.evaluate(async()=>{
    const v=window.v2Inspection;
    const before=v.dialogueStatus(),count=v.frameCount();
    window.holdFrames=true;
    await new Promise(r=>setTimeout(r,3700));
    const held=v.frameCount()-count;
    window.resumeFrames();
    while(v.frameCount()<=count+held)await new Promise(r=>requestAnimationFrame(r));
    return {before,held,after:v.dialogueStatus(),inMotion:v.snapshot().elapsed!=null};
  });
  assert.ok(resume.held<=1 && !resume.inMotion && resume.after.currentPoseKey==='speaking_3');
  assert.ok(resume.after.speech-resume.before.speech>3.3 && resume.after.loads===1);
  assert.deepEqual(errors,[]);
  await writeFile('reports/v2-r25/recovery.json',JSON.stringify({
    browser:browser.version(),failures,lost,resume,errors},null,2)+'\n');
  console.log(failures,resume.before.speech,resume.after.speech);
}finally{
  await browser.close();
  await server.close();
}
