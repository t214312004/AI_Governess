// Sample both the baked nod and the SDK's live transition out of it.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
const out='reports/v2-r25/';
const b=await chromium.launch({channel:'msedge'});
try {
 const p=await b.newPage();
 await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
 await p.waitForFunction(()=>!!window.v2Inspection);
 await p.waitForFunction(()=>{
   const gl=document.querySelector('#native').getContext('webgl2');
   const pixel=new Uint8Array(4);
   gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
   return pixel[3]>200;
 });
 const {strip,...r}=await p.evaluate(ids=>{
   const v=window.v2Inspection;
   v.beginRecording('sending_1');
   const button=document.querySelector('#thought');
   button.click();
   const native=document.querySelector('#native');
   const canvas=document.createElement('canvas');
   canvas.width=1200;canvas.height=552;
   const ctx=canvas.getContext('2d');
   ctx.fillStyle='#ede9e2';ctx.fillRect(0,0,1200,552);
   const frames=[0,13,17,25,35,45,49,53,60,72],samples=[];
   const center=m=>[0,1].map(i=>m.vertices.filter((_,j)=>j%2===i).reduce((a,b)=>a+b,0)*2048/m.vertices.length*(i?-1:1));
   for(let i=0;i<=72;i++) {
     v.advance(i?1/30:0);
     const {params:q,meshes:m}=v.snapshot();
     const orig=center(m.ArtMeshMouthClose),mouth=center(m[ids.MouthThink]);
     samples.push({i,eye:q.ParamEyeLOpen,pitch:q.ParamProportion,dx:mouth[0]-orig[0],dy:mouth[1]-orig[1],alpha:m[ids.MouthThink].opacity});
     const j=frames.indexOf(i);
     if(j>=0){
       const x=240*(j%5),y=Math.floor(j/5)*276;
       ctx.drawImage(native,230,73,240,250,x,y,240,250);
       ctx.fillStyle='#213142';ctx.font='15px Segoe UI';ctx.fillText((i/30).toFixed(2)+' s',x+12,y+266);
     }
   }
   v.advance(1.12);
   v.advance(1/24,new Float32Array(920).fill(.65));
   const open=v.snapshot();
   v.transitionTo('speaking_7');
   for(let i=0;i<36;i++)v.advance(1/24,new Float32Array(920));
   const end=v.snapshot();
   return {strip:canvas.toDataURL('image/jpeg',.97),samples,
     maxDrift:Math.max(...samples.map(s=>Math.hypot(s.dx-samples[0].dx,s.dy-samples[0].dy))),
     speech:[open.params.ParamMouthOpenY,open.meshes[ids.MouthThink].opacity,open.meshes[ids.MouthThinkMask].opacity],
     exit:[end.currentPoseKey,end.params.ParamProportion,end.params.ParamMouthThink,button.getAttribute('aria-pressed'),end.loads]};
 },ids);
 await writeFile(out+'thought-sdk.jpg',Buffer.from(strip.split(',')[1],'base64'));
 await writeFile(out+'thought-check.json',JSON.stringify(r,null,2)+'\n');
 console.log(r.samples[0],r.samples[35],r.samples[72],r.maxDrift,r.speech,r.exit);
 assert.ok(r.samples[0].eye>.9 && r.samples[72].eye>.9);
 assert.ok(r.samples[35].eye<.01 && Math.abs(r.samples[35].pitch+2.2)<.001);
 assert.ok(r.samples.every(s=>s.alpha>.99));
 assert.ok(r.maxDrift<1);
 assert.ok(r.speech[0]>.3 && r.speech[1]<.01 && r.speech[2]<.01);
 assert.deepEqual(r.exit,['speaking_7',0,0,'false',1]);
} finally {await b.close()}
