import art from '../design/palm-transition.json';
import handoffs from '../design/palm-handoffs.json';
import gesture from '../design/gesture-g2a.json';
import {fitOutline} from './outline-fit';

type Point = readonly number[];
type Transform = (point: Point) => Point;
type Drawables = {
  ids: string[];
  dynamicFlags: Uint8Array;
  opacities: Float32Array;
  vertexPositions: Float32Array[];
  indices: Uint16Array[];
};
type CanvasInfo = {CanvasOriginX:number; CanvasOriginY:number; PixelsPerUnit:number};
type Part = keyof typeof art.ids;

const add = (a: Point, b: Point) => [a[0] + b[0], a[1] + b[1]];
const sub = (a: Point, b: Point) => [a[0] - b[0], a[1] - b[1]];
const multiply = (p: Point, value: number) => [p[0] * value, p[1] * value];
const along = (a: Point, b: Point) => a[0] * b[0] + a[1] * b[1];
const magnitude = (a: Point) => Math.hypot(a[0], a[1]);
const angle = (a: Point) => Math.atan2(a[1], a[0]);
const direction = (a: number) => [Math.cos(a), Math.sin(a)];
const rotate = ([x, y]: Point, a: number) => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
const blend = (a: number, b: number, t: number) => a + (b - a) * t;
const mix = (a: Point, b: Point, t: number) => [blend(a[0], b[0], t), blend(a[1], b[1], t)];
const move = (from: Point, to: Point, radians: number): Transform => p => add(to,rotate(sub(p,from),radians));
const turn = (from: number,to: number) => Math.atan2(Math.sin(to-from),Math.cos(to-from));

export function phase(start:number,end:number,progress:number) {
  const t = Math.min(1,Math.max(0,(progress-start)/(end-start)));
  return t ** 3 * (10 + t * (-15 + 6 * t));
}

const {chin, open} = art;
const initialUpper = sub(chin.elbow,chin.shoulder), finalUpper = sub(open.elbow,chin.shoulder);
const initialDepth = Math.acos(magnitude(initialUpper) / art.upperLength);
const finalDepth = Math.acos(magnitude(finalUpper) / art.upperLength);
const initialForearmAngle = angle(sub(chin.wrist,chin.elbow));
const endForearmAngle = angle(sub(open.wrist,open.elbow));
const palmAxis = angle(sub(chin.palm,chin.wrist));
const openPalmAxis = angle(sub(open.palm,open.wrist));
const supportUpperLength = magnitude(sub(chin.supportElbow,chin.supportShoulder));
const supportGripLength = magnitude(sub(chin.supportGrip,chin.supportElbow));

export function palmJoints(progress:number) {
  const reach = phase(.03,.9,progress);
  const depth = blend(initialDepth,finalDepth,reach);
  const upperAngle = angle(initialUpper) + turn(angle(initialUpper),angle(finalUpper)) * reach;
  const projectedUpper = art.upperLength * Math.cos(depth);
  const elbow = add(chin.shoulder,multiply(direction(upperAngle),projectedUpper));
  const forearmAngle = initialForearmAngle + turn(initialForearmAngle,endForearmAngle) * reach;
  const wrist = add(elbow,multiply(direction(forearmAngle),art.forearmLength));
  const handAngle = palmAxis + turn(palmAxis,openPalmAxis) * phase(.19,.89,progress);

  // The opposite fingers follow the elbow. Solve the two fixed-radius arm
  // segments from that contact instead of translating or stretching the support arm.
  const gripOffset = mix(sub(chin.supportGrip,chin.elbow),[-31,57],reach);
  const grip = add(elbow,gripOffset);
  const aim = sub(grip,chin.supportShoulder), span = magnitude(aim);
  const unit = multiply(aim,1/span);
  const axial = (supportUpperLength**2 - supportGripLength**2 + span**2)/(2*span);
  const cross = Math.sqrt(Math.max(0,supportUpperLength**2-axial**2));
  const supportElbow = add(chin.supportShoulder,add(multiply(unit,axial),multiply([-unit[1],unit[0]],-cross)));
  const supportAngle = turn(angle(sub(chin.supportGrip,chin.supportElbow)),angle(sub(grip,supportElbow)));
  const supportWrist = move(chin.supportElbow,supportElbow,supportAngle)(chin.supportWrist);
  return {elbow,wrist,upperAngle,depth,forearmAngle,handAngle,supportElbow,supportWrist,supportAngle,grip};
}

