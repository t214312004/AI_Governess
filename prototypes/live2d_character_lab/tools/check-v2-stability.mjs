import {observeAudio} from './v2-audio-probe.mjs';
// Real elapsed time on the production bundle. No clock substitution or
// shortened audio. Use --long for the separate half-hour endurance test.
import {chromium} from 'playwright';
import {preview} from 'vite';
import {mkdir,writeFile,readFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';

const dist=process.env.LAB_DIST||'dist';
const desktop=process.argv.includes('--desktop');
await mkdir('.cache',{recursive:true});
const long=process.argv.includes('--long');
const seconds=long?1800:300;
const name=(desktop?'desktop-':process.argv.includes('--candidate')?'candidate-':'')+(long?'endurance':'performance');
const report='reports/v2-anatomy/'+name+'.json';
const server=await preview({configFile:false,build:{outDir:dist},preview:{host:'127.0.0.1',port:0,open:false}});
const browser=await chromium.launch({channel:'msedge',headless:!desktop,args:[...(desktop?['--window-size=990,800']:[]),'--mute-audio','--enable-precise-memory-info']});
try{
  const p=await browser.newPage({viewport:desktop?null:{width:1280,height:1080}});
  if(desktop){
    // Do not accept Playwright's emulated tab focus as a desktop foreground run.
    const cdp=await p.context().newCDPSession(p);
    await cdp.send('Emulation.setFocusEmulationEnabled',{enabled:false});
  }
  const errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  p.on('crash',()=>errors.push('page crashed'));
  await observeAudio(p);
  await p.goto('http://127.0.0.1:'+server.httpServer.address().port+'/v2-anatomy.html');
  await p.waitForFunction(()=>!!window.v2Inspection);
  const bundle=await p.evaluate(()=>document.querySelector('script[type=module]').src.split('/').pop());
  const moc3=createHash('sha256').update(await readFile(dist+'/generated/models/v2-anatomy/original.moc3')).digest('hex');
  await p.selectOption('#scenario','fast');
  await p.selectOption('#fps','30');
  await p.click('#dialogue-start');
  await p.waitForFunction(()=>window.v2Inspection.dialogueStatus().active);
  await p.waitForFunction(()=>!window.v2Inspection.dialogueStatus().active);
  if(desktop)await p.evaluate(()=>{
    document.title='Sophia G4 | '+document.title;
    document.querySelector('#native').scrollIntoView({block:'center'});
  });
  const startedAt=new Date().toISOString();
  await p.exposeFunction('checkpoint',async data=>{
    await writeFile('.cache/'+name+'-progress.json',JSON.stringify(data));
  });
  const results=await p.evaluate(async seconds=>{
    const v=window.v2Inspection, button=document.querySelector('#dialogue-start');
    const gl=document.querySelector('#native').getContext('webgl2');
    const info=gl.getExtension('WEBGL_debug_renderer_info');
    const device={renderer:info && gl.getParameter(info.UNMASKED_RENDERER_WEBGL),
      dpiScale:devicePixelRatio,width:gl.drawingBufferWidth,height:gl.drawingBufferHeight};
    const intervals=[],rounds=[],windows=[];
    const canvas=document.querySelector('#native');
    device.viewport=[innerWidth,innerHeight];
    device.screen=[screen.width,screen.height];
    const focusEvents=[];
    const recordFocus=()=>focusEvents.push({ms:Math.round(performance.now()-started),
      hidden:document.hidden,focused:document.hasFocus()});
    const started=performance.now();
    window.addEventListener('blur',recordFocus);
    window.addEventListener('focus',recordFocus);
    document.addEventListener('visibilitychange',recordFocus);
    recordFocus();
    let block=0,firstIndex=0,unfocused=0,outOfView=0,background=0,lost=0;
    canvas.addEventListener('webglcontextlost',()=>lost++);
    let last=started, count=v.frameCount(), hidden=0, states=[],maxMouth=0,active=false;
    const begin=()=>{states=[];maxMouth=0;active=false;button.click()};
    const stats=(from=0)=>{
      const values=intervals.slice(from).sort((a,b)=>a-b);
      const pct=q=>+values[Math.max(0,Math.ceil(q*values.length)-1)].toFixed(2);
      return {frames:values.length,p50:pct(.5),p95:pct(.95),p99:pct(.99),max:pct(1),
        over40:values.filter(x=>x>40).length,over100:values.filter(x=>x>100).length};
    };
    begin();
    let lastCheckpoint=0;
    while(true){
      await new Promise(resolve=>requestAnimationFrame(resolve));
      const now=performance.now(),elapsed=(now-started)/1000;
      if(document.hidden){hidden++;background++}
      if(!document.hasFocus())unfocused++;
      if(v.frameCount()===count)continue;
      if(elapsed>=block+300){
        windows.push({from:block,to:block+300,hidden:background,unfocused,outOfView,
          stats:stats(firstIndex)});
        block+=300;
        firstIndex=intervals.length;
        background=unfocused=outOfView=0;
      }
      const rect=canvas.getBoundingClientRect();
      if(rect.bottom<=0 || rect.top>=innerHeight || rect.width===0)outOfView++;
      count=v.frameCount();
      if(elapsed<=seconds && last!==started)intervals.push(now-last);
      last=now;
      const f=v.dialogueStatus();
      if(f.active){
        active=true;
        if(f.state!==states.at(-1))states.push(f.state);
        if(f.speech!=null)maxMouth=Math.max(maxMouth,f.mouth);
      }else if(active){
        rounds.push({elapsed:+elapsed.toFixed(2),states,maxMouth,loads:f.loads,
          heapMB:performance.memory?.usedJSHeapSize/1048576, ...window.usage});
        if(elapsed>=seconds)break;
        begin();
      }
      if(elapsed-lastCheckpoint>=30){
        lastCheckpoint=elapsed;
        void window.checkpoint({elapsed,rounds:rounds.length,stats:stats(),usage:window.usage,hidden,unfocused,windows,heap:performance.memory?.usedJSHeapSize});
      }
      if(elapsed>seconds+30)throw Error('Playback stalled');
    }
    return {device,hidden,windows,focusEvents,lost,seconds,elapsed:(performance.now()-started)/1000,
      stats:stats(),rounds,usage:window.usage,contextLost:gl.isContextLost()};
  },seconds);
  const complete='IDLE_LISTEN,COLLECTING,SENDING,SPEAKING,HOT_LISTEN,IDLE_LISTEN';
  const stable=!errors.length && !results.hidden && !results.lost && !results.contextLost && results.rounds.length>=20 &&
    results.rounds.every(r=>r.states.join(',')===complete && r.maxMouth>.2 && r.loads===1 &&
      r.connected===0 && r.maxConnected===1 && r.decodes===1 && r.contexts===1);
  const foreground=desktop && results.windows.some(w=>!w.hidden && !w.unfocused && !w.outOfView &&
    !results.focusEvents.some(e=>e.ms>=w.from*1000 && e.ms<w.to*1000 && (e.hidden || !e.focused)) &&
    w.stats.frames>0 && w.stats.p95<=40);
  const summary={startedAt,bundle,moc3,foreground,browser:browser.version(),headless:!desktop,warmupRounds:1,mode:'fast',fps:30,
    ...results,errors,stable,p95Within40ms:results.stats.p95<=40};
  await writeFile(report,JSON.stringify(summary,null,2)+'\n');
  console.log(results.stats,results.rounds.length,results.usage,stable);
  assert.ok(stable);
  if(desktop)assert.ok(foreground,'No qualifying 5-minute desktop window');
}finally{
  await browser.close();
  await server.close();
}
