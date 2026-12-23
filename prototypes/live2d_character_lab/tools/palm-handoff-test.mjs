import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import utils from 'playwright-core/lib/utilsBundle';

const origin='http://127.0.0.1:5187';
const out='reports/g2/palm-transition';
const art=JSON.parse(await readFile('design/palm-transition.json','utf8'));
const handoffs=JSON.parse(await readFile('design/palm-handoffs.json','utf8'));
const config=JSON.parse(await readFile('design/gesture-g2a.json','utf8'));
const {left, top, size, pixels}=config.pointSleeveFit.viewport;
const drawings=['GestureChestClosed','GestureChestRelease','GestureChestUnfold','GesturePalmUp'];
const zones=[
  {part:'hand',index:0,box:[343,295,478,439]},
  {part:'hand',index:1,box:[285,295,437,442]},
  {part:'hand',index:2,box:[168,324,373,470]},
  {part:'cuff',index:2,box:[230,510,375,748]},
];
const {PNG}=utils;

function silhouetteDifference(outgoing,incoming,cuff,box){
  const [x0,y0,x1,y1]=box;
  const masks=[outgoing,incoming,cuff].map(value=>value?PNG.sync.read(Buffer.from(value,'base64')).data:null);
  let changed=0,union=0;
  for(let y=y0;y<y1;y++) for(let x=x0;x<x1;x++){
    const alpha=(y*pixels+x)*4+3;
    const a=Math.max(masks[0][alpha],masks[2]?.[alpha]??0)>=128,b=masks[1][alpha]>=128;
    union+=Number(a||b);
    changed+=Number(a!==b);
  }
  assert.ok(union>0,'The isolated drawable rendered no pixels');
  return changed/union;
}

await mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  await page.route(origin+'/palm-handoff-review.html',route=>route.fulfill({
    contentType:'text/html',
    body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(origin+'/palm-handoff-review.html');
  const {shots,triangles}=await page.evaluate(async ({art,handoffs,drawings,left,top,size,pixels})=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {bindPalmTransition}=await import('/viewer/palm-transition.ts');
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=pixels;
    const gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    avatar.sourceViewport({left,top,width:size,height:size});
    const {canvasinfo,drawables}=avatar.getModel().getModel();
    const edit=bindPalmTransition(drawables,canvasinfo);
    const controls={angle:0,tilt:0,brow:0,smile:0};
    const render=(side,progress,drawing,fit,inspectDrawable)=>{
      gl.clearColor(0,0,0,0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      avatar.frame(0,0,{...controls,
        parameters:{...gestureG2a(progress,0,side,'palm-transition'),ParamEyeROpen:1,ParamEyeLOpen:1,ParamBreath:0},
        editDrawables:()=>edit(progress,side,{drawing,fit}),inspectDrawable,
      },0,canvas);
    };
    const capture=()=>canvas.toDataURL().split(',')[1];
    const idIndex=id=>drawables.ids.indexOf(id);
    const areas=id=>{
      const index=idIndex(id), v=drawables.vertexPositions[index], indices=drawables.indices[index];
      const area=[];
      for(let j=0;j<indices.length;j+=3){
        const a=2*indices[j],b=2*indices[j+1],c=2*indices[j+2];
        area.push(((v[b]-v[a])*(v[c+1]-v[a+1])-(v[b+1]-v[a+1])*(v[c]-v[a]))*canvasinfo.PixelsPerUnit**2);
      }
      return area;
    };
    const shots={},triangles=[];
    try{
      // Wait for an opaque chest pixel before measuring the isolated layers.
      const probe=new Uint8Array(4);
      for(let i=0;i<60&&probe[3]<128;i++){
        render(0,handoffs[0].at,drawings[0],false);
        gl.readPixels(pixels/2,pixels/2,1,1,gl.RGBA,gl.UNSIGNED_BYTE,probe);
        if(probe[3]<128) await new Promise(resolve=>requestAnimationFrame(resolve));
      }
      if(probe[3]<128) throw Error('The Cubism frame did not render');
      for(const side of [0,1]) for(const [index,{at,span}] of handoffs.entries()){
        for(const step of [0,1]){
          const drawing=drawings[index+step], skin=art.ids[drawing][side];
          const cuff=drawing==='GesturePalmUp'?null:art.ids.GestureCuff[side];
          const parts=cuff?[skin,cuff]:[skin];
          for(let i=0;i<=16;i++) {
            const progress=at+(step?1:-1)*span*i/16;
            render(side,progress,drawing,false);
            const plain=parts.map(areas);
            render(side,progress,drawing,true);
            const fitted=parts.map(areas);
            let flipped=0;
            for(const [part,mesh] of plain.entries()) for(const [j,area] of mesh.entries()){
              if(Math.abs(area)>2&&Math.abs(fitted[part][j])>1&&area*fitted[part][j]<0) flipped++;
            }
            triangles.push({side,at,drawing,progress,flipped});
          }
          for(const fit of [false,true]){
            render(side,at,drawing,fit);
            const scene=capture();
            render(side,at,drawing,fit,skin);
            const hand=capture();
            if(cuff) render(side,at,drawing,fit,cuff);
            shots[[side,index,step,Number(fit)].join('-')]={scene,hand,cuff:cuff?capture():null};
          }
        }
      }
    }finally{avatar.dispose(gl);}
    return {shots,triangles};
  },{art,handoffs,drawings,left,top,size,pixels});

  const result=[];
  const mirrorX=2*(art.mirrorAxis-art.originX-left)*pixels/size;
  for(const side of [0,1]) for(const {index,part,box} of zones){
    const crop=side?[Math.round(mirrorX-box[2]),box[1],Math.round(mirrorX-box[0]),box[3]]:box;
    const mismatch=[0,1].map(fit=>{
      const a=shots[[side,index,0,fit].join('-')], b=shots[[side,index,1,fit].join('-')];
      return silhouetteDifference(a.hand,b.hand,part==='cuff'?a.cuff:null,crop);
    });
    result.push({side,progress:handoffs[index].at,part,before:mismatch[0],after:mismatch[1]});
    assert.ok(mismatch[1]<mismatch[0],`Contour mismatch did not improve at ${side}/${index}/${part}`);
  }
  const inverted=triangles.filter(frame=>frame.flipped);
  await writeFile(out+'/handoff-detail.json',JSON.stringify({samples:triangles.length,inverted,contours:result},null,2)+'\n');
  const cache='.cache/palm-handoff-review';
  await mkdir(cache,{recursive:true});
  await Promise.all(Object.entries(shots).map(([key,{scene}])=>writeFile(cache+'/'+key+'.png',Buffer.from(scene,'base64'))));
  assert.deepEqual(errors,[]);
  assert.deepEqual(inverted,[],'The new fit folded a rendered triangle');
  console.log(result);
}finally{await browser.close();}
