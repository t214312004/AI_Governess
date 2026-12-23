import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const origin='http://127.0.0.1:5187';
const browser=await chromium.launch({channel:'msedge'});
let results;
try{
  const page=await browser.newPage();
  if(process.env.CLASP_TO_CHIN_CANDIDATE) await page.route('**/generated/models/gesture-face/**',route=>{
    const path=new URL(route.request().url()).pathname.split('/gesture-face/')[1];
    return route.fulfill({path:'.cache/clasp-inbetween-candidate/'+path});
  });
  await page.route(origin+'/clasp-mask-test',route=>route.fulfill({
    contentType:'text/html',body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(origin+'/clasp-mask-test');
  results=await page.evaluate(async()=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {bindClaspToChin,claspToChinPose,claspTransitionParts}=await import('/viewer/clasp-to-chin.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {idleClaspMotion}=await import('/viewer/idle-clasp.ts');
    const {default:art}=await import('/design/palm-transition.json');
    const {default:gesture}=await import('/design/gesture-g2a.json');
    const {left,top,size,pixels}=gesture.pointSleeveFit.viewport;
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=pixels;
    const gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    avatar.sourceViewport({left,top,width:size,height:size});
    const model=avatar.getModel();
    const {drawables,canvasinfo}=model.getModel();
    const edit=bindClaspToChin(drawables,canvasinfo,()=>model.getRenderOrders());
    if(!drawables.ids.includes('ArtMeshImage_58'))throw Error('Missing the registered supporting hand inbetween');
    const index=claspTransitionParts.map(id=>drawables.ids.indexOf(id));
    const opacity=()=>index.map(i=>drawables.opacities[i]);
    const pixel=new Uint8Array(pixels*pixels*4);
    function draw(progress,side,parts){
      gl.clearColor(0,0,0,0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      const visible=parts&&new Set(parts);
      avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,parameters:{
        ...gestureG2a(progress,0,side,'clasp-to-chin'),...idleClaspMotion(true,0),
        ParamGestureClaspTransition:1,ParamBreath:0,
      },editDrawables:()=>{
        const restore=edit(progress,side);
        if(!visible)return restore;
        const saved=drawables.opacities.slice();
        const isolate=()=>{
          for(let i=0;i<saved.length;i++)if(!visible.has(drawables.ids[i]))drawables.opacities[i]=0;
        };
        isolate();
        const undo=()=>{drawables.opacities.set(saved);restore();};
        const change=restore.handChange;
        if(!change)return undo;
        return Object.assign(undo,{handChange:{...change,
          drawLayer:(layer,draw)=>change.drawLayer(layer,()=>{isolate();draw();}),
          drawPose:(incoming,draw)=>change.drawPose(incoming,()=>{isolate();draw();})}});
      }},0,canvas);
      gl.readPixels(0,0,pixels,pixels,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
      return Uint8Array.from(pixel.filter((_,i)=>i%4===3));
    }
    const alpha=(image,x,y)=>image[(pixels-1-Math.round(y))*pixels+Math.round(x)];
    const project=(point,side)=>[
      ((side?2*art.mirrorAxis-point[0]:point[0])-art.originX-left)*pixels/size,
      (point[1]-top)*pixels/size,
    ];
    try{
      for(let i=0;i<60;i++){
        if(alpha(draw(0,0),pixels/2,pixels/2)>200)break;
        await new Promise(resolve=>requestAnimationFrame(resolve));
        if(i===59)throw Error('Cubism did not render the frame');
      }
      const wrists=[],elbows=[],handoffs=[],wristEdges=[];
      const wristCheck=(progress,side,armIndex,parts)=>{
        const arm=claspToChinPose(progress)[armIndex];
        const [x,y]=project(arm.wrist,side);
        const [ex,ey]=project(arm.elbow,side);
        const distance=Math.hypot(x-ex,y-ey);
        const ux=(x-ex)/distance,uy=(y-ey)/distance;
        const image=draw(progress,side,parts);
        let gaps=0;
        for(let along=-24;along<=20;along++){
          for(const across of [-9,-5,0,5,9]){
            if(alpha(image,x+ux*along-uy*across,y+uy*along+ux*across)<140)gaps++;
          }
        }
        wrists.push({side,arm:armIndex,progress,gaps});
      };
      for(const side of [0,1]){
        const raising=[art.ids.GestureCuff[side],'ArtMeshImage_56','ArtMeshImage_57',
          art.ids.GestureChestClosed[side]];
        const supporting=['ArtMeshImage_58','ArtMeshImage_50','ArtMeshImage_51','ArtMeshImage_52','ArtMeshImage_53'];
        for(const progress of [.24,.34,.48,.64,.72]){
          const arm=claspToChinPose(progress)[1];
          const [x,y]=project(arm.wrist,side),[ex,ey]=project(arm.elbow,side);
          const radius=Math.hypot(x-ex,y-ey),dx=(x-ex)/radius,dy=(y-ey)/radius;
          const image=draw(progress,side,['ArtMeshImage_50','ArtMeshImage_52','ArtMeshImage_53','ArtMeshImage_58']);
          // Subpixel alpha crossings along both ink edges in a wrist-locked frame.
          function sample(px,py){
            const ix=Math.floor(px),iy=Math.floor(py),fx=px-ix,fy=py-iy;
            return (1-fy)*((1-fx)*alpha(image,ix,iy)+fx*alpha(image,ix+1,iy))+
              fy*((1-fx)*alpha(image,ix,iy+1)+fx*alpha(image,ix+1,iy+1));
          }
          let previous,maxStep=0;
          for(let u=-18;u<=18;u++){
            let low=Infinity,high=-Infinity;
            for(let v=-80;v<=80;v+=.25){
              if(sample(x+u*dx-v*dy,y+u*dy+v*dx)<128)continue;
              low=Math.min(low,v);high=v;
            }
            if(low>high)throw Error('Open wrist silhouette at '+progress);
            if(previous)maxStep=Math.max(maxStep,Math.abs(low-previous[0]),Math.abs(high-previous[1]));
            previous=[low,high];
          }
          wristEdges.push({side,progress,maxStep});
        }
        for(let frame=0;frame<=75;frame++){
          wristCheck(frame/75,side,0,raising);
          wristCheck(frame/75,side,1,supporting);
        }
        for(const progress of [.19,.2,.21,.214,.218,.223,.228,.232,.235,.245,.255,.312,.707,.718,.729,.748,.75,.756,.76,.764,.765,.774,.784,.8,.811]){
          draw(progress-.0001,side);
          const before=pixel.slice();
          draw(progress+.0001,side);
          let jumps=0;
          for(let i=0;i<pixel.length;i+=4){
            for(let c=i;c<i+4;c++){
              if(Math.abs(pixel[c]-before[c])<=96)continue;
              jumps++;
              break;
            }
          }
          handoffs.push({side,progress,jumps});
        }
        const progress=.48;
        const [ex,ey]=project(claspToChinPose(progress)[1].elbow,side).map(Math.round);
        const upper=draw(progress,side,['ArtMeshImage_55']);
        const forearm=draw(progress,side,['ArtMeshImage_51']);
        let outside=0,overlap=0;
        for(let y=ey-38;y<ey+8;y++){
          for(let d=5;d<78;d++){
            const x=ex+d*(side?-1:1);
            if(alpha(upper,x,y)>=140&&alpha(forearm,x,y)<140)outside++;
          }
          for(let x=ex-35;x<ex+35;x++){
            if(alpha(upper,x,y)>=140&&alpha(forearm,x,y)>=140)overlap++;
          }
        }
        elbows.push({side,progress,outside,overlap});
      }
      avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,parameters:{}},0,canvas);
      avatar.set('ParamGestureClaspTransition',0);
      model.update();
      const hidden=opacity();
      avatar.set('ParamGestureClaspTransition',1);
      model.update();
      return {wrists,wristEdges,elbows,handoffs,nativeVisibility:[hidden,opacity()]};
    }finally{avatar.dispose(gl);}
  });
}finally{await browser.close();}

await mkdir('reports/g2/g2e',{recursive:true});
await writeFile('reports/g2/g2e/sleeve-joins.json',JSON.stringify(results,null,2)+'\n');
console.log(JSON.stringify(results));
assert.ok(results.wrists.every(({gaps})=>gaps===0),'A gap opened between the palm and cuff');
assert.ok(results.wristEdges.every(({maxStep})=>maxStep<=1.5),'A step developed along the supporting wrist edge');
assert.ok(results.elbows.every(({outside,overlap})=>outside<=20&&overlap>=100),
  'The supporting elbow exposed a second sleeve edge or lost its overlap');
assert.ok(results.handoffs.every(({jumps})=>jumps<=16),'The rendered hands jumped between neighboring frames');
assert.deepEqual(results.nativeVisibility,[Array(9).fill(0),Array(9).fill(1)]);
