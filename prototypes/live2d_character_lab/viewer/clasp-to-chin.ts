import idle from '../design/idle-clasp.json';
import art from '../design/palm-transition.json';
import {bindAnchor,phase} from './palm-transition';
import {sampleArm} from './arm-kinematics.mjs';

type Point = readonly number[];
type Transform = (point: Point) => Point;
type Arm = {shoulder:Point; elbow:Point; wrist:Point};
type Skin = Arm & {handAngle:number};
type CoreDrawables = {
  ids:string[];
  indices:Uint16Array[];
  vertexPositions:Float32Array[];
  opacities:Float32Array;
  dynamicFlags:Uint8Array;
};
type CanvasInfo = {CanvasOriginX:number; CanvasOriginY:number; PixelsPerUnit:number};

const add=(a:Point,b:Point)=>[a[0]+b[0],a[1]+b[1]];
const sub=(a:Point,b:Point)=>[a[0]-b[0],a[1]-b[1]];
const mul=(p:Point,k:number)=>[p[0]*k,p[1]*k];
const dot=(a:Point,b:Point)=>a[0]*b[0]+a[1]*b[1];
const length=(p:Point)=>Math.hypot(...p);
const angle=(p:Point)=>Math.atan2(p[1],p[0]);
const unit=(r:number)=>[Math.cos(r),Math.sin(r)];
const across=(r:number)=>[-Math.sin(r),Math.cos(r)];
const delta=(a:number,b:number)=>Math.atan2(Math.sin(b-a),Math.cos(b-a));
const lerp=(a:number,b:number,t:number)=>a+(b-a)*t;
const mix=(a:Point,b:Point,t:number)=>[lerp(a[0],b[0],t),lerp(a[1],b[1],t)];
const turn=(p:Point,r:number)=>add(mul(unit(r),p[0]),mul(across(r),p[1]));
const axis=(arm:Arm)=>angle(sub(arm.wrist,arm.elbow));
const {chin}=art;

function bindSkin(arm:Arm,palm:Point):Skin {
  return {...arm,handAngle:angle(sub(palm,arm.wrist))};
}
const claspPalm=[1134,1447];
const rightIdle=bindSkin(idle.arms.Right,claspPalm);
// The supporting forearm continues under the other hand after leaving its cuff.
const leftIdle=bindSkin({...idle.arms.Left,wrist:[1147,1459]},[1013,1548]);
const rightChin=bindSkin(chin,chin.palm);
const leftChin=bindSkin({shoulder:chin.supportShoulder,elbow:chin.supportElbow,wrist:chin.supportWrist},chin.supportGrip);

function pose(from:Skin,to:Skin,upper:number,lower:number,depth:number,hand:number){
  const arm=sampleArm(from,to,art,upper,lower,depth);
  return {...arm,handAngle:arm.lowerAngle+lerp(delta(axis(from),from.handAngle),delta(axis(to),to.handAngle),hand)};
}

export const claspToChinSeconds=1.24;
export function claspToChinPose(t:number){
  // Each forearm sweeps and changes depth on the same motion clock.
  const lift=phase(.055,.86,t), support=phase(.20,.835,t);
  return [
    pose(rightIdle,rightChin,phase(.07,.78,t),lift,lift,lift),
    pose(leftIdle,leftChin,phase(.21,.83,t),support,support,support),
  ];
}

function alongBone(point:Point,from:Point,fromAngle:number,to:Point,toAngle:number,ratio:number){
  const local=sub(point,from);
  return add(to,add(mul(unit(toAngle),dot(local,unit(fromAngle))*ratio),
    mul(across(toAngle),dot(local,across(fromAngle)))));
}

function upperMap(p:Point,from:Arm,to:Arm){
  const a=sub(from.elbow,from.shoulder), b=sub(to.elbow,to.shoulder);
  return alongBone(p,from.shoulder,angle(a),to.shoulder,angle(b),length(b)/length(a));
}

function cuffMap(p:Point,from:Skin,to:Skin){
  return add(to.elbow,turn(sub(p,from.elbow),delta(axis(from),axis(to))));
}

