import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {track} from './mesh-landmark.mjs';

const art=JSON.parse(await readFile('design/palm-transition.json','utf8'));
const out='reports/g2/palm-transition';
const capturePhases=[0,.22,.24,.43,.45,.6,.75,.77,.9,1];
const phases=[...new Set([...Array.from({length:51},(_,i)=>i/50),...capturePhases,.229,.231,.439,.441,.759,.761])].sort((a,b)=>a-b);
const hands=['GestureChestClosed','GestureChestRelease','GestureChestUnfold','GestureChestHand','GesturePalmUp'];
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);

await mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge',args:['--autoplay-policy=no-user-gesture-required']});
try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  if(process.env.PALM_FLOW_CANDIDATE) await page.route('**/generated/models/gesture-face/**',route=>{
    const relative=new URL(route.request().url()).pathname.split('/gesture-face/')[1];
    return route.fulfill({path:'.cache/gesture-flow-candidate/'+relative});
  });
  await page.goto('http://127.0.0.1:5187/shared-face.html?gesture=1&pose=palm-transition');
  await page.waitForFunction(()=>window.__shared?.ready);
  const modelIds=Object.values(art.ids).flat();
  const frame=async (t,save)=>{
    const state=await page.evaluate(async ({t,ids,capture})=>{
      const range=document.querySelector('#GestureProgress');
      range.step='any';
      range.value=String(t);
      range.dispatchEvent(new Event('input'));
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const snapshot=window.__sharedSnapshot();
      return {loads:snapshot.loads,meshes:Object.fromEntries(ids.map(id=>[id,snapshot.meshes[id]])),
              image:capture?document.querySelector('#avatar').toDataURL().split(',')[1]:null};
    },{t,ids:modelIds,capture:!!save});
    if(save) await writeFile(out+'/'+save+'.png',Buffer.from(state.image,'base64'));
    assert.equal(state.loads,1);
    return state.meshes;
  };
  const jointTargets=await page.evaluate(async samples=>{
    const {palmJoints}=await import('/viewer/palm-transition.ts');
    return samples.map(palmJoints);
  },phases);
  const measurements=[], mirror=[];
  let maxMeasuredLengthError=0, maxPlacementError=0, maxMirrorError=0, maxReverseError=0;
  let maxPalmLengthError=0, maxSwitchWristStep=0, maxSwitchPalmStep=0;
  for(const side of [0,1]){
    await page.selectOption('#gesture-side',String(side));
    await page.selectOption('#gesture-target','palm-transition');
    const origin=([x,y])=>[(side?2*art.mirrorAxis-x:x)-art.originX,y];
    const scene=(pose,part)=>pose[art.ids[part][side]];
    const start=await frame(0);
    await page.selectOption('#gesture-target','palm');
    const end=await frame(1);
    await page.selectOption('#gesture-target','palm-transition');
    const checkpoints=[];
    let previous;
    for(const [i,t] of phases.entries()){
      const pose=await frame(t,capturePhases.includes(t)?`${side}-${t}`:null);
      const visible=hands.filter(name=>scene(pose,name).opacity>.001);
      assert.equal(visible.length,1,`Expected exactly one hand at ${side}/${t}`);
      const hand=visible[0], open=hand==='GesturePalmUp';
      assert.equal(scene(pose,hand).opacity,1);
      for(const name of hands) assert.equal(pose[art.ids[name][1-side]].opacity,0,name);
      const mark=(ref,part,where)=>track(scene(ref,part),scene(pose,part),origin(where));
      const elbow=open?mark(end,hand,art.open.elbow):mark(start,'GestureCuff',art.chin.elbow);
      const wrist=open?mark(end,hand,art.open.wrist):mark(start,hand,art.chin.wrist);
      const palm=open?mark(end,hand,art.open.palm):mark(start,hand,art.chin.palm);
      const shoulder=mark(start,'GestureChestSleeveBridge',art.chin.shoulder);
      const supportElbow=mark(start,'GestureSupportBack',art.chin.supportElbow);
      const supportWrist=mark(start,'GestureSupportBack',art.chin.supportWrist);
      const target=jointTargets[i];
      const lengthErrors={
        forearm:Math.abs(distance(elbow,wrist)-art.forearmLength),
        upperArm:Math.abs(Math.hypot(distance(elbow,shoulder),art.upperLength*Math.sin(target.depth))-art.upperLength),
        supportForearm:Math.abs(distance(supportElbow,supportWrist)-distance(art.chin.supportElbow,art.chin.supportWrist)),
        supportUpper:Math.abs(distance(supportElbow,origin(art.chin.supportShoulder))-distance(art.chin.supportElbow,art.chin.supportShoulder)),
      };
      for(const [bone,error] of Object.entries(lengthErrors)){
        assert.ok(error<2,`${bone} length error ${error}px at ${side}/${t}`);
        maxMeasuredLengthError=Math.max(maxMeasuredLengthError,error);
      }
      const tracked={elbow,wrist,palm,supportElbow,supportWrist};
      const referenceHand=open?art.open:art.chin;
      maxPalmLengthError=Math.max(maxPalmLengthError,
        Math.abs(distance(wrist,palm)-distance(referenceHand.wrist,referenceHand.palm)));
      if(previous&&previous.hand!==hand){
        maxSwitchWristStep=Math.max(maxSwitchWristStep,distance(wrist,previous.wrist));
        maxSwitchPalmStep=Math.max(maxSwitchPalmStep,distance(palm,previous.palm));
      }
      previous={hand,wrist,palm};
      const placement=Math.max(...['elbow','wrist','supportElbow','supportWrist'].map(id=>distance(tracked[id],origin(target[id]))));
      maxPlacementError=Math.max(maxPlacementError,placement);
      assert.ok(placement<2,`Arm left the computed joint path by ${placement}px at ${side}/${t}`);
      if(side){
        for(const [name,value] of Object.entries(tracked)){
          const [x,y]=mirror[i][name];
          maxMirrorError=Math.max(maxMirrorError,distance([2*(art.mirrorAxis-art.originX)-x,y],value));
        }
      }else mirror.push(tracked);
      if(capturePhases.includes(t)) measurements.push({side,progress:t,hand,lengthErrors,positions:tracked});
      checkpoints.push(scene(pose,hand).sourceVertices);
    }
    for(let i=phases.length-1;i>=0;i--){
      const pose=await frame(phases[i]);
      const hand=hands.find(name=>scene(pose,name).opacity===1);
      const actual=scene(pose,hand).sourceVertices;
      assert.equal(actual.length,checkpoints[i].length);
      maxReverseError=Math.max(maxReverseError,...actual.map((value,j)=>Math.abs(value-checkpoints[i][j])));
    }
  }
  assert.ok(maxMirrorError<2,`Side mismatch ${maxMirrorError}px`);
  assert.ok(maxPalmLengthError<2,`Palm length error ${maxPalmLengthError}px`);
  assert.ok(maxSwitchWristStep<2,`Wrist jumps ${maxSwitchWristStep}px at the drawing switch`);
  assert.ok(maxSwitchPalmStep<4,`Palm anchor jumps ${maxSwitchPalmStep}px at the drawing switch`);
  assert.equal(maxReverseError,0);
  await page.selectOption('#gesture-target','point');
  const chinPose=await frame(0);
  for(const hand of hands.slice(0,-1)) for(const id of art.ids[hand]) assert.equal(chinPose[id].opacity,0);
  await page.selectOption('#gesture-target','palm-transition');
  await page.locator('#audio').evaluate(audio=>audio.play());
  await page.locator('#gesture-motion').evaluate(button=>button.click());
  await page.waitForFunction(()=>window.__shared.audioDriven && window.__shared.values.ParamMouthOpenY>.1 &&
    window.__shared.values.GestureProgress>.02 && window.__shared.values.GestureProgress<1);
  await page.waitForFunction(()=>window.__shared.values.GestureProgress===1);
  assert.deepEqual(errors,[]);
  const result={samplesPerSidePerDirection:phases.length,maxMeasuredLengthError,maxPlacementError,
    maxMirrorError,maxReverseError,maxPalmLengthError,maxSwitchWristStep,maxSwitchPalmStep,
    simultaneousSpeech:true,measurements};
  await writeFile(out+'/results.json',JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({...result,measurements:measurements.length}));
}finally{
  await browser.close();
}
