// Calibrate the approved v11 controls in the v2 viewport. Use soft ink
// regions to avoid fitting hair or the hand to features near the eyes.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
const dir='models/v2-anatomy/';
const json=async path=>JSON.parse(await readFile(dir+path,'utf8'));
const motions=(await json('original.model3.json')).FileReferences.Motions;
const names=new Set();
const result={};
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  await page.goto((process.env.LAB_URL||'http://127.0.0.1:5199')+'/v2-anatomy.html');
  await page.waitForFunction(()=>!!window.v2Inspection);
  await page.evaluate(()=>window.v2Inspection.beginRecording('idle_listen_1'));
  for (const [name,[{File}]] of Object.entries(motions)) {
    if(!name.startsWith('Reference_')||names.has(File))continue;
    names.add(File);
    const key=name.slice(10);
    const start=Object.fromEntries((await json(File)).Curves.map(({Id,Segments})=>[Id,Segments[1]]));
    result[key]=await page.evaluate(async ({key,start})=>{
      const v=window.v2Inspection, canvas=document.querySelector('#native');
      const g=canvas.getContext('webgl2');
      const img=new Image();
      img.src='/generated/references/'+key+'.png';
      await img.decode();
      const x=269,y=138,w=164,h=130;
      const ref=document.createElement('canvas');
      ref.width=w;ref.height=h;
      const ctx=ref.getContext('2d');
      ctx.drawImage(img,342+x*2.2,38+y*2.2,w*2.2,h*2.2,0,0,w,h);
      const base=ctx.getImageData(0,0,w,h).data;
      const pixels=new Uint8Array(4*w*h);
      const region=[];
      for(let j=0;j<h;j++)for(let i=0;i<w;i++){
        const dy=j-44,dx=i-81;
        if((Math.abs(dx)<74&&j<71&&j>4)||(Math.abs(dx)<32&&j>=71&&j<124))
          region.push([4*(j*w+i),4*((h-1-j)*w+i),j<30?.75:j<72?1.4:1]);
      }
      const deltas={};
      v.clearOverrides();v.setParams(start);
      function error(){
        v.setParams(deltas);v.advance(0);
        g.readPixels(x,canvas.height-y-h,w,h,g.RGBA,g.UNSIGNED_BYTE,pixels);
        let sum=0;
        for(const [a,b,weight] of region){
          const diff=Math.abs(base[a+1]-pixels[b+1])+.4*Math.abs(base[a]-pixels[b]);
          sum+=weight*diff;
        }
        return sum/region.length;
      }
      error();await new Promise(requestAnimationFrame);
      let best=error();
      const initial=best;
      const axes=[
        ['HeadTilt',[-6,-4.5,-3,-1.5,0,1.5,3,4.5,6],.65,-6,6],
        ['AngleX',[-6,-3,0,3,6],1.3,-6,6],
        ['AngleY',[-4,-2,0,2,4],.85,-4,4],
      ];
      if(start.ParamEyeLOpen>.75) axes.push(
        ['EyeBallX',[-.75,-.45,-.15,0,.2,.4,.6,.8,1],.11,-1,1],
        ['EyeBallY',[-.55,-.25,0,.25,.55],.09,-.7,.7],
        ...['BrowLY','BrowRY','BrowLAngle','BrowRAngle'].map(id=>[id,[-.65,-.3,0,.3,.65],.14,-.85,.85]));
      if(!start.ParamMouthThink) axes.push(['MouthWidth',[-.45,-.2,0,.2,.45],.1,-.65,.65]);
      if(key==='collecting_2')axes.push(['MouthOpenY',[.26,.38,.5,.62],.05,.18,.66]);
      if(!['idle_listen_1','idle_listen_4','speaking_1'].includes(key)){
        for(let pass=0;pass<2;pass++) for(const [axis,grid,step,min,max] of axes){
          const id='Param'+axis;
          let value=deltas[id]??start[id];
          for(const test of (pass?[Math.max(min,value-step),Math.min(max,value+step)]:grid)){
            deltas[id]=test;
            const e=error();
            if(e<best-.004){best=e;value=test;}
          }
          deltas[id]=value;
        }
      }
      const final=error();
      return {initial,final,parameters:Object.fromEntries(Object.entries(deltas).filter(([k,val])=>val!==start[k]))};
    },{key,start});
    console.log(key,JSON.stringify(result[key]));
  }
  await writeFile(process.argv[2]||'.cache/face-fit-r6.json',JSON.stringify(result,null,2)+'\n');
}finally{await browser.close()}
