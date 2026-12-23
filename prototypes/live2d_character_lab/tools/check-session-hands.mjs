// Use the installed Cubism Core, including its actual parameter clamps and topology.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {planMove,sampleMove} from '../viewer/v2-session-hands.mjs';
import assert from 'node:assert/strict';
const dir='../../ai_voice_assistant/assets/live2d/';
const json=async p=>JSON.parse(await readFile(p));
const ids=await json('authoring/v2-anatomy/ids.json');
const presets=await json(dir+'pose-presets.json');
const pose=k=>({...presets[k].arm,...presets[k].face,ParamBreath:0});
const paths=[];
for(const [a,b] of [['speaking_3','speaking_7'],['speaking_7','hot_listen_1']]){
 const move=planMove(pose(a),pose(b)), frames=[];
 for(let i=0;i<=Math.ceil(120*move.duration);i++){
   const t=Math.min(i/120,move.duration);
   frames.push({t,pose:sampleMove(move,t)});
 }
 assert.deepEqual(frames[0].pose,pose(a));
 assert.deepEqual(frames.at(-1).pose,pose(b));
 paths.push({a,b,frames});
}
const browser=await chromium.launch({channel:'msedge',headless:true});
try {
 const p=await browser.newPage();
 await p.route('http://localhost/**',r=>{
   const name=new URL(r.request().url()).pathname.slice(1);
   if(!name)return r.fulfill({contentType:'text/html',body:'<script src="/core.js"></script>'});
   return r.fulfill({path:name.startsWith('viewer/')?name:dir+name});
 });
 await p.goto('http://localhost/');
 const result=await p.evaluate(async({ids,paths})=>{
   const {bindCurl}=await import('/viewer/v2-finger-curl.mjs');
   const lib=window.Live2DCubismCore;
   const moc=lib.Moc.fromArrayBuffer(await (await fetch('/original.moc3')).arrayBuffer());
   const model=lib.Model.fromMoc(moc), d=model.drawables, par=model.parameters;
   const vertices=i=>d.vertexPositions[i];
   const curl=bindCurl({getModel:()=>model,update:()=>model.update(),getDrawableVertices:vertices});
   const {PixelsPerUnit:u,CanvasOriginX:x,CanvasOriginY:y}=model.canvasinfo;
   const index=name=>d.ids.indexOf(ids[name]);
   const anchor=name=>{
     const v=vertices(index(name));let best=Infinity,k=0;
     for(let i=0;i<v.length;i+=2){
       const dist=Math.hypot(x+v[i]*u-256,y-v[i+1]*u-1616);
       if(dist<best){best=dist;k=i}
     }
     return [name,best,k];
   };
   const anchors=['Hand13','Hand11','Hand05','Hand09'].map(anchor);
   const area=(v,i,j,k)=>(v[2*j]-v[2*i])*(v[2*k+1]-v[2*i+1])-(v[2*j+1]-v[2*i+1])*(v[2*k]-v[2*i]);
   const rows=[];
   const contact={};
   for(const [shape,name] of [[6,'Hand13'],[2,'Hand05']]){
     const i=index(name),v=vertices(i),tri=d.indices[i];
     par.values[par.ids.indexOf('ParamArmRightHandShape')]=shape;
     par.values[par.ids.indexOf('ParamArmRightFlex')]=shape===6?.875:.99;
     par.values[par.ids.indexOf('ParamArmRightWristAngle')]=shape===6?8:5;
     model.update();
     const xy=()=>Array.from({length:v.length/2},(_,j)=>[256-(x+u*v[2*j]),1616-(y-u*v[2*j+1])]);
     const neutral=xy();
     const undo=curl({ParamArmRightHandShape:shape,ParamArmRightUpperAngle:0,ParamArmRightElbowAngle:0,ParamArmRightWristAngle:shape===6?8:5},.5625);
     contact[name]={neutral,projected:xy(),tri:Array.from(tri)};
     undo();
   }
   for(const path of paths) for (const {t,pose} of path.frames) {
     for(const [k,v] of Object.entries(pose)) if(par.ids.includes(k))par.values[par.ids.indexOf(k)]=v;
     model.update();
     const i=index(pose.ParamArmRightHandShape===2?'Hand05':'Hand13'),orig=vertices(i).slice(),v=vertices(i);
     const undo=curl(pose,pose.fingerBend);
     let minRatio=1,flips=0,peak=0;
     if(undo){
       const tri=d.indices[i];
       for(let j=0;j<tri.length;j+=3){
         const a=tri[j],b=tri[j+1],c=tri[j+2];
         const ratio=area(v,a,b,c)/area(orig,a,b,c);
         if(ratio<=0) flips++;
         if(isFinite(ratio)) minRatio=Math.min(minRatio,ratio);
       }
       for(let j=0;j<v.length;j+=2)peak=Math.max(peak,u*Math.hypot(v[j]-orig[j],v[j+1]-orig[j+1]));
     }
     const hands=['Right','Left'].map((side,n)=>{
       const k='ParamArm'+side;
       const name='Hand'+String((n?[2,4,7,10,12]:[1,3,5,8,9,11,13,14,15])[pose[k+'HandShape']]).padStart(2,'0');
       const idx=index(name);
       return {name,opacity:d.opacities[idx],flex:pose[k+'Flex'],wrist:pose[k+'WristAngle'],slide:pose[k+'CuffSlide'],elbow:pose[k+'ElbowAngle']};
     });
     rows.push({path:path.a,t,hands,flips,minRatio,peak});
     undo?.();
     if(orig.some((x,i)=>x!==v[i]))throw Error('Restore failed');
   }
   return {anchors,rows,contact};
 },{ids,paths});
 await writeFile('reports/v2-r25/session4/geometry.json',JSON.stringify(result));
 console.log(result.anchors,result.rows.length,'minRatio',Math.min(...result.rows.map(x=>x.minRatio)),'peak',Math.max(...result.rows.map(x=>x.peak)));
 assert.ok(result.rows.every(r=>r.hands.every(h=>h.opacity>.99)&&!r.flips));
 assert.ok(result.rows.some(r=>r.peak>10));
}finally{await browser.close()}
