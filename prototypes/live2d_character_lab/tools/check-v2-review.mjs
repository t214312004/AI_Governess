// Feed identical input to the three reopened Cubism exports.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const json=async f=>JSON.parse(await readFile(f,'utf8'));
const ids=await json('authoring/v2-anatomy/ids.json');
const poses=await json('models/v2-anatomy/pose-presets.json');
const track=(await json('.cache/v2-all-frames/arm-track.json')).filter(row=>row.path);
const paths=new Set(track.map(row=>row.path)).size;
assert.equal(paths,42);
const blobs=await Promise.all(['.cache/v2-r22-snapshot/','.cache/v2-r23-snapshot/','']
  .map(root=>readFile(root+'models/v2-anatomy/original.moc3')));
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  await page.addScriptTag({path:'vendor/cubism/CubismSdkForWeb-5-r.5/Core/live2dcubismcore.min.js'});
  const result=await page.evaluate(({bytes,ids,track,poses})=>{
    const core=window.Live2DCubismCore;
    const models=bytes.map(data=>core.Model.fromMoc(core.Moc.fromArrayBuffer(
      Uint8Array.from(atob(data),x=>x.charCodeAt(0)).buffer)));
    const [old,prior,current]=models;
    function apply(model,params){
      const p=model.parameters;
      p.values.set(p.defaultValues);
      for(const [key,value] of Object.entries(params)){
        const index=p.ids.indexOf(key);
        if(index<0)throw Error(key);
        p.values[index]=value;
      }
      model.update();
    }
    const vertices=(m,id)=>m.drawables.vertexPositions[m.drawables.ids.indexOf(id)];
    const peak={};
    for(const {arm} of [...Object.values(poses),...track]){
      for(const m of models)apply(m,arm);
      for(const key of Object.keys(ids).filter(k=>/^(UpperArm|Forearm)/.test(k))){
        const a=vertices(key==='UpperArmL'?old:prior,ids[key]),b=vertices(current,ids[key]);
        if(!a.length || a.length!==b.length)throw Error(key);
        let max=peak[key]??0;
        for(let i=0;i<a.length;i+=2)
          max=Math.max(max,Math.hypot(a[i]-b[i],a[i+1]-b[i+1])*current.canvasinfo.PixelsPerUnit);
        peak[key]=max;
      }
    }
    const iris=['ArtMeshFaceDetail2','ArtMeshFaceDetail3'];
    function eye(m,id){
      const d=m.drawables,i=d.ids.indexOf(id),x=vertices(m,id).filter((_,i)=>!(i%2));
      return {x:(Math.max(...x)+Math.min(...x))/2*m.canvasinfo.PixelsPerUnit,
        opacity:d.opacities[i],masks:d.maskCounts[i]};
    }
    const gaze=[];
    for(const [key,{face}] of Object.entries(poses)){
      const {ParamThoughtGaze:amount,...shared}=face;
      if(amount!==Number(key==='sending_1'))throw Error('Unexpected thought weight '+key);
      apply(prior,shared);
      apply(current,face);
      // The adjacent mesh is the lower lip. The gaze must never move it.
      const lip='ArtMeshFaceDetail';
      if(Math.abs(eye(prior,lip).x-eye(current,lip).x)>.01)throw Error(key+' lip displacement');
      for(const id of iris){
        const a=eye(prior,id),b=eye(current,id);
        if(!a.masks || a.masks!==b.masks || Math.abs(a.opacity-b.opacity)>.001)throw Error(key+' clipping');
        gaze.push({key,id,dx:b.x-a.x,masks:b.masks});
      }
    }
    for(const open of [0,.02,.5,1])for(const weight of [0,.5,1]){
      apply(current,{...poses.sending_1.face,ParamEyeLOpen:open,ParamEyeROpen:open,ParamThoughtGaze:weight});
      for(const id of iris)
        if(Math.abs(eye(current,id).opacity-Number(open>0))>.01)throw Error('Blink '+id+' '+open);
    }
    for(const [side,id] of [['L',iris[0]],['R',iris[1]]]){
      apply(current,{ParamThoughtGaze:1,['ParamEye'+side+'Open']:0});
      if(eye(current,id).opacity!==0 || eye(current,iris.find(x=>x!==id)).opacity<.99)
        throw Error('Independent blink '+side);
    }
    return {peak,gaze};
  },{bytes:blobs.map(b=>b.toString('base64')),ids,track,poses});
  const moc3=blobs.map(data=>createHash('sha256').update(data).digest('hex'));
  console.log(result.peak,result.gaze.filter(g=>g.key==='sending_1'));
  assert.ok(Object.values(result.peak).every(px=>px<.05));
  for(const g of result.gaze)
    assert.ok(g.key==='sending_1'?g.dx>4 && g.dx<13:Math.abs(g.dx)<.1,JSON.stringify(g));
  await writeFile('reports/v2-r25/review-geometry.json',
    JSON.stringify({moc3,paths,frames:track.length,...result},null,2)+'\n');
} finally {await browser.close()}
