import { chromium } from 'playwright';
import { writeFile } from 'node:fs/promises';

const origin='http://127.0.0.1:5187';
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  await page.route(origin+'/support-sleeve-source',route=>route.fulfill({
    contentType:'text/html',body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(origin+'/support-sleeve-source');
  const images=await page.evaluate(async()=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {default:art}=await import('/design/palm-transition.json');
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=1024;
    const gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    const {drawables}=avatar.getModel().getModel();
    const active=['GestureActiveYoke','GestureChestSleeveBridge'];
    const support=['GesturePassiveYoke','GesturePassiveShoulder','GestureChestBody'];
    const sources=[
      ['ChinSupportSource',['GestureSupportBack'],{left:130,top:930},[592,384]],
      ['ClaspUpperActiveSource',active,{left:80,top:705},[154,285]],
      ['ClaspUpperSupportSource',support,{left:80,top:705},[748,295]],
    ];
    try{
      const output={};
      for(const [name,parts,viewport,[x,y]] of sources){
        canvas.width=canvas.height=name==='ChinSupportSource'?800:1024;
        avatar.sourceViewport({...viewport,width:canvas.width,height:canvas.height});
        const visible=new Set(parts.map(part=>art.ids[part][0]));
        const isolate=()=>{
          const saved=drawables.opacities.slice();
          for(let i=0;i<saved.length;i++)if(!visible.has(drawables.ids[i]))drawables.opacities[i]=0;
          return ()=>drawables.opacities.set(saved);
        };
        const pixel=new Uint8Array(4);
        for(let i=0;i<60;i++){
          gl.clearColor(0,0,0,0);
          gl.clear(gl.COLOR_BUFFER_BIT);
          avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,
            parameters:{...gestureG2a(0,0,0,'chest'),ParamBreath:0},editDrawables:isolate},0,canvas);
          gl.readPixels(x,canvas.height-y-1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
          if(pixel[3]>100&&pixel[2]>pixel[0]+15){
            output[name]=canvas.toDataURL().split(',')[1];
            break;
          }
          await new Promise(resolve=>requestAnimationFrame(resolve));
        }
        if(!output[name])throw Error('Cubism did not render '+name);
      }
      return output;
    }finally{avatar.dispose(gl);}
  });
  await Promise.all(Object.entries(images).map(([name,image])=>
    writeFile('authoring/gesture-g2e/'+name+'.png',Buffer.from(image,'base64'))));
}finally{await browser.close();}
