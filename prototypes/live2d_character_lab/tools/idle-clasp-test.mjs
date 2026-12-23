import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {track} from './mesh-landmark.mjs';

const origin='http://127.0.0.1:5187';
const out='reports/g2/g2d';
const art=JSON.parse(await readFile('design/idle-clasp.json','utf8'));
const armFit=JSON.parse(await readFile('design/palm-transition.json','utf8'));
const ids=JSON.parse(await readFile('authoring/gesture-g2d/runtime-map.json','utf8'));
const measure=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const inCanvas=([x,y])=>[x-armFit.originX,y];
const drawables=[...Object.values(ids),...art.previousBodyParts];
const keys=['IdleSleeveRight','IdleSleeveLeft','IdleHandFront','IdleHandBack'];
const grips={
  Right:{hand:'IdleHandFront',digits:[[1252,1387],[1169,1497]]},
  Left:{hand:'IdleHandBack',digits:[[1012,1618],[970,1615]]},
};

await mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge',args:['--autoplay-policy=no-user-gesture-required']});
try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  if(process.env.IDLE_CLASP_CANDIDATE) await page.route('**/generated/models/gesture-face/**',route=>{
    const path=new URL(route.request().url()).pathname.split('/gesture-face/')[1];
    return route.fulfill({path:'.cache/idle-clasp-candidate/'+path});
  });
  await page.goto(origin+'/shared-face.html?gesture=1&pose=idle');
  await page.waitForFunction(()=>window.__shared?.ready);
  await page.waitForFunction(()=>{
    const canvas=document.getElementById('avatar');
    const probe=document.createElement('canvas');
    probe.width=probe.height=1;
    const ctx=probe.getContext('2d');
    ctx.drawImage(canvas,canvas.width/2,canvas.height/2,1,1,0,0,1,1);
    return ctx.getImageData(0,0,1,1).data[3]>200;
  });
  assert.equal(await page.locator('#gesture-target').inputValue(),'idle');
  assert.ok(await page.locator('#gesture-side').isDisabled());

  const frame=async (progress,filename)=>{
    const state=await page.evaluate(async ({progress,drawables,capture})=>{
      const range=document.getElementById('GestureProgress');
      range.step='any';
      range.value=String(progress);
      range.dispatchEvent(new Event('input'));
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const {meshes,renderOrders,loads}=window.__sharedSnapshot();
      return {loads,meshes:Object.fromEntries(drawables.map(id=>[id,meshes[id]])),renderOrders,
              image:capture?document.getElementById('avatar').toDataURL().split(',')[1]:null};
    },{progress,drawables,capture:!!filename});
    if(filename)await writeFile(out+'/'+filename+'.png',Buffer.from(state.image,'base64'));
    assert.equal(state.loads,1,'A second model was loaded');
    return state;
  };
  const neutral=await frame(0,'clasp-neutral');
  assert.ok(ids.SharedTorso,'The pose needs the common torso');
  const shared=neutral.meshes[ids.SharedTorso].sourceVertices;
  const mark=(sample,name,point)=>track(neutral.meshes[ids[name]],sample.meshes[ids[name]],inCanvas(point));
  const phases=Array.from({length:41},(_,i)=>i/40);
  let maxBoneError=0,maxFingerError=0,maxWristTravel=0;
  const projected=Object.fromEntries(Object.entries(art.arms).map(([side,arm])=>[side,{
    upper:measure(arm.shoulder,arm.elbow),lower:measure(arm.elbow,arm.wrist),
  }]));
  const depths=Object.fromEntries(Object.entries(projected).map(([side,projection])=>[side,{
    upper:Math.acos(projection.upper/armFit.upperLength)*180/Math.PI,
    lower:Math.acos(projection.lower/armFit.forearmLength)*180/Math.PI,
  }]));
  const samples=[];
  for(const t of phases){
    const sample=await frame(t,t===.45?'clasp-settled':null);
    for(const name of Object.keys(ids)) assert.equal(sample.meshes[ids[name]].opacity,1,name);
    for(const id of art.previousBodyParts) assert.equal(sample.meshes[id].opacity,0,id);
    assert.deepEqual(sample.meshes[ids.SharedTorso].sourceVertices,shared);
    const z=sample.renderOrders;
    for(const sleeve of ['IdleSleeveRight','IdleSleeveLeft']){
      assert.ok(z[ids.SharedTorso]<z[ids[sleeve]]);
      assert.ok(z[ids[sleeve]]<z[ids.IdleHandBack]);
    }
    assert.ok(z[ids.IdleHandBack]<z[ids.IdleHandFront],'The clasp occlusion was reversed');
    const offsets={};
    for(const [side,arm] of Object.entries(art.arms)){
      const {hand,digits}=grips[side];
      const shoulder=mark(sample,'IdleSleeve'+side,arm.shoulder);
      const elbow=mark(sample,'IdleSleeve'+side,arm.elbow);
      const wrist=mark(sample,hand,arm.wrist);
      const errors=[Math.abs(measure(shoulder,elbow)-projected[side].upper),
                    Math.abs(measure(elbow,wrist)-projected[side].lower)];
      maxBoneError=Math.max(maxBoneError,...errors);
      for(const digit of digits){
        const tip=mark(sample,hand,digit);
        maxFingerError=Math.max(maxFingerError,Math.abs(measure(wrist,tip)-measure(arm.wrist,digit)));
      }
      const start=inCanvas(arm.wrist);
      offsets[side]=wrist.map((v,i)=>v-start[i]);
      maxWristTravel=Math.max(maxWristTravel,measure(wrist,start));
    }
    assert.ok(measure(offsets.Right,offsets.Left)<.1,'The joined hands slid apart');
    samples.push(offsets.Right);
  }
  assert.ok(maxBoneError<1,`Arm length error ${maxBoneError}px`);
  assert.ok(maxFingerError<.1,`Digit moved relative to the wrist by ${maxFingerError}px`);
  assert.ok(Math.abs(maxWristTravel-Math.hypot(...art.settle))<.1);
  assert.ok(Math.hypot(...samples.at(-1))<.01,'The animation cycle did not return to neutral');

  const gestures=['point','chest','palm','palm-transition'];
  for(const name of gestures){
    await page.selectOption('#gesture-target',name);
    for(const t of [0,.5,1]){
      const sample=await frame(t);
      assert.equal(sample.meshes[ids.SharedTorso].opacity,1);
      assert.deepEqual(sample.meshes[ids.SharedTorso].sourceVertices,shared);
      for(const part of keys)assert.equal(sample.meshes[ids[part]].opacity,0,part);
    }
  }

  for(const ref of ['idle_listen_1','idle_listen_4']){
    await page.locator('#reference-state').evaluate((select,ref)=>{
      select.value=ref;
      select.dispatchEvent(new Event('change'));
    },ref);
    await page.waitForFunction(ref=>window.__sharedReference?.ready&&window.__sharedReference.source===ref,ref);
    await page.locator('#apply-reference').evaluate(button=>button.click());
    assert.equal(await page.locator('#gesture-target').inputValue(),'idle');
    await page.locator('#reference-mode').evaluate(select=>{
      select.value='overlay';
      select.dispatchEvent(new Event('change'));
    });
    await frame(0);
    await page.locator('#stage').screenshot({path:out+'/'+ref+'-overlay.png'});
  }

  await page.locator('#listening').evaluate(button=>button.click());
  await page.locator('#audio').evaluate(audio=>audio.play());
  await page.waitForFunction(()=>window.__shared.audioDriven&&window.__shared.values.ParamMouthOpenY>.1&&
    window.__shared.values.GestureProgress>.12);
  const listening=await page.evaluate(()=>window.__sharedSnapshot());
  assert.equal(listening.meshes[ids.SharedTorso].opacity,1);
  assert.deepEqual(errors,[]);
  const result={samples:phases.length,maxBoneError,maxFingerError,maxWristTravel,depths,
    sharedTorsoId:ids.SharedTorso,poses:['idle',...gestures],audioAndListening:true,modelLoads:listening.loads};
  await writeFile(out+'/results.json',JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify(result));
}finally{await browser.close();}
