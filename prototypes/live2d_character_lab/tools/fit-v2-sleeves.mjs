// Local search only, retaining the hand view, support relationship and
// fixed-length chain. Suggestions need visual review before authoring.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
const browser=await chromium.launch({channel:'msedge'});
const presets=JSON.parse(await readFile('models/v2-anatomy/pose-presets.json','utf8'));
try{
 const p=await browser.newPage();
 await p.goto((process.env.LAB_URL||'http://127.0.0.1:5199')+'/v2-anatomy.html');
 await p.waitForFunction(()=>!!window.v2Inspection);
 const out={};
 for (const [k,{arm}] of Object.entries(presets)){
   out[k]=await p.evaluate(async ({k,arm})=>{
     const v=window.v2Inspection;
     v.beginRecording(k);
     v.setPoseInstant(k);
     const img=new Image();
     img.src='/generated/references/'+k+'.png';await img.decode();
     const c=document.createElement('canvas'),g=document.querySelector('#native').getContext('webgl2');
     const x=108,y=286,w=480,h=390;
     c.width=w;c.height=h;
     const ctx=c.getContext('2d');ctx.drawImage(img,342+2.2*x,38+2.2*y,w*2.2,h*2.2,0,0,w,h);
     const ref=ctx.getImageData(0,0,w,h).data;
     const pixels=new Uint8Array(4*w*h);
     const delta={};
     function score(){
       v.setParams(delta);v.advance(0);
       g.readPixels(x,900-y-h,w,h,g.RGBA,g.UNSIGNED_BYTE,pixels);
       let sum=0;
       for(let j=0;j<h;j+=2)for(let i=0;i<w;i+=2){
         const a=4*(i+j*w),b=4*(i+(h-1-j)*w);
         const alpha=ref[a+3]/255, add=(pixels[b+3]-ref[a+3])*.9;
         for(let z=0;z<3;z++)sum+=Math.abs(alpha*ref[a+z]-pixels[b+z]+add);
       }
       return sum*4/w/h/3;
     }
     score();await new Promise(requestAnimationFrame);
     const initial=score();let best=initial;
     for (const step of [1,.36])for(const side of ['Right','Left']){
       for(const [joint,span,min,max] of [['UpperAngle',1.8,-45,60],['ElbowAngle',2.8,-195,195],['ForearmDepth',.079,0,1],['WristAngle',3.4,-45,45],['CuffSlide',10,-45,70]]){
         const id='ParamArm'+side+joint;

         let chosen=delta[id]??arm[id];
         for(const sign of [-1,1]){
           const z=+(chosen+sign*span*step).toFixed(3);
           if(z<min||z>max)continue;
           delta[id]=z;const error=score();
           if(error<best-.006){chosen=z;best=error;}
         }
         delta[id]=chosen;
       }
     }
     return {initial,final:score(),changes:Object.fromEntries(Object.entries(delta).filter(([id,val])=>arm[id]!==val))};
   },{k,arm});console.log(k,JSON.stringify(out[k]));
 }
 await writeFile('.cache/arm-fit.json',JSON.stringify(out,null,2));
}finally{await browser.close()}
