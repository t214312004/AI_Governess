import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const base='http://127.0.0.1:5187';
const out=process.argv[2]??'reports/g2/g2e';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge',args:['--autoplay-policy=no-user-gesture-required']});
try{
  const page=await browser.newPage();
  const candidate=process.env.CLASP_MODEL_DIR || (process.env.CLASP_TO_CHIN_CANDIDATE && '.cache/clasp-inbetween-candidate');
  if(candidate) await page.route('**/generated/models/gesture-face/**',route=>{
    const path=new URL(route.request().url()).pathname.split('/gesture-face/')[1];
    return route.fulfill({path:candidate+'/'+path});
  });
  const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(base+'/shared-face.html?gesture=1&pose=clasp-to-chin');
  await page.waitForFunction(()=>window.__shared?.ready);
  assert.equal(await page.locator('#gesture-target').inputValue(),'clasp-to-chin');
  const evidence=await page.evaluate(async ()=>{
    const {claspToChinPose,claspToChinSeconds,claspHandMotion}=await import('/viewer/clasp-to-chin.ts');
    const {track}=await import('/tools/mesh-landmark.mjs');
    const {default:art}=await import('/design/palm-transition.json');
    const {default:idle}=await import('/design/idle-clasp.json');
    const range=document.getElementById('GestureProgress');
    const sideControl=document.getElementById('gesture-side');
    const canvas=document.getElementById('avatar');
    const scratch=document.createElement('canvas');
    const ctx=scratch.getContext('2d',{willReadFrequently:true});
    range.step='any';
    const next=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const frame=async t=>{
      range.value=String(t);
      range.dispatchEvent(new Event('input'));
      await next();
      return window.__sharedSnapshot();
    };
    const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
    for(let k=0;k<50;k++){
      ctx.clearRect(0,0,1,1);
      ctx.drawImage(canvas,450,450,1,1,0,0,1,1);
      if(ctx.getImageData(0,0,1,1).data[3]>200) break;
      await next();
      if(k===49)throw Error('Cubism model did not render');
    }
    const images={},sides=[];
    let maxError=0,maxDistanceError=0,maxPalmError=0,maxForearmDrift=0;
    let worstForearmDrift;
    let armVertices=0;
    const palmAxes=[],halfWrists=[];
    const reverseSamples=[.9,.765,.756,.748,.54,.312,.232,.223,.214,.12,0];
    const torso='ArtMeshImage_45';
    const torsoBefore=(await frame(0)).meshes[torso].sourceVertices;
    for(const side of [0,1]){
      sideControl.value=String(side);
      sideControl.dispatchEvent(new Event('change'));
      const initial=await frame(0);
      const final=await frame(1);
      const {chin,ids}=art;
      const lift='ArtMeshImage_56',release='ArtMeshImage_50';
      const sleeve='ArtMeshImage_51',skin='ArtMeshImage_52';
      const upper=['ArtMeshImage_54','ArtMeshImage_55'];
      const legacyUpper=['GestureActiveYoke','GestureChestSleeveBridge','GesturePassiveYoke',
        'GesturePassiveShoulder','GestureChestBody'].map(part=>ids[part][side]);
      const anchor= (id,point,base=initial.meshes[id],baseSide=side) => ({id,point,base,baseSide});
      const ending=(name,point)=>anchor(ids[name][side],point,final.meshes[ids[name][side]]);
      const arms=[
        {
          shoulder:anchor(upper[0],chin.shoulder,final.meshes[upper[0]]),elbow:ending('GestureCuff',chin.elbow),
          wrists:[anchor(lift,idle.arms.Right.wrist),ending('GestureChestClosed',chin.wrist)],
        },
        {
          shoulder:anchor(upper[1],chin.supportShoulder,final.meshes[upper[1]]),
          elbow:anchor(sleeve,chin.supportElbow,final.meshes[sleeve]),
          wrists:[anchor(release,[1147,1459]),anchor(skin,chin.supportWrist,final.meshes[skin])],
        },
      ];
      const palms=[anchor(lift,[1134,1447]),ending('GestureChestClosed',chin.palm)];
      const projectedPalm=distance(idle.arms.Right.wrist,palms[0].point);
      const anchors=(mesh,reference)=>{
        const [x,y]=mesh.point;
        return track(mesh.base,reference.meshes[mesh.id],[(mesh.baseSide?2*art.mirrorAxis-x:x)-art.originX,y]);
      };
      const coordinates=p=>[(side?2*art.mirrorAxis-p[0]:p[0])-art.originX,p[1]];
      const local=(xy,pose,fromWrist=false)=>{
        const [ex,ey]=coordinates(pose.elbow),[wx,wy]=coordinates(pose.wrist);
        const radius=Math.hypot(wx-ex,wy-ey);
        const a=(wx-ex)/radius,b=(wy-ey)/radius;
        const x=xy[0]-(fromWrist?wx:ex),y=xy[1]-(fromWrist?wy:ey);
        return [x*a+y*b,y*a-x*b];
      };
      const cloth=[ids.GestureCuff[side],sleeve];
      const midWrists=[anchor('ArtMeshImage_57',idle.arms.Right.wrist,initial.meshes.ArtMeshImage_57,0),
        anchor('ArtMeshImage_58',[1147,1459],initial.meshes.ArtMeshImage_58,0)];
      const atEnd=claspToChinPose(1);
      const forearmArt=[...cloth.map((id,arm)=>({id,arm,skin:false})),
        {id:ids.GestureChestClosed[side],arm:0,skin:true},{id:skin,arm:1,skin:true},
        {id:lift,arm:0,skin:true},{id:release,arm:1,skin:true}]
        .map(({id,arm,skin})=>{
        const start=id===lift||id===release;
        const pose=start?claspToChinPose(0):atEnd;
        const vertices=(start?initial:final).meshes[id].sourceVertices;
        const landmarks=vertices.flatMap((_,i)=>{
          if(i%2)return [];
          const marker=local(vertices.slice(i,i+2),pose[arm],skin);
          return (skin?marker[0]<=-12:marker[0]>=22)?[{i,marker}]:[];
        });
        return {id,arm,skin,landmarks};
      });
      armVertices+=forearmArt.reduce((sum,part)=>sum+part.landmarks.length,0);
      const samples=[], reverseReference=new Map();
      const armMeshes=[lift,'ArtMeshImage_46','ArtMeshImage_47','ArtMeshImage_48','ArtMeshImage_49','ArtMeshImage_50',
        sleeve,skin,'ArtMeshImage_53',...upper,['ArtMeshImage_2','ArtMeshImage_20'][side],
        ...Object.values(ids).map(pair=>pair[side])];
      const drawn=snapshot=>JSON.stringify(armMeshes.filter(id=>snapshot.meshes[id].opacity>0)
        .map(id=>[id,snapshot.renderOrders[id],snapshot.meshes[id].sourceVertices]));
      const phases=[...new Set([...Array.from({length:41},(_,i)=>i/40),...reverseSamples,.217,.219,.221,.225,.227,
        .12,.308,.312,.316,.536,.54,.544,.786,.79,.794])].sort((a,b)=>a-b);
      for(const t of phases){
        const ref=await frame(t);
        if(ref.loads!==1||ref.meshes[torso].opacity!==1||
          ref.meshes[torso].sourceVertices.some((x,i)=>x!==torsoBefore[i]))
          throw Error('The transition lost the original torso');
        const intended=claspToChinPose(t), current=[];
        for(const [open,closed] of [[lift,ids.GestureChestClosed[side]],[release,'ArtMeshImage_53']]){
          if(Math.max(ref.meshes[open].opacity,ref.meshes[closed].opacity)<1)
            throw Error('Both skin drawings faded at the same time');
        }
        if(cloth.some(id=>ref.meshes[id].opacity!==1)||ref.meshes[skin].opacity!==ref.meshes['ArtMeshImage_53'].opacity||
          ['ArtMeshImage_47','ArtMeshImage_48','ArtMeshImage_49',['ArtMeshImage_2','ArtMeshImage_20'][side],ids.GestureSupportBack[side]].some(id=>ref.meshes[id].opacity))
          throw Error('A forearm drawing was substituted or faded');
        if((t>=.765 && ref.meshes['ArtMeshImage_53'].opacity!==1))
          throw Error('A retired palm appeared or the grip changed after elbow contact');
        if(upper.some(id=>ref.meshes[id].opacity!==1)||legacyUpper.some(id=>ref.meshes[id].opacity))
          throw Error('The original upper sleeve added a second elbow to the frame');
        for(let i=0;i<arms.length;i++){
          const arm=arms[i],joints=intended[i];
          const wrist=arm.wrists.reduce((a,b)=>ref.meshes[a.id].opacity>=ref.meshes[b.id].opacity?a:b);
          const markers=[arm.shoulder,arm.elbow,wrist];
          const actual=markers.map(mark=>anchors(mark,ref));
          const target=[joints.shoulder,joints.elbow,joints.wrist].map(coordinates);
          const angular=[joints.upperDepth,joints.lowerDepth].map(radians=>radians*180/Math.PI);
          const physical=[art.upperLength,art.forearmLength];
          const error=Math.max(...actual.map((p,j)=>distance(p,target[j])));
          const boneError=Math.max(...physical.map((bone,j)=>
            Math.abs(distance(actual[j],actual[j+1])/Math.cos(angular[j]*Math.PI/180)-bone)));
          maxError=Math.max(maxError,error);
          maxDistanceError=Math.max(maxDistanceError,boneError);
          current.push({actual,angular,boneError,error});
        }
        for(const part of forearmArt){
          const {opacity,sourceVertices}=ref.meshes[part.id];
          if(!opacity)continue;
          for(const {i,marker} of part.landmarks){
            const p=sourceVertices.slice(i,i+2);
            const drift=distance(local(p,intended[part.arm],part.skin),marker);
            if(drift>maxForearmDrift){
              maxForearmDrift=drift;
              worstForearmDrift={t,side,id:part.id,vertex:i/2,marker};
            }
          }
        }
        for(const [arm,mid] of midWrists.entries()){
          if(ref.meshes[mid.id].opacity>0)halfWrists.push({side,arm,t,
            drift:distance(anchors(mid,ref),coordinates(intended[arm].wrist))});
        }
        const activePalm=palms.reduce((a,b)=>ref.meshes[a.id].opacity>=ref.meshes[b.id].opacity?a:b);
        if(palms.every(a=>ref.meshes[a.id].opacity>0)){
          const angles=palms.map((p,k)=>{
            const [x,y]=anchors(p,ref), [wx,wy]=anchors(arms[0].wrists[k],ref);
            return Math.atan2(y-wy,x-wx);
          });
          // Remove the calibrated rest-angle offset before comparing the two
          // artwork axes. Both still advance on the same physical wrist clock.
          const restOffset=(claspHandMotion('lift-closed',t).wrist-claspHandMotion('lift-open',t).wrist)*(side?-1:1);
          const delta=angles[1]-angles[0]-restOffset;
          const degrees=Math.atan2(Math.sin(delta),Math.cos(delta))*180/Math.PI;
          const prev=palmAxes.at(-1);
          const speed=prev?.side===side?(degrees-prev.degrees)/((t-prev.t)*claspToChinSeconds):0;
          palmAxes.push({side,t,degrees,speed});
        }
        const measuredPalm=distance(current[0].actual[2],anchors(activePalm,ref));
        maxPalmError=Math.max(maxPalmError,Math.abs(measuredPalm-projectedPalm));
        if(['ArtMeshImage_50','ArtMeshImage_53'].some(id=>ref.meshes[id].opacity&&
          ref.renderOrders[id]>=ref.renderOrders[ids.GestureCuff[side]]))
          throw Error('The released hand overlaps the front of the elbow');
        samples.push({t,arms:current});
        if(reverseSamples.includes(t))reverseReference.set(t,drawn(ref));
        if([0,.25,.5,.75,1].includes(t))images[side+'-'+t]=canvas.toDataURL().split(',')[1];
      }
      for(const t of reverseSamples){
        if(drawn(await frame(t))!==reverseReference.get(t))
          throw Error('The reversed slider produced a different pose at '+t);
      }
      sides.push({side,samples});
    }
    const maxMirrorError=Math.max(...sides[0].samples.flatMap((left,i)=>left.arms.flatMap((arm,j)=>
      arm.actual.map(([x,y],k)=>distance([2*(art.mirrorAxis-art.originX)-x,y],sides[1].samples[i].arms[j].actual[k])))));
    return {images,sides,palmAxes,halfWrists,maxError,maxDistanceError,maxPalmError,maxMirrorError,maxForearmDrift,worstForearmDrift,armVertices,torso,
      reverseSamples:reverseSamples.length,loads:window.__sharedSnapshot().loads};
  });

  const {images,...result}=evidence;
  await Promise.all(Object.entries(images).map(([key,value])=>
    writeFile(out+'/clasp-to-chin-'+key+'.png',Buffer.from(value,'base64'))));
  await page.locator('#GestureProgress').evaluate(range=>{
    range.value='0';
    range.dispatchEvent(new Event('input'));
  });
  await page.locator('#audio').evaluate(audio=>audio.play());
  await page.locator('#gesture-motion').evaluate(button=>button.click());
  await page.waitForFunction(()=>window.__shared?.audioDriven&&window.__shared.values.ParamMouthOpenY>.1&&
    window.__shared.values.GestureProgress>.02&&window.__shared.values.GestureProgress<.96);
  await page.waitForFunction(()=>window.__shared.values.GestureProgress===1);
  assert.deepEqual(errors,[]);
  result.simultaneousSpeech=true;
  for(const pose of ['idle','point','chest','palm','palm-transition']){
    await page.selectOption('#gesture-target',pose);
    const opacity=await page.evaluate(async()=>{
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      const {meshes}=window.__sharedSnapshot();
      const {claspTransitionParts}=await import('/viewer/clasp-to-chin.ts');
      return claspTransitionParts.map(id=>meshes[id].opacity);
    });
    assert.deepEqual(opacity,Array(9).fill(0),`Clasp transition parts remained visible in ${pose}`);
  }
  result.sleevesHiddenInOtherPoses=true;
  await writeFile(out+'/results.json',JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({maxJointError:result.maxError,maxBoneError:result.maxDistanceError,
    maxPalmError:result.maxPalmError,maxMirrorError:result.maxMirrorError,samplesPerSide:result.sides[0].samples.length,
    maxForearmDrift:result.maxForearmDrift,worstForearmDrift:result.worstForearmDrift,armVertices:result.armVertices,
    loads:result.loads,simultaneousSpeech:result.simultaneousSpeech}));
  assert.ok(result.halfWrists.length>0 && result.halfWrists.every(p=>p.drift<2),'The native half-curl separated from the wrist');
  assert.ok(result.maxError<2, 'The drawn shoulder, elbow or wrist drifted along the transition');
  assert.ok(result.maxDistanceError<2, 'The measured bone lengths shifted along the transition');
  assert.ok(result.maxPalmError<1.5,'The primary palm changed length at the handoff');
  assert.ok(result.palmAxes.length>=10 && result.palmAxes.every(p=>Math.abs(p.degrees)<.05 && Math.abs(p.speed)<.5),
    'The two hand drawings tracked different axes or angular speeds during release');
  assert.ok(result.maxMirrorError<1,'The two routes diverged from the mirrored joint path');
  assert.ok(result.armVertices>0&&result.maxForearmDrift<.25,'The forearm drawing stretched relative to its bone');
}finally{await browser.close();}
