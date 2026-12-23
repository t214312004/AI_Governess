// Deterministic full-stage SDK preview, paired with a wrist-local crop.
import {build} from 'vite';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {planMove,sampleMove} from '../viewer/v2-session-hands.mjs';

const output='reports/v2-r25/session4/';
const assets='../../ai_voice_assistant/assets/live2d/';
const poses=JSON.parse(await readFile(assets+'pose-presets.json'));
const pose=k=>({...poses[k].arm,...poses[k].face,ParamBreath:0});
const move=planMove(pose('speaking_7'),pose('hot_listen_1'));
const frames=Array.from({length:16},(_,i)=>sampleMove(move,(10+i)/30));
const [bundle]=await build({configFile:false,publicDir:false,logLevel:'error',
 resolve:{alias:{'@cubism':resolve('vendor/cubism/CubismSdkForWeb-5-r.5/Framework/src')}},
 plugins:[{name:'test-pose',transform(code,id){
   if(id.endsWith('v2-session.ts'))return code.replace('alpha:true','alpha:true,preserveDrawingBuffer:true')
    .replace('for (const [id, value]', 'if (window.sample) current=window.sample; for (const [id, value]');
 }}],
 build:{write:false,lib:{entry:resolve('viewer/v2-session.ts'),name:'Test',formats:['iife']}}});
const browser=await chromium.launch({channel:'msedge',headless:true});
try{
 const p=await browser.newPage({viewport:{width:2109,height:1909}});
 p.on('pageerror',err=>console.error(err));
 await p.addInitScript(()=>{
   globalThis.raf=[];
   globalThis.requestAnimationFrame=f=>raf.push(f);
   globalThis.EventSource=class {constructor(){window.stage=this}};
 });
 await p.route('**/*',r=>{
   const k=new URL(r.request().url()).pathname.slice(1);
   if(k==='session.js')return r.fulfill({body:bundle.output[0].code,contentType:'text/javascript'});
   if(k==='viewport.json')return r.fulfill({json:{offset:-100}});
   if(k==='background.png')return r.fulfill({path:output+'../session3/background.png'});
   if(['ready','failed'].includes(k))return r.fulfill({status:204});
   return r.fulfill({path:assets+(k||'index.html')});
 });
 await p.goto('http://localhost/');
 await p.waitForFunction(()=>window.stage&&raf.length,null,{polling:40,timeout:8000});
 const data=await p.evaluate(async frames=>{
   const canvas=document.querySelector('canvas'),c=document.createElement('canvas');
   c.width=1440;c.height=628;const g=c.getContext('2d');
   g.fillStyle='#eee4da';g.fillRect(0,0,c.width,c.height);
   stage.onmessage({data:JSON.stringify({state:'HOT_LISTEN',epoch:'test',paused:false,rms:0})});
   for(let i=-6;i<frames.length;i++){
     const pose=window.sample=frames[Math.max(0,i)];
     raf.shift()(1000+40*i);
     if(i<0){await new Promise(r=>setTimeout(r,65));continue}
     const a=k=>pose['ParamArmRight'+k],ua=a('UpperAngle')*Math.PI/180,fa=ua+a('ElbowAngle')*Math.PI/180;
     const l=416*(1-.38*a('UpperDepth')),f=376*(1-.35*a('ForearmDepth'));
     const x=856+a('ShoulderX')-l*Math.sin(ua)-f*Math.sin(fa)-64;
     const y=824+a('ShoulderY')+l*Math.cos(ua)+f*Math.cos(fa)+42;
     const left=(i%8)*180,top=Math.floor(i/8)*314;
     g.save();g.beginPath();g.rect(left,top,179,313);g.clip();
     g.translate(left+97,top+217);g.scale(.75,.75);g.rotate(-fa-Math.PI);
     g.drawImage(canvas,-x,-y);g.restore();
     g.fillStyle='#153346';g.fillRect(left,top,86,18);g.fillStyle='white';g.font='14px Consolas';
     g.fillText((10+i)+' • '+a('HandShape')+' '+a('Flex').toFixed(2),left+4,top+14);
     g.fillStyle='#b63541';g.fillRect(left+95,top+215,4,4);
   }
   return c.toDataURL();
 },frames);
 await writeFile(output+'preview.png',Buffer.from(data.split(',')[1],'base64'));
}finally{await browser.close()}
