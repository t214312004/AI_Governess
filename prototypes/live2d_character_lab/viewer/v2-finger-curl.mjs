import {ease} from './v2-motion.mjs';

// Wrist-local coordinates, positive y down in the source art. The four
// fingers share two phalangeal segments and close in ulnar-to-radial order.
function palm(x,y,t) {
  const across = .951*(x-54) - .309*(y-143);
  const along = .309*(x-54) + .951*(y-143);
  const lead=ease(across,-43,54);
  const weight=ease(across,-67,-43);
  const u=t/.5625;
  const prox=Math.max(0,Math.min(61,along)),dist=Math.max(0,along-61);
  const a=ease(u,.20-.20*lead,.97-.20*lead);
  const b=ease(u,.36-.18*lead,1-.12*lead);
  const turn=ease(u,.42,1.04);
  const thumb=(1-ease(x,-2,39))*ease(y,126,209);
  const opposition=ease(u,.23,.84);
  const bearing=ease(y,75,242)*turn;
  // The radial fingertip rolls down onto the thumb pad. Only the two
  // free edges meet. Keep the web and the proximal phalanx separate.
  const touch=(1-ease(x,63,113))*ease(y,181,271)*ease(u,.49,.84);
  const pad=thumb*ease(u,.42,.83);
  const wrap=ease(u,.70,1);
  const tuck=(1-ease(x,7,29))*ease(y,140,204)*wrap;
  return [
    -weight*(.145*prox*a+.235*dist*b+turn*(.17*prox+.12*dist))-thumb*7*opposition-7*bearing-6*touch+3*pad+3*tuck,
    -weight*(.28*prox*a+.27*dist*b)+thumb*(5*opposition-8*turn)+bearing*(x-78)*.13-8*touch+3*pad+2*tuck,
  ];
}

// Start with a side view of the folded fingers. Let the little finger hook
// in first, then roll the larger knuckles onto the unmodified chin pose.
function fist(x,y,t) {
  const k=(t-.5625)/.4375;
  const pad=ease(y,35,156);
  const tip=ease(y,120,240);
  const open=1-ease(k,0,.93);
  const hook=1-ease(k,.12,1);
  const pinky=1-ease(x,-48,35);
  const index=ease(y,191,241)*ease(x,-28,44);
  const little=(1-ease(x,-42,15))*ease(y,38,97)*(1-ease(y,90,205));
  const release=1-ease(k,.06,.78);
  const roll=ease(y,62,133)*(1-ease(y,147,207))*ease(x,-48,37)*(1-ease(x,55,98));
  return [
    pad*open*(-.12*x+.09*(y-155)+4)-tip*11*open-5*index*hook-4*little*release-18*roll*release,
    pad*open*(-.10*x)+tip*(-11*open)+pinky*ease(y,50,140)*19*hook
      -ease(x,-15,60)*tip*7*open+ease(x,5,92)*pad*12*hook+27*little*release,
  ];
}

// Pre-bind displacements on the r25 neutral mesh once. Per draw only the
// visible hand and its contact shadow are sampled. No extra draw or texture.
export function bindCurl(model) {
  const {drawables,canvasinfo:info}=model.getModel();
  const ppu=info.PixelsPerUnit;
  model.update();
  const bound={6:[],2:[]}, steps=64;
  for(const [shape,id,ox,oy] of [[6,27,0,0],[6,42,-15,-15],[2,17,0,0],[2,35,-20,-14]]){
    const index=drawables.ids.indexOf('ArtMeshImage_'+id);
    if(index<0) continue;
    const v=model.getDrawableVertices(index);
    const keys=Array.from({length:steps+1},()=>new Float32Array(v.length));
    const joints=[];
    for(let i=0;i<v.length;i+=2){
      const x=info.CanvasOriginX+v[i]*ppu-256-ox;
      const y=info.CanvasOriginY-v[i+1]*ppu-1616-oy;
      if(y<=35)continue;
      joints.push(i);
      for(let j=0;j<=steps;j++){
        const [dx,dy]=(shape===6?palm:fist)(x,y,j/steps);
        keys[j][i]=dx;keys[j][i+1]=dy;
      }
    }
    bound[shape].push({index,keys,joints,backup:v.slice()});
  }
  return (pose,progress)=>{
    const meshes=bound[pose.ParamArmRightHandShape];
    if(!progress||!meshes)return;
    const f=Math.min(steps,progress*steps),k=Math.min(steps-1,Math.floor(f)),w=f-k;
    const angle=(pose.ParamArmRightUpperAngle+pose.ParamArmRightElbowAngle+
      pose.ParamArmRightWristAngle)*Math.PI/180;
    const c=Math.cos(angle)/ppu,s=Math.sin(angle)/ppu;
    for(const {index,keys,joints,backup} of meshes){
      const v=model.getDrawableVertices(index),a=keys[k],b=keys[k+1];
      backup.set(v);
      for(const i of joints){
        const x=a[i]+(b[i]-a[i])*w, y=a[i+1]+(b[i+1]-a[i+1])*w;
        v[i]+=c*x-s*y;
        v[i+1]-=s*x+c*y;
      }
    }
    return ()=>{for(const {index,backup} of meshes)model.getDrawableVertices(index).set(backup)};
  };
}
