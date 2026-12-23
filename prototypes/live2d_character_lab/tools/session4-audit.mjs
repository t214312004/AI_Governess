// Run from the lab with session4/baseline containing the archived stage 3 sources.
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import * as a from '../reports/v2-r25/session4/baseline/v2-session-hands.mjs';
import * as b from '../viewer/v2-session-hands.mjs';

const root='reports/v2-r25/',out=root+'session4/',dir='../../ai_voice_assistant/assets/live2d/';
const json=async path=>JSON.parse(await readFile(path));
const prior=await json(root+'session3/manifest.json');
for(const name of ['v2-session-hands.mjs','v2-motion.mjs','v2-finger-curl.mjs']){
  const bytes=await readFile(out+'baseline/'+name);
  assert.equal(createHash('sha256').update(bytes).digest('hex'),prior.code['prototypes/live2d_character_lab/viewer/'+name]);
}
const data=await json(dir+'pose-presets.json');
const pose=k=>({...data[k].arm,...data[k].face,ParamBreath:0});
const report={hz:120,paths:{}};
let schedules;
for(const [from,to] of [['speaking_3','speaking_7'],['speaking_7','hot_listen_1']]){
  const moves=[a,b].map(s=>s.planMove(pose(from),pose(to)));
  const seconds=moves[0].duration;
  assert.equal(seconds,moves[1].duration);
  const changed=new Set();
  schedules=[[],[]];
  for(let i=0;i<=Math.ceil(seconds*120);i++){
    const t=Math.min(i/120,seconds);
    const [x,y]=[a,b].map((s,j)=>s.sampleMove(moves[j],t));
    schedules[0].push(x);schedules[1].push(y);
    if(!i||t===seconds||from==='speaking_3')assert.deepEqual(x,y);
    for(const key of new Set([...Object.keys(x),...Object.keys(y)])){
      if(x[key]!==y[key]){
        assert.ok(['ParamArmRightWristAngle','ParamArmRightFlex','fingerBend'].includes(key),key);
        changed.add(key);
      }
    }
  }
  report.paths[from+'__'+to]={seconds,count:schedules[0].length,changed:[...changed]};
}
report.contact={};
for(const version of ['session3','session4']){
  const c=await json(root+version+'/cuffs.json');
  const rows=c.palms.speaking_7__hot_listen_1.map(r=>r[1]);
  const k=rows.findIndex((r,i)=>i && r[0]==='Hand05' && rows[i-1][0]==='Hand13');
  assert.ok(k>0);
  const stats=Object.values(c.stats);
  const [width,reach,area,offset]=rows[k].slice(1,5).map((v,j)=>+Math.abs(v-rows[k-1][j+1]).toFixed(2));
  report.contact[version]={at:[k-1,k],rows:rows.slice(k-1,k+1),absoluteDelta:{width,reach,area,offset},
    minOverlap:Math.min(...stats.map(s=>s.minOverlap)),maxSpill:Math.max(...stats.map(s=>s.maxSpill)),
    samples:['Left','Right'].map(side=>stats.filter(s=>s.side===side).reduce((n,s)=>n+s.n,0))};
}
// Time only the bind and displacement/restore operations on the real mesh, excluding draw.
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
  const p=await browser.newPage();
  await p.route('http://localhost/**',r=>{
    const name=new URL(r.request().url()).pathname.slice(1);
    if(!name)return r.fulfill({contentType:'text/html',body:'<script src="/core.js"></script>'});
    if(['original.moc3','core.js'].includes(name))return r.fulfill({path:dir+name});
    if(!/^(viewer|baseline)\/v2-(motion|finger-curl)\.mjs$/.test(name))return r.abort();
    return r.fulfill({path:name.startsWith('viewer/')?name:out+name});
  });
  await p.goto('http://localhost/');
  report.microbench=await p.evaluate(async schedules=>{
    const lib=window.Live2DCubismCore;
    const moc=lib.Moc.fromArrayBuffer(await (await fetch('/original.moc3')).arrayBuffer());
    const model=lib.Model.fromMoc(moc);
    const adapter={getModel:()=>model,update:()=>model.update(),getDrawableVertices:i=>model.drawables.vertexPositions[i]};
    const binds=await Promise.all(['baseline','viewer'].map(async name=>(await import('/'+name+'/v2-finger-curl.mjs')).bindCurl));
    const times=[[],[]],init=[[],[]],loops=200;
    const count=ms=>ms.map(v=>+v.toFixed(4));
    for(let j=0;j<12;j++)for(const i of j%2?[0,1]:[1,0]){
      const start=performance.now(),curl=binds[i](adapter),bound=performance.now();
      for(let k=0;k<loops;k++)for(const pose of schedules[i])if(pose.fingerBend)curl(pose,pose.fingerBend)?.();
      if(j>=3){
        times[i].push((performance.now()-bound)/loops);
        init[i].push(bound-start);
      }
    }
    const median=x=>count(x).sort((a,b)=>a-b)[4];
    return {loops,bindMs:init.map(count),msPerGesture:times.map(count),medianBind:init.map(median),medianGesture:times.map(median)};
  },schedules);
}finally{await browser.close()}
await writeFile(out+'audit.json',JSON.stringify(report,null,2));
console.log(JSON.stringify(report));
