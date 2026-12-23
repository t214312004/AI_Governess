// Verify actual post-export vertices, independent joint axes and planted feet.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
const out='reports/v2-r25/';
const browser=await chromium.launch({channel:'msedge'});
const errors=[];
try {
  const p=await browser.newPage({viewport:{width:1200,height:1100}});
  p.on('pageerror',e=>errors.push(String(e)));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5199')+'/v2-anatomy.html?view=full');
  await p.waitForFunction(()=>window.v2Inspection&&document.querySelector('#reference').dataset.frame==='full-figure');
  const report=await p.evaluate(async ids=>{
    const api=window.v2Inspection;
    api.beginRecording('idle_listen_1');
    const native=document.querySelector('#native');
    const sides=['Right','Left'];
    const legs=['ThighR','CalfR','ShoeR','ThighL','CalfL','ShoeL','SkirtHem'];
    function pose(controls={}){
      api.setPoseInstant('idle_listen_1');
      api.setParams(controls);api.advance(0);return api.snapshot();
    }
    const rest=pose();
    const pos=(s,k)=>s.meshes[ids[k]].vertices;
    const delta=(s,k)=>Math.max(...pos(s,k).map((x,i)=>Math.abs(x-pos(rest,k)[i])))*rest.canvasInfo.PixelsPerUnit;
    let maxFootDrift=0, maxStationary=0;
    const balance=[],range={},jointAngles={};
    for(let i=-20;i<=20;i++){
      const state=pose({ParamWeightShift:i/20});
      const row=legs.map(k=>+delta(state,k).toFixed(5));
      maxFootDrift=Math.max(maxFootDrift,row[2],row[5]);
      balance.push([i/20,...row]);
    }
    for(const side of sides) for (const [bone,value] of [['Hip',5],['Knee',8],['Ankle',10]]) {
      const id='ParamLeg'+side+bone;
      const s=pose({[id]:value});
      range[id]=legs.map(k=>+delta(s,k).toFixed(4));
      jointAngles[id]=s.params[id];
    }
    const presets=await (await fetch('/generated/models/v2-anatomy/pose-presets.json')).json();
    for(const key of Object.keys(presets)){
      api.setPoseInstant(key);api.advance(0);
      const s=api.snapshot();
      for(const k of legs)maxStationary=Math.max(maxStationary,delta(s,k));
    }
    const mask=Object.entries(ids).filter(([key])=>key.startsWith('Cast')).map(([key,id])=>{
      const m=rest.meshes[id];return [key,m.drawOrder,m.maskIds];
    });
    const info={};
    for(const k of legs){
      const {CanvasOriginY:cy,PixelsPerUnit:ppu}=rest.canvasInfo;
      const y=pos(rest,k).filter((_,i)=>i%2).map(v=>cy-v*ppu);
      info[k]=[Math.min(...y),Math.max(...y),rest.meshes[ids[k]].opacity];
    }
    return {legs,maxFootDrift,maxStationary,balance,range,jointAngles,info,mask,torsoId:ids.Torso};
  },ids);
  const captures=[['full-body',{}],['balance-left',{ParamWeightShift:-1}],['balance-right',{ParamWeightShift:1}],
    ['leg-right',{ParamLegRightHip:3,ParamLegRightKnee:3,ParamLegRightAnkle:1}],
    ['leg-left',{ParamLegLeftHip:3,ParamLegLeftKnee:3,ParamLegLeftAnkle:1}]];
  for(const [i,[name,params]] of captures.entries()){
    const data=await p.evaluate(([index,params])=>{
      const api=window.v2Inspection;
      const f=document.querySelector('#framing');
      f.value=index?'legs':'full'; f.dispatchEvent(new Event('change'));
      const c=document.querySelector('#native');
      c.width=1050;c.height=1350;
      api.setPoseInstant('idle_listen_1');api.setParams(params);api.advance(0);
      return c.toDataURL().split(',')[1];
    },[i,params]);
    await writeFile(i?'.cache/'+name+'.png':out+name+'.png',Buffer.from(data,'base64'));
  }
  // Inspect independent controls alongside the balanced pose at one scale.
  const sheet=await browser.newPage({viewport:{width:1280,height:810}});
  const panels=[];
  for(const [name] of captures.slice(1)){
    const png=(await readFile('.cache/'+name+'.png')).toString('base64');
    panels.push('<div><header>'+name+'</header><img src="data:image/png;base64,'+png+'"></div>');
  }
  await sheet.setContent('<style>body{margin:0;display:flex;background:#eae6df;font:17px Segoe UI;text-align:center}div{width:320px;overflow:hidden;border-right:1px solid white}header{padding:9px;background:#205962;color:white}img{width:595px;margin:0 -150px}</style>'+panels.join(''));
  await sheet.screenshot({path:out+'leg-poses.jpg',quality:95});
  report.errors=errors;
  await writeFile(out+'full-check.json',JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify({...report,balance:undefined,mask:report.mask.slice(0,2)},null,1));
  assert.deepEqual(errors,[]);
  assert.ok(report.maxFootDrift<.1);
  assert.ok(report.maxStationary<.001);
  assert.ok(report.balance[0].at(-1)>10);
  for(const side of ['L','R']){
    const [top,end]=report.info['Calf'+side];
    const [ankle,bottom]=report.info['Shoe'+side];
    assert.ok(top<report.info['Thigh'+side][1] && top>2350 && ankle<end && ankle>3000 && bottom<3480 && bottom>3400);
  }
  for(const [key,row] of Object.entries(report.range)){
    const i=key.includes('Right')?0:3;
    const start=key.endsWith('Hip')?0:key.endsWith('Knee')?1:2;
    for(let j=0;j<6;j++)assert.ok(j>=i+start&&j<i+3?row[j]>2:row[j]<.001,key+' '+j);
  }
  assert.equal(report.mask.length,15);
  for(const [key,order,source] of report.mask) {
    assert.deepEqual(source,[ids.Torso],key);
    assert.equal(order,7,key);
  }
}finally{await browser.close()}
