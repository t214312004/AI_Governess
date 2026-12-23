// Replay the same RMS and synthetic rAF times into both *built* bundles.
// The actual scene and Cubism Core run. This isolates the control signal;
// there is no hardware or compositor delay measurement in this check.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const root='reports/v2-r25/', out=root+'session3/', assets='../../ai_voice_assistant/assets/live2d/';
const meta=JSON.parse(await readFile(out+'native.json'));
const hash=buffer=>createHash('sha256').update(buffer).digest('hex');
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
const takes=[];
try{
 for(const [name,path] of [['A',out+'baseline/session.js'],['B',assets+'session.js']]){
   const js=await readFile(path);
   const source=JSON.parse(await readFile(root+(name==='A'?'session':'session3')+'/native.json'));
   assert.equal(hash(js),source.sessionSHA256);
   const p=await browser.newPage({viewport:{width:220,height:200}});
   const errors=[];
   p.on('pageerror',err=>errors.push(err.message));
   await p.addInitScript(()=>{
     globalThis.queue=[];
     globalThis.requestAnimationFrame=cb=>queue.push(cb);
     globalThis.EventSource=class {constructor(){globalThis.stream=this}};
   });
   await p.route('**/*',route=>{
     const url=new URL(route.request().url());
     if(url.host!=='localhost')return route.abort();
     const key=url.pathname.slice(1);
     if(key==='viewport.json')return route.fulfill({json:{offset:-100}});
     if(key==='ready')return route.fulfill({status:204});
     if(key==='failed'){errors.push('stage failed');return route.fulfill({status:204})}
     if(key==='background.png')return route.fulfill({path:out+key});
     if(key==='session.js')return route.fulfill({body:js,contentType:'text/javascript'});
     if(!key)return route.fulfill({contentType:'text/html',body:`<!doctype html>
       <canvas style="width:220px;height:199px"></canvas>
       <script src="/core.js"></script>
       <script>
       const Model=Live2DCubismCore.Model,original=Model.fromMoc;
       Model.fromMoc=function(...args){return window.model=original.apply(this,args)};
       </script><script src="/session.js"></script>`});
     return route.fulfill({path:assets+key});
   });
   await p.goto('http://localhost/');
   await p.waitForFunction(()=>window.model&&window.stream&&queue.length,{},{polling:30,timeout:12000});
   const data=await p.evaluate(async events=>{
     const values=[],par=model.parameters;
     const index=k=>par.ids.indexOf(k);
     const mouth=index('ParamMouthOpenY'),hand=index('ParamArmRightHandShape');
     if(mouth<0||hand<0)throw Error('missing parameter');
     let state='IDLE_LISTEN';
     for(let i=0;i<1050;i++){
       const t=i/30;
       while(events.length&&events[0][0]<=t)state=events.shift()[1];
       const voiced=(t>=9.77&&t<10.47)||(t>=11.12&&t<16.41)||(t>=17.135&&t<18.92)||(t>=27.315&&t<28.8);
       const rms=voiced?(.012+.115*(.5+.5*Math.sin(i*.78))):0;
       stream.onmessage({data:JSON.stringify({state,epoch:'test',rms,paused:false})});
       if(!queue.length)throw Error('frame loop stopped');
       queue.shift()(1000+i*1000/30);
       values.push([par.values[mouth],par.values[hand]]);
       if(i%15===0)await new Promise(done=>setTimeout(done,12));
     }
     return values;
   },meta.events.filter(([,kind])=>/^[A-Z_]+$/.test(kind)));
   assert.deepEqual(errors,[]);
   takes.push({name,hash:source.sessionSHA256,data});
   await p.close();
 }
 const [a,b]=takes.map(t=>t.data);
 const report={method:'synthetic shared input, 30 Hz, installed Core, no display/audio devices',
               frames:a.length,bundles:takes.map(t=>t.hash),
               mismatches:a.filter(([v],i)=>v!==b[i][0]).length,
               maxDifference:Math.max(...a.map(([v],i)=>Math.abs(v-b[i][0]))),
               handDiffFrames:a.filter(([,v],i)=>v!==b[i][1]).length,
               mouthRange:[Math.min(...a.map(r=>r[0])),Math.max(...a.map(r=>r[0]))]};
 console.log(report);
 assert.ok(report.handDiffFrames>0&&report.mouthRange[1]>.4);
 await writeFile(out+'clock.json',JSON.stringify({...report,takes},null,0));
 assert.equal(report.mismatches,0);
}finally{await browser.close()}
