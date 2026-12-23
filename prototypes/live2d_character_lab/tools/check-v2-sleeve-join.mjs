// Compare cloth on either side of the actual uninked elbow seam. Sample
// both materials at corresponding UVs using the released Cubism Core geometry.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import utils from 'playwright-core/lib/utilsBundle';

const root='models/v2-anatomy/';
const json=async f=>JSON.parse(await readFile(f,'utf8'));
const {FileReferences:files}=await json(root+'original.model3.json');
const ids=await json('authoring/v2-anatomy/ids.json');
const {anatomy}=await json('authoring/v2-anatomy/parts-spec.json');
const hash=data=>createHash('sha256').update(data).digest('hex');
const moc=await readFile(root+files.Moc);
const snapshot=process.argv[2]||'.cache/v2-r19-snapshot';
const old=snapshot+'/'+root;
const raw=root+'original.4096/texture_00.png';
const material=root+files.Textures[0];
const previous=old+(await json(old+'original.model3.json')).FileReferences.Textures[0];
const poses=await json(root+'pose-presets.json');
const arms = table => Object.fromEntries(Object.entries(table).map(([key,p]) => [key,p.arm]));
// The clasp fit changed in r25. Compare the same current UV probes on
// each material, keeping the six other poses fixed to their baseline.
const baselineArms=arms(await json(old+'pose-presets.json'));
const idle=poses.idle_listen_1.arm;
for(const k of ['ShoulderX','ForearmDepth','UpperAngle','WristAngle','CuffSlide'])
  baselineArms.idle_listen_1['ParamArmRight'+k]=idle['ParamArmRight'+k];
assert.deepEqual(arms(poses),baselineArms,'Unexpected pose change');
const track=await json('.cache/v2-all-frames/arm-track.json');
const samples=[...Object.entries(poses).map(([key,{arm}])=>({key,arm})),
  ...track.filter(f=>f.path).map(({path,arm,file})=>({key:path,arm,file}))];
