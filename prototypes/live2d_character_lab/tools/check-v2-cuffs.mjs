// Check the actual opaque skin and fabric, not just the shared wrist origin.
// Render each pair into a common forearm-local frame from the exported
// triangles and atlas alpha. Both hands are measured at every transition key.
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';

const session4=process.argv[2]==='--session4';
const session3=session4||process.argv[2]==='--session3';
const baseline=session3 ? null : process.argv[2];
const root=baseline ? baseline+'/' : '';
const dir=root+'models/v2-anatomy/';
const json=async f=>JSON.parse(await readFile(f,'utf8'));
const {FileReferences:files}=await json(dir+'original.model3.json');
const ids=await json(root+'authoring/v2-anatomy/ids.json');
const {anatomy}=await json(root+'authoring/v2-anatomy/parts-spec.json');
const motions={};
const film=process.env.V2_ARM_TRACK;
if(session3){
  const {planMove,sampleMove}=await import('../viewer/v2-session-hands.mjs');
  const presets=await json(dir+'pose-presets.json');
  const pose=k=>({...presets[k].arm,...presets[k].face,ParamBreath:0});
  for(const [a,b] of [['speaking_3','speaking_7'],['speaking_7','hot_listen_1'],
                      ['hot_listen_1','speaking_7'],['speaking_7','speaking_3']]){
    const move=planMove(pose(a),pose(b)),curves=motions[a+'__'+b]={};
    for(let i=0;i<=Math.ceil(120*move.duration);i++){
      const poseAt=sampleMove(move,Math.min(i/120,move.duration));
      for(const [k,v] of Object.entries({...poseAt,fingerBend:poseAt.fingerBend??0}))
        (curves[k]??=[]).push(v);
    }
  }
}else if(film){
  for(const {path,arm} of await json(film)){
    if(!path)continue;
    const curves=motions[path]??={};
    for(const [k,v] of Object.entries(arm))(curves[k]??=[]).push(v);
  }
}else for(const [name,[{File}]] of Object.entries(files.Motions)){
  if(!/^(Transition|Reference|Gesture)_/.test(name))continue;
  const {Curves}=await json(dir+File);
  const arm=Curves.filter(c=>/^Param(Arm|TorsoTurn)/.test(c.Id));
  const count=Math.max(...arm.map(c=>(c.Segments.length+1)/3));
  motions[name.replace(/^Transition_/,'')]=Object.fromEntries(arm.map(({Id,Segments})=>{
    const samples=Segments.filter((_,i)=>i%3===1);
    if(samples.length===count)return [Id,samples];
    assert.ok(samples.every(v=>v===samples[0]),name+' has inconsistent time keys for '+Id);
    return [Id,Array(count).fill(samples[0])];
  }));
}
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  for(const file of [...files.Textures,files.Moc]){
    await page.route('**/cuff-test/'+file,route=>route.fulfill({path:dir+file}));
  }
  if(session3){
    await page.route('http://localhost/',r=>r.fulfill({contentType:'text/html',body:'<script src="/core.js"></script>'}));
    await page.route('http://localhost/core.js',r=>r.fulfill({path:'../../ai_voice_assistant/assets/live2d/core.js'}));
    for(const name of ['v2-finger-curl','v2-motion'])
      await page.route('http://localhost/'+name+'.mjs',r=>r.fulfill({path:'viewer/'+name+'.mjs'}));
    await page.goto('http://localhost/');
  } else await page.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await page.waitForFunction(()=>!!window.Live2DCubismCore);
  const result=await page.evaluate(async ({ids,files,anatomy,motions,session3})=>{
    const core=window.Live2DCubismCore;
    const moc=core.Moc.fromArrayBuffer(await (await fetch('/cuff-test/'+files.Moc)).arrayBuffer());
    const model=core.Model.fromMoc(moc);
    const d=model.drawables,p=model.parameters;
    const {CanvasOriginX:cx,CanvasOriginY:cy,PixelsPerUnit:ppu}=model.canvasinfo;
    const shapes={Left:['02','04','07','10','12'],Right:['01','03','05','08','09','11','13','14','15']};
    const idx=Object.fromEntries(Object.entries(ids).map(([k,id])=>[k,d.ids.indexOf(id)]));
    const textures=[];
    for(const file of files.Textures){
      const a=new Image();a.src='/cuff-test/'+file;await a.decode();
      const c=document.createElement('canvas');c.width=a.width;c.height=a.height;
      const g=c.getContext('2d');g.drawImage(a,0,0);
      const rgba=g.getImageData(0,0,a.width,a.height).data;
      const alpha=new Uint8Array(a.width*a.height);
      const light=new Uint8Array(alpha.length);
      for(let i=0;i<alpha.length;i++){
        alpha[i]=rgba[i*4+3];
        light[i]=Math.round(.2126*rgba[i*4]+.7152*rgba[i*4+1]+.0722*rgba[i*4+2]);
      }
      textures.push({alpha,light,w:a.width,h:a.height});
    }
    // Transverse scan lines at 2 px intervals. At each line sample the
    // original atlas with barycentric UVs at 1 px across the forearm.
    const occupied=new Uint32Array(800*191);
    let pass=0;
    function raster(index,ox,oy,c,s,palm=false,mask=null,wrist=0,elbow=null){
      pass++;
      const xy=d.vertexPositions[index],uv=d.vertexUvs[index],tri=d.indices[index];
      const {alpha,light,w,h}=textures[d.textureIndices[index]];
      const pts=[];
      for(let i=0;i<xy.length;i+=2){
        const x=cx+600+xy[i]*ppu-ox,y=cy-xy[i+1]*ppu-oy;
        pts.push([x*c+y*s,(-x*s+y*c)/2,uv[i]*w,(1-uv[i+1])*h]);
      }
      const lo=new Int16Array(109).fill(999),hi=new Int16Array(109).fill(-999);
      const center=new Uint8Array(109);
      const lip=[Infinity,Infinity,Infinity];
      // Distance to the wrist is invariant to its bearing. Use an annular
      // band below the knuckles to avoid measuring thumb/finger extension
      // as palm width. The distal radius is a separate finger-reach check.
      const ring=palm ? new Uint16Array(420) : null;
      let area=0,band=0,midX=0,midY=0;
      for(let i=0;i<tri.length;i+=3){
        const [x0,y0,u0,v0]=pts[tri[i]], [x1,y1,u1,v1]=pts[tri[i+1]], [x2,y2,u2,v2]=pts[tri[i+2]];
        const det=(y1-y2)*(x0-x2)+(x2-x1)*(y0-y2);
        if(Math.abs(det)<1e-6)continue;
        const first=Math.max(elbow?-20:palm?0:-108,Math.ceil(Math.min(y0,y1,y2)));
        const last=Math.min(elbow?32:palm?190:0,Math.floor(Math.max(y0,y1,y2)));
        const start=Math.ceil(Math.min(x0,x1,x2)),end=Math.floor(Math.max(x0,x1,x2));
        for(let y=first;y<=last;y++)for(let x=start;x<=end;x++){
          const a=((y1-y2)*(x-x2)+(x2-x1)*(y-y2))/det;
          const b=((y2-y0)*(x-x2)+(x0-x2)*(y-y2))/det;
          if(a<0||b<0||a+b>1)continue;
          const u=Math.floor(u2+(u0-u2)*a+(u1-u2)*b);
          const v=Math.floor(v2+(v0-v2)*a+(v1-v2)*b);
          if(u<0||u>=w||v<0||v>=h||alpha[v*w+u]<128)continue;
          if(elbow){
            // Sample the blue cloth in the elbow's own coordinates.
            // Reject background, moving contours and transparent edges.
            if(x>=-58&&x<=58)elbow[(y+20)*117+x+58]=light[v*w+u];
            continue;
          }
          if(palm){
            // A shared triangle edge or overlapping knuckles contribute
            // one pixel to the final visible silhouette, never two.
            const address=y*800+x+400;
            if(occupied[address]===pass)continue;
            occupied[address]=pass;
            if(mask && x>=-240 && x<240)mask[y*240+Math.floor((x+240)/2)]=1;
            const r=Math.floor(Math.sqrt(x*x+4*y*y));
            ring[r]++;
            area+=2;
            if(r>=45&&r<115){band+=2;midX+=2*x;midY+=4*y;}
            continue;
          }
          if(x===0)center[-y]=1;
          if(x===-32||x===0||x===32)lip[1+x/32]=Math.min(lip[1+x/32],-2*y);
          lo[-y]=Math.min(lo[-y],x);hi[-y]=Math.max(hi[-y],x);
        }
      }
      if(!palm)return {lo,hi,center,lip};
      if(!band)throw Error('Missing palm '+index);
      let tail=0,reach=ring.length;
      while(tail<area*.001&&reach>0)tail+=ring[--reach];
      const lateral=(midX*Math.cos(wrist)-midY*Math.sin(wrist))/band;
      return [+(band/70).toFixed(2),reach,area,+lateral.toFixed(2)];
    }
    // Draw both views with the same wrist point, axis and scale. Compare
    // silhouettes without using the moving screen-space bounding box.
    const curl=session3 ? (await import('/v2-finger-curl.mjs')).bindCurl({
      getModel:()=>model,update:()=>model.update(),getDrawableVertices:i=>d.vertexPositions[i]}) : null;
    const compare=session3 ? ['09/13','13/11','11/13','13/05','05/13','13/15','15/09'] :
      ['01/13','13/01','05/13','09/03','03/05','15/13','13/11','08/14'];
    const sheet=document.createElement('canvas');
    sheet.width=4*240;sheet.height=2*210;
    const g=sheet.getContext('2d');
    g.fillStyle='#fcfaf6';g.fillRect(0,0,sheet.width,sheet.height);
    function overlay(slot,pair,first,second){
      const x=slot%4*240,y=Math.floor(slot/4)*210;
      g.fillStyle='#203a4c';g.font='bold 14px Arial';
      g.fillText('Hand'+pair.replace('/','  →  Hand'),x+12,y+17);
      for(let k=0;k<first.length;k++){
        if(!first[k]&&!second[k])continue;
        g.fillStyle=first[k]&&second[k]?'#264755':first[k]?'#e78a46':'#23aaa3';
        g.fillRect(x+k%240,y+30+Math.floor(k/240),1,1);
      }
      g.fillStyle='#829cac77';g.fillRect(x+120,y+24,1,175);
      g.fillRect(x+45,y+30,150,1);
      g.fillStyle='#c82542';g.fillRect(x+118,y+28,5,5);
    }
    const seen=new Set(),stats={},frames={},poses={},palms={};
    for(const [name,curves] of Object.entries(motions)){
      const samples=(name.includes('__') ? frames : poses)[name]=[];
      const hands=palms[name]=[];
      const previous={};
      const params=Object.entries(curves).filter(([k])=>k!=='fingerBend').map(([k,v])=>[p.ids.indexOf(k),v]);
      for(let j=0;j<params[0][1].length;j++){
        for(const [n,values] of params)p.values[n]=values[j];
        model.update();
        const undo=curl?.(Object.fromEntries(Object.entries(curves).map(([k,v])=>[k,v[j]])),curves.fingerBend[j]);
        const row=[],measured=[];
        for(const side of ['Left','Right']){
          const value=k=>curves['ParamArm'+side+k][j];
          const hand='Hand'+shapes[side][value('HandShape')];
          const open=side==='Right' ? value('OpenCuff') : 0;
          const sleeve=side==='Right' && d.opacities[idx.ForearmOpenFrontR]>.99 ?
            'ForearmOpenFrontR':'ForearmSide'+side[0];
          if(d.opacities[idx[hand]]<.99||d.opacities[idx[sleeve]]<.99||
             model.getRenderOrders()[idx[hand]]>=model.getRenderOrders()[idx[sleeve]])throw Error('Cuff layer '+name+' '+j);
          if(side==='Right' && sleeve==='ForearmSideR' &&
             d.opacities[idx.ForearmOpenBackR]>.99 &&
             model.getRenderOrders()[idx.ForearmOpenBackR]>=model.getRenderOrders()[idx[hand]])
            throw Error('Lining covered wrist '+name+' '+j);
          const ua=value('UpperAngle')*Math.PI/180,fa=ua+value('ElbowAngle')*Math.PI/180;
          const c=Math.cos(fa),s=Math.sin(fa);
          const lu=anatomy.l_upper*(1-.38*value('UpperDepth'));
          const lf=anatomy.l_forearm*(1-.35*value('ForearmDepth'));
          const x=anatomy.x_mid+(side==='Left'?1:-1)*anatomy.shoulder_half_span+value('ShoulderX')-lu*Math.sin(ua)-lf*s;
          const y=anatomy.shoulder_y+value('ShoulderY')+lu*Math.cos(ua)+lf*c;
          const skin=raster(idx[hand],x,y,c,s),cloth=raster(idx[sleeve],x,y,c,s);
          const wa=fa+value('WristAngle')*Math.PI/180;
          const codes=shapes[side],indices=curves['ParamArm'+side+'HandShape'];
          const pair=codes[indices[j-1]]+'/'+codes[indices[j]];
          const upcoming=codes[indices[j]]+'/'+codes[indices[j+1]];
          const mask=compare.includes(pair)||compare.includes(upcoming)?new Uint8Array(240*191):null;
          const span=raster(idx[hand],x,y,Math.cos(wa),Math.sin(wa),true,null,wa-fa);
          // For the overlay, remove the forearm swing only. Keep the
          // wrist correction that registers the knuckles as views change.
          if(mask)raster(idx[hand],x,y,c,s,true,mask);
          if(compare.includes(pair)&&!seen.has(pair)){
            overlay(compare.indexOf(pair),pair,previous[side],mask);
            seen.add(pair);
          }
          previous[side]=mask;
          measured.push([hand,...span,value(hand==='Hand08'?'IndexCurl':'Flex')]);
          const edge=cloth.center.indexOf(1);
          let spill=0,overlap=0;
          if(edge<0)throw Error('Missing cuff at '+name+' '+j+' '+side);
          for(let k=edge;k<skin.lo.length;k++){
            // Only count continuous contact starting at the front lip.
            if(overlap===2*(k-edge)&&skin.center[k]&&cloth.center[k])overlap+=2;
            // Exclude the beveled lip itself. The rear of a cuff should
            // completely cover the cut skin edge further up the sleeve.
            if(k>=edge+4 && cloth.hi[k]-cloth.lo[k]>88 && skin.lo[k]<skin.hi[k]){
              spill=Math.max(spill,cloth.lo[k]-skin.lo[k],skin.hi[k]-cloth.hi[k]);
            }
          }
          const stat=stats[hand]??={side,n:0,exposed:0,maxSpill:0,minOverlap:999};
          stat.n++;
          if(spill>0)stat.exposed++;
          if(spill>stat.maxSpill){stat.maxSpill=spill;stat.worst=[name,j];}
          if(overlap<stat.minOverlap){stat.minOverlap=overlap;stat.shallowest=[name,j];}
          // Track the front fabric, excluding the back of the open rim.
          // Sample the opaque lip in forearm space, independent of the
          // changing hand drawing, wrist angle and screen-space bounds.
          if(!cloth.lip.every(Number.isFinite))throw Error('Missing rim '+name+' '+j);
          const length=lf-2*edge;
          let lightStep=0;
          if(side==='Right'){
            const elbow=new Int16Array(53*117).fill(-1);
            raster(idx[sleeve],x+lf*s,y-lf*c,c,s,false,null,0,elbow);
            if(previous.elbow){
              let count=0,diff=0;
              for(let k=0;k<elbow.length;k++){
                if(elbow[k]<0||previous.elbow[k]<0)continue;
                count++;diff+=Math.abs(previous.elbow[k]-elbow[k]);
              }
              if(count<.90*elbow.length)throw Error('Insufficient cloth samples '+name+' '+j+' '+count);
              lightStep=+(diff/count).toFixed(3);
            }
            previous.elbow=elbow;
          }
          row.push([hand,overlap,spill,+length.toFixed(2),2*edge,
            +(100*length/lf).toFixed(2),+open,...cloth.lip,lightStep]);
        }
        samples.push(row);
        hands.push(measured);
        undo?.();
      }
    }
    model.release();moc._release();
    if(seen.size!==compare.length)throw Error('Missing palm comparison '+[...seen]);
    return {stats,frames,poses,palms,overlay:sheet.toDataURL().split(',')[1]};
  },{ids,files,anatomy,motions,session3});
  const sha=createHash('sha256').update(await readFile(dir+files.Moc)).digest('hex');
  const {palms,overlay,...cuffs}=result;
  const report={moc3:sha,columns:'Left then Right [hand, center overlap px, lateral spill px, elbow to cuff px, exposed forearm px, forearm coverage %, opening fraction, exposed at x=-32,0,+32 px, mean absolute luma delta at right elbow]',...cuffs};
  if(session3){
    const dir=session4?'reports/v2-r25/session4/':'.cache/r25-session3/';
    await writeFile(dir+'cuffs.json',JSON.stringify({...report,hz:120,palms}));
    await writeFile(dir+'wrist.png',Buffer.from(overlay,'base64'));
    assert.equal(Object.keys(result.frames).length,4);
    for(const [name,t] of Object.entries(result.stats)){
      console.log(name,t.n,t.minOverlap,t.maxSpill,t.exposed);
      assert.ok(t.minOverlap>=4&&t.maxSpill===0,name+' '+JSON.stringify(t));
    }
  }else{
  const {summarizePalms}=await import('./measure-v2-palms.mjs');
  const suffix=(film?'24fps-':'')+(baseline?'before':'check');
  await writeFile('reports/v2-r25/palm-'+suffix+'.png',Buffer.from(overlay,'base64'));
  await summarizePalms(palms,sha,suffix);
  await writeFile('reports/v2-r25/cuff-'+suffix+'.json',JSON.stringify(report)+'\n');
  const {summarizeSleeves}=await import('./measure-v2-sleeves.mjs');
  await summarizeSleeves(report,suffix);
  for(const [name,t] of Object.entries(result.stats))console.log(name,t.n,t.minOverlap,t.maxSpill,t.exposed,t.worst??'');
  assert.equal(Object.keys(result.frames).length,42);
  assert.equal(Object.keys(result.poses).length,film?0:37);
  assert.equal(Object.keys(result.stats).length,14);
  if(!baseline)for(const [name,t] of Object.entries(result.stats)){
    assert.ok(t.minOverlap>=4&&t.maxSpill===0,name+' '+JSON.stringify(t));
  }
  }
}finally{await browser.close()}