const chestDrawings = ['GestureChestClosed','GestureChestRelease','GestureChestUnfold','GestureChestHand'] as const;
// Distal extents measured along each drawing's neutral palm axis, in source px.
const tipReach = {
  GestureChestClosed:238, GestureChestRelease:253.6, GestureChestUnfold:242, GesturePalmUp:310,
};

const {left,top,size,pixels}=gesture.pointSleeveFit.viewport;
const scale=pixels/size;
const toSheet=([x,y]:Point)=>[(x-art.originX-left)*scale,(y-top)*scale];
const sheetDelta=(p:Point)=>multiply(p,1/scale);
const hands=['GestureChestClosed','GestureChestRelease','GestureChestUnfold','GesturePalmUp'] as const;
type Hand=typeof hands[number];

function fitPair(pairs:number[][], anchors:Point[], radius:number, individual?:number[][][]) {
  return [0,1].map(side=>{
    const matched=pairs.map(([x,y,u,v])=>[side===0?[x,y]:[u,v],[(x+u)/2,(y+v)/2]]);
    const local=(individual?.[side]??[]).map(([x,y,u,v])=>[[x,y],[u,v]]);
    const controls=[...matched,...local,...anchors.map(p=>[p,p])];
    return fitOutline(controls.map(([p])=>p),controls.map(([p,target])=>sub(target,p)),radius);
  });
}

const registeredHandoffs=handoffs.map((data,index)=>{
  const joints=palmJoints(data.at);
  const palm=add(joints.wrist,multiply(direction(joints.handAngle),magnitude(sub(chin.palm,chin.wrist))));
  return {
    ...data,
    joints,
    drawings:[hands[index],hands[index+1]],
    fingers:fitPair(data.hand,[toSheet(joints.wrist),toSheet(palm)],data.handRadius,data.thumb),
    cuff:data.sleeve&&data.sleeveRadius
      ? fitPair(data.sleeve,[toSheet(joints.elbow),toSheet(joints.wrist)],data.sleeveRadius) : null,
  };
});

function outlinePatch(progress:number, drawing:Hand, current:ReturnType<typeof palmJoints>, sleeve=false):Transform {
  const handoff=registeredHandoffs.find(item=>Math.abs(progress-item.at)<item.span);
  if(!handoff) return p=>p;
  const index=handoff.drawings.indexOf(drawing);
  const layers=sleeve?handoff.cuff:handoff.fingers;
  if(!layers||index<0) return p=>p;
  const reference=handoff.joints, field=layers[index];
  const pivot=sleeve?current.elbow:current.wrist;
  const referencePivot=sleeve?reference.elbow:reference.wrist;
  const angle=sleeve?current.forearmAngle-reference.forearmAngle:current.handAngle-reference.handAngle;
  const anchor=move(pivot,referencePivot,-angle);
  const distance=Math.abs(progress-handoff.at);
  const weight=1-phase(0,handoff.span,distance);
  return p=>add(p,multiply(rotate(sheetDelta(field(toSheet(anchor(p)))),angle),weight));
}

export function bindAnchor(vertices:Float32Array,indices:Uint16Array,[x,y]:Point,pixelsPerUnit:number,
  weightAt?:(x:number,y:number)=>number) {
  const weights=new Float32Array(vertices.length/2);
  for(let i=0;i<vertices.length;i+=2) {
    const distance=Math.hypot(x-vertices[i],y-vertices[i+1])*pixelsPerUnit;
    weights[i/2]=(1-phase(20,82,distance))*(weightAt?.(vertices[i],vertices[i+1])??1);
  }
  for(let i=0;i<indices.length;i+=3) {
    const [a,b,c]=indices.slice(i,i+3).map(value=>2*value);
    const dx=vertices[b]-vertices[a], dy=vertices[b+1]-vertices[a+1];
    const ex=vertices[c]-vertices[a], ey=vertices[c+1]-vertices[a+1];
    const determinant=dx*ey-dy*ex;
    if(Math.abs(determinant)<1e-10) continue;
    const u=((x-vertices[a])*ey-(y-vertices[a+1])*ex)/determinant;
    const v=(dx*(y-vertices[a+1])-dy*(x-vertices[a]))/determinant;
    if(Math.min(u,v,1-u-v)<-.001) continue;
    const w=1-u-v;
    const influence=w*weights[a/2]+u*weights[b/2]+v*weights[c/2];
    if(influence<.01) continue;
    return (posed:Float32Array, target:Point) => {
      const offsetX=(target[0]-w*posed[a]-u*posed[b]-v*posed[c])/influence;
      const offsetY=(target[1]-w*posed[a+1]-u*posed[b+1]-v*posed[c+1])/influence;
      for(let j=0;j<posed.length;j+=2) {
        posed[j]+=weights[j/2]*offsetX;
        posed[j+1]+=weights[j/2]*offsetY;
      }
    };
  }
  throw new Error('The joint anchor is outside its Live2D mesh');
}

