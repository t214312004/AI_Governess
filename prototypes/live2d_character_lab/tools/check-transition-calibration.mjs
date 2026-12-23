import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {ArmTransition} from '../viewer/arm-transition.mjs';
import {sampleArm} from '../viewer/arm-kinematics.mjs';
import {fitSharedFist} from '../viewer/shared-fist-fit.mjs';

const read = async path => JSON.parse(await readFile(new URL('../'+path,import.meta.url),'utf8'));
const reference = await read('design/transition-endpoints.json');
const rig = await read('design/palm-transition.json');
const artwork = await read('authoring/standard-hands/elbow-length/registration.json');
const frames = await read('authoring/standard-hands/frame-hands.json');
const poses = fitSharedFist(reference,frames,artwork);
const keys=Object.keys(poses), sides=['left','right'], joints=['shoulder','elbow','wrist'];
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const mirror=p=>[2*rig.mirrorAxis-p[0],p[1]];
const reflect=arm=>Object.fromEntries(joints.map(k=>[k,mirror(arm[k])]));
const mismatch=(a,b)=>Math.max(...joints.map(k=>distance(a[k],b[k])));
const routes=[],placements=[];
for(const frame of keys){
  for(const side of sides){
    const art=artwork.find(r=>r.id.slice(3)===frames[frame][side]);
    assert.equal(art.side,side);
    const arm=poses[frame][side];
    const wrist=art.indexPreview?.frame===frame?art.indexPreview.sourceWrist:art.sourceWrist;
    const elbow=art.sourceElbow.map((v,i)=>v+wrist[i]-art.sourceWrist[i]);
    placements.push({frame,side,texture:art.texture,artWristOffsetPx:distance(wrist,arm.wrist),
                     artElbowOffsetPx:distance(elbow,arm.elbow),forearmProjectionPx:distance(arm.wrist,arm.elbow),
                     referenceWristShiftPx:distance(reference[frame][side].wrist,arm.wrist),
                     referenceElbowShiftPx:distance(reference[frame][side].elbow,arm.elbow),
                     mountedJoints:arm});
  }
}
for(const a of keys) for(const b of keys){
  if(a===b) continue;
  let maxBone=0,maxMirror=0,maxEndpoint=0;
  const run=new ArmTransition(poses[a],rig);
  run.request(poses[b],0);
  const duration=run.motion.duration;
  const samples=Array.from({length:101},(_,i)=>run.at(duration*i/100));
  for(const side of sides){
    const start=poses[a][side],end=poses[b][side];
    for(let f=0;f<=100;f++){
      const t=f/100,u=t*t*t*(10+t*(-15+6*t));
      const arm=samples[f][side];
      const linearClockArm=sampleArm(start,end,rig,u,u);
      const flipped=sampleArm(reflect(start),reflect(end),rig,u,u);
      for(const [len,depth,root,tip] of [[rig.upperLength,arm.upperDepth,'shoulder','elbow'],
        [rig.forearmLength,arm.lowerDepth,'elbow','wrist']]){
        const reconstructed=Math.hypot(distance(arm[root],arm[tip]),len*Math.sin(depth));
        maxBone=Math.max(maxBone,Math.abs(reconstructed-len));
      }
      maxMirror=Math.max(maxMirror,mismatch(reflect(linearClockArm),flipped));
      if(f===0||f===100) maxEndpoint=Math.max(maxEndpoint,mismatch(arm,f===0?start:end));
    }
  }
  routes.push({from:a,to:b,maxBone,maxMirror,maxEndpoint});
}
const controller=new ArmTransition(poses[keys[0]],rig);
let maxRequestJump=0,maxRequestVelocityChange=0;
const dt=1e-5;
for(let i=1;i<=25;i++){
  const t=i*.2,key=keys[i%keys.length];
  const prev=controller.at(t-dt),before=controller.at(t);
  controller.request(poses[key],t);
  const after=controller.at(t),next=controller.at(t+dt);
  for(const side of sides){
    maxRequestJump=Math.max(maxRequestJump,mismatch(before[side],after[side]));
    for(const k of joints){
      const accelerationStep=next[side][k].map((v,j)=>(v-after[side][k][j]-before[side][k][j]+prev[side][k][j])/dt);
      maxRequestVelocityChange=Math.max(maxRequestVelocityChange,Math.hypot(...accelerationStep));
    }
  }
}
const final=controller.at(8),last=poses[keys[25%keys.length]];
const finalError=Math.max(...sides.map(side=>mismatch(final[side],last[side])));
const result={pairs:routes.length,withinOnePixel:routes.filter(r=>r.maxEndpoint<=1).length,
  maxEndpoint:Math.max(...routes.map(r=>r.maxEndpoint)),maxBone:Math.max(...routes.map(r=>r.maxBone)),
  maxMirror:Math.max(...routes.map(r=>r.maxMirror)),interruptions:25,maxRequestJump,maxRequestVelocityChange,finalError};
assert.equal(placements.find(p=>p.frame==='sending_1'&&p.side==='left').texture,
             placements.find(p=>p.frame==='speaking_3'&&p.side==='left').texture);
const fistFrames=placements.filter(p=>p.side==='left' && p.texture.endsWith('10-waist-loose-fist-left.png'));
assert.equal(fistFrames.length,3);
assert.ok(fistFrames.every(p=>p.artWristOffsetPx<1e-8 &&
  Math.abs(p.forearmProjectionPx-fistFrames[0].forearmProjectionPx)<1e-8));
for(const [from,to,leading,waiting] of [['sending_1','speaking_3','right','left'],['speaking_3','sending_1','left','right']]){
  const run=new ArmTransition(poses[from],rig);
  run.request(poses[to],0);
  const t=run.motion.duration*.15;
  assert.ok(mismatch(run.at(t)[waiting],poses[from][waiting])<1e-6);
  assert.ok(mismatch(run.at(t)[leading],poses[from][leading])>1);
}
assert.equal(result.withinOnePixel,42);
assert.ok(result.maxBone<1e-8 && result.maxMirror<1e-8,JSON.stringify(result));
assert.ok(maxRequestJump<.001 && maxRequestVelocityChange<1 && finalError<1 && !controller.motion);
const out=new URL('../reports/transition-study/calibration/',import.meta.url);
await mkdir(out,{recursive:true});
await writeFile(new URL('results.json',out),JSON.stringify({result,placements,routes},null,2)+'\n');
console.log(result);
