// Run in fresh profiles against a relocated, unpacked copy, with network disabled.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {resolve,relative} from 'node:path';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const dir=resolve(process.argv[2]),reports='reports/v2-r25/';
const summary=JSON.parse(await readFile(reports+'review-package.json'));
assert.ok(relative(process.cwd(),dir).startsWith('..'));
const file=n=>pathToFileURL(resolve(dir,n)).href;
const unpacked=JSON.parse(await readFile(resolve(dir,'manifest.json')));
assert.equal(unpacked.fingerprint,summary.fingerprint);
for(const [name,sha] of Object.entries(summary.files)){
  const bytes=await readFile(resolve(dir,name));
  assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
}
const runs=[];
for(const channel of ['msedge','chrome']){
  const browser=await chromium.launch({channel,args:['--mute-audio']});
  try{
    const c=await browser.newContext({offline:true,acceptDownloads:true,viewport:{width:1366,height:820}});
    const errors=[],external=[];
    c.on('weberror',e=>errors.push(e.error().message));
    c.on('request',r=>{if(/^https?:/.test(r.url()))external.push(new URL(r.url()).host)});
    const p=await c.newPage();
    p.setDefaultTimeout(12000);
    await p.goto(file('review.html'));
    const ready=()=>p.waitForFunction(()=>document.querySelector('video').readyState>=2 && document.querySelector('#art').naturalWidth>0);
    await ready();
    const clips=[];
    for(let i=0;i<5;i++){
      await p.locator('nav button').nth(i).click();
      await ready();
      const clip=await p.evaluate(async()=>{
        const v=document.querySelector('video');
        await v.play();
        await new Promise(r=>setTimeout(r,380));
        v.pause();
        const height=v.getBoundingClientRect().height;
        const offset=document.querySelector('#crop').getBoundingClientRect().top-v.getBoundingClientRect().top;
        return {duration:v.duration,playhead:v.currentTime,height,offset,width:v.videoWidth};
      });
      assert.ok(clip.playhead>0 && Math.abs(clip.offset)<1 && clip.width===700);
      clips.push(clip);
    }
    for (const [index,frame] of [248,226,250,53,55,32,79,499,12,172,654,135].entries()){
      await p.locator('#focus button').nth(index).click();
      await p.waitForFunction(n=>{
        const v=document.querySelector('video');
        return v.readyState>=2 && !v.seeking && v.paused && Math.floor(v.currentTime*24)===n;
      },frame);
    }
    await p.locator('nav button').first().click();
    await ready();
    await p.evaluate(()=>document.querySelector('video').currentTime=12);
    await p.waitForFunction(()=>!document.querySelector('video').seeking);
    await p.click('#next');
    assert.equal(await p.locator('#stamp').textContent(),'00:12:01');
    await p.click('#prev');
    assert.equal(await p.locator('#stamp').textContent(),'00:12:00');
    await p.waitForFunction(()=>document.querySelector('#art').src.endsWith('/speaking_1.png'));
    await p.click('#compare');
    assert.ok(await p.isHidden('#reference'));
    await p.click('#compare');
    await p.selectOption('#speed','.5');
    assert.equal(await p.locator('video').evaluate(v=>v.playbackRate),.5);
    await p.click('#mark');
    await p.fill('#text','自動測試用標記，非使用者意見');
    await p.click('#add');
    await p.locator('#scores button').first().click();
    assert.equal(await p.inputValue('#decision'),'');
    await p.selectOption('#decision','修正後再看');
    await p.reload();
    await ready();
    await p.locator('#notes button').first().click();
    await p.waitForFunction(()=>document.querySelector('#stamp').textContent==='00:12:00');
    const downloadPromise=p.waitForEvent('download');
    await p.click('#export');
    const downloaded=JSON.parse(await readFile(await (await downloadPromise).path(),'utf8'));
    assert.equal(downloaded.decision,'修正後再看');
    await p.selectOption('#decision','');
    assert.equal(downloaded.notes[0].frame,288);
    assert.equal(downloaded.notes[0].file,'dialogue.mp4');
    assert.equal(downloaded.fingerprint,summary.fingerprint);
    assert.equal(downloaded.scores['角色相似度'],1);
    await p.click('#notes .note button:last-child');
    await p.locator('#scores button').first().click();
    assert.equal(await p.locator('#progress').textContent(),'0 / 6');
    await p.setViewportSize({width:390,height:780});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.setViewportSize({width:1366,height:820});
    const popup=c.waitForEvent('page');
    await p.click('header a');
    const live=await popup;
    live.setDefaultTimeout(18000);
    await live.waitForFunction(()=>!!window.v2Inspection && window.v2Inspection.frameCount()>20);
    assert.equal(live.url(),file('Sophia.html'));
    const refs=await live.locator('#frame').evaluate(el=>Array.from(el.options,o=>o.value).filter(Boolean));
    assert.equal(refs.length,30);
    for(const ref of refs){
      await live.selectOption('#frame',ref);
      await live.waitForFunction(k=>document.querySelector('#reference').dataset.frame===k,ref);
    }
    await live.selectOption('#framing','full');
    await live.waitForFunction(()=>document.querySelector('#reference').dataset.frame==='full-figure');
    await live.selectOption('#framing','portrait');
    await live.click('#pose-buttons button:first-of-type');
    await live.selectOption('#scenario','fast');
    await live.click('#dialogue-start');
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().speech>.1 && window.v2Inspection.dialogueStatus().mouth>.2);
    await live.click('#interrupt');
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().cut && window.v2Inspection.dialogueStatus().mouth<.01);
    await live.click('#reply-now');
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().turnNumber===2 && window.v2Inspection.dialogueStatus().mouth>.2);
    await live.click('#dialogue-start');
    await live.click('#explain');
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().currentPoseKey==='sending_1');
    await live.selectOption('#expression','curious');
    await live.click('#explain');
    await live.selectOption('#expression','auto');
    await live.evaluate(()=>document.querySelector('#audio').play());
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().mouth>.25);
    await live.evaluate(()=>document.querySelector('#audio').pause());
    await live.waitForFunction(()=>window.v2Inspection.dialogueStatus().mouth<.01);
    assert.ok(await live.isHidden('#viewer-error'));
    const scene=await live.evaluate(()=>{
      const gl=document.querySelector('#native').getContext('webgl2'),pixel=new Uint8Array(4);
      gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
      return {loads:window.v2Inspection.dialogueStatus().loads,alpha:pixel[3]};
    });
    assert.ok(scene.loads===1 && scene.alpha>200);
    assert.deepEqual(errors,[]);
    assert.deepEqual(external,[]);
    runs.push({channel,version:browser.version(),offline:true,references:refs.length,clips,scene,errors,external,
      reviewRoundTrip:true,dialogueInterruptAndReply:true});
    console.log(channel,browser.version(),clips.length,refs.length,scene);
  }finally{await browser.close()}
}
await writeFile(reports+'offline-check.json',JSON.stringify({fingerprint:summary.fingerprint,zip:summary.zipSha256,runs},null,2)+'\n');
