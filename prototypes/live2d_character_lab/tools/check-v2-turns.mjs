import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {observeAudio} from './v2-audio-probe.mjs';

const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
  const p=await browser.newPage({viewport:{width:1280,height:1080}});
  const errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  await observeAudio(p);
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await p.waitForFunction(()=>!!window.v2Inspection);
  const start=async name=>{
    await p.selectOption('#scenario',name);
    await p.click('#dialogue-start');
    await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().active);
  };
  const cuts=[];
  async function cutAt(where){
    await p.waitForFunction(where=>{
      const f=window.v2Inspection.dialogueStatus();
      if(where==='before')return f.state==='SPEAKING' && f.speech===null;
      if(where==='after')return f.state==='HOT_LISTEN';
      return f.speech>.4 && f.mouth>.2;
    },where,{timeout:16000});
    const cut=await p.evaluate(async()=>{
      const v=window.v2Inspection,before=v.dialogueStatus(),start=performance.now();
      document.querySelector('#interrupt').click();
      let after;
      do{
        await new Promise(resolve=>requestAnimationFrame(resolve));
        after=v.dialogueStatus();
      }while(after.mouth>.01 && performance.now()-start<1000);
      return {before,after,ms:performance.now()-start,usage:{...window.usage}};
    });
    console.log(where,cut.ms,cut.before.mouth,cut.after.mouth,cut.after.turn,cut.after.time);
    cuts.push(cut);
    assert.equal(cut.after.state,'COLLECTING');
    assert.ok(cut.after.cut && !cut.after.scheduled && cut.after.speech==null);
    assert.ok(cut.after.mouth<=.01 && cut.ms<150);
    assert.equal(cut.usage.connected,0);
  }
  await start('fast');
  for(const where of ['during','before','during']){
    await cutAt(where);
    // Stay in listening past the cancelled source's scheduled start.
    await p.waitForFunction(t=>window.v2Inspection.dialogueStatus().time>t+1,cuts.at(-1).after.time);
    const f=await p.evaluate(()=>window.v2Inspection.dialogueStatus());
    assert.ok(f.cut && !f.scheduled && f.state==='COLLECTING');
    await p.evaluate(()=>{
      const reply=document.querySelector('#reply-now');
      reply.click();
      reply.click();
    });
    const next=await p.evaluate(()=>window.v2Inspection.dialogueStatus());
    assert.ok(next.scheduled && !next.cut && next.turnNumber===cuts.length+1);
  }
  await cutAt('after');
  await p.waitForFunction(()=>!window.v2Inspection.dialogueStatus().active);
  await start('long');
  const wait=await p.evaluate(async()=>{
    const v=window.v2Inspection;
    let frames=0,first,last,maxMouth=0,nods=[],down=false;
    const deadline=performance.now()+70000;
    while(performance.now()<deadline){
      await new Promise(resolve=>requestAnimationFrame(resolve));
      const f=v.dialogueStatus();
      if(f.state==='SENDING'){
        if(f.speech!=null || !f.scheduled || f.loads!==1)throw Error('Unexpected playback');
        first??=f.time;
        last=f.time;
        maxMouth=Math.max(maxMouth,f.mouth);
        if(!down && f.tilt<-1 && f.eye<.05){nods.push(f.time);down=true}
        if(f.eye>.5)down=false;
        frames++;
      }
      if(f.speech>.1 && f.mouth>.15)return {first,last,frames,nods,maxMouth,speaking:f};
    }
    throw Error('No speech after long wait');
  });
  await p.waitForFunction(()=>!window.v2Inspection.dialogueStatus().active);
  const usage=await p.evaluate(()=>window.usage);
  const report={cuts,wait,usage,errors};
  await writeFile('reports/v2-r25/dialogue-events.json',JSON.stringify(report,null,2)+'\n');
  console.log(cuts.map(c=>c.ms),wait.last-wait.first,wait.maxMouth,wait.nods,usage);
  assert.ok(wait.last-wait.first>44.8 && wait.nods.length>=3 && wait.maxMouth<.01);
  assert.deepEqual(usage,{created:5,connected:0,maxConnected:1,decodes:1,contexts:1});
  assert.deepEqual(errors,[]);
}finally{await browser.close()}
