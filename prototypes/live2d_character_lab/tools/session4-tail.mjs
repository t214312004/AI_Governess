// Local-only offline replay. Requires tools/session4-tail.py to have run first.
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
import {approachMouth, rmsToMouth} from '../viewer/v2-voice.mjs';
const out='reports/v2-r25/session4-tail/',assets='../../ai_voice_assistant/assets/live2d/';
const inputs=JSON.parse(await readFile(out+'inputs.json'));
const hash=b=>createHash('sha256').update(b).digest('hex');
assert.equal(hash(await readFile(assets+'session.js')),inputs.stage4);
const manifest=JSON.parse(await readFile('reports/v2-r25/session4/manifest.json'));
assert.equal(hash(await readFile('viewer/v2-voice.mjs')),manifest.code['prototypes/live2d_character_lab/viewer/v2-voice.mjs']);
const rounded=x=>+x.toFixed(3);
function simulate(c,framePhase,pollPhase){
  let epoch='',mouth=0;
  const rows=[];
  for(let i=0;i<64;i++){
    const t=(i-6)*1000/30+framePhase;
    const poll=Math.floor((t-pollPhase)/9)*9+pollPhase;
    const [rms,key]=c.queries[poll-c.queryStartMs];
    if(key!==epoch)mouth=0;
    epoch=key;
    const target=rmsToMouth([rms]);
    mouth=approachMouth(mouth,target,1/30);
    rows.push({i,t,poll,rms,epoch,target,mouth});
  }
  const ref=c.cutMs??c.lastActiveEndMs;
  const last=rows.findLastIndex(r=>r.target>0);
  const at=rows.findLastIndex(r=>r.mouth>=.05);
  return {framePhase,pollPhase,ref,rows,firstQuietMs:rounded(rows[last+1].t-ref),
    below05Ms:rounded(rows[at+1].t-ref),levelAtLastPositive:rounded(rows[last].mouth),
    onset05Ms:rounded(rows.find(r=>r.mouth>=.05).t-c.onsetMs)};
}
const aggregate=v=>{const s=v.slice().sort((a,b)=>a-b);return [s[0],s[Math.floor(s.length/2)],s.at(-1)]};
const sweep={};
for(const [name,c] of Object.entries(inputs.cases)){
  const cases=[];
  for(let f=0;f<100;f++)for(let p=0;p<9;p++){
    const {rows,...r}=simulate(c,f/3,p);
    cases.push(r);
  }
  sweep[name]=cases;
  console.log(name,aggregate(cases.map(x=>x.below05Ms)),aggregate(cases.map(x=>x.firstQuietMs)));
}
const differences=sweep.full.map((r,i)=>rounded(r.below05Ms-sweep.withoutQuietTail[i].below05Ms));
console.log('tail effect',aggregate(differences),differences.filter(x=>x).length);
const full=sweep.full;
const indices=[0,225,450,675];
const cases=Object.entries(inputs.cases).flatMap(([name,c])=>indices.map(index=>({
  name,index,...simulate(c,full[index].framePhase,full[index].pollPhase)})));
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio','--disable-background-networking']});
try{
  const p=await browser.newPage({viewport:{width:1187,height:1074},serviceWorkers:'block'});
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
    if(!key)return route.fulfill({contentType:'text/html',body:`<!doctype html>
      <canvas style="width:1187px;height:1074px"></canvas>
      <script src="/core.js"></script>
      <script>
      const Model=Live2DCubismCore.Model,original=Model.fromMoc;
      Model.fromMoc=function(...args){return window.model=original.apply(this,args)};
      </script><script src="/session.js"></script>`});
    return route.fulfill({path:assets+key});
  });
  const data=[],sheets=[];
  for(const type of Object.keys(inputs.cases)){
  await p.goto('http://localhost/');
  await p.waitForFunction(()=>window.model&&window.stream&&queue.length,{},{polling:30,timeout:12000});
  const part=await p.evaluate(async cases=>{
    let tick=0;
    // The stale-SSE watchdog and requestAnimationFrame share the same clock.
    performance.now=()=>1000+tick*1000/30;
    const render=(r,state='SPEAKING')=>{
      stream.onmessage({data:JSON.stringify({state,epoch:r.epoch,rms:r.rms,paused:false})});
      queue.shift()(1000+(tick++)*1000/30);
    };
    const par=model.parameters,idx=par.ids.indexOf('ParamMouthOpenY');
    const stage=document.querySelector('canvas');
    const canvas=document.createElement('canvas');canvas.width=69;canvas.height=38;
    const g=canvas.getContext('2d',{willReadFrequently:true});
    const sheet=document.createElement('canvas');sheet.width=1420;sheet.height=638;
    const ctx=sheet.getContext('2d');
    ctx.fillStyle='#102331';ctx.fillRect(0,0,sheet.width,sheet.height);
    const text=(s,x,y,size=18,color='#eaf4ff')=>{
      ctx.fillStyle=color;ctx.font='bold '+size+'px Segoe UI,Microsoft JhengHei';ctx.fillText(s,x,y);
    };
    text('r25.04  /  同句英文離線重播　　時間為繪製時刻，未加螢幕延遲',20,36,24);
    const data=[];
    for(const test of cases){
      const silent={rms:0,epoch:'pre'};
      for(let i=0;i<32;i++){
        render(silent,'IDLE_LISTEN');
        if(i%8===0)await new Promise(resolve=>setTimeout(resolve,18));
      }
      for(let i=0;i<24;i++)render(silent);
      const {index,name,rows,ref}=test;
      const y=60+['full','withoutQuietTail','interrupt'].indexOf(name)*187;
      const show=index===(name==='interrupt'?225:675);
      if(show)text(({full:'A　保留尾音',withoutQuietTail:'B　僅移除最後有聲塊之後的低能量尾音',interrupt:'C　同一句中途打斷'})[name]+
        (name==='interrupt'?'　／　相對打斷指令':'　／　相對最後有聲塊末端'),20,y+18,19,'#86e9da');
      for(const r of rows){
        render(r);
        const value=par.values[idx];
        if(Math.abs(value-r.mouth)>1e-5)throw Error('envelope mismatch '+[r.t,value,r.mouth]);
        const dt=r.t-ref;
        if((dt>=-110&&dt<=270)||Math.abs(r.t)<100){
          g.drawImage(stage,555,330,69,38,0,0,69,38);
          const rgba=g.getImageData(0,0,69,38).data;
          let dark=0;
          for(let k=0;k<rgba.length;k+=4){
            if(rgba[k+3]<250)throw Error('mouth ROI outside face');
            if(Math.round(16+(65.481*rgba[k]+128.553*rgba[k+1]+24.966*rgba[k+2])/255)<168)dark++;
          }
          r.dark=dark;r.drawn=value;
          if(show&&dt>=-65&&dt<201.6667){
            const x=20+173*Math.floor((dt+65)*.03);
            text((dt>0?'+':'')+dt.toFixed(1)+' ms',x,y+45,16);
            ctx.drawImage(canvas,x,y+53,152,84);
            text(value.toFixed(3)+'   /   '+dark+' px',x,y+159,16,dark<77?'#9ff2c0':'#ffcf85');
          }
        }
        if(r.i%15===0)await new Promise(resolve=>setTimeout(resolve,1));
      }
      const last=rows.findLastIndex(r=>r.t>=ref-110&&r.dark>=77);
      const onset=rows.find(r=>Math.abs(r.t)<100&&r.dark>=77);
      if(!onset||last<0||!(rows[last+1].dark<77))throw Error('missing pixel crossings');
      data.push({...test,pixelOnsetMs:onset.t,pixelClosedMs:rows[last+1].t-ref});
    }
    text('每格下方為 ParamMouthOpenY  /  嘴部暗像素數。綠字代表低於原判準 77 px。',20,627,16);
    return {data,sheet:sheet.toDataURL().split(',')[1]};
  },cases.filter(c=>c.name===type));
  data.push(...part.data);
  sheets.push(part.sheet);
  }
  const sheet=await p.evaluate(async sheets=>{
    const c=document.createElement('canvas');c.width=1420;c.height=638;
    for(const [i,src] of sheets.entries()){
      const img=new Image();img.src='data:image/png;base64,'+src;await img.decode();
      const y=i===0?0:60+i*187, h=i===0?247:i===1?187:204;
      c.getContext('2d').drawImage(img,0,y,c.width,h,0,y,c.width,h);
    }
    return c.toDataURL().split(',')[1];
  },sheets);
  assert.deepEqual(errors,[]);
  assert.deepEqual(sweep.full.map(r=>r.onset05Ms),sweep.withoutQuietTail.map(r=>r.onset05Ms));
  for(const index of indices){
    const pair=data.filter(t=>t.index===index);
    const onsets=pair.map(t=>t.rows.filter(r=>Math.abs(r.t)<100).map(r=>[r.drawn,r.dark]));
    for(const onset of onsets)assert.deepEqual(onset,onsets[0]);
    for(const r of pair.slice(0,2))assert.ok(r.pixelClosedMs<r.below05Ms);
    assert.ok(pair[2].rows.filter(r=>r.t>=pair[2].ref+pair[2].below05Ms+.001).every(r=>r.mouth===0));
  }
  for(const d of data)console.log(d.name,d.index,rounded(d.pixelOnsetMs),rounded(d.pixelClosedMs),d.below05Ms);
  await writeFile(out+'mouth.png',Buffer.from(sheet,'base64'));
  const page=await browser.newPage({viewport:{width:1420,height:460}});
  await page.route('**/*',r=>r.request().url().startsWith('file:')?r.continue():r.abort());
  await page.goto(pathToFileURL('reports/v2-r25/session4/index.html').href);
  const pts=await page.evaluate(async recordings=>{
    document.querySelector('main').hidden=true;
    const c=document.createElement('canvas');
    document.body.prepend(c);
    const g=c.getContext('2d');c.width=1420;c.height=460;
    g.fillStyle='#102331';g.fillRect(0,0,c.width,c.height);
    const text=(s,x,y,size=18,color='#eaf4ff')=>{
      g.fillStyle=color;g.font='bold '+size+'px Segoe UI,Microsoft JhengHei';g.fillText(s,x,y);
    };
    text('Windows 原片  /  英文語尾　　相對各片最後一個有聲塊末端',20,35,24);
    const pts=[];
    for(const [i,source] of ['session3','session4'].entries()){
      const m=hidden[i];document.body.append(m);
      m.style='position:fixed;top:0;left:0;width:80px;height:50px;opacity:.001';
      let stamp;
      const cb=(_,info)=>{stamp=info.mediaTime;m.requestVideoFrameCallback(cb)};
      m.requestVideoFrameCallback(cb);
      const y=56+191*i;
      text((i?'第四階段':'第三階段')+'　／　音軌參考點 '+recordings[source].referenceSec.toFixed(3)+' s',20,y+19,19,'#86e9da');
      for(const [slot,[n,delay,count]] of recordings[source].pixels.entries()){
        const x=20+173*slot;
        await seek(m,(at(i,n)+at(i,n+1))/2);
        for(let k=0;k<20&&stamp!==at(i,n);k++)await new Promise(r=>requestAnimationFrame(r));
        if(Math.abs(stamp-at(i,n))>1e-5||!Number.isFinite(stamp))throw Error('wrong PTS '+stamp);
        pts.push(stamp);
        text('#'+n+'  '+(delay>0?'+':'')+delay.toFixed(1)+' ms',x,y+46,16);
        g.drawImage(m,625,433,69,38,x,y+55,152,84);
        text(count+' px',x,y+164,16,count<77?'#9ff2c0':'#ffcf85');
      }
    }
    text('綠字代表低於歷次使用的 77 px 判準。原片只提供影像與音軌，沒有逐格參數。',20,444,16);
    return pts;
  },inputs.recordings);
  await page.locator('body > canvas').screenshot({path:out+'native.png',style:'video{opacity:0!important}'});
  await writeFile(out+'clock.json',JSON.stringify({bundle:inputs.stage4,sweep,data,pts}));
}finally{await browser.close()}
