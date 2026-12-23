import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {chromium} from 'playwright';

const root=new URL('../',import.meta.url);
const json=async path=>JSON.parse(await readFile(new URL(path,root),'utf8'));
const poses=Object.keys(await json('design/transition-endpoints.json'));
const sleeves=[
  ['IdleSleeveL','IdleSleeveR'],['EarSleeve','LongSleeve','UpperR'],
  ['FistSleeve','RaisedR'],['RaisedL','RaisedR'],['FistSleeve','TallR','UpperR'],
  ['FistSleeve','RaisedR'],['FistSleeve','TallR','UpperR']
];
const hands=await json('authoring/standard-hands/frame-hands.json');
const meshes=await json('authoring/seven-poses/ids.json');
const parts=await json('authoring/seven-poses/parts.json');
const states=(await json('references/inventory.json')).states;
const seen=new Set(),captureKeys=new Set(poses);
for(const state of Object.values(states))for(const f of state.frames){
  if(!seen.has(f.sha256))captureKeys.add(f.path.split('/').at(-1).slice(0,-4));
  seen.add(f.sha256);
}
const library=await json('authoring/standard-hands/elbow-length/registration.json');
const handNames=Object.fromEntries(library.map(({id})=>[id.slice(3),'Hand'+(id.startsWith('06')?'10':id.slice(0,2))]));
const report=new URL('reports/g2/seven-poses/',root);
const captures=new URL('.cache/g2-native-captures/',root);
await Promise.all([mkdir(report,{recursive:true}),mkdir(captures,{recursive:true})]);
const browser=await chromium.launch({channel:'msedge',args:['--autoplay-policy=no-user-gesture-required']});
try{
  const page=await browser.newPage(),errors=[];
  if(process.env.CUBISM_RUNTIME_PATH){
    await page.route('**/generated/models/seven-poses/**',route=>{
      const relative=new URL(route.request().url()).pathname.split('/models/seven-poses/')[1];
      return route.fulfill({path:resolve(process.env.CUBISM_RUNTIME_PATH,relative)});
    });
  }
  page.on('pageerror',e=>errors.push(String(e)));
  await page.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/seven-poses.html');
  await page.waitForFunction(()=>typeof window.sevenPoseInspection==='function',null,{timeout:90000});
  const tick=()=>page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  async function slide(id,value){
    await page.locator('#'+id).evaluate((e,v)=>{e.value=String(v);e.dispatchEvent(new Event('input'));},value);
    await tick();
  }
  async function frame(key){
    await page.selectOption('#frame',key);
    await slide('progress',0);
    await page.waitForFunction(k=>document.querySelector('#reference').dataset.frame===k,key);
  }
  const rows=[];
  for(const [key,pair] of Object.entries(hands)){
    await frame(key);
    const expected=Object.values(pair).map(k=>handNames[k]).sort();
    const snapshot=await page.evaluate(ids=>{
      const s=window.sevenPoseInspection(),visible=Object.keys(ids)
        .filter(k=>k.startsWith('Hand')&&s.meshes[ids[k]].opacity>.99).sort();
      const partial=Object.entries(ids).filter(([,id])=>{
        const a=s.meshes[id].opacity;return a>.001&&a<.999;
      }).map(([k])=>k);
      const cloth=Object.entries(ids).filter(([k,id])=>!k.startsWith('Hand')&&k!=='SharedTorso'&&
        s.meshes[id].opacity>.99).map(([k])=>k).sort();
      return {loads:s.loads,torso:s.meshes[ids.SharedTorso].opacity,visible,partial,cloth,
        left:s.params.ParamG2ArmLeft,right:s.params.ParamG2ArmRight};
    },meshes);
    assert.deepEqual(snapshot.visible,expected,key);assert.equal(snapshot.loads,1);assert.equal(snapshot.torso,1);
    assert.deepEqual(snapshot.partial,[],key+' partial ghosts');
    assert.equal(snapshot.left,snapshot.right);
    assert.deepEqual(snapshot.cloth,sleeves[snapshot.left],key+' sleeve layers');
    assert.deepEqual(hands[poses[snapshot.left]],pair);
    rows.push({key,...snapshot});
    if(captureKeys.has(key)){
      // Capture one framebuffer pixel per original artwork pixel.
      await page.locator('#native,#reference').evaluateAll(list=>list.forEach(c=>{c.width=1400;c.height=1800;}));
      await tick();
      for(const [suffix,id] of [['a','native'],['b','reference']]){
        const data=await page.locator('#'+id).evaluate(c=>c.toDataURL().split(',')[1]);
        await writeFile(new URL(key+suffix+'.png',captures),Buffer.from(data,'base64'));
      }
      await page.locator('#native,#reference').evaluateAll(list=>list.forEach(c=>{c.width=700;c.height=900;}));
      await tick();
    }
  }
  const geometry=await page.evaluate(async({poses,hands,handNames,meshes,parts})=>{
    const core=window.Live2DCubismCore;
    const data=await (await fetch('/generated/models/seven-poses/original.moc3')).arrayBuffer();
    const moc=core.Moc.fromArrayBuffer(data),model=core.Model.fromMoc(moc);
    try{
      const params=model.parameters,draw=model.drawables;
      const set=(id,value)=>{params.values[params.ids.indexOf(id)]=value;};
      const vertices=name=>draw.vertexPositions[draw.ids.indexOf(meshes[name])].slice();
      const results=[];
      for(const [index,key] of poses.entries()){
        set('ParamG2ArmLeft',index);set('ParamG2ArmRight',index);model.update();
        for(const [side,other] of [['left','right'],['right','left']]){
          const suffix=side==='left'?'Left':'Right';
          const own=handNames[hands[key][side]],opposite=handNames[hands[key][other]];
          const rest=vertices(own),restOther=vertices(opposite);
          for(const part of ['Shoulder','Elbow']){
            let maxSpanPx=0,maxOtherPx=0;
            for(const v of [-1,-.75,-.5,-.25,.25,.5,.75,1]){
              set('ParamG2'+part+suffix,v);model.update();
              const now=vertices(own),otherNow=vertices(opposite);
              for(let i=0;i<otherNow.length;i++)maxOtherPx=Math.max(maxOtherPx,
                Math.abs(otherNow[i]-restOther[i])*model.canvasinfo.PixelsPerUnit);
              for(let i=0;i<now.length;i+=2)for(let j=0;j<i;j+=2){
                const span=a=>Math.hypot(a[i]-a[j],a[i+1]-a[j+1]);
                maxSpanPx=Math.max(maxSpanPx,Math.abs(span(rest)-span(now))*model.canvasinfo.PixelsPerUnit);
              }
            }
            set('ParamG2'+part+suffix,0);model.update();
            results.push({key,side,part,maxSpanPx,maxOtherPx});
          }
        }
      }
      const pose=(l,r)=>{set('ParamG2ArmLeft',l);set('ParamG2ArmRight',r);model.update();};
      const names=Object.keys(meshes),indices=names.map(k=>draw.ids.indexOf(meshes[k]));
      const visibility=()=>indices.map(i=>draw.opacities[i]);
      const source=poses.map((_,i)=>{pose(i,i);return visibility();});
      const torso=vertices('SharedTorso');
      let pairs=0,maxOpacityError=0,maxTorsoPx=0;
      for(let l=0;l<poses.length;l++)for(let r=0;r<poses.length;r++){
        pose(l,r);pairs++;const actual=visibility(),current=vertices('SharedTorso');
        for(let i=0;i<names.length;i++){
          const expected=source[parts[names[i]].side==='left'?l:r][i];
          maxOpacityError=Math.max(maxOpacityError,Math.abs(actual[i]-expected));
        }
        for(let i=0;i<torso.length;i++)maxTorsoPx=Math.max(maxTorsoPx,
          Math.abs(torso[i]-current[i])*model.canvasinfo.PixelsPerUnit);
      }
      return {rigid:results,combinations:{pairs,maxOpacityError,maxTorsoPx}};
    }finally{model.release();moc._release();}
  },{poses,hands,handNames,meshes,parts});
  const {rigid,combinations}=geometry;
  assert.deepEqual(combinations,{pairs:49,maxOpacityError:0,maxTorsoPx:0});
  assert.ok(rigid.every(r=>r.maxSpanPx<1&&r.maxOtherPx===0),JSON.stringify(rigid.filter(r=>r.maxSpanPx>=1||r.maxOtherPx!==0)));
  const motionSamples={};
  for(const key of poses){
    await frame(key);await slide('progress',1.2);
    const atPeak=await page.evaluate(()=>window.sevenPoseInspection().params.ParamG2ElbowRight);
    const free=['collecting_1','speaking_3','speaking_7'].includes(key);
    assert.ok(Math.abs(atPeak-(free?.4:0))<.002,key+' loop '+atPeak);
    motionSamples[key]=atPeak;
    if(free){
      for(const t of [0,.6,1.2]){
        await slide('progress',t);
        const png=await page.locator('#native').evaluate(c=>c.toDataURL().split(',')[1]);
        await writeFile(new URL(key+'-t'+(t*10)+'.png',captures),Buffer.from(png,'base64'));
      }
    }
  }
  const tests=[];
  await frame('speaking_1');
  await page.locator('summary').filter({hasText:'原生關節'}).click();
  await page.selectOption('#ParamG2ArmLeft','1');await tick();
  const assigned=await page.evaluate(()=>window.sevenPoseInspection().params);
  assert.equal(assigned.ParamG2ArmLeft,1);assert.equal(assigned.ParamG2ArmRight,4);
  await page.selectOption('#ParamG2ArmLeft','');await tick();
  assert.equal(await page.evaluate(()=>window.sevenPoseInspection().params.ParamG2ArmLeft),4);
  async function sample(){
    return page.evaluate(ids=>{
      const s=window.sevenPoseInspection();
      return {right:s.meshes[ids.Hand08].vertices,left:s.meshes[ids.Hand10].vertices,
        torso:s.meshes[ids.SharedTorso].vertices,unit:s.canvasInfo.PixelsPerUnit};
    },meshes);
  }
  const neutral=await sample();
  const displacement=(a,b)=>Math.max(...a.map((v,i)=>Math.abs(v-b[i])))*neutral.unit;
  for(const side of ['Left','Right']) for(const joint of ['Shoulder','Elbow','Wrist']){
    const id='ParamG2'+joint+side,own=side.toLowerCase(),other=own==='left'?'right':'left';
    for(const v of [-1,1]){
      await slide(id,v);const s=await sample(),active=displacement(s[own],neutral[own]);
      assert.ok(active>.01,id+' inactive');assert.equal(displacement(s[other],neutral[other]),0,id);
      assert.equal(displacement(s.torso,neutral.torso),0,id);
      let spanDrift=null;
      if(joint!=='Wrist'){
        const a=s[own],b=neutral[own];spanDrift=0;
        for(let i=0;i<a.length;i+=2)for(let j=0;j<i;j+=2){
          const span=v=>Math.hypot(v[i]-v[j],v[i+1]-v[j+1]);
          spanDrift=Math.max(spanDrift,Math.abs(span(a)-span(b))*neutral.unit);
        }
        assert.ok(spanDrift<.1,id+' span '+spanDrift);
      }
      tests.push({id,value:v,activePx:active,otherSidePx:0,torsoPx:0,spanDriftPx:spanDrift});
    }
    await slide(id,0);
  }
  await slide('ParamG2IndexCurl',1);
  const curled=await sample(),fingerPx=displacement(curled.right,neutral.right);
  assert.ok(fingerPx>.01);assert.equal(displacement(curled.left,neutral.left),0);
  await page.locator('#reset').click();
  await tick();const beforeAudio=await sample();
  await page.locator('#audio').evaluate(e=>e.play());
  await page.waitForFunction(()=>window.sevenPoseInspection().params.ParamMouthOpenY>.1,null,{timeout:15000});
  const audioOpen=await page.evaluate(()=>window.sevenPoseInspection().params.ParamMouthOpenY);
  const speaking=await sample();
  for(const k of ['left','right','torso'])assert.equal(displacement(speaking[k],beforeAudio[k]),0);
  await page.locator('#audio').evaluate(e=>{e.muted=true;});await tick();
  assert.equal(await page.evaluate(()=>window.sevenPoseInspection().params.ParamMouthOpenY),0);
  await page.locator('#audio').evaluate(e=>{e.muted=false;});
  await page.locator('#audio').evaluate(e=>e.pause());await tick();
  assert.equal(await page.evaluate(()=>window.sevenPoseInspection().params.ParamMouthOpenY),0);
  await page.locator('#native').evaluate(c=>{
    const r=c.getBoundingClientRect();
    c.dispatchEvent(new PointerEvent('pointerdown',{clientX:r.left+r.width*.36,clientY:r.top+r.height*.48}));
  });
  await page.waitForFunction(()=>document.querySelector('#magnify').open&&document.querySelector('#native').width===1400);
  await tick();
  const crops=await page.locator('#zoom-native,#zoom-source').evaluateAll(cs=>cs.map(c=>{
    const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let occupied=0;
    for(let i=3;i<d.length;i+=4)if(d[i]>120)occupied++;
    return occupied;
  }));
  assert.ok(crops.every(n=>n>1000));
  const face=await page.evaluate(async()=>{
    const core=window.Live2DCubismCore;
    const loaded=[];
    try{
      for(const folder of ['polish-face','seven-poses']){
        const buf=await (await fetch('/generated/models/'+folder+'/original.moc3')).arrayBuffer();
        const moc=core.Moc.fromArrayBuffer(buf);loaded.push({moc,model:core.Model.fromMoc(moc)});
      }
      const [base,next]=loaded.map(r=>r.model);
      const ids=base.drawables.ids.filter(k=>/eye|lash|brow|mouth|lip|nose|hair|neck|face/i.test(k));
      const rows=[];
      for(const [angle,pitch,tilt,eye,mouth] of [[0,0,0,1,0],[-6,4,6,.5,.8],[6,-4,-6,0,.6]]){
        for(const model of [base,next]){
          const controls={ParamAngleX:angle,ParamAngleY:pitch,ParamHeadTilt:tilt,
            ParamEyeROpen:eye,ParamEyeLOpen:eye,ParamMouthOpenY:mouth};
          for(const [key,v] of Object.entries(controls))model.parameters.values[model.parameters.ids.indexOf(key)]=v;
          model.update();
        }
        let maxPx=0,opacityDelta=0;
        for(const id of ids){
          const a=base.drawables.ids.indexOf(id),b=next.drawables.ids.indexOf(id);
          if(b<0)throw Error('Missing v11 mesh '+id);
          const v=base.drawables.vertexPositions[a],w=next.drawables.vertexPositions[b];
          if(v.length!==w.length)throw Error('Topology '+id);
          for(let i=0;i<v.length;i++)maxPx=Math.max(maxPx,Math.abs(v[i]-w[i])*base.canvasinfo.PixelsPerUnit);
          opacityDelta=Math.max(opacityDelta,Math.abs(base.drawables.opacities[a]-next.drawables.opacities[b]));
        }
        rows.push({angle,pitch,tilt,eye,mouth,maxPx,opacityDelta});
      }
      return {meshes:ids.length,rows};
    }finally{for(const r of loaded){r.model.release();r.moc._release();}}
  });
  assert.ok(face.meshes>10);assert.ok(face.rows.every(r=>r.maxPx<.1&&r.opacityDelta<.001),JSON.stringify(face));
  assert.deepEqual(errors,[]);
  await writeFile(new URL('sdk-check.json',report),JSON.stringify({rows,motionSamples,rigid,combinations,joints:tests,fingerPx,audioOpen,face,errors},null,2)+'\n');
  console.log(rows.length+' source frames, '+tests.length+' independent joint extremes, raised finger and audio passed');
}finally{await browser.close();}
