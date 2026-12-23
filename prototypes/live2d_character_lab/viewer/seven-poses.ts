import {Avatar} from './avatar';
import {CubismMotion} from '@cubism/motion/cubismmotion';
import {CubismMotionQueueManager} from '@cubism/motion/cubismmotionqueuemanager';
import {CubismMatrix44} from '@cubism/math/cubismmatrix44';
import {rmsToMouth,approachMouth} from './controller.mjs';

const canvas=document.querySelector<HTMLCanvasElement>('#native')!;
const reference=document.querySelector<HTMLCanvasElement>('#reference')!;
const ref=reference.getContext('2d')!;
const magnify=document.querySelector<HTMLDetailsElement>('#magnify')!;
const zoomNative=document.querySelector<HTMLCanvasElement>('#zoom-native')!.getContext('2d')!;
const zoomSource=document.querySelector<HTMLCanvasElement>('#zoom-source')!.getContext('2d')!;
let focusX=.37,focusY=.52;
magnify.ontoggle=()=>{
  for(const c of [canvas,reference]){c.width=magnify.open?1400:700;c.height=magnify.open?1800:900;}
};
for(const target of [canvas,reference])target.onpointerdown=e=>{
  const rect=target.getBoundingClientRect();
  focusX=(e.clientX-rect.left)/rect.width;focusY=(e.clientY-rect.top)/rect.height;
  magnify.open=true;
};
const select=document.querySelector<HTMLSelectElement>('#frame')!;
const slider=document.querySelector<HTMLInputElement>('#progress')!;
const pause=document.querySelector<HTMLButtonElement>('#pause')!;
const mirror=document.querySelector<HTMLInputElement>('#mirror')!;
const voice=document.querySelector<HTMLInputElement>('#voice')!;
const audio=document.querySelector<HTMLAudioElement>('#audio')!;
const status=document.querySelector('#status')!;
const overlay=document.querySelector<HTMLInputElement>('#overlay')!;
const opacity=document.querySelector<HTMLInputElement>('#opacity')!;
function alignReference(){
  document.querySelector('main')!.classList.toggle('overlay',overlay.checked);
  opacity.disabled=!overlay.checked;
  reference.style.opacity=overlay.checked?String(Number(opacity.value)/100):'1';
}
overlay.onchange=alignReference;opacity.oninput=alignReference;
const directory='/generated/models/seven-poses/';
const gl=canvas.getContext('webgl2',{alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true})!;
const view={left:-188,top:145,width:1400,height:1800};
const labels:Record<string,string>={idle_listen:'待機交握',collecting:'靠耳收音',sending:'托腮',
  speaking:'說話',hot_listen:'雙手靠下巴'};