const original=await readFile(old+files.Moc);
const oldIds=await json(snapshot+'/authoring/v2-anatomy/ids.json');
const textures=await Promise.all([raw,previous,material].map(f=>readFile(f)));
const last=(process.argv[3]||'.cache/v2-r22-snapshot')+'/'+root;
const atlas='original.4096/texture_00.png';
assert.equal(hash(await readFile(last+atlas)),hash(textures[0]),'r22 comparison requires an identical raw atlas');
const lastLight=await readFile(last+(await json(last+'original.model3.json')).FileReferences.Textures[0]);
const [base,before,after,prior]=[...textures,lastLight].map(data=>utils.PNG.sync.read(data));
const {width:w,height:h}=base;
for(const img of [before,after,prior]){
  assert.equal(img.width,w);assert.equal(img.height,h);
  if(img!==before)for(let i=3;i<base.data.length;i+=4)if(base.data[i]!==img.data[i])throw Error('Alpha changed '+i);
}
const browser=await chromium.launch({channel:'msedge'});
let probes;
try{
  const page=await browser.newPage();
  await page.route('https://cloth.invalid/**',r=>r.fulfill(r.request().url().endsWith('/base')
    ? {body:textures[0],contentType:'image/png'}:{body:'<body></body>',contentType:'text/html'}));
  await page.goto('https://cloth.invalid/');
  await page.addScriptTag({path:'vendor/cubism/CubismSdkForWeb-5-r.5/Core/live2dcubismcore.min.js'});
  probes=await page.evaluate(async ({ids,bytes,oldBytes,oldIds,samples,A,w,h})=>{
    const core=window.Live2DCubismCore;
    const moc=core.Moc.fromArrayBuffer(Uint8Array.from(atob(bytes),s=>s.charCodeAt(0)).buffer);
    const m=core.Model.fromMoc(moc),d=m.drawables,p=m.parameters;
    const {CanvasOriginX:cx,CanvasOriginY:cy,PixelsPerUnit:ppu}=m.canvasinfo;
    const image=new Image();image.src='/base';await image.decode();
    const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
    const g=canvas.getContext('2d');g.drawImage(image,0,0);
    const raw=g.getImageData(0,0,w,h).data;
    const index=Object.fromEntries(Object.entries(ids).map(([key,id])=>[key,d.ids.indexOf(id)]));
    // Reopening and re-exporting a native project can move packed UVs.
    // Check each mesh independently, then address the same source texel.
    const oldMoc=core.Moc.fromArrayBuffer(Uint8Array.from(atob(oldBytes),s=>s.charCodeAt(0)).buffer);
    const oldModel=core.Model.fromMoc(oldMoc);
    oldModel.update();m.update();
    const offsets={};
    for(const side of ['L','R'])for(const part of ['ForearmSide','UpperArm']){
      const key=part+side,i=index[key],od=oldModel.drawables,j=od.ids.indexOf(oldIds[key]);
      const prev=od.vertexUvs[j],now=d.vertexUvs[i];
      if(j<0||od.textureIndices[j]!==0||prev.length!==now.length||
         od.indices[j].length!==d.indices[i].length||od.indices[j].some((n,k)=>n!==d.indices[i][k])||
         od.vertexPositions[j].some((n,k)=>{
           // The new left sleeve narrows in X at rest. Its vertical
           // registration, UV mapping and vertex order must be unchanged.
           const tolerance=side==='L' && k%2===0 ? (part==='UpperArm'?11:21) : .05;
           return Math.abs(n-d.vertexPositions[i][k])*ppu>tolerance;
         }))
        throw Error('Unregistered sleeve mesh '+key);
      const dx=Math.round((prev[0]-now[0])*w),dy=Math.round((now[1]-prev[1])*h);
      if(now.some((v,k)=>Math.abs((prev[k]-v)*(k%2?-h:w)-(k%2?dy:dx))>.01))
        throw Error('Nonrigid atlas repack '+key);
      offsets[key]=(dx+dy*w)*4;
    }
    oldModel.release();oldMoc._release();
    // Coordinates in a frame rotating with the upper arm. Project the
    // mesh to parallel columns spaced 2 px apart, with 1 px axial steps.
    const width=65,height=123;
    function raster(name,ox,oy,c,s){
      const id=index[name],xy=d.vertexPositions[id],uv=d.vertexUvs[id],tri=d.indices[id];
      if(d.textureIndices[id]!==0)throw Error(name);
      const pixels=new Int32Array(width*height).fill(-1);
      if(d.opacities[id]<.1)return pixels;
      const vertex=i=>{
        const x=cx+600+xy[2*i]*ppu-ox,y=cy-xy[2*i+1]*ppu-oy;
        return [(x*c+y*s)/2+32,y*c-x*s+111,uv[2*i]*w,(1-uv[2*i+1])*h];
      };
      for(let i=0;i<tri.length;i+=3){
        const [x,y,u,v]=vertex(tri[i]),[a,b,f,l]=vertex(tri[i+1]),[e,j,n,q]=vertex(tri[i+2]);
        const det=(a-x)*(j-y)-(b-y)*(e-x);
        if(Math.abs(det)<1e-6)continue;
        const x0=Math.max(0,Math.ceil(Math.min(x,a,e))),x1=Math.min(width-1,Math.max(x,a,e));
        const y0=Math.max(0,Math.ceil(Math.min(y,b,j))),y1=Math.min(height-1,Math.max(y,b,j));
        for(let t=y0;t<=y1;t++)for(let r=x0;r<=x1;r++){
          const k=((r-x)*(j-y)-(t-y)*(e-x))/det,z=((t-y)*(a-x)-(r-x)*(b-y))/det;
          if(k<0||z<0||k+z>1)continue;
          const offset=4*(Math.floor(v+k*(l-v)+z*(q-v))*w+Math.floor(u+k*(f-u)+z*(n-u)));
          if(raw[offset+3]>=128)pixels[t*width+r]=offset;
        }
      }
      return pixels;
    }
    const rows=[];
    for(const sample of samples){
      p.values.set(p.defaultValues);
      for(const [name,v] of Object.entries(sample.arm)){
        const idx=p.ids.indexOf(name);
        if(idx>=0)p.values[idx]=v;
      }
      m.update();
      for(const side of ['Left','Right']){
        const val=q=>sample.arm['ParamArm'+side+q];
        const angle=Math.abs(val('ElbowAngle'));
        // Beyond 105 degrees the forearm crosses in front of the upper
        // arm; a contour and shadow are intentional at that overlap.
        if(!(angle<=105))continue;
        const rad=val('UpperAngle')*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad);
        const length=A.l_upper*(1-.38*val('UpperDepth'));
        const ox=A.x_mid+(side==='Left'?1:-1)*A.shoulder_half_span+val('ShoulderX')-length*s;
        const oy=A.shoulder_y+val('ShoulderY')+length*c;
        const [upper,fore,ink,fold,tip]=['UpperArm','ForearmSide','ElbowInk','ElbowFold','ElbowTip'].map(k=>raster(k+side[0],ox,oy,c,s));
        const pairs=[];
        for(let x=0;x<width;x++){
          let i=x;
          while(i<fore.length && fore[i]<0)i+=width;
          if(i<width*5||i>=fore.length-5*width)continue;
          const a=upper[i-4*width],b=fore[i+4*width];
          if(a<0||b<0||upper[i]<0||raw[a+1]<135||raw[b+1]<135)continue;
          let clean=true;
          for(let j=i-width*4;j<=i+width*4;j+=width){
            if(ink[j]>=0||fold[j]>=0||tip[j]>=0)clean=false;
          }
          if(clean)pairs.push([a,b,a+offsets['UpperArm'+side[0]],b+offsets['ForearmSide'+side[0]]]);
        }
        rows.push({key:sample.key,file:sample.file,side,angle,pairs});
      }
    }
    m.release();moc._release();
    return rows;
  },{ids,bytes:moc.toString('base64'),oldBytes:original.toString('base64'),oldIds,samples,A:anatomy,w,h});
}finally{await browser.close()}
const groups=new Map();
for(const {key,file,side,angle,pairs} of probes){
  const bucket=file?side+(angle<30?' 0–30':angle<65?' 30–65':' 65–105'):key+' '+side;
  if(!groups.has(bucket))groups.set(bucket,[]);
  groups.get(bucket).push(...pairs);
}
function stats(pairs){
  for(const [a,b,c,d] of pairs)if(before.data[c+3]!==after.data[a+3]||before.data[d+3]!==after.data[b+3])
    throw Error('Mismatched seam alpha');
  const score=({data},offset)=>{
    const gaps=pairs.map(pair=>{
      const a=pair[offset],b=pair[offset+1];
      return (Math.abs(data[a]-data[b])+Math.abs(data[a+1]-data[b+1])+Math.abs(data[a+2]-data[b+2]))/3;
    }).sort((a,b)=>a-b);
    return {mean:+(gaps.reduce((sum,x)=>sum+x,0)/gaps.length).toFixed(2),
            p95:+gaps[Math.floor(.95*gaps.length)].toFixed(2)};
  };
  return {n:pairs.length,r19:score(before,2),r22:score(prior,0),r25:score(after,0)};
}
assert.ok(probes.every(row=>Number.isFinite(row.angle)));
const summary=Object.fromEntries([...groups].filter(([,pairs])=>pairs.length).map(([k,pairs])=>[k,stats(pairs)]));
// Report both the original measurement and a matched cloth-only subset.
// The short outline on ForearmSideL is now part of the baked material.
// Apply the same green threshold to both versions and keep identical pairs.
const all=probes.filter(r=>r.file).flatMap(r=>r.pairs);
const transitions=stats(all);
const fabric=([a,b,c,d])=>after.data[a+1]>=135 && after.data[b+1]>=135 &&
  prior.data[a+1]>=135 && prior.data[b+1]>=135 &&
  before.data[c+1]>=135 && before.data[d+1]>=135;
