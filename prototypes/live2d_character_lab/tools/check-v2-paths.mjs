// Exercise the exported model on every directed path. Register shoulder,
// elbow and wrist from the exported cap vertices, undoing cloth drape.
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
const read = async file => JSON.parse(await readFile(file,'utf8'));
const dir = 'authoring/v2-anatomy/';
const ids = await read(dir + 'ids.json');
const {parts, anatomy} = await read(dir + 'parts-spec.json');
const presets = await read('models/v2-anatomy/pose-presets.json');
const keys = Object.keys(presets);
const errors = [];
const browser = await chromium.launch({channel:'msedge'});
try {
  const page = await browser.newPage();
  page.on('pageerror',e => errors.push(e.message));
  await page.goto((process.env.LAB_URL || 'http://127.0.0.1:5199') + '/v2-anatomy.html');
  await page.waitForFunction(() => !!window.v2Inspection);
  const report = await page.evaluate(async ({keys, ids, parts, anatomy, presets}) => {
    const v = window.v2Inspection;
    v.beginRecording(keys[0]);
    v.setPoseInstant(keys[0]);
    v.setParams(Object.fromEntries(Object.keys(presets[keys[0]].arm).map(k => [k,0])));
    v.advance(0);
    const rest = v.snapshot(true);
    const sides = ['Right','Left'];
    const shapes = { Right:['01','03','05','08','09','11','13','14','15'], Left:['02','04','07','10','12'] };
    // The skin underneath each cuff has its own centerline. Measure each
    // hand at its visible registration key with zero flex and zero rotation.
    for(const side of sides)for(const [i,code] of shapes[side].entries()){
      v.setParams({['ParamArm'+side+'HandShape']:i});
      v.advance(0);
      const id=ids['Hand'+code];
      rest.meshes[id]=v.snapshot(true).meshes[id];
    }
    v.setParams({ParamTorsoTurn:1});
    v.advance(0);
    const turned = v.snapshot();
    v.setParams({ParamTorsoTurn:0});
    v.advance(0);
    const {CanvasOriginX:cx,CanvasOriginY:cy,PixelsPerUnit:ppu} = rest.canvasInfo;
    const points = (s,name) => {
      const a = s.meshes[ids[name]].vertices;
      return Array.from({length:a.length/2},(_,i)=>[600 + cx + a[2*i]*ppu, cy-a[2*i+1]*ppu]);
    };
    function area(pts, indices, j) {
      const a=pts[indices[j]], b=pts[indices[j+1]], c=pts[indices[j+2]];
      return (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1]);
    }
    const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
    const markers = {};
    for (const name of Object.keys(parts).filter(k => /^(Hand|UpperArm|ForearmSide|ForearmOpenFront)/.test(k))) {
      const [x,y] = parts[name].pivot;
      const vertices = points(rest,name);
      const local = vertices.map(([a,b]) => [a-x,b-y]);
      // Only the band immediately behind the carpus is rigid. The skin
      // further up now follows the forearm and is audited by check-v2-cuffs.
      // Hand03 has an extra permanent -11.5 degree cant. Undo that
      // partial rotation to classify the original carpal band, otherwise
      // a flexing palm vertex crosses y=0 and biases the wrist estimate.
      const use = local.flatMap(([a,b],i) => {
        if(!name.startsWith('Hand'))return b< -25 ? [i] : [];
        let y=b;
        if(name==='Hand03' && b>-35 && b<20){
          for(let j=0;j<12;j++){
            const t=Math.max(0,Math.min(1,(y+30)/79));
            const angle=11.5*Math.PI/180*t*t*(3-2*t);
            y=a*Math.sin(angle)+b*Math.cos(angle);
          }
        }
        return y>=-19.98 && y<=0 ? [i] : [];
      });
      if (use.length < 2) throw Error('Missing markers ' + name);
      markers[name] = {vertices,local,use};
    }
    // Reconstruct the draped cap against the independent elbow marker.
    const openName = 'ForearmSideR';
    const hemDelta = points(turned,openName).map(([x,y],i) => {
      const [a,b] = markers[openName].vertices[i];
      return [x-a,y-b];
    });
    const sleeve = {tipTravel:Math.max(...hemDelta.map(([x,y])=>Math.hypot(x,y))),
      minAreaRatio:1, maxPivotError:0, visible:0};
    const sleeveIndices=rest.meshes[ids[openName]].indices;
    const supporting = {samples:0, minAreaRatio:1,lit:0,fading:0,maxLightError:0,maxLightDrift:0};
    const supportIndices=rest.meshes[ids.ForearmSideL].indices;
    const inkIndices=rest.meshes[ids.ElbowInkL].indices;
    const inkBase=points(rest,'ElbowInkL');
    supporting.minInkRatio=1;
    supporting.inkSamples=0;
    function checkSupport(s) {
      const pts=points(s,'ForearmSideL'), base=markers.ForearmSideL.vertices;
      const layer=s.meshes[ids.ElbowShadeL],cloth=s.meshes[ids.ForearmSideL];
      const angle=s.params.ParamArmLeftElbowAngle;
      const target=.68*Math.max(0,Math.min(1,angle/94))
        +.32*Math.max(0,Math.min(1,(angle-94)/57));
      if(!layer || layer.maskIds.length!==1 || layer.maskIds[0]!==ids.ForearmSideL ||
         layer.drawOrder<=cloth.drawOrder || layer.drawOrder>=s.meshes[ids.ElbowInkL].drawOrder)
        throw Error('Invalid elbow lighting mask or layer order');
      const err=Math.abs(layer.opacity-target);
      supporting.maxLightError=Math.max(supporting.maxLightError,err);
      if(layer.opacity>.01)supporting.lit++;
      if(layer.opacity>.01 && layer.opacity<.99)supporting.fading++;
      if(layer.vertices.length!==cloth.vertices.length)throw Error('Mismatched sleeve topology');
      for(let i=0;i<layer.vertices.length;i++){
        supporting.maxLightDrift=Math.max(supporting.maxLightDrift,
          Math.abs(layer.vertices[i]-cloth.vertices[i])*ppu);
      }
      if(s.meshes[ids.ElbowInkL].opacity>.01){
        const ink=points(s,'ElbowInkL');
        supporting.inkSamples++;
        for(let j=0;j<inkIndices.length;j+=3){
          const ratio=area(ink,inkIndices,j)/area(inkBase,inkIndices,j);
          supporting.minInkRatio=Math.min(supporting.minInkRatio,ratio);
        }
      }
      supporting.samples++;
      for(let j=0;j<supportIndices.length;j+=3) {
        const ratio=area(pts,supportIndices,j)/area(base,supportIndices,j);
        supporting.minAreaRatio=Math.min(supporting.minAreaRatio,ratio);
      }
    }
    // The cuff's drape depends on the slide independently of foreshortening.
    for(const angle of [-195,-2,0,25,42,56,81,94,122,151,178,195]){
      for(const slide of [-45,-22.5,0,35,70])for(const depth of [0,.25,.5,.75,1]){
        v.setParams({ParamArmLeftElbowAngle:angle,ParamArmLeftCuffSlide:slide,ParamArmLeftForearmDepth:depth});
        v.advance(0);
        checkSupport(v.snapshot());
      }
    }
    v.setParams({ParamArmLeftElbowAngle:0,ParamArmLeftCuffSlide:0,ParamArmLeftForearmDepth:0});
    v.advance(0);
    sleeve.supporting = supporting;
    function checkSleeve(s) {
      checkSupport(s);
      const m=s.meshes;
      if (m[ids[openName]].opacity<.999 || m[ids.ForearmOpenFrontR].opacity>.001 ||
          m[ids.ForearmOpenBackR].opacity<.999) throw Error('Lost the continuous right sleeve');
      sleeve.visible++;
      const pts=points(s,openName);
      for(let j=0;j<sleeveIndices.length;j+=3){
        const ratio=area(pts,sleeveIndices,j)/area(markers[openName].vertices,sleeveIndices,j);
        sleeve.minAreaRatio=Math.min(sleeve.minAreaRatio,ratio);
      }
    }
    for(const roll of [0,.25,.5,.75,1])for(const depth of [0,.5,1])
      for(const slide of [-45,0,70])for(const turn of [0,1]){
        v.setParams({ParamArmRightOpenCuff:roll,ParamArmRightCuffSlide:slide,
          ParamArmRightForearmDepth:depth,ParamTorsoTurn:turn});
        v.advance(0);
        checkSleeve(v.snapshot());
      }
    v.setParams({ParamArmRightOpenCuff:0,ParamArmRightCuffSlide:0,
      ParamArmRightForearmDepth:0,ParamTorsoTurn:0});
    v.advance(0);
    // Measure each cap in its parent frame. The turn and bend keyforms
    // combine bilinearly. The forearm body and cuff must not move these
    // landmarks as depth or cuff slide change. The hidden right anchor
    // remains independent of the bend and checks the recovered pivot.
    const caps={};
    for (const side of sides) {
      const name='ForearmSide'+side[0],sign=side==='Right'?-1:1;
      const [ex,ey]=parts[name].pivot;
      const table=caps[name]=[];
      // The left sleeve relaxes over the entire bend from the straight
      // arm. The two ends of the negative span are separate shape keys.
      const bends=side==='Left'?[-195,0,94,151,178,195]:[94,151,178,195];
      for(const bend of bends){
        const angle=bend*sign*Math.PI/180,c=Math.cos(angle),d=Math.sin(angle);
        const values=[];
        for(const turn of side==='Right'?[0,1]:[0]){
          v.setParams({['ParamArm'+side+'ElbowAngle']:bend*sign,ParamTorsoTurn:turn});
          v.advance(0);
          const s=v.snapshot();
          checkSleeve(s);
          values.push(points(s,name).map(([x,y])=>[(x-ex)*c+(y-ey)*d,(y-ey)*c-(x-ex)*d]));
        }
        table.push({bend,values});
      }
      v.setParams({['ParamArm'+side+'ElbowAngle']:0,ParamTorsoTurn:0});
      v.advance(0);
    }
    function capAt(name,index,degrees,turn){
      const rows=caps[name],bend=name===openName?-degrees:degrees;
      if(bend<=rows[0].bend)return rows[0].values[0][index];
      const j=rows.findIndex(row=>row.bend>=bend);
      const lo=rows[j-1],hi=rows[j];
      const u=(bend-lo.bend)/(hi.bend-lo.bend);
      const sample=(row,k)=>{
        const [rest,lean=rest]=row.values;
        return rest[index][k]+turn*(lean[index][k]-rest[index][k]);
      };
      return [0,1].map(k=>sample(lo,k)*(1-u)+sample(hi,k)*u);
    }
    // Follow the point of the cloth and its ink independently, removing
    // joint rotation before checking the motion at one-degree intervals.
    sleeve.elbows={};
    for(const side of sides){
      const suffix=side[0],sign=side==='Right'?-1:1;
      const name='ForearmSide'+suffix,[ex,ey]=parts[name].pivot;
      const stat=sleeve.elbows[side]={maxStep:0,maxInkDrift:0,pull:[]};
      let prior;
      for(let bend=90;bend<=195;bend++){
        v.setParams({['ParamArm'+side+'ElbowAngle']:sign*bend});
        v.advance(0);
        const s=v.snapshot();
        checkSleeve(s);
        const theta=sign*bend*Math.PI/180;
        const extension=mesh=>Math.max(...points(s,mesh).map(([x,y])=>
          Math.sin(theta)*(x-ex)-Math.cos(theta)*(y-ey)));
        const cloth=extension(name),ink=extension('ElbowTip'+suffix);
        if(!prior){prior={cloth,ink};stat.zero=cloth;stat.offset=cloth-ink;}
        stat.pull.push(+(cloth-stat.zero).toFixed(3));
        stat.maxStep=Math.max(stat.maxStep,Math.abs(cloth-prior.cloth),Math.abs(ink-prior.ink));
        stat.maxInkDrift=Math.max(stat.maxInkDrift,Math.abs(cloth-ink-stat.offset));
        prior={cloth,ink};
      }
      v.setParams({['ParamArm'+side+'ElbowAngle']:0});
      v.advance(0);
    }
    // Also probe the full manual range, even where a transition would
    // already have swapped to a different hand.
    const flex = {};
    for (const side of sides) {
      for (const [index,code] of shapes[side].entries()) {
        const name='Hand'+code;
        const indices=rest.meshes[ids[name]].indices;
        const stat=flex[name]={minAreaRatio:1,peakDisplacement:0};
        for (let i=0;i<=20;i++) {
          v.setParams({['ParamArm'+side+'HandShape']:index,
            ['ParamArm'+side+'Flex']:i/20, ParamArmRightIndexCurl:i/20});
          v.advance(0);
          const current=points(v.snapshot(),name);
          const base=markers[name].vertices;
          for (let j=0;j<indices.length;j+=3) {
            stat.minAreaRatio=Math.min(stat.minAreaRatio,area(current,indices,j)/area(base,indices,j));
          }
          stat.peakDisplacement=Math.max(stat.peakDisplacement,...current.map((q,n)=>distance(q,base[n])));
        }
      }
    }
    v.setPoseInstant(keys[0]);
    v.setParams({ParamBreath:1});
    v.advance(0);
    const torsoBase=points(rest,'Torso');
    const breathPx=Math.max(...points(v.snapshot(),'Torso').map((q,i)=>distance(q,torsoBase[i])));
    // A turn must preserve winding throughout the breath cycle. The lower
    // edge of the jacket/dress tile joins the stationary skirt at y=1752.
    const torsoIndices=rest.meshes[ids.Torso].indices;
    const earIndices=rest.meshes[ids.ListeningEar].indices;
    const earBase=points(rest,'ListeningEar');
    const listeningEar={minAreaRatio:1,visibleSamples:0,tiltTravelPx:0,turnDriftPx:0};
    const checkEar=s=>{
      const mesh=s.meshes[ids.ListeningEar], level=s.params.ParamTorsoTurn;
      if(level===0 && mesh.opacity!==0)throw Error('Ear overlay leaked outside listening');
      if(level===1 && mesh.opacity<.999)throw Error('Missing listening ear');
      if(mesh.opacity<.001)return;
      listeningEar.visibleSamples++;
      if(mesh.renderOrder<=s.meshes.ArtMeshFace.renderOrder ||
          mesh.renderOrder>=s.meshes[ids.Hand03].renderOrder)throw Error('Ear depth order');
      const pts=points(s,'ListeningEar');
      for(let j=0;j<earIndices.length;j+=3){
        const ratio=area(pts,earIndices,j)/area(earBase,earIndices,j);
        listeningEar.minAreaRatio=Math.min(listeningEar.minAreaRatio,ratio);
      }
    };
    const turn={samples:0,minAreaRatio:1,maxAreaRatio:1,hemDrift:0,breathAtEar:0,paths:0,landmarks:{}};
    const inspectTorso=now=>{
      for(let j=0;j<torsoIndices.length;j+=3){
        const ratio=area(now,torsoIndices,j)/area(torsoBase,torsoIndices,j);
        turn.minAreaRatio=Math.min(turn.minAreaRatio,ratio);
        turn.maxAreaRatio=Math.max(turn.maxAreaRatio,ratio);
      }
      torsoBase.forEach((q,i)=>{
        if(q[1]>=1752)turn.hemDrift=Math.max(turn.hemDrift,distance(q,now[i]));
      });
    };
    let ear;
    for(let i=0;i<=20;i++)for(const breath of [0,.5,1]){
      v.setParams({ParamTorsoTurn:i/20,ParamBreath:breath});
      v.advance(0);
      const state=v.snapshot(), now=points(state,'Torso');
      // Keep head and breathing fixed while isolating the ear overlay.
      if(!breath){
        const earPoints=points(state,'ListeningEar');
        if(i===0)listeningEar.start=earPoints;
        listeningEar.turnDriftPx=Math.max(listeningEar.turnDriftPx,
          ...earPoints.map((q,j)=>distance(q,listeningEar.start[j])));
      }
      inspectTorso(now);
      turn.samples++;
      if(i===20 && !breath){
        ear=now;
        for(const [k,anchor] of Object.entries({neck:[1114,711],collar:[1114,848],chest:[1114,1020],waist:[1114,1250]})){
          const n=torsoBase.reduce((best,q,j)=>distance(q,anchor)<distance(torsoBase[best],anchor)?j:best,0);
          turn.landmarks[k]={vertex:n,start:torsoBase[n],dx:now[n][0]-torsoBase[n][0],dy:now[n][1]-torsoBase[n][1]};
        }
      }
      if(i===20 && breath===1) turn.breathAtEar=Math.max(...now.map((q,n)=>distance(q,ear[n])));
    }
    delete listeningEar.start;
    v.setPoseInstant('collecting_1');
    const upright=points(v.snapshot(),'ListeningEar');
    for(const tilt of [-3,3]){
      v.setParams({ParamHeadTilt:tilt,ParamEyeLOpen:0,ParamEyeROpen:0});
      v.advance(0);
      const s=v.snapshot();
      checkEar(s);
      listeningEar.tiltTravelPx=Math.max(listeningEar.tiltTravelPx,
        ...points(s,'ListeningEar').map((q,j)=>distance(q,upright[j])));
    }
    v.setPoseInstant(keys[0]);
    let broken = 0, partial = 0, torsoLost = 0, inspected = 0, bakedDelta = 0;
    let castErrors=0, stanceDrift=0;
    const stationary=['ThighL','ThighR','CalfL','CalfR','ShoeL','ShoeR','SkirtHem'];
    const back=['UpperArmL','UpperArmR'];
    const front=Object.keys(ids).filter(k=>/^(Forearm|Elbow|Hand)/.test(k));
    const occlusion={behind:back,inFront:front,checked:{live:0,motion3:0}};
    const checkLayers=(s,label)=>{
      const rank=k=>s.meshes[ids[k]].renderOrder;
      for(const k of back) if(!(rank(k)<rank('Torso')))throw Error(label+' '+k+' covered torso');
      for(const k of front) if(!(rank(k)>rank('Torso')))throw Error(label+' torso covered '+k);
      occlusion.checked[label.at(-1)]++;
    };
    const worst = {}, paths = [], states = new Set(), flips = {};
    const round = x => +x.toFixed(5);
    // Register landmarks once in the exported Hand03 wrist frame. Barycentric
    // coordinates then follow the actual grip deformation and wrist rotation.
    // The five markers lie just inside the pads, not at the transparent edge.
    const pads = {thumb:[36,172],index:[114,229],middle:[142,239],ring:[153,218],little:[158,178]};
    function register([x,y]){
      const idx = rest.meshes[ids.Hand03].indices;
      const base = markers.Hand03.local;
      for(let j=0;j<idx.length;j+=3){
        const tri=idx.slice(j,j+3);
        const [[ax,ay],[bx,by],[cx,cy]]=tri.map(i=>base[i]);
        const det=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy);
        if(Math.abs(det)<1e-8)continue;
        const a=((by-cy)*(x-cx)+(cx-bx)*(y-cy))/det;
        const b=((cy-ay)*(x-cx)+(ax-cx)*(y-cy))/det;
        const weights=[a,b,1-a-b];
        if(Math.min(...weights)>=-1e-6)return {tri,weights};
      }
      throw Error('Hand03 landmark outside mesh '+[x,y]);
    }
    const anchors=Object.values(pads).map(register);
    const fingers={pads,anchors,samples:0,minGap:Infinity,minOrder:Infinity,closest:null,loop:[]};
    function checkPads(s,frame,loop=false){
      if(s.meshes[ids.Hand03].opacity<.999)return;
      const pts=points(s,'Hand03');
      const tips=anchors.map(({tri,weights})=>[0,1].map(k=>tri.reduce((sum,n,i)=>sum+weights[i]*pts[n][k],0)));
      const angle=(s.params.ParamArmRightUpperAngle+s.params.ParamArmRightElbowAngle+
                   s.params.ParamArmRightWristAngle-30)*Math.PI/180;
      const across=tips.map(([x,y])=>x*Math.cos(angle)+y*Math.sin(angle));
      for(let i=1;i<tips.length;i++){
        fingers.minOrder=Math.min(fingers.minOrder,across[i]-across[i-1]);
        for(let j=0;j<i;j++){
          const gap=distance(tips[i],tips[j]);
          if(gap<fingers.minGap){
            fingers.minGap=gap;
            fingers.closest={frame,pair:[Object.keys(pads)[j],Object.keys(pads)[i]]};
          }
        }
      }
      fingers.samples++;
      if(loop)fingers.loop.push(tips.map(q=>q.map(round)));
    }
    const status = k => k.slice(0,k.lastIndexOf('_'));
    for (const a of keys) for (const b of keys) {
      if (a===b) continue;
      const n = Math.ceil(60*v.duration(a,b));
      const baked = await v.loadBaked(a,b);
      const path = {from:a,to:b,steps:n,swaps:{Right:[],Left:[]},frames:[]};
      const previous = {};
      const entering=b==='collecting_1',leaving=a==='collecting_1';
      if(entering||leaving)turn.paths++;
      let previousTurn=leaving?1:0;
      if (status(a)!==status(b)) states.add(status(a)+'>'+status(b));
      for (let frame=0;frame<=n;frame++) {
        v.setTransitionProgress(a,b,frame/n);
        const s = v.snapshot(), row = [];
        // Sample inside every changing roll segment of the actual file.
        // A hold key on either curve must fail even if keys agree.
        const roll=s.params.ParamArmRightOpenCuff;
        if(frame && previous.open !== roll) {
          const slide=s.params.ParamArmRightCuffSlide;
          for(const part of [.25,.5,.9]){
            baked(v.duration(a,b)*(frame-1+part)/n);
            const {params}=v.snapshot();
            if(Math.abs(params.ParamArmRightOpenCuff-(previous.open+(roll-previous.open)*part))>.001 ||
               Math.abs(params.ParamArmRightCuffSlide-(previous.slide+(slide-previous.slide)*part))>.002)
              throw Error('Discontinuous sleeve '+[a,b,frame,part]);
            sleeve.subframes=(sleeve.subframes??0)+1;
          }
        }
        previous.open=s.params.ParamArmRightOpenCuff;
        previous.slide=s.params.ParamArmRightCuffSlide;
        baked(+(v.duration(a,b)*(frame/n)).toFixed(6));
        const native = v.snapshot();
        checkLayers(s,[a,b,frame,'live']);
        checkLayers(native,[a,b,frame,'motion3']);
        checkEar(s);
        checkEar(native);
        checkSleeve(s);
        checkSleeve(native);
        checkPads(s,[a,b,frame,'live']);
        checkPads(native,[a,b,frame,'motion3']);
        const amount=s.params.ParamTorsoTurn;
        if(entering||leaving){
          if((amount-previousTurn)*(entering?1:-1)<-.0001)throw Error('Reversed turn '+a+' '+b);
          inspectTorso(points(s,'Torso'));
        }else if(amount!==0)throw Error('Unexpected torso turn '+a+' '+b);
        if(frame===n&&amount!==Number(entering))throw Error('Incorrect torso endpoint '+b);
        previousTurn=amount;
        for (const id of Object.keys(presets[a].arm)) {
          const diff=Math.abs(native.params[id]-s.params[id]);
          if (diff>.001) throw Error([a,b,frame,id,native.params[id],s.params[id]].join(' '));
          bakedDelta=Math.max(bakedDelta,diff);
        }
        inspected++;
        for(const name of stationary){
          const base=rest.meshes[ids[name]].vertices;
          const mesh=s.meshes[ids[name]];
          if(mesh.opacity!==1)throw Error('Lost '+name);
          for(let j=0;j<base.length;j++)stanceDrift=Math.max(stanceDrift,ppu*Math.abs(mesh.vertices[j]-base[j]));
        }
        for(const [key,id] of Object.entries(ids)){
          if(!key.startsWith('Cast'))continue;
          const src=s.meshes[ids[key.slice(4)]], cast=s.meshes[id];
          if((src.opacity>.5)!==(cast.opacity>.01) || cast.drawOrder<=s.meshes[ids.Torso].drawOrder ||
             cast.drawOrder>=src.drawOrder || cast.maskIds.length!==1 || cast.maskIds[0]!==ids.Torso)castErrors++;
        }
        if (s.meshes[ids.Torso].opacity!==1 || s.loads!==1) torsoLost++;
        for (const side of sides) {
          const p = key => s.params['ParamArm'+side+key];
          const suf = side[0];
          const visible = shapes[side].filter(code=>s.meshes[ids['Hand'+code]].opacity>.001);
          if (visible.length!==1 || visible[0]!==shapes[side][p('HandShape')]) broken++;
          const hand='Hand'+visible[0];
          if (s.meshes[ids[hand]].opacity<.999) partial++;
          if (hand!==previous[side]) path.swaps[side].push([frame,hand]);
          previous[side]=hand;
          const ua=p('UpperAngle'), fa=ua+p('ElbowAngle'), wa=fa+p('WristAngle');
          let rigid=0;
          function origin(name,deg) {
            const {local,use,vertices}=markers[name];
            const current=points(s,name);
            const angle=deg*Math.PI/180, c=Math.cos(angle), d=Math.sin(angle);
            const estimates=use.map(i=>{
              let [x,y]=local[i];
              if(caps[name] && (name!==openName || -p('ElbowAngle')>94)){
                [x,y]=capAt(name,i,p('ElbowAngle'),amount);
              }else if(name===openName){
                x+=amount*hemDelta[i][0];
                y+=amount*hemDelta[i][1];
              }
              return [current[i][0]-x*c+y*d,current[i][1]-x*d-y*c];
            });
            const center = [0,1].map(k=>estimates.reduce((sum,v)=>sum+v[k],0)/use.length);
            rigid=Math.max(rigid,...estimates.map(q=>distance(q,center)));
            if (name===hand) {
              const indices=rest.meshes[ids[name]].indices;
              for(let j=0;j<indices.length;j+=3) {
                const ref=area(vertices,indices,j);
                if(area(current,indices,j)*ref<0) {
                  flips[name] ??= {a,b,frame,triangle:j/3,count:0};
                  flips[name].count++;
                }
              }
            }
            return center;
          }
          const shoulder=origin('UpperArm'+suf,ua);
          const elbow=origin('ForearmSide'+suf,fa);
          if(side==='Right') sleeve.maxPivotError=Math.max(sleeve.maxPivotError,
            distance(elbow,origin('ForearmOpenFrontR',fa)));
          const wrist=origin(hand,wa);
          const upper=Math.abs(distance(shoulder,elbow)-anatomy.l_upper*(1-.38*p('UpperDepth')));
          const lower=Math.abs(distance(elbow,wrist)-anatomy.l_forearm*(1-.35*p('ForearmDepth')));
          for (const [metric,value] of Object.entries({upper,lower,rigid})) {
            const k=side+metric;
            if (!worst[k] || value>worst[k].px) worst[k]={px:value,a,b,frame,hand};
          }
          row.push([...shoulder,...elbow,...wrist,upper,lower,rigid].map(round));
        }
        path.frames.push(row);
      }
      paths.push(path);
    }
    // Compare the actual SDK loop against the live settling motion at
    // every authored key. The live breath and blink clocks run separately.
    v.beginRecording('collecting_1');
    const hold = await v.loadBaked('collecting_1');
    const listeningLoop = {samples:0,maxDelta:0,peakDrop:0};
    const startDepth = presets.collecting_1.arm.ParamArmRightUpperDepth;
    for(let i=0;i<=144;i++){
      v.advance(i ? 1/30 : 0);
      const live = v.snapshot();
      hold(i/30);
      const baked = v.snapshot();
      for(const key of Object.keys(presets.collecting_1.relaxedArm)){
        listeningLoop.maxDelta=Math.max(listeningLoop.maxDelta, Math.abs(live.params[key]-baked.params[key]));
      }
      listeningLoop.samples++;
      listeningLoop.peakDrop=Math.max(listeningLoop.peakDrop,startDepth-live.params.ParamArmRightUpperDepth);
      checkSleeve(live);
      checkSleeve(baked);
      checkPads(live,['hold',i,'live'],true);
      checkPads(baked,['hold',i,'motion3']);
    }
    return {inspected,turn,listeningEar,listeningLoop,fingers,sleeve,occlusion,bakedDelta,broken,partial,torsoLost,castErrors,stanceDrift,flips,worst,flex,breathPx,crossStatePairs:states.size,
      landmarks:Object.fromEntries(Object.entries(markers).map(([k,m])=>[k,m.use])), paths};
  },{keys,ids,parts,anatomy,presets});
  const {paths,...summary} = report;
  summary.moc3 = createHash('sha256').update(await readFile('models/v2-anatomy/original.moc3')).digest('hex');
  summary.directed=paths.length;
  summary.columns='Right, Left [sx, sy, ex, ey, wx, wy, upperError, forearmError, anchorSpread] in source pixels';
  await writeFile('reports/v2-r25/path-frames.json', JSON.stringify({columns:summary.columns,paths})+'\n');
  // Stable crops of the two hand changes, independent of which sampled
  // frame wins a near tie for the smallest gap.
  const focus=['hot_listen_1','speaking_7'].map(a=>{
    const path=paths.find(p=>p.from===a && p.to==='collecting_1');
    return {a,b:path.to,mid:path.swaps.Right.find(([,hand])=>hand==='Hand03')[0],steps:path.steps};
  });
  const detail=await page.evaluate(rows=>{
    const v=window.v2Inspection;
    const c=document.querySelector('#native');
    c.width=1540;c.height=1980;
    const sheet=document.createElement('canvas');
    const g=sheet.getContext('2d');
    const w=470,h=870;
    sheet.width=7*w;sheet.height=(h+46)*(1+rows.length);
    g.fillStyle='#ece7df';g.fillRect(0,0,sheet.width,sheet.height);
    g.font='bold 21px Segoe UI';
    const draw=(i,row,label)=>{
      const x=i*w,y=row*(h+46);
      g.fillStyle='#185e63';g.fillRect(x,y,w,46);
      g.fillStyle='white';g.fillText(label,x+14,y+30);
      g.drawImage(c,row===1 ? 340 : 235,332,w,h,x,y+46,w,h);
    };
    v.beginRecording('collecting_1');
    let frame=0;
    for(const [i,n] of [0,24,39,52,69,92,115].entries()){
      while(frame<n){v.advance(1/24);frame++;}
      draw(i,0,'collecting_1   /   '+(frame/24).toFixed(2)+' s');
    }
    for(const [j,{a,b,mid,steps}] of rows.entries())for(let i=0;i<7;i++){
      const n=Math.max(0,Math.min(steps,mid+i-3));
      v.setTransitionProgress(a,b,n/steps);
      v.advance(0);
      draw(i,j+1,a+' > '+b+'   /   '+n+' of '+steps);
    }
    return sheet.toDataURL('image/jpeg',.96).split(',')[1];
  }, focus);
  await writeFile('reports/v2-r25/listening-detail.jpg',Buffer.from(detail,'base64'));
  // Isolate the bend from the reach. Keep the chin, elbow, wrist and
  // centre of the lip fixed as the lining turns into view.
  const roll=await page.evaluate(()=>{
    const v=window.v2Inspection,c=document.querySelector('#native');
    c.width=1540;c.height=1980;
    const sheet=document.createElement('canvas'),g=sheet.getContext('2d');
    const w=334,h=518;
    sheet.width=w*5;sheet.height=h+92;
    g.fillStyle='#173340';g.fillRect(0,0,sheet.width,sheet.height);
    g.font='bold 24px Microsoft JhengHei';g.fillStyle='#fff';
    g.fillText('右袖口開合　｜　固定托腮姿勢與袖緣中央位置',20,34);
    g.fillStyle='#e9e4dd';g.fillRect(0,52,sheet.width,h);
    v.beginRecording('hot_listen_1');
    v.setPoseInstant('hot_listen_1');
    for(let i=0;i<5;i++){
      const amount=i/4;
      v.setParams({ParamArmRightOpenCuff:amount,ParamArmRightCuffSlide:-39+78*amount});
      v.advance(0);
      g.drawImage(c,434,780,w,h,i*w,52,w,h);
      g.fillStyle='#fff';g.font='bold 20px Segoe UI';
      g.fillText(100*amount+'%',i*w+140,h+78);
      g.fillStyle='#fff9';g.fillRect(i*w,52,2,h);
    }
    return sheet.toDataURL().split(',')[1];
  });
  await writeFile('reports/v2-r25/sleeve-roll.png',Buffer.from(roll,'base64'));
  // Restart the viewer in real time and check re-entry and interruptions.
  await page.reload();
  await page.waitForFunction(()=>!!window.v2Inspection);
  summary.interrupt = await page.evaluate(async keys=>{
    const v=window.v2Inspection;
    const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
    v.transitionTo(keys[1]);
    await wait(220);
    const before=v.snapshot().elapsed;
    for(let i=0;i<10;i++)v.transitionTo(keys[1]);
    const repeated=v.snapshot().elapsed;
    for(let i=0;i<25;i++) {
      v.transitionTo(keys[i%keys.length]);
      await wait(200);
    }
    return {before,repeated};
  },keys);
  await page.waitForFunction(()=>window.v2Inspection.snapshot().elapsed===undefined);
  const end=await page.evaluate(()=>window.v2Inspection.snapshot());
  Object.assign(summary.interrupt,{target:end.currentPoseKey,loads:end.loads});
  summary.errors=errors;
  await writeFile('reports/v2-r25/path-check.json',JSON.stringify(summary,null,2)+'\n');
  console.log(JSON.stringify({...summary,landmarks:undefined,fingers:{...summary.fingers,loop:undefined}},null,2));
  assert.equal(summary.directed,42);
  assert.ok(summary.fingers.loop.length===145 && summary.fingers.minGap>0 && summary.fingers.minOrder>0);
  assert.ok(summary.listeningLoop.maxDelta<.001 && summary.listeningLoop.peakDrop>.01,JSON.stringify(summary.listeningLoop));
  assert.ok(summary.sleeve.tipTravel>15 && summary.sleeve.visible>0 && summary.sleeve.minAreaRatio>0);
  assert.ok(summary.sleeve.supporting.samples>=2*summary.inspected+25 && summary.sleeve.supporting.minAreaRatio>0,
    JSON.stringify(summary.sleeve.supporting));
  const {lit,fading,maxLightError,maxLightDrift,inkSamples,minInkRatio}=summary.sleeve.supporting;
  assert.ok(inkSamples>0 && minInkRatio>0,JSON.stringify(summary.sleeve.supporting));
  assert.ok(lit>0 && fading>0 && maxLightError<.001 && maxLightDrift<.05,
    JSON.stringify(summary.sleeve.supporting));
  assert.ok(summary.sleeve.maxPivotError<.05,JSON.stringify(summary.sleeve));
  assert.ok(summary.sleeve.subframes>3*20*12);
  for(const [side,stat] of Object.entries(summary.sleeve.elbows)){
    assert.ok(stat.maxStep<1.2 && stat.maxInkDrift<2,JSON.stringify(stat));
    // The raised right tip now projects six more source pixels at full bend.
    const target=side==='Right'?19:13;
    assert.ok(Math.abs(stat.pull[4])<.05 && Math.abs(stat.pull[61]-target-21)<1 &&
              Math.abs(stat.pull[88]-target)<1,JSON.stringify(stat));
  }
  assert.equal(summary.turn.paths,12);
  assert.ok(summary.listeningEar.minAreaRatio>0 && summary.listeningEar.tiltTravelPx>4);
  assert.ok(summary.listeningEar.visibleSamples>2);
  assert.ok(summary.listeningEar.turnDriftPx<.05);
  assert.ok(summary.turn.breathAtEar>1 && summary.turn.minAreaRatio>.4 && summary.turn.maxAreaRatio<2);
  assert.ok(summary.turn.hemDrift<.01 && summary.turn.landmarks.chest.dx < -50);
  assert.equal(summary.crossStatePairs,20);
  assert.equal(summary.broken+summary.partial+summary.torsoLost,0);
  assert.equal(summary.castErrors,0);
  assert.ok(summary.stanceDrift<.001);
  assert.equal(summary.interrupt.before,summary.interrupt.repeated);
  assert.ok(summary.interrupt.before>0);
  assert.equal(end.currentPoseKey,keys[24%keys.length]);
  assert.equal(end.loads,1);
  assert.equal(end.params.ParamMouthOpenY,0);
  assert.deepEqual(errors,[]);
  assert.deepEqual(summary.flips,{});
  assert.ok(summary.breathPx>1);
  for (const [name,f] of Object.entries(summary.flex)) {
    assert.ok(f.minAreaRatio>0 && f.peakDisplacement>1,name);
  }
  for (const x of Object.values(summary.worst)) assert.ok(x.px<.05,JSON.stringify(x));
} finally {
  await browser.close();
}
