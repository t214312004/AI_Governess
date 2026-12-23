import poses from '../design/transition-endpoints.json';
import lengths from '../design/palm-transition.json';
import frames from '../authoring/standard-hands/frame-hands.json';
import registered from '../authoring/standard-hands/elbow-length/registration.json';
import {ArmTransition} from './arm-transition.mjs';
import fistUrl from '../authoring/standard-hands/elbow-length/registered/10-waist-loose-fist-left.png?url';
import cuffUrl from '../authoring/gesture-g2a/GestureCuff.png?url';
import parts from '../authoring/gesture-g2a/parts.json';
import {fitSharedFist} from './shared-fist-fit.mjs';
import {makeSupportSleeve} from './support-sleeve';
import torsoUrl from '../authoring/gesture-g2d/SharedTorso.png?url';
import bodyParts from '../authoring/gesture-g2d/parts.json';
import yokeUrl from '../authoring/gesture-g2e/ClaspUpperSupport.png?url';
import upperParts from '../authoring/gesture-g2e/parts.json';

type Key = keyof typeof poses;
type Arm = {shoulder:number[];elbow:number[];wrist:number[]};
const select = (id:string)=>document.getElementById(id) as HTMLSelectElement;
const from=select('from'),to=select('to');
const canvas=document.getElementById('stage') as HTMLCanvasElement;
const ctx=canvas.getContext('2d')!;
const mirror=document.getElementById('mirror') as HTMLInputElement;
const status=document.getElementById('status')!;
const sides=['right','left'] as const;
const images=new Map<Key,HTMLImageElement>();
const fist=new Image();fist.src=fistUrl;
const cuff=new Image();cuff.src=cuffUrl;
const fitted=fitSharedFist(poses,frames,registered);
const fistControl=document.getElementById('fist') as HTMLInputElement;
const bones=document.getElementById('bones') as HTMLInputElement;
const sleeveControl=document.getElementById('sleeve') as HTMLInputElement;
const torso=new Image();torso.src=torsoUrl;
let sleeve:ReturnType<typeof makeSupportSleeve>;
const handFor=(key:Key)=>registered.find(v=>v.id.slice(3)===frames[key].left)!;
const fistMaster=handFor('speaking_3');
const axis=(a:Arm)=>Math.atan2(a.wrist[1]-a.elbow[1],a.wrist[0]-a.elbow[0]);
const restAngle=axis(poses.speaking_3.left);
for(const key of Object.keys(poses) as Key[]){
  for(const field of [from,to]) field.add(new Option(poses[key].label,key));
  const img=new Image();
  img.src=import.meta.env.BASE_URL+'generated/references/'+key+'.png';
  images.set(key,img);
}
from.value='sending_1';to.value='speaking_3';
const yoke=new Image();yoke.src=yokeUrl;
const sleeveSource=images.get('speaking_3')!;
Promise.all([yoke.decode(),sleeveSource.decode()]).then(()=>{
  const cap=upperParts.ClaspUpperSupport;
  sleeve=makeSupportSleeve(sleeveSource,yoke,[cap.left+lengths.originX,cap.top],poses.speaking_3.left);
  if(!sleeve){sleeveControl.checked=false;sleeveControl.disabled=true;sleeveControl.parentElement!.append('（需要 WebGL）');}
}).catch(()=>{sleeveControl.checked=false;sleeveControl.disabled=true;sleeveControl.parentElement!.append('（素材載入失敗）');});
let currentKey=from.value as Key;
let showFist=handFor(currentKey).texture===fistMaster.texture;
let controller=new ArmTransition(fitted[currentKey],lengths);
document.getElementById('reset')!.onclick=()=>{
  currentKey=from.value as Key;
  showFist=handFor(currentKey).texture===fistMaster.texture;
  controller=new ArmTransition(fitted[currentKey],lengths);
};
document.getElementById('play')!.onclick=()=>{
  const next=to.value as Key;
  showFist=showFist&&handFor(next).texture===fistMaster.texture;
  currentKey=next;
  controller.request(fitted[currentKey],performance.now()/1000);
};
function arm(points:Arm){
  ctx.strokeStyle='#146659';ctx.fillStyle='#146659';ctx.lineWidth=7;
  ctx.beginPath();ctx.moveTo(...xy(points.shoulder));ctx.lineTo(...xy(points.elbow));ctx.lineTo(...xy(points.wrist));ctx.stroke();
  for(const p of [points.shoulder,points.elbow,points.wrist]){
    ctx.beginPath();ctx.arc(...xy(p),12,0,Math.PI*2);ctx.fill();
  }
}
function xy(p:number[]):[number,number]{return [p[0],p[1]];}
const detail=document.getElementById('detail') as HTMLCanvasElement;
const detailContext=detail.getContext('2d')!;
const zoomPanel=document.getElementById('zoom') as HTMLDetailsElement;
function drawParts(ctx:CanvasRenderingContext2D,pose:{left:Arm;right:Arm}){
  const {wrist,elbow}=pose.left;
  const dressed=sleeveControl.checked && sleeve && torso.complete && torso.naturalWidth;
  if(dressed) ctx.drawImage(torso,bodyParts.SharedTorso.left+lengths.originX,bodyParts.SharedTorso.top);
  ctx.save();ctx.translate(wrist[0],wrist[1]);
  ctx.rotate(Math.atan2(wrist[1]-elbow[1],wrist[0]-elbow[0])-restAngle);
  if(dressed){
    // Hand and skin extend just inside the shared ivory cuff throughout.
    ctx.beginPath();ctx.moveTo(-500,-450);ctx.lineTo(135,-450);ctx.lineTo(135,-61);
    ctx.lineTo(174,-60);ctx.lineTo(185,44);ctx.lineTo(158,44);
    ctx.lineTo(158,450);ctx.lineTo(-500,450);ctx.closePath();ctx.clip();
  }
  ctx.drawImage(fist,-768,-768);ctx.restore();
  if(dressed) sleeve!(ctx,pose.left);
  if(cuff.complete&&cuff.naturalWidth){
    const right=pose.right,rest=poses.sending_1.right;
    ctx.save();ctx.translate(right.elbow[0],right.elbow[1]);
    ctx.rotate(axis(right)-axis(rest));
    ctx.drawImage(cuff,parts.GestureCuff.left+lengths.originX-rest.elbow[0],parts.GestureCuff.top-rest.elbow[1]);
    ctx.restore();
  }
}
function drawDetail(pose:{left:Arm;right:Arm},target:Key){
  const c=detailContext;
  c.fillStyle='#eae6df';c.fillRect(0,0,detail.width,detail.height);
  for(const panel of [0,1]){
    c.save();c.beginPath();c.rect(panel*420,0,420,690);c.clip();
    c.translate(panel*420+(mirror.checked?420:0),0);c.scale(mirror.checked?-1:1,1);c.translate(-1100,-710);
    if(panel===0) drawParts(c,pose);
    else if(images.get(target)!.naturalWidth) c.drawImage(images.get(target)!,0,0);
    c.restore();
  }
}
function draw(now:number){
  const pose=controller.at(now/1000),target=to.value as Key;
  if(!controller.motion) showFist=handFor(currentKey).texture===fistMaster.texture;
  ctx.fillStyle='#eae6df';ctx.fillRect(0,0,1060,620);
  for(const panel of [0,1]){
    ctx.save();ctx.beginPath();ctx.rect(panel*530,43,530,577);ctx.clip();
    ctx.translate(panel*530+265,43);ctx.scale((mirror.checked?-1:1)*.36,.36);ctx.translate(-lengths.mirrorAxis,-375);
    if(panel){
      const img=images.get(target)!;
      if(img.complete&&img.naturalWidth) ctx.drawImage(img,0,0);
    } else if(showFist&&fistControl.checked&&fist.complete&&fist.naturalWidth){
      drawParts(ctx,pose);
    }
    for(const side of sides){
      if(!bones.checked && (panel || (showFist && fistControl.checked))) continue;
      arm(panel?fitted[target][side]:pose[side]);
      if(!panel) continue;
      const original=poses[target][side].elbow;
      const mounted=fitted[target][side].elbow;
      if(Math.hypot(original[0]-mounted[0],original[1]-mounted[1])>1){
        ctx.strokeStyle='#855012';ctx.lineWidth=5;
        ctx.strokeRect(original[0]-12,original[1]-12,24,24);
      }
      const id=frames[target][side];
      const art=registered.find(v=>v.id.slice(3)===id)!;
      const base=art.indexPreview?.frame===target?art.indexPreview.sourceWrist:art.sourceWrist;
      const shift=base.map((v,j)=>v-art.sourceWrist[j]);
      ctx.strokeStyle='#a02f65';ctx.lineWidth=4;
      for(const [x,y] of [base,art.sourceElbow.map((v,j)=>v+shift[j])]){
        ctx.beginPath();ctx.moveTo(x-12,y);ctx.lineTo(x+12,y);ctx.moveTo(x,y-12);ctx.lineTo(x,y+12);ctx.stroke();
      }
    }
    ctx.restore();
  }
  ctx.fillStyle='#34302d';ctx.font='18px "Microsoft JhengHei", sans-serif';
  ctx.fillText('骨架播放 · '+poses[currentKey].label,16,29);
  ctx.fillText('目標原畫 · '+poses[target].label,546,29);
  const message=controller.brake?'減速改道':controller.motion?'移動中':'已定位';
  if(status.textContent!==message) status.textContent=message;
  document.getElementById('note')!.textContent=poses[target].basis;
  const canZoom=showFist && fistControl.checked && !!sleeve && sleeveControl.checked;
  zoomPanel.hidden=!canZoom;
  if(canZoom && zoomPanel.open) drawDetail(pose,target);
  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);