const fabricOnly=stats(all.filter(fabric));
const paths=new Set(samples.filter(f=>f.file).map(f=>f.key)).size;
const result={moc3:hash(moc),baseline:hash(original),r22Material:hash(lastLight),textures:textures.map(hash),paths,transitionFrames:samples.filter(f=>f.file).length,
  metric:'Mean absolute RGB channel step at +/-4 px from the forearm edge along the upper-arm axis, before torso occlusion or the separate elbow lighting pass. Elbow angle <=105 degrees, no separate ink, tip or fold between samples. Units 0–255.',transitions,summary,
  fabricOnly:{...fabricOnly,metric:'Matched subset with green >= 135 on both sides of the seam in all three materials, excluding dark outlines baked into the atlas.'}};
console.log({paths,transitions,fabricOnly});
for(const [label,r] of Object.entries(summary)){
  console.log(label,r.n,r.r19.mean,r.r22.mean,r.r25.mean);
  assert.ok(r.r25.mean<r.r19.mean,label);
}
assert.equal(paths,42);
assert.ok(transitions.r25.mean<transitions.r22.mean);
assert.ok(fabricOnly.r25.mean<fabricOnly.r22.mean);
assert.ok(summary['collecting_1 Left'].r25.mean<summary['collecting_1 Left'].r19.mean);
await writeFile('reports/v2-r25/sleeve-join.json',JSON.stringify(result,null,2)+'\n');
