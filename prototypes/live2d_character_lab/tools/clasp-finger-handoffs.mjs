import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';

const root='http://127.0.0.1:5187';
const dir=process.argv[2] || '.cache/clasp-finger-handoffs';
await mkdir(dir,{recursive:true});
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  await page.route(root+'/clasp-geometry-check',route=>route.fulfill({
    contentType:'text/html',body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>',
  }));
  await page.goto(root+'/clasp-geometry-check');
  const data=await page.evaluate(async ()=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {bindClaspToChin,claspToChinPose}=await import('/viewer/clasp-to-chin.ts');
    const {bindIdleClasp,idleClaspMotion}=await import('/viewer/idle-clasp.ts');
    const {default:art}=await import('/design/palm-transition.json');
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=900;
    const gl=canvas.getContext('webgl',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true});
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    avatar.sourceViewport({left:-255,top:105,width:1540,height:1540});
    const model=avatar.getModel();
    const {drawables,canvasinfo}=model.getModel();
    const edit=bindClaspToChin(drawables,canvasinfo,()=>model.getRenderOrders());
    const tracked=new Set([...art.ids.GestureChestClosed,...art.ids.GestureSupportFingers,'ArtMeshImage_50','ArtMeshImage_53','ArtMeshImage_56','ArtMeshImage_57','ArtMeshImage_58']);
    const ppu=canvasinfo.PixelsPerUnit;
    function areas(i){
      const a=drawables.vertexPositions[i],tri=drawables.indices[i],out=[];
      for(let j=0;j<tri.length;j+=3){
        const u=tri[j]*2,v=tri[j+1]*2,w=tri[j+2]*2;
        out.push(ppu**2*((a[v]-a[u])*(a[w+1]-a[u+1])-(a[v+1]-a[u+1])*(a[w]-a[u])));
      }
      return out;
    }
    const indices=drawables.ids.flatMap((id,i)=>tracked.has(id)?[i]:[]);
    const params=(t,side)=>({...gestureG2a(t,0,side,'clasp-to-chin'),...idleClaspMotion(true,0),ParamGestureClaspTransition:1,ParamEyeLOpen:1,ParamEyeROpen:1,ParamBreath:0});
    const stats=[];
    try{
      for(const side of [0,1]){
        for(const t of Array.from({length:1001},(_,i)=>i/1000).filter(t=>(t>=.13&&t<=.32)||(t>=.61&&t<=.85))){
          for(const [key,value] of Object.entries(params(t,side)))avatar.set(key,value);
          model.update();
          const before=new Map(indices.map(i=>[i,areas(i)]));
          const restore=edit(t,side);
          const count={};
          for(const i of indices){
            if(!drawables.opacities[i])continue;
            const now=areas(i),base=before.get(i);
            const flips=now.flatMap((a,j)=>Math.abs(base[j])>1 && a*base[j]<=0?[j]:[]);
            if(flips.length)count[drawables.ids[i]]=flips;
          }
          if(Object.keys(count).length)stats.push({side,t,count});
          restore?.();
        }
      }
      let heldDrawings;
      const shots={};
      function render(t,side,id,variant,inspectHold=false,layer){
        gl.clearColor(0,0,0,0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,parameters:params(t,side),
          inspectDrawable:id,editDrawables:()=>{
          const undo=edit(t,side);const i=drawables.ids.indexOf(id);
          if(inspectHold){
            const change=undo.handChange;
            const ids=t<.5?['ArtMeshImage_56','ArtMeshImage_57',art.ids.GestureChestClosed[side]]:
              ['ArtMeshImage_50','ArtMeshImage_58','ArtMeshImage_53',art.ids.GestureSupportFingers[side]];
            if(change.weight!==0 && change.weight!==1)throw Error('A middle exposure still crossfades');
            change.drawPose(change.weight===1,()=>{
              heldDrawings=ids.filter(id=>drawables.opacities[drawables.ids.indexOf(id)]>0);
              if(drawables.opacities[drawables.ids.indexOf(ids[1])]!==1)throw Error('Translucent middle hand');
            });
          }
          if(layer){
            const change=undo.handChange;
            return Object.assign(undo,{handChange:{weight:0,drawPose:(_,draw)=>change.drawLayer(layer,draw)}});
          }
          if(variant!==undefined){
            const {drawPose}=undo.handChange;
            return Object.assign(undo,{handChange:{weight:Number(variant),drawPose}});
          }
          if(i<0||drawables.opacities[i]<=0)return undo;
          const opacity=drawables.opacities[i];drawables.opacities[i]=1;
          return ()=>{drawables.opacities[i]=opacity;undo();};
        }},0,canvas);
      }
      const probe=new Uint8Array(4);
      const deadline=performance.now()+30000;
      while(true){
        render(0,0);
        gl.readPixels(450,450,1,1,gl.RGBA,gl.UNSIGNED_BYTE,probe);
        if(probe[3]>200)break;
        if(gl.isContextLost() || performance.now()>deadline)throw Error("Cubism did not draw the handoff reference frame");
        await new Promise(resolve=>requestAnimationFrame(resolve));
      }
      const blendChecks=[];
      function pixels(t,side,variant,inspectHold=false){
        render(t,side,undefined,variant,inspectHold);
        const result=new Uint8Array(canvas.width*canvas.height*4);
        gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,result);
        return result;
      }
      for(const side of [0,1])for(const t of [.2,.245,.718,.774]){
        const old=pixels(t,side,false),next=pixels(t,side,true),actual=pixels(t,side);
        let maxChannelError=0,changed=0,sharedAlphaLoss=0;
        for(let i=0;i<actual.length;i++){
          maxChannelError=Math.max(maxChannelError,Math.abs(actual[i]-(old[i]+next[i])/2));
          if(Math.abs(old[i]-next[i])>45)changed++;
          if(i%4===3 && old[i]===255 && next[i]===255)sharedAlphaLoss=Math.max(sharedAlphaLoss,255-actual[i]);
        }
        const registered=t!==.718;
        if(registered){
          for(const layer of ['under','over','outgoing','incoming']){
            render(t,side,undefined,undefined,false,layer);
            shots[layer+'-'+side+'-'+t]=canvas.toDataURL().split(',')[1];
          }
        }
        blendChecks.push({side,t,registered,changed,rawMixDifference:maxChannelError,sharedAlphaLoss});

      }
      const holds=[];
      for(const side of [0,1])for(const [t,half] of [[.214,true],[.222,true],[.23,false],[.737,true],[.754,false],[.76,false]]){
        const expected=pixels(t,side,half),actual=pixels(t,side,undefined,true);
        const maxChannelError=actual.reduce((n,v,i)=>Math.max(n,Math.abs(v-expected[i])),0);
        holds.push({side,t,drawings:heldDrawings,maxChannelError});
      }
      const times=[[190,255],[707,784]].flatMap(([start,end])=>Array.from({length:end-start+1},(_,i)=>(start+i)/1000));
      const paired=[.215,.218,.221,.224,.746,.749,.752,.755];
      for(const t of times){
        for(const side of [0,1]){
          render(t,side);
          shots[side+'-'+t]=canvas.toDataURL().split(',')[1];
          if(!paired.includes(t))continue;
          const layers={out:t<.5?'ArtMeshImage_56':'ArtMeshImage_50',
            in:t<.5?art.ids.GestureChestClosed[side]:'ArtMeshImage_53',cuff:art.ids.GestureCuff[side]};
          for(const [name,id] of Object.entries(layers)){
            render(t,side,id);
            shots[name+'-'+side+'-'+t]=canvas.toDataURL().split(',')[1];
          }
        }
      }
      for(const t of [.784,.774,.764,.718,.255,.245,.235,.2,.19]){
        for(const side of [0,1]){
          render(t,side);
          shots['reverse-'+side+'-'+t]=canvas.toDataURL().split(',')[1];
        }
      }
      for(const t of [.2,.245,.774]){
        const source=t>.5?'ArtMeshImage_58':t<.21?'ArtMeshImage_56':'ArtMeshImage_57';
        const dest=t>.5?'ArtMeshImage_53':t<.21?'ArtMeshImage_57':art.ids.GestureChestClosed[0];
        for(const [label,id] of Object.entries({a:source,b:dest,cuff:art.ids.GestureCuff[0]})){
          render(t,0,id);shots[label+t]=canvas.toDataURL().split(',')[1];
        }
      }
      const handDrawings=[
        ['active-palm','ArtMeshImage_56',[0,.205]],
        ['active-skin',art.ids.GestureChestClosed[0],[1,.44]],
        ['support-palm','ArtMeshImage_50',[0,.69]],
        ['grip','ArtMeshImage_53',[1,.82]]
      ];
      for(const [name,id,progress] of handDrawings){
        for(const t of progress){
          render(t,0,id);
          shots[name+'-'+t]=canvas.toDataURL().split(',')[1];
          times.push(t);
        }
      }
      const editIdle=bindIdleClasp(drawables);
      for(const [label,id] of [['upper','ArtMeshImage_47'],['lower','ArtMeshImage_46']]){
        gl.clearColor(0,0,0,0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        avatar.frame(0,0,{angle:0,tilt:0,brow:0,smile:0,parameters:{
          ...gestureG2a(0,0,0,'idle'),...idleClaspMotion(true,0),ParamGestureClaspTransition:0,
          ParamBreath:0},inspectDrawable:id,editDrawables:editIdle},0,canvas);
        shots['idle-'+label]=canvas.toDataURL().split(',')[1];
      }
      return {stats,blendChecks,holds,shots,mirror:art.mirrorAxis,poses:Object.fromEntries(times.map(t=>[t,claspToChinPose(t)]))};
    }finally{avatar.dispose(gl);}
  });
  const {shots,...numeric}=data;
  await Promise.all(Object.entries(shots).map(([key,base64])=>writeFile(dir+'/'+key+'.png',Buffer.from(base64,'base64'))));
  await writeFile(dir+'/mesh.json',JSON.stringify(numeric));
  const counts={};
  for(const {count} of numeric.stats){for(const [id,flips] of Object.entries(count))counts[id]=(counts[id]??0)+flips.length;}
  console.log(JSON.stringify({folds:counts,blendChecks:numeric.blendChecks}));
  if(numeric.holds.some(p=>p.maxChannelError>1 || p.drawings.length!==1 || p.drawings[0]!== (p.t<.5?"ArtMeshImage_57":"ArtMeshImage_58")))throw Error("An endpoint hand leaked into the middle pose");
  if(numeric.blendChecks.some(p=>p.changed<200 || (!p.registered && (p.rawMixDifference>2||p.sharedAlphaLoss>1))))
    throw Error('The native hand alternatives were missing or their unregistered blend lost coverage');
  if(numeric.stats.length)throw Error('A visible finger triangle inverted during the change of hand shape');
}finally{await browser.close();}
