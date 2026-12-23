// Classify r25 exporter diagnostics independently of live SDK behavior.
// Do not delete or suppress the source warnings.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const dir='models/v2-anatomy/';
const warnings=JSON.parse(await readFile(dir+'export-warnings.json','utf8'));
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
const rules={
  duplicate:/^Duplicate layer names/,
  bounds:/neutral pose deviates from PSD/,
  notable:/neutral pose has notable deviation from PSD/,
  extremes:/Incomplete drawable geometry/,
  lashOrder:/FractionalDrawOrderNotStorable/,
  resolution:/Atlas holds/,
};
const categories=Object.fromEntries(Object.entries(rules).map(([key,re])=>[
  key,warnings.flatMap((text,i)=>re.test(text)?[i+1]:[])]));
const counts=Object.fromEntries(Object.entries(categories).map(([k,v])=>[k,v.length]));
const requirements=categories.extremes.map(n=>warnings[n-1].split('missing=')[1].split(', ').sort());
const meshes=['ArtMeshFace','ArtMeshEyebrowR',ids.MouthThink,ids.MouthThinkMask];
for(const list of requirements)assert.deepEqual(list,meshes.slice().sort());
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await page.waitForFunction(()=>!!window.v2Inspection);
  const check=await page.evaluate(({meshes,ids})=>{
    const v=window.v2Inspection;
    v.beginRecording('idle_listen_1');
    v.setPoseInstant('idle_listen_1');
    const x=[-6,-3,0,3,6],y=[-4,-2,0,2,4],tilt=x;
    const states=[
      {eye:1,think:0,mouth:0},{eye:0,think:1,mouth:0},
      {eye:.5,think:0,mouth:.5},{eye:1,think:0,mouth:1},
    ];
    const required=[...meshes,'ArtMeshEyeCloseL','ArtMeshEyeCloseR','ArtMeshMouthOpen'];
    const bounds=Object.fromEntries(required.map(id=>[id,{minArea:Infinity,peakOpacity:0,visible:0}]));
    let count=0;
    for(const a of x)for(const b of y)for(const c of tilt)for(const state of states){
      const input={ParamAngleX:a,ParamAngleY:b,ParamHeadTilt:c,ParamEyeLOpen:state.eye,
        ParamEyeROpen:state.eye,ParamMouthThink:state.think,ParamMouthOpenY:state.mouth};
      v.setParams(input);
      v.advance(0);
      const s=v.snapshot();
      for(const [id,value] of Object.entries(input)){
        if(Math.abs(s.params[id]-value)>1e-5)throw Error('Clamped '+id+' at '+value);
      }
      for(const id of required){
        const m=s.meshes[id],stats=bounds[id];
        if(!m || !m.vertices.length || !m.vertices.every(Number.isFinite))throw Error('Geometry '+id);
        stats.peakOpacity=Math.max(stats.peakOpacity,m.opacity);
        if(m.opacity>.5){
          stats.visible++;
          const xs=m.vertices.filter((_,i)=>i%2===0),ys=m.vertices.filter((_,i)=>i%2===1);
          const area=(Math.max(...xs)-Math.min(...xs))*(Math.max(...ys)-Math.min(...ys));
          stats.minArea=Math.min(stats.minArea,area);
        }
      }
      for(const id of ['ArtMeshFace','ArtMeshEyebrowR'])if(s.meshes[id].opacity<.99)throw Error('Hidden '+id);
      for(const id of [ids.MouthThink,ids.MouthThinkMask]){
        if(Math.abs(s.meshes[id].opacity-state.think)>.001)throw Error('Unexpected lip mask '+id);
      }
      count++;
    }
    return {x,y,tilt,states,count,bounds};
  },{meshes,ids});
  const result={moc3:createHash('sha256').update(await readFile(dir+'original.moc3')).digest('hex'),
    total:warnings.length,counts,oneBasedIndices:categories,check,errors};
  await writeFile('reports/v2-r25/warning-review.json',JSON.stringify(result,null,2)+'\n');
  console.log(counts,check.count,check.bounds);
  assert.equal(Object.values(categories).flat().length,warnings.length);
  assert.equal(new Set(Object.values(categories).flat()).size,warnings.length);
  for(const b of Object.values(check.bounds))assert.ok(b.visible>0 && b.minArea>0);
  assert.deepEqual(errors,[]);
}finally{await browser.close()}