async function run(){
  const file=directory+'original.model3.json';
  const spec=await (await fetch(file)).json();
  const avatar=await Avatar.open(file,gl,canvas);
  avatar.sourceViewport(view);
  const model=avatar.getModel();
  const overrides=new Map<string,number>();
  const sliders=new Map<string,HTMLInputElement>();
  const armSelectors:HTMLSelectElement[]=[];
  const armNames=['待機交握','靠耳收音','托腮','雙手靠下巴','舉食指','靠胸','攤掌'];
  function joint(id:string,title:string,min:number){
    if(!avatar.ids.has(id))return;
    const label=document.createElement('label'),input=document.createElement('input');
    input.type='range';input.min=String(min);input.max='1';input.step='.02';input.value='0';
    input.id=id;input.oninput=()=>overrides.set(id,Number(input.value));
    label.append(title,input);document.querySelector('#joints')!.append(label);
    sliders.set(id,input);
  }
  for(const [side,title] of [['Left','角色左'],['Right','角色右']]){
    const id='ParamG2Arm'+side,arm=document.createElement('select'),label=document.createElement('label');
    arm.add(new Option('隨原畫',''));
    armNames.forEach((name,i)=>arm.add(new Option(name,String(i))));
    arm.id=id;arm.onchange=()=>{
      if(arm.value==='')overrides.delete(id);else overrides.set(id,Number(arm.value));
    };
    label.append(title+'臂姿勢 ',arm);document.querySelector('#arms')!.append(label);armSelectors.push(arm);
    for(const [part,word] of [['Shoulder','肩'],['Elbow','肘'],['Wrist','腕']]){
      joint('ParamG2'+part+side,title+word,-1);
    }
  }
  joint('ParamG2IndexCurl','舉起的食指彎曲',0);
  function reset(){
    for(const [id,input] of sliders){avatar.set(id,0);input.value='0';}
    for(const arm of armSelectors)arm.value='';
    overrides.clear();
  }
  document.querySelector<HTMLButtonElement>('#reset')!.onclick=reset;
  const motions=new Map<string,CubismMotion>();
  const entries=Object.entries(spec.FileReferences.Motions).filter(([k])=>k.startsWith('Reference_'));
  const groups=entries.map(([k,v])=>[k.slice(10),(v as {File:string}[])[0].File]);
  for(const path of new Set(groups.map(x=>x[1]))){
    const data=await (await fetch(directory+path)).arrayBuffer();
    const motion=CubismMotion.create(data,data.byteLength,undefined,undefined,true);
    if(!motion) throw Error('Cubism motion 讀取失敗 '+path);
    motion.setEffectIds([],[]);
    motions.set(path,motion);
  }
  const pathFor=new Map(groups.map(([frame,path])=>[frame,path] as const));
  for(const frame of pathFor.keys()){
    const state=frame.slice(0,frame.lastIndexOf('_'));
    select.add(new Option(labels[state]+' '+frame.split('_').at(-1),frame));
  }
  const queue=new CubismMotionQueueManager();
  const img=new Image();
  let t=0,playing=true,last=performance.now();
  let audioContext:AudioContext|undefined,analyser:AnalyserNode|undefined;
  let samples=new Float32Array(1024),mouth=0;
  audio.onplay=async()=>{
    voice.checked=true;
    if(!audioContext){
      audioContext=new AudioContext();analyser=audioContext.createAnalyser();analyser.fftSize=samples.length;
      audioContext.createMediaElementSource(audio).connect(analyser);analyser.connect(audioContext.destination);
    }
    await audioContext.resume();
  };
  function restart(){
    queue.stopAllMotions();
    queue.startMotion(motions.get(pathFor.get(select.value)!)!,false);
    queue.doUpdateMotion(model,0);
  }
  function change(){
    t=0;reset();restart();delete reference.dataset.frame;img.src='/generated/references/'+select.value+'.png';
    canvas.dataset.frame=select.value;
  }
  select.onchange=change;
  pause.onclick=()=>{playing=!playing;pause.textContent=playing?'暫停':'播放';};
  slider.oninput=()=>{playing=false;pause.textContent='播放';t=Number(slider.value);restart();};
  change();
  function draw(now:number){
    const dt=Math.max(0,(now-last)/1000);
    if(playing){t+=dt;if(t>=2.4){t%=2.4;restart();}}
    last=now;slider.value=String(t);
    queue.doUpdateMotion(model,t);
    for(const [id,value] of overrides)avatar.set(id,value);
    if(voice.checked){
      if(analyser && !audio.paused && !audio.ended && !audio.muted && audio.volume>0){
        analyser.getFloatTimeDomainData(samples);mouth=approachMouth(mouth,rmsToMouth(samples,audio.volume),dt);
      } else mouth=0;
      avatar.set('ParamMouthOpenY',mouth);
    }
    model.update();
    gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    const m=new CubismMatrix44();m.scale((mirror.checked?-1:1)*canvas.height/canvas.width,1);
    m.multiplyByMatrix(avatar.getModelMatrix());
    const renderer=avatar.getRenderer();renderer.setMvpMatrix(m);
    renderer.setRenderState(null,[0,0,canvas.width,canvas.height]);renderer.drawModel('/generated/shaders/');
    ref.setTransform(reference.width/700,0,0,reference.height/900,0,0);
    ref.clearRect(0,0,700,900);ref.save();
    if(mirror.checked){ref.translate(700,0);ref.scale(-1,1);}
    if(img.complete&&img.naturalWidth){
      ref.drawImage(img,view.left+600,view.top,view.width,view.height,0,0,700,900);
      reference.dataset.frame=select.value;
    }
    ref.restore();
    if(magnify.open){
      const x=Math.max(0,Math.min(1160,focusX*1400-120)),y=Math.max(0,Math.min(1620,focusY*1800-90));
      for(const [src,ctx] of [[canvas,zoomNative],[reference,zoomSource]] as const){
        const scale=src.width/1400;
        ctx.clearRect(0,0,480,360);ctx.drawImage(src,x*scale,y*scale,240*scale,180*scale,0,0,480,360);
      }
      document.querySelector('#point')!.textContent='原畫座標 ('+Math.round(412+1400*(mirror.checked?1-focusX:focusX))+', '+Math.round(145+1800*focusY)+')';
    }
    requestAnimationFrame(draw);
  }
  // Expose read-only geometry for remeasuring actual exported ArtMeshes.
  (window as any).sevenPoseInspection=()=>({loads:Avatar.loads,canvasInfo:model.getModel().canvasinfo,
    params:Object.fromEntries([...avatar.ids].map(([key,id])=>[key,model.getParameterValueById(id)])),
    meshes:Object.fromEntries(Array.from({length:model.getDrawableCount()},(_,i)=>[
      model.getDrawableId(i).getString(),{opacity:model.getDrawableOpacity(i),vertices:Array.from(model.getDrawableVertices(i))}]))});
  status.textContent='已載入單一模型，可播放 30 個原畫影格對應的動作。';
  requestAnimationFrame(draw);
}
run().catch(e=>{status.textContent=String(e);console.error(e);});