function elbowCap(p:Point,from:Skin,to:Skin,weight:number){
  const lowerAxis=unit(axis(to)),posed=cuffMap(p,from,to);
  // Ease the cloth behind the elbow into the upper sleeve. All points on
  // the wrist side of the elbow retain the rigid forearm rotation.
  const behind=Math.max(0,-dot(sub(posed,to.elbow),lowerAxis)-21);
  return add(posed,mul(lowerAxis,behind*.66*weight));
}

function exposedForearm(p:Point,from:Skin,to:Skin){
  const fromAxis=axis(from),toAxis=axis(to),local=sub(p,from.wrist);
  const depth=dot(local,unit(fromAxis)),width=dot(local,across(fromAxis));
  // The cuff covers the proximal end of this rigid skin strip. Only the
  // hand side of the wrist blends into the separately articulated palm.
  const handTurn=delta(from.handAngle,to.handAngle)-delta(fromAxis,toAxis);
  const palmDepth=dot(local,unit(from.handAngle));
  const direction=toAxis+handTurn*phase(0,48,palmDepth);
  return add(to.wrist,turn([depth,width],direction));
}

// A pose drawing can show the same knuckle row at a different angle to the
// wrist. Roll the rigid palm first, then rotate the visible digits about it.
type HandMotion={wrist:number;swing:number;flexion:number};
type Drawing='lift-open'|'lift-half'|'lift-closed'|'support-open'|'support-half'|'support-closed';
export function claspHandMotion(drawing:Drawing,t:number):HandMotion {
  const reach=phase(.13,.19,t),first=1-phase(.21,.235,t),last=1-first;
  const settle=1-phase(.255,.34,t);
  const contact=phase(.746,.775,t),release=1-phase(.784,.86,t);
  switch(drawing){
    case 'lift-open':return {wrist:.04*reach,swing:-.10*reach,flexion:.30*reach};
    case 'lift-half':return {wrist:-.085*first+.015*last,swing:-.24*first-.015*last,flexion:.055*first+.55*last};
    case 'lift-closed':return {wrist:-.147*settle,swing:-.17*settle,flexion:.10*settle};
    case 'support-open':return {wrist:0,swing:.36*phase(.62,.716,t),flexion:0};
    case 'support-half':return {wrist:0,swing:-.12*contact,flexion:.86*contact};
    case 'support-closed':return {wrist:.117*release,swing:.11*release,flexion:.15*release};
  }
}
function handDrawing(from:Skin,pose:Skin,motion:HandMotion,support:boolean){
  const to={...pose,handAngle:pose.handAngle+motion.wrist};
  const start=support?143:from===rightChin?194:174;
  const hinge=support?[153,14]:[start+10,-8];
  const pivot=add(to.wrist,turn(hinge,to.handAngle));
  const map=(p:Point)=>{
    const local=turn(sub(p,from.wrist),-from.handAngle);
    const f=(local[0]-start)/(support?41:38);
    if(f<=0 || (!motion.swing&&!motion.flexion))return exposedForearm(p,from,to);
    const x=Math.min(1,f),gain=x*x*(3-2*x);
    // The missing projected component is (u-hinge.x)*sin(flexion*gain).
    const delta=[(local[0]-hinge[0])*Math.cos(motion.flexion*gain),local[1]-hinge[1]];
    return add(pivot,turn(delta,to.handAngle+motion.swing*gain));
  };
  return map;
}

const idleIds={back:'ArtMeshImage_46',front:'ArtMeshImage_47',right:'ArtMeshImage_48',left:'ArtMeshImage_49',
  release:'ArtMeshImage_50'};
const supportIds={sleeve:'ArtMeshImage_51',skin:'ArtMeshImage_52',grip:'ArtMeshImage_53'};
const upperIds={active:'ArtMeshImage_54',support:'ArtMeshImage_55'};
const liftSkin='ArtMeshImage_56';
const liftHalf='ArtMeshImage_57',cupHalf='ArtMeshImage_58';
const wristUnderlapIds=['ArtMeshImage_2','ArtMeshImage_20'];
export const claspTransitionParts=[idleIds.release,...Object.values(supportIds),...Object.values(upperIds),liftSkin,liftHalf,cupHalf];
const chinIds=art.ids;
const legacyUppers=['GestureChestSleeveBridge','GestureActiveYoke','GestureChestBody',
  'GesturePassiveShoulder','GesturePassiveYoke'] as const;