export function bindPalmTransition(drawables:Drawables, canvas:CanvasInfo) {
  const locations = new Map(drawables.ids.map((id,index)=>[String(id),index]));
  const indexFor = (part:Part,side:number) => locations.get(art.ids[part][side]);
  if (Object.values(art.ids).flat().some(id=>!locations.has(id))) return;
  const anchors=new Map<string,ReturnType<typeof bindAnchor>>();
  const toFigure = ([x,y]: Point,side:number) => {
    const px = art.originX + canvas.CanvasOriginX + x * canvas.PixelsPerUnit;
    return [side ? 2 * art.mirrorAxis - px : px, canvas.CanvasOriginY - y * canvas.PixelsPerUnit];
  };
  const toModel = ([x,y]: Point, side:number) => [
    ((side ? 2 * art.mirrorAxis - x : x) - art.originX - canvas.CanvasOriginX) / canvas.PixelsPerUnit,
    (canvas.CanvasOriginY - y) / canvas.PixelsPerUnit,
  ];

  // Inspection freezes either drawing at the same joint pose for an overlay.
  return function edit(progress:number,side:number,inspection?:{drawing:Hand;fit:boolean}) {
    const restore: (()=>void)[] = [];
    function opacity(part:Part,orientation:number,value:number) {
      const index = indexFor(part,orientation)!;
      const original = drawables.opacities[index];
      if (value === original) return;
      const flags = drawables.dynamicFlags[index];
      drawables.opacities[index] = value;
      // Core derives visibility before the host applies the continuous blend.
      drawables.dynamicFlags[index] = value > 0 ? flags | 1 : flags & ~1;
      restore.push(()=>{
        drawables.opacities[index]=original;
        drawables.dynamicFlags[index]=flags;
      });
    }
    function deform(part:Part,transform:Transform,locks:{from:Point;to:Point}[] = []) {
      const index = indexFor(part,side)!;
      if (!drawables.opacities[index]) return;
      const vertices = drawables.vertexPositions[index];
      const saved = vertices.slice();
      for(let i=0;i<vertices.length;i+=2) {
        const p=toFigure([vertices[i],vertices[i+1]],side);
        const [x,y]=toModel(transform(p),side);
        vertices[i]=x;vertices[i+1]=y;
      }
      for (const lock of locks) {
        // Preserve the sampled pivot as the ink and fabric move around it.
        const key=`${index}:${lock.from.join(',')}`;
        let attach=anchors.get(key);
        if(!attach){
          attach=bindAnchor(saved,drawables.indices[index],toModel(lock.from,side),canvas.PixelsPerUnit);
          anchors.set(key,attach);
        }
        attach(vertices,toModel(lock.to,side));
      }
      restore.push(()=>vertices.set(saved));
    }
    if (progress === 0) return ()=>{};

    const joints = palmJoints(progress);
    const startToArm = move(chin.elbow,joints.elbow,joints.forearmAngle-initialForearmAngle);
    const openToArm = move(open.elbow,joints.elbow,joints.forearmAngle-endForearmAngle);
    const support = move(chin.supportElbow,joints.supportElbow,joints.supportAngle);
    const upperTurn = joints.upperAngle - angle(initialUpper);
    const upperRatio = art.upperLength * Math.cos(joints.depth) / magnitude(initialUpper);
    const upperAxis = direction(angle(initialUpper));
    const upper:Transform = p => {
      const local=sub(p,chin.shoulder);
      const projected=add(local,multiply(upperAxis,along(local,upperAxis)*(upperRatio-1)));
      return add(chin.shoulder,rotate(projected,upperTurn));
    };
    const supportUpper = move(chin.supportShoulder,chin.supportShoulder,
      turn(angle(sub(chin.supportElbow,chin.supportShoulder)),angle(sub(joints.supportElbow,chin.supportShoulder))));

    function hand(fromWrist:Point, fromAxis:number, forearmAngle:number, toArm:Transform,
                  drawing:keyof typeof tipReach):Transform {
      const palm = move(fromWrist,joints.wrist,turn(fromAxis,joints.handAngle));
      const localAxis = direction(forearmAngle);
      const axis=direction(fromAxis), perpendicular=[-axis[1],axis[0]];
      const reach=238+4*phase(.23,.44,progress)+68*phase(.76,.96,progress);
      const edgeOn=phase(.59,.76,progress)*(1-phase(.76,.94,progress));
      return p => {
        const local=sub(p,fromWrist), depth=along(local,axis);
        const distal=phase(153,tipReach[drawing],depth)*(reach-tipReach[drawing]);
        const lateral=-.56*edgeOn*phase(38,110,depth)*along(local,perpendicular);
        const projected=add(p,add(multiply(axis,distal),multiply(perpendicular,lateral)));
        return mix(toArm(p),palm(projected),phase(-19,60,along(local,localAxis)));
      };
    }

    const drawing = inspection?.drawing ?? hands[handoffs.filter(handoff=>progress>=handoff.at).length];
    const showPalm = Number(drawing === 'GesturePalmUp');
    for (const part of chestDrawings) opacity(part,side,Number(drawing === part));
    opacity('GesturePalmUp',side,showPalm);
    opacity('GestureCuff',side,1-showPalm);
    const openHand=drawing==='GesturePalmUp';
    const skin=openHand?open:chin;
    const rawHand=openHand?hand(open.wrist,openPalmAxis,endForearmAngle,openToArm,drawing)
      :hand(chin.wrist,palmAxis,initialForearmAngle,startToArm,drawing);
    const fingers=inspection?.fit===false ? (p:Point)=>p : outlinePatch(progress,drawing,joints);
    const cuff=inspection?.fit===false ? (p:Point)=>p : outlinePatch(progress,drawing,joints,true);
    const palm=add(joints.wrist,multiply(direction(joints.handAngle),magnitude(sub(skin.palm,skin.wrist))));
    const handLocks=[{from:skin.wrist,to:joints.wrist},{from:skin.palm,to:palm}];
    if(openHand) handLocks.push({from:open.elbow,to:joints.elbow});
    deform(drawing,p=>cuff(fingers(rawHand(p))),handLocks);
    deform('GestureCuff',p=>cuff(startToArm(p)),[{from:chin.elbow,to:joints.elbow}]);
    deform('GestureChestSleeveBridge',p=>{
      const projected=upper(p);
      const trailing=Math.max(0,along(sub(projected,joints.elbow),direction(joints.upperAngle)));
      return sub(projected,multiply(direction(joints.upperAngle),trailing*.65*phase(.28,.9,progress)));
    });
    deform('GestureChestBacking',p=>mix(p,upper(p),(1-phase(885,970,p[0]))*(1-phase(1300,1450,p[1]))));
    deform('GestureActiveYoke',p=>mix(p,upper(p),(1-phase(930,974,p[0]))*phase(730,767,p[1])));
    const behindShoulder:Transform=p=>mix(p,supportUpper(p),phase(1250,1295,p[0])*phase(730,767,p[1]));
    deform('GesturePassiveYoke',behindShoulder);
    deform('GesturePassiveShoulder',behindShoulder);
    deform('GestureChestBody',p=>mix(
      mix(p,upper(p),(1-phase(885,970,p[0]))*(1-phase(1185,1410,p[1]))),
      mix(supportUpper(p),support(p),phase(1195,1320,p[1])),
      phase(1250,1295,p[0])*(1-phase(1370,1450,p[1])),
    ));
    deform('GestureSupportBack',support);
    deform('GestureSupportFingers',support);
    return ()=>restore.forEach(undo=>undo());
  };
}
