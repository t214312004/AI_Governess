import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const out='reports/g2/g2d';
const origin='http://127.0.0.1:5187';
const art=JSON.parse(await readFile('design/palm-transition.json','utf8'));
const spec=JSON.parse(await readFile('design/gesture-g2a.json','utf8'));
const {left,top,size,pixels}=spec.pointSleeveFit.viewport;
const stages=[0,.25,.5,.75,1];
await mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  await page.route(origin+'/chest-shoulder-review.html',route=>route.fulfill({
    contentType:'text/html',
    body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(origin+'/chest-shoulder-review.html');
  const result=await page.evaluate(async ({art,left,top,size,pixels,stages})=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {bindChestShoulder}=await import('/viewer/chest-shoulder.ts');
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=pixels;
    const gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    avatar.sourceViewport({left,top,width:size,height:size});
    const {drawables,canvasinfo}=avatar.getModel().getModel();
    const edit=bindChestShoulder(drawables,canvasinfo);
    const buffer=document.createElement('canvas');
    buffer.width=buffer.height=pixels;
    const ctx=buffer.getContext('2d',{willReadFrequently:true});
    const source=new Image();
    source.src='/generated/references/speaking_3.png';
    await source.decode();
    ctx.drawImage(source,art.originX+left,top,size,size,0,0,pixels,pixels);
    const columns=Array.from({length:15},(_,i)=>565+5*i);
    const mirror=2*(art.mirrorAxis-art.originX-left)*pixels/size;
    function contour(side){
      const rgba=ctx.getImageData(0,0,pixels,pixels).data;
      return columns.map(x=>{
        const col=side?Math.round(mirror-x):x;
        for(let y=355;y<520;y++)if(rgba[(y*pixels+col)*4+3]>=180)return y;
        throw new Error('Shoulder contour missing in column '+col);
      });
    }
    const target=contour(0);
    const render=(side,t,rounded)=>{
      gl.clearColor(0,0,0,0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,parameters:{
        ...gestureG2a(t,0,side,'chest'),ParamEyeLOpen:1,ParamEyeROpen:1,ParamBreath:0,
      },editDrawables:rounded?()=>edit(t,side):undefined},0,canvas);
    };
    const areas=side=>['GesturePassiveYoke','GesturePassiveShoulder'].flatMap(name=>{
      const i=drawables.ids.indexOf(art.ids[name][side]);
      const v=drawables.vertexPositions[i],tri=drawables.indices[i], out=[];
      for(let j=0;j<tri.length;j+=3){
        const a=tri[j]*2,b=tri[j+1]*2,c=tri[j+2]*2;
        out.push(((v[b]-v[a])*(v[c+1]-v[a+1])-(v[b+1]-v[a+1])*(v[c]-v[a]))*canvasinfo.PixelsPerUnit**2);
      }
      return out;
    });
    const readImage=side=>{
      ctx.clearRect(0,0,pixels,pixels);
      ctx.drawImage(canvas,0,0);
      return contour(side);
    };
    const captures={},measurements=[];
    let inverted=0;
    try{
      const probe=new Uint8Array(4);
      for(let i=0;i<60&&probe[3]<128;i++){
        render(0,0,false);
        gl.readPixels(pixels/2,pixels/2,1,1,gl.RGBA,gl.UNSIGNED_BYTE,probe);
        if(probe[3]<128)await new Promise(resolve=>requestAnimationFrame(resolve));
      }
      if(probe[3]<128)throw Error('The Cubism frame did not render');
      for(const side of [0,1]){
        for(let k=0;k<=30;k++){
          const time=k/30;
          render(side,time,false);
          const before=areas(side);
          render(side,time,true);
          const after=areas(side);
          inverted+=before.filter((area,i)=>Math.abs(area)>.05&&area*after[i]<=0).length;
        }
        for(const t of stages){
          const profiles=[];
          for(const rounded of [false,true]){
            render(side,t,rounded);
            profiles.push(readImage(side));
            if(t===.5||t===1)captures[[side,t,Number(rounded)].join('-')]=canvas.toDataURL().split(',')[1];
          }
          const relativeError=line=>line.reduce((sum,y,i)=>sum+Math.abs((y-line[0])-(target[i]-target[0])),0)/line.length;
          measurements.push({side,progress:t,before:relativeError(profiles[0]),after:relativeError(profiles[1])});
        }
      }
    }finally{avatar.dispose(gl);}
    return {inverted,captures,measurements};
  },{art,left,top,size,pixels,stages});
  await Promise.all(Object.entries(result.captures).map(([key,image])=>
    writeFile(out+'/shoulder-'+key+'.png',Buffer.from(image,'base64'))));
  for(const frame of result.measurements){
    if(frame.progress<=.25)assert.equal(frame.before,frame.after);
    if(frame.progress>.25)assert.ok(frame.after<frame.before,JSON.stringify(frame));
    if(frame.progress===1)assert.ok(frame.after<=3&&frame.after<frame.before*.7,JSON.stringify(frame));
  }
  assert.equal(result.inverted,0,'The shape correction must keep the mesh facing forward');
  const evidence={inverted:result.inverted,measurements:result.measurements};
  await writeFile(out+'/chest-shoulder.json',JSON.stringify(evidence,null,2)+'\n');
  console.log(evidence);
}finally{await browser.close();}