export function bindClaspToChin(drawables:CoreDrawables,canvas:CanvasInfo,getRenderOrders:()=>Int32Array){
  const index=new Map(drawables.ids.map((id,i)=>[String(id),i]));
  const hasHalves=index.has(liftHalf)&&index.has(cupHalf);
  if(index.has(liftHalf)&&!hasHalves)return; // Older experimental atlas used slot 56 for a different hand.
  if([...Object.values(idleIds),...Object.values(supportIds),...Object.values(upperIds),liftSkin,
       ...Object.values(chinIds).flat(),...wristUnderlapIds]
    .some(id=>!index.has(id)))return;
  const xOrigin=art.originX+canvas.CanvasOriginX;
  const mirror=(x:number,side:number)=>side?2*art.mirrorAxis-x:x;
  const toModel=([x,y]:Point,side:number)=>[(mirror(x,side)-xOrigin)/canvas.PixelsPerUnit,
    (canvas.CanvasOriginY-y)/canvas.PixelsPerUnit];
  const pins=new Map<string,ReturnType<typeof bindAnchor>>();

  return (t:number,side:number)=>{
    const restore:(()=>void)[]=[];
    const [right,left]=claspToChinPose(t);
    // Keep both source meshes available for the complete-pose blend and for inspection.
    const liftChanging=hasHalves?t>.19 && t<.255:t>.211 && t<.237;
    const gripChanging=hasHalves?t>.707 && t<.784:t>.743 && t<.771;
    const claspPalmOpacity=1-phase(.225,.237,t);
    const chinPalmOpacity=phase(.211,.225,t);
    const openPalmOpacity=1-phase(.757,.771,t);
    const gripOpacity=phase(.743,.757,t);
    type Lock={rest:Point;target:Point;elbowAxis?:Point;palmAxis?:Point};
    function edit(id:string,opacity:number,map?:Transform,sourceSide=side,locks:Lock[]=[]){
      const i=index.get(id)!;
      const previous=drawables.opacities[i], flags=drawables.dynamicFlags[i];
      drawables.opacities[i]=opacity;
      drawables.dynamicFlags[i]=opacity>0?flags|1:flags&~1;
      restore.push(()=>{
        drawables.opacities[i]=previous;
        drawables.dynamicFlags[i]=flags;
      });
      if (!opacity || !map)return;
      const vertices=drawables.vertexPositions[i], saved=vertices.slice();
      for(let j=0;j<vertices.length;j+=2){
        const x=mirror(xOrigin+vertices[j]*canvas.PixelsPerUnit,sourceSide);
        const y=canvas.CanvasOriginY-vertices[j+1]*canvas.PixelsPerUnit;
        const [px,py]=map([x,y]);
        vertices[j]=(mirror(px,side)-xOrigin)/canvas.PixelsPerUnit;
        vertices[j+1]=(canvas.CanvasOriginY-py)/canvas.PixelsPerUnit;
      }
      restore.push(()=>vertices.set(saved));
      for(const lock of locks){
        const key=i+':'+lock.rest.join(',');
        let pin=pins.get(key);
        if(!pin){
          const restrictedAxis=lock.elbowAxis??lock.palmAxis;
          const influence=restrictedAxis?(x:number,y:number)=>{
            const source=[mirror(xOrigin+x*canvas.PixelsPerUnit,sourceSide),
              canvas.CanvasOriginY-y*canvas.PixelsPerUnit];
            const distance=dot(sub(source,lock.rest),restrictedAxis);
            return lock.elbowAxis?1-phase(-8,18,distance):phase(0,8,distance)*(1-phase(38,48,distance));
          }:undefined;
          pin=bindAnchor(saved,drawables.indices[i],toModel(lock.rest,sourceSide),canvas.PixelsPerUnit,influence);
          pins.set(key,pin);
        }
        pin(vertices,toModel(lock.target,side));
      }
      if(sourceSide!==side){
        const triangles=drawables.indices[i];
        const flip=()=>{
          for(let k=0;k<triangles.length;k+=3){
            const a=triangles[k];triangles[k]=triangles[k+1];triangles[k+1]=a;
          }
        };
        flip();
        restore.push(flip);
      }
    }
    function coverWith(backId:string,frontId:string){
      const orders=getRenderOrders(),saved=orders.slice();
      const back=index.get(backId)!,front=index.get(frontId)!;
      if(saved[back]<=saved[front])return;
      for(let i=0;i<orders.length;i++){
        if(saved[i]>=saved[front]&&saved[i]<saved[back])orders[i]++;
      }
      orders[back]=saved[front];
      restore.push(()=>orders.set(saved));
    }
    const chinPart=(part:keyof typeof chinIds,opacity:number,map:Transform,locks?:Lock[])=>
      edit(chinIds[part][side],opacity,map,side,locks);
    edit(idleIds.right,0);
    edit(idleIds.left,0);
    edit(idleIds.back,0);
    edit(idleIds.front,0);
    const motion=(drawing:Drawing)=>hasHalves?claspHandMotion(drawing,t):{wrist:0,swing:0,flexion:0};
    const lifting=handDrawing(rightIdle,right,motion('lift-open'),false);
    const chinHand=handDrawing(rightChin,right,motion('lift-closed'),false);
    const receiving=handDrawing(leftChin,left,motion('support-closed'),true);
    edit(liftSkin,claspPalmOpacity,lifting,0,
      [{rest:rightIdle.wrist,target:right.wrist,palmAxis:unit(rightIdle.handAngle)}]);
    edit(idleIds.release,openPalmOpacity,handDrawing(leftIdle,left,motion('support-open'),true),0);
    if(hasHalves){
      edit(liftHalf,Number(liftChanging),handDrawing(rightIdle,right,motion('lift-half'),false),0);
      edit(cupHalf,Number(gripChanging),handDrawing(leftIdle,left,motion('support-half'),true),0);
    }
    const activeUpper:Transform=p=>upperMap(p,rightChin,right);
    const passiveUpper:Transform=p=>upperMap(p,leftChin,left);
    const activeCuff:Transform=p=>elbowCap(p,rightChin,right,1-phase(.14,.54,t));
    const passiveCuff:Transform=p=>elbowCap(p,leftChin,left,1-phase(.2,.7,t));
    const activeUpperWithCollar:Transform=p=>mix(p,activeUpper(p),
      (1-phase(28,122,p[0]-rightChin.shoulder[0]))*phase(728,806,p[1]));
    const supportUpper:Transform=p=>{
      const [x,y]=p;
      const mapped=mix(p,passiveUpper(p),phase(1318,leftChin.shoulder[0],x)*phase(728,806,y));
      // Meet the forearm's outside tangent while retaining a fabric overlap
      // against the torso on the inner edge. The two joints stay anchored.
      const bend=11*phase(.23,.45,t)*(1-phase(.5,.72,t));
      const rim=(31+bend)*phase(1368,1460,x)*phase(1042,1185,y);
      const underarm=33*phase(1260,1323,x)*(1-phase(1342,1405,x))*
        phase(995,1075,y)*(1-phase(1185,1280,y));
      const outerContact=16*phase(.50,.64,t)*(1-phase(.73,.85,t))*
        phase(1390,1470,x)*phase(1085,1185,y);
      return [mapped[0]-(rim+underarm)*(1-phase(.53,.93,t))+outerContact,mapped[1]];
    };
    for(const part of legacyUppers)edit(chinIds[part][side],0);
    edit(chinIds.GestureChestBacking[side],phase(.64,.92,t));
    chinPart('GestureCuff',1,activeCuff,
      [{rest:rightChin.elbow,target:right.elbow,elbowAxis:unit(axis(rightChin))}]);
    edit(upperIds.active,1,activeUpperWithCollar,0,[{rest:rightChin.shoulder,target:right.shoulder}]);
    edit(upperIds.support,1,supportUpper,0,[{rest:leftChin.shoulder,target:left.shoulder}]);
    edit(wristUnderlapIds[side],0);
    chinPart('GestureChestClosed',chinPalmOpacity,chinHand,
      [{rest:rightChin.wrist,target:right.wrist,palmAxis:unit(rightChin.handAngle)}]);
    edit(chinIds.GestureSupportBack[side],0);
    edit(supportIds.sleeve,1,passiveCuff,0);
    edit(supportIds.skin,gripOpacity,receiving,0);
    const gripMap=receiving;
    edit(supportIds.grip,gripOpacity,gripMap,0);
    chinPart('GestureSupportFingers',phase(.784,.835,t),gripMap);
    coverWith(liftSkin,chinIds.GestureChestClosed[side]);
    coverWith(liftSkin,chinIds.GestureCuff[side]);
    coverWith(idleIds.release,supportIds.sleeve);
    coverWith(supportIds.skin,supportIds.sleeve);
    coverWith(idleIds.release,supportIds.grip);
    coverWith(idleIds.release,chinIds.GestureCuff[side]);
    coverWith(supportIds.grip,chinIds.GestureCuff[side]);
    coverWith(upperIds.support,'ArtMeshImage_45');
    if(hasHalves){
      coverWith(liftHalf,chinIds.GestureCuff[side]);
      coverWith(cupHalf,chinIds.GestureCuff[side]);
      coverWith(cupHalf,supportIds.sleeve);
    }
    const undo=()=>restore.reverse().forEach(action=>action());
    if(!liftChanging && !gripChanging)return undo;
    // Each hand releases, holds its illustrated half-curl, then settles.
    // The opposite elbow stays in front of the supporting fingers.
    const half=index.get(liftChanging?liftHalf:cupHalf)!;
    const open=index.get(liftChanging?liftSkin:idleIds.release)!;
    const closed=liftChanging?[index.get(chinIds.GestureChestClosed[side])!]:
      [supportIds.skin,supportIds.grip,chinIds.GestureSupportFingers[side]].map(id=>index.get(id)!);
    const entering=hasHalves && t<(liftChanging ? .223 : .754);
    let interval=liftChanging ? [.215,.229] : [.747,.761];
    if(hasHalves){
      const intoHalf=liftChanging ? [.19,.21] : [.707,.729];
      const outOfHalf=liftChanging ? [.235,.255] : [.764,.784];
      interval=entering ? intoHalf : outOfHalf;
    }
    const weight=phase(interval[0],interval[1],t);
    function drawPose(useIncoming:boolean|null,draw:()=>void){
      const affected=hasHalves?[open,half,...closed]:[open,...closed];
      const saved=affected.map(i=>drawables.opacities[i]);
      try{
        for(const i of affected)drawables.opacities[i]=0;
        if(useIncoming===null){draw();return;}
        if((entering||!hasHalves)&&!useIncoming)drawables.opacities[open]=1;
        else if(entering||!useIncoming)drawables.opacities[half]=1;
        else{
          for(const i of closed)drawables.opacities[i]=1;
          if(gripChanging)drawables.opacities[closed[2]]=saved[saved.length-1];
        }
        draw();
      }finally{
        affected.forEach((i,n)=>{drawables.opacities[i]=saved[n];});
      }
    }
    const hand=liftChanging?right:left;
    const basis=[hand.wrist,add(hand.wrist,unit(hand.handAngle)),add(hand.wrist,across(hand.handAngle))];
    const key=liftChanging?(entering?'release':'chin'):'elbow';
    const registration=hasHalves&&(liftChanging||!entering)?{key,basis:basis.map(p=>toModel(p,side))}:undefined;
    function drawLayer(layer:'under'|'over'|'outgoing'|'incoming',draw:()=>void){
      const orders=getRenderOrders();
      const affected=new Set([open,half,...closed]);
      const slot=orders[half];
      const saved=drawables.opacities.slice();
      try{
        if(layer==='under'||layer==='over'){
          for(let i=0;i<saved.length;i++){
            if(affected.has(i)||(orders[i]<slot)!==(layer==='under'))drawables.opacities[i]=0;
          }
          draw();
        }else{
          drawPose(layer==='incoming',()=>{
            for(let i=0;i<saved.length;i++)if(!affected.has(i))drawables.opacities[i]=0;
            draw();
          });
        }
      }finally{drawables.opacities.set(saved);}
    }
    return Object.assign(undo,{handChange:{weight,drawPose,drawLayer,registration}});
  };
}
