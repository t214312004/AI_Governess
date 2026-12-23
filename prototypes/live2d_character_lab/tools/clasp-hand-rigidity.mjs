import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';

const root=process.env.LAB_URL??'http://127.0.0.1:5187';
const directory=process.argv[2]??'reports/g2/g2e';
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  await page.route(root+'/clasp-rigidity',route=>route.fulfill({contentType:'text/html',
    body:'<!doctype html><script src="/generated/live2dcubismcore.min.js"></script>'}));
  await page.goto(root+'/clasp-rigidity');
  const result=await page.evaluate(async()=>{
    const {Avatar}=await import('/viewer/avatar.ts');
    const {gestureG2a}=await import('/viewer/gesture-g2a.ts');
    const {bindClaspToChin,claspToChinPose,claspHandMotion}=await import('/viewer/clasp-to-chin.ts');
    const {idleClaspMotion}=await import('/viewer/idle-clasp.ts');
    const {default:art}=await import('/design/palm-transition.json');
    const {default:idle}=await import('/design/idle-clasp.json');
    const handBasis=(elbow,wrist,palm)=>({elbow,wrist,handAngle:Math.atan2(palm[1]-wrist[1],palm[0]-wrist[0])});
    const {chin}=art;
    const restHands=[
      [handBasis(idle.arms.Right.elbow,idle.arms.Right.wrist,[1134,1447]),handBasis(idle.arms.Left.elbow,[1147,1459],[1013,1548])],
      [handBasis(chin.elbow,chin.wrist,chin.palm),handBasis(chin.supportElbow,chin.supportWrist,chin.supportGrip)]
    ];
    const canvas=document.createElement('canvas');
    const gl=canvas.getContext('webgl');
    const avatar=await Avatar.open('/generated/models/gesture-face/original.model3.json',gl,canvas);
    const model=avatar.getModel(),{drawables,canvasinfo}=model.getModel();
    const apply=bindClaspToChin(drawables,canvasinfo,()=>model.getRenderOrders());
    const scale=canvasinfo.PixelsPerUnit;
    const frame=(t,side)=>{
      const parameters={...gestureG2a(t,0,side,'clasp-to-chin'),...idleClaspMotion(true,0),ParamGestureClaspTransition:1};
      for(const [key,value] of Object.entries(parameters))avatar.set(key,value);
      model.update();
    };
    function point(vertices,index,mirror){
      const x=art.originX+canvasinfo.CanvasOriginX+scale*vertices[2*index];
      return [mirror?2*art.mirrorAxis-x:x,canvasinfo.CanvasOriginY-scale*vertices[2*index+1]];
    }
    const sides=[];
    try {
      for(const side of [0,1]){
        const parts=[
          ['lift-half','ArtMeshImage_57',0,0,false],['support-half','ArtMeshImage_58',1,0,false],
          ['lift-open','ArtMeshImage_56',0,0,false],
          ['lift-closed',art.ids.GestureChestClosed[side],0,1,side],
          ['support-open','ArtMeshImage_50',1,0,false],
          ['support-forearm','ArtMeshImage_52',1,1,false],
          ['support-grip','ArtMeshImage_53',1,1,false],
          ['support-fingertips',art.ids.GestureSupportFingers[side],1,1,side]
        ].map(([name,id,arm,t,mirroredSource])=>{
          frame(t,side);
          const i=drawables.ids.indexOf(id);
          if(i<0)throw Error('Missing '+id);
          const vertices=drawables.vertexPositions[i],rest=restHands[t][arm];
          const samples=[];
          for(let k=0;k<vertices.length/2;k++){
            const [x,y]=point(vertices,k,mirroredSource);
            const dx=x-rest.wrist[0],dy=y-rest.wrist[1];
            const depth=dx*Math.cos(rest.handAngle)+dy*Math.sin(rest.handAngle);
            // Measure from the native endpoint drawing, independent of every intermediate frame.
            if(depth>0 && depth<48)continue;
            const lo=arm?143:name==='lift-closed'?194:174,hi=lo+(arm?41:38);
            const section=depth<=0?'forearm':depth<=lo?'palm':depth<hi?'knuckles':'digits';
            const baseAngle=section==='forearm'?Math.atan2(rest.wrist[1]-rest.elbow[1],rest.wrist[0]-rest.elbow[0]):rest.handAngle;
            samples.push({k,section,along:dx*Math.cos(baseAngle)+dy*Math.sin(baseAngle),
              across:dy*Math.cos(baseAngle)-dx*Math.sin(baseAngle)});
          }
          return {name,i,arm,samples};
        });
        const stats={};
        for(let n=0;n<=500;n++){
          const t=n/500;
          frame(t,side);
          const arms=claspToChinPose(t),undo=apply(t,side);
          for(const {name,i,arm,samples} of parts){
            if(drawables.opacities[i]<=0)continue;
            const pose=arms[arm];
            const shaft=Math.atan2(pose.wrist[1]-pose.elbow[1],pose.wrist[0]-pose.elbow[0]);
            const calibrated=['support-grip','support-forearm','support-fingertips'].includes(name)?'support-closed':name;
            const motion=claspHandMotion(calibrated,t);
            const start=arm?143:name==='lift-closed'?194:174;
            const [hu,hv]=arm?[153,14]:[start+10,-8];
            for(const {k,section,along,across} of samples){
              const angle=section==='forearm'?shaft:pose.handAngle+motion.wrist;
              let u=along,v=across,depthZ=0;
              const articulated=section==='digits'||section==='knuckles';
              if(articulated){
                const f=Math.max(0,Math.min(1,(along-start)/(arm?41:38)));
                const gain=f*f*(3-2*f),theta=motion.swing*gain,flexion=motion.flexion*gain;
                depthZ=(along-hu)*Math.sin(flexion);
                const forward=(along-hu)*Math.cos(flexion);
                u=hu+Math.cos(theta)*forward-Math.sin(theta)*(across-hv);
                v=hv+Math.sin(theta)*forward+Math.cos(theta)*(across-hv);
              }
              const targetX=pose.wrist[0]+Math.cos(angle)*u-Math.sin(angle)*v;
              const targetY=pose.wrist[1]+Math.sin(angle)*u+Math.cos(angle)*v;
              const [x,y]=point(drawables.vertexPositions[i],k,side);
              const error=Math.hypot(targetX-x,targetY-y);
              const entry=(stats[name]??={})[section]??={samples:0,maxErrorPx:0};
              entry.samples++;
              if(articulated){
                const px=pose.wrist[0]+hu*Math.cos(angle)-hv*Math.sin(angle);
                const py=pose.wrist[1]+hu*Math.sin(angle)+hv*Math.cos(angle);
                const radiusError=Math.abs(Math.hypot(x-px,y-py,depthZ)-Math.hypot(along-hu,across-hv));
                entry.maxRadiusError3DPx=Math.max(entry.maxRadiusError3DPx??0,radiusError);
              }
              if(error>entry.maxErrorPx)Object.assign(entry,{maxErrorPx:error,vertex:k,progress:t});
            }
          }
          undo();
        }
        sides.push(stats);
      }
      return {framesPerSide:501,units:'original drawing pixels',wristBandPx:[0,48],liftOpenKnuckleBandPx:[174,212],liftClosedKnuckleBandPx:[194,232],supportKnuckleBandPx:[143,184],sides};
    }finally{avatar.dispose(gl);}
  });
  await mkdir(directory,{recursive:true});
  await writeFile(directory+'/hand-rigidity.json',JSON.stringify(result,null,2)+'\n');
  for(const [side,parts] of result.sides.entries()){
    const regions=Object.values(parts).flatMap(Object.values);
    console.log(JSON.stringify({side,maxErrorPx:Math.max(...regions.map(p=>p.maxErrorPx)),regions:regions.length}));
    for(const part of ['lift-open','lift-closed','support-open','support-grip','support-fingertips','lift-half','support-half']){
      assert.ok(parts[part]?.digits?.samples>0,'Missing distal measurement on '+part);
    }
    assert.ok(regions.every(p=>p.maxErrorPx<.25&&(p.maxRadiusError3DPx??0)<.25),'Rigid skin moved relative to its original drawing');
  }
}finally{await browser.close();}
