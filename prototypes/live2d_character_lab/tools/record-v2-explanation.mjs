// Replay the viewer's one-shot gesture using the exported Cubism model.
// Record the same sequence with and without a user override in the middle.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {explanation} from '../viewer/v2-expression.mjs';

const cache='.cache/v2-explanation/', reports='reports/v2-r25/';
await mkdir(cache,{recursive:true});
const hash=async file=>createHash('sha256').update(await readFile(file)).digest('hex');
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
  const p=await browser.newPage();
  const errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await p.waitForFunction(()=>window.v2Inspection);
  await p.waitForFunction(()=>{
    const gl=document.querySelector('#native').getContext('webgl2'),pix=new Uint8Array(4);
    gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pix);
    return pix[3]>200;
  });
  const fps=24;
  await p.evaluate(async ids=>{
    const clip=await (await fetch('/generated/audio/demo.wav')).arrayBuffer();
    const pcm=(await new OfflineAudioContext(1,1,22050).decodeAudioData(clip)).getChannelData(0);
    const v=window.v2Inspection, canvas=document.createElement('canvas');
    canvas.width=700;canvas.height=970;
    const g=canvas.getContext('2d');
    const style=document.querySelector('#expression'),play=document.querySelector('#explain');
    const choose=name=>{style.value=name;style.dispatchEvent(new Event('change'))};
    window.begin=()=>{
      v.beginRecording('idle_listen_1');
      choose('auto');
      play.click();
    };
    window.take=({i,manual,fps})=>{
      const t=i/fps;
      if(manual && t===5.5)choose('intent');
      if(manual && t===10.5)document.querySelector('#pose-buttons button').click();
      if(manual && t===11)choose('auto');
      const start=3.875, index=i-start*fps;
      const sample=Math.floor(index*22050/fps);
      const audible=sample>=0 && sample<pcm.length && (!manual || t<6.5);
      v.advance(i?1/fps:0,audible?pcm.subarray(Math.max(0,sample-Math.ceil(22050/fps)),sample):undefined);
      const {params,meshes,loads,currentPoseKey}=v.snapshot();
      const torso=meshes[ids.Torso];
      if(loads!==1 || Math.abs(1-torso.opacity)>1e-6)throw Error('Torso lost at '+t);
      for(const [k,id] of Object.entries(ids)){
        if(/^UpperArm/.test(k) && meshes[id].renderOrder>=torso.renderOrder)throw Error(k+' over torso');
        if(/^(Hand|Forearm|Elbow)/.test(k) && meshes[id].renderOrder<=torso.renderOrder)throw Error(k+' behind torso');
      }
      const hands=[['01','03','05','08','09','11','13','14','15'],['02','04','07','10','12']].map(list=>{
        const visible=list.filter(n=>meshes[ids['Hand'+n]].opacity>.001);
        if(visible.length!==1 || meshes[ids['Hand'+visible[0]]].opacity<.999)throw Error('Hand overlap at '+t);
        return visible[0];
      });
      const row={t,pose:currentPoseKey,style:style.value,playing:play.getAttribute('aria-pressed')==='true',
        sample:audible?sample:-1,hands,gaze:params.ParamThoughtGaze,mouth:params.ParamMouthOpenY,think:params.ParamMouthThink,
        left:params.ParamEyeLOpen,right:params.ParamEyeROpen,tilt:params.ParamHeadTilt,
        yaw:params.ParamAngleX,brow:params.ParamBrowRY,elbow:params.ParamArmRightElbowAngle};
      if(manual)return {row};
      const phase=t<.5?'待機':t<3.125?'托腮思考':t<7.875?'舉手示意':t<12.5?'攤掌說明':'收手';
      g.fillStyle='#ece7df';g.fillRect(0,0,700,900);
      g.drawImage(document.querySelector('#native'),0,0);
      g.fillStyle='#173b3c';g.fillRect(0,900,700,70);
      g.fillStyle='#fff';g.font='bold 23px Microsoft JhengHei, sans-serif';g.fillText(phase,28,943);
      g.fillStyle='#ffe2a9';g.font='20px Microsoft JhengHei, sans-serif';
      g.fillText(style.selectedOptions[0].textContent,180,943);
      g.fillStyle='#b8dbd4';g.font='17px Segoe UI';g.fillText('SOPHIA   /   LIVE2D',515,943);
      return {row,png:canvas.toDataURL().split(',')[1]};
    };
  },ids);
  const manifest=[],takes=[];
  for(const manual of [false,true]){
    await p.evaluate(()=>window.begin());
    const rows=[];
    for(let i=0;i<15*fps;i++){
      const {row,png}=await p.evaluate(options=>window.take(options),{i,manual,fps});
      rows.push(row);
      if(!png)continue;
      const file='x'+i+'.png';
      await writeFile(cache+file,Buffer.from(png,'base64'));
      manifest.push({file,label:row.pose,sample:row.sample});
    }
    takes.push(rows);
    assert.ok(rows.filter(x=>x.sample>=0).every(x=>x.think===0));
    assert.ok(rows.at(-1).pose==='idle_listen_1' && !rows.at(-1).playing && rows.at(-1).style==='auto');
  }
  const [normal,manual]=takes;
  assert.ok(normal[32].gaze>.99 && normal[135].gaze<.01,'Gaze must be confined to contemplation');
  for(const i of [32,50,90,135,200,270]){
    assert.ok(normal[i].left>.99 && normal[i].right>.99,'Narrowed eyelids at '+i);
  }
  assert.ok(manual.slice(5.5*fps,11*fps).every(x=>x.style==='intent'));
  assert.ok(manual.slice(6.5*fps).every(x=>x.mouth<.01));
  assert.ok(manual.slice(7*fps,10.5*fps).some(x=>x.pose==='speaking_7' && x.think>.99));
  assert.ok(manual.slice(10.5*fps).every(x=>x.pose==='idle_listen_1' && !x.playing));
  for(const name of ['curious','smile']){
    assert.ok(normal.some(x=>x.style===name && x.mouth>.4 && Math.abs(x.tilt)>1));
    assert.ok(normal.some(x=>x.style===name && x.left<.05 && x.right<.05 && x.sample>=0));
  }
  const maxStep=Math.max(...normal.slice(1).map((x,i)=>Math.abs(x.tilt-normal[i].tilt)));
  assert.ok(maxStep<1.3,'Excessive head rotation between frames');
  assert.deepEqual(errors,[]);
  await writeFile(cache+'manifest.json',JSON.stringify(manifest));
  const result={fps,seconds:15,frames:manifest.length,explanation,
    moc3:await hash('models/v2-anatomy/original.moc3'),audio:await hash('fixtures/audio/demo.wav'),
    normal,manual,maxStep,errors};
  await writeFile(reports+'explanation.json',JSON.stringify(result));
  console.log('Two takes passed',manifest.length,'frames each');
}finally{await browser.close()}
