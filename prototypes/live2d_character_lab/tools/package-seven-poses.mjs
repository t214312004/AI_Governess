import {readFile,writeFile,mkdir} from 'node:fs/promises';
const root=new URL('../',import.meta.url);
const folder=new URL('models/seven-poses/',root);
const read=async(file)=>JSON.parse(await readFile(file,'utf8'));
const save=(file,data)=>writeFile(file,JSON.stringify(data,null,2)+'\n');
const poses=await read(new URL('design/transition-endpoints.json',root));
const hands=await read(new URL('authoring/standard-hands/frame-hands.json',root));
const faces=(await read(new URL('design/expression-reference-poses.json',root))).frames;
const calibrated=await read(new URL('design/seven-pose-face-fit.json',root));
const inventory=(await read(new URL('references/inventory.json',root))).states;
const modelFile=new URL('original.model3.json',folder),model=await read(modelFile);
const keys=Object.keys(poses);
const motionDir=new URL('motions/',folder);
await mkdir(motionDir,{recursive:true});
const duration=2.4;
const parameters=(overrides)=>Object.fromEntries(Object.entries(overrides).map(([id,value])=>['Param'+id,value]));
function face(frame){
  if(faces[frame]) return faces[frame];
  if(frame.startsWith('speaking')) return {...faces.speaking_1,ParamMouthOpenY:1,...(
    frame==='speaking_7'?parameters({HeadTilt:1.5,EyeBallX:.12}):{})};
  if(frame.startsWith('collecting')) return parameters({AngleX:3,HeadTilt:1.5,
    EyeBallX:frame==='collecting_4'?.1:.23,MouthOpenY:frame==='collecting_2'?.16:0});
  if(frame.startsWith('hot')) return parameters({EyeBallX:frame==='hot_listen_2'?-.14:.04,
    MouthWidth:.07,HeadTilt:frame==='hot_listen_3'?1.2:0});
  if(frame.startsWith('sending')) return parameters({EyeBallX:frame==='sending_2'?.14:.36,
    EyeLOpen:frame==='sending_5'?0:1,EyeROpen:frame==='sending_5'?0:1,
    BrowLAngle:.23,BrowRAngle:.23,MouthForm:-.5,MouthWidth:-.24});
  return parameters({EyeBallX:.35,HeadTilt:1.3});
}
const defaults=parameters({AngleX:0,AngleY:0,HeadTilt:0,EyeBallX:0,EyeBallY:0,EyeLOpen:1,EyeROpen:1,
  BrowLY:0,BrowRY:0,BrowLAngle:0,BrowRAngle:0,EyeLForm:0,EyeRForm:0,BrowLForm:0,BrowRForm:0,
  MouthForm:0,MouthWidth:0,MouthOpenY:0});
function motion(index,expression){
  const values={ParamG2ArmLeft:index,ParamG2ArmRight:index,...expression};
  const curves=Object.entries(values).map(([Id,v])=>({Target:'Parameter',Id,Segments:[0,v,0,duration,v]}));
  for(const side of ['Left','Right']){
    const Segments=[0,0];
    const free=[1,5,6].includes(index);
    for(let i=1;i<=24;i++) Segments.push(0,i/10,free?.2*(1-Math.cos(i*Math.PI/12)):0);
    curves.push({Target:'Parameter',Id:'ParamG2Elbow'+side,Segments});
  }
  const segments=curves.reduce((n,c)=>n+(c.Segments.length-2)/3,0);
  return {Version:3,Meta:{Duration:duration,Fps:30,Loop:true,AreBeziersRestricted:true,
    CurveCount:curves.length,TotalSegmentCount:segments,TotalPointCount:segments+curves.length,
    UserDataCount:0,TotalUserDataSize:0,FadeInTime:0,FadeOutTime:0},Curves:curves};
}
const seen=new Map();
for(const [i,frame] of keys.entries()){
  const file='motions/'+frame+'.motion3.json';
  await save(new URL(file,folder),motion(i,{}));
  model.FileReferences.Motions['Gesture_'+frame]=[{File:file,FadeInTime:0,FadeOutTime:0}];
}
for(const state of Object.values(inventory)) for(const row of state.frames){
  const frame=row.path.split('/').pop().slice(0,-4);
  let file=seen.get(row.sha256);
  if(!file){
    const i=keys.findIndex(k=>hands[k].left===hands[frame].left && hands[k].right===hands[frame].right);
    if(i<0) throw Error(frame);
    file='motions/ref-'+frame+'.motion3.json';
    await save(new URL(file,folder),motion(i,{...defaults,...face(frame),...calibrated[frame]?.parameters}));
    seen.set(row.sha256,file);
  }
  model.FileReferences.Motions['Reference_'+frame]=[{File:file,FadeInTime:0,FadeOutTime:0}];
}
await save(modelFile,model);
