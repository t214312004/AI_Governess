// Render the same clock and gesture code used by the live dialogue control.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdir,writeFile,readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {DialogueSession,dialogueFrame,phases} from '../viewer/v2-dialogue.mjs';

const events=process.argv.includes('--events');
const ids=JSON.parse(await readFile('authoring/v2-anatomy/ids.json','utf8'));
const out=events?'.cache/v2-event-frames/':'.cache/v2-dialogue-frames/',reports='reports/v2-r25/',fps=24;
await mkdir(out,{recursive:true});
const b=await chromium.launch({channel:'msedge'});
try{
  const p=await b.newPage();
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await p.waitForFunction(()=>window.v2Inspection);
  await p.waitForFunction(()=>{
    const gl=document.querySelector('#native').getContext('webgl2'),pix=new Uint8Array(4);
    gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pix);
    return pix[3]>200;
  });
  const seconds=await p.evaluate(async ()=>{
    const data=await (await fetch('/generated/audio/demo.wav')).arrayBuffer();
    const ctx=new OfflineAudioContext(1,1,22050);
    const clip=await ctx.decodeAudioData(data);
    window.fixture=clip.getChannelData(0);
    const sheet=window.sheet=document.createElement('canvas');
    sheet.width=1120;sheet.height=772;
    return clip.duration;
  });
  const manifest=[],traces=[];
  const cutAt=13.75;
  const cuts=[4.75,10.25],replies=[6.25,11.75];
  const session=new DialogueSession(seconds,'fast');
  if(events)await p.selectOption('#scenario','fast');
  for(const cut of events?[null]:[null,cutAt]){
    await p.evaluate(()=>{
      const v=window.v2Inspection;
      v.beginRecording('idle_listen_1');
      v.beginDialogueRecording(window.fixture,22050);
    });
    const trace=[];
    const marks=events?[1.25,3.875,5.5,8.75,11.25,14.75,17.25,20.5]:cut==null?[.75,4.125,8,12.25,15,17.75,21.5,25.75]:[];
    for(let i=0;;i++){
      const t=i/fps;
      const interrupt=events?cuts.includes(t):t===cut, reply=events && replies.includes(t);
      if(events && interrupt)assert.ok(session.interrupt(t));
      if(reply)assert.ok(session.reply(t));
      const expected=events?session.at(t):dialogueFrame(t,seconds,cut);
      if(expected.done)break;
      const {data,frame}=await p.evaluate(({t,cut,labels,index,interrupt,reply,events,ids})=>{
        const v=window.v2Inspection;
        v.dialogueTick(t,interrupt);
        if(reply){
          document.querySelector('#reply-now').click();
          v.dialogueTick(t);
        }
        const frame=v.dialogueStatus();
        if(events){
          const {meshes,params}=v.snapshot();
          const torso=meshes[ids.Torso];
          frame.torsoOpacity=torso.opacity;
          if(Math.abs(1-torso.opacity)>1e-6)throw Error('Torso opacity '+torso.opacity+' at '+t);
          for(const [key,id] of Object.entries(ids)){
            if(/^UpperArm/.test(key) && meshes[id].renderOrder>=torso.renderOrder)throw Error(key+' over torso at '+t);
            if(/^(Forearm|Hand|Elbow)/.test(key) && meshes[id].renderOrder<=torso.renderOrder)throw Error(key+' behind torso at '+t);
          }
          frame.arms=Object.fromEntries(Object.entries(params).filter(([id])=>/^Param(Arm|TorsoTurn)/.test(id)));
          frame.hands=[['01','03','05','08','09','11','13','14','15'],['02','04','07','10','12']].map(codes=>{
            const hands=codes.filter(n=>meshes[ids['Hand'+n]].opacity>.001);
            if(hands.length!==1 || meshes[ids['Hand'+hands[0]]].opacity<.999)throw Error('Hand visibility at '+t);
            return hands[0];
          });
        }
        if(cut!=null && t<8.5)return {frame};
        const canvas=document.createElement('canvas');
        canvas.width=700;canvas.height=996;
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='#ece7df'; ctx.fillRect(0,0,700,996);
        ctx.drawImage(document.querySelector('#native'),0,0);
        ctx.fillStyle='#173b3c'; ctx.fillRect(0,900,700,96);
        ctx.fillStyle='#fff';ctx.font='bold 21px Microsoft JhengHei, sans-serif';
        const title=events ? (frame.cut?'使用者插話，重新聆聽':['01    快速回覆','02    再次回覆','03    完整回覆'][frame.turnNumber-1]) : cut==null?'01    完整對話':frame.cut?'02    使用者插話，停止回覆':'02    插話測試';
        ctx.fillText(title,26,936);
        ctx.textAlign='right';ctx.fillStyle='#b8dbd4';ctx.font='17px Segoe UI';
        ctx.fillText('SOPHIA    /    LIVE2D',672,936);
        ctx.textAlign='center';
        for(const [j,title] of labels.entries()){
          ctx.fillStyle=j===frame.phase?'#ffe2a9':'#b8dbd4';
          ctx.font=(j===frame.phase?'bold ':'')+'18px Microsoft JhengHei, sans-serif';
          ctx.fillText(title,90+j*130,971);
          if(j===frame.phase)ctx.fillRect(36+j*130,984,108,4);
        }
        if(index>=0){
          const x=(index%4)*280,y=Math.floor(index/4)*386;
          const g=window.sheet.getContext('2d');
          g.imageSmoothingQuality='high';
          g.fillStyle='#faf7f3';g.fillRect(x,y,280,386);
          g.drawImage(canvas,0,0,700,900,x+2,y+2,276,354);
          g.fillStyle='#173b3c';g.fillRect(x+2,y+354,276,30);
          g.font='bold 15px Microsoft JhengHei, sans-serif';g.fillStyle='#fff';
          const captions=events?['收音','快速回覆','第一次插話','再次回覆','第二次插話','舉食指','手放胸前','攤掌']:['待機','收音','思考','舉食指','手放胸前','攤掌','等待回覆','回到待機'];
          g.fillText(captions[index],x+16,y+375);
          g.font='14px Segoe UI';g.fillStyle='#b8dbd4';g.fillText(t.toFixed(1)+' s',x+214,y+375);
        }
        return {frame,data:canvas.toDataURL().split(',')[1]};
      },{t,cut,interrupt,reply,events,ids:events?ids:null,labels:phases,index:marks.indexOf(t)});
      assert.equal(frame.state,expected.state);
      assert.equal(frame.currentPoseKey,frame.pose);
      assert.equal(frame.loads,1);
      trace.push(frame);
      if(!data)continue;
      const file='d'+manifest.length+'.png';
      await writeFile(out+file,Buffer.from(data,'base64'));
      const sample=frame.speech==null?-1:Math.floor(frame.speech*22050+1e-6);
      manifest.push({file,label:frame.state,sample});
    }
    traces.push(trace);
  }
  const [normal,cut]=traces;
  const sequence=rows=>rows.filter((f,i)=>f.state!==rows[i-1]?.state).map(f=>f.state);
  if(events){
    assert.deepEqual(sequence(normal),['IDLE_LISTEN',...Array(3).fill(['COLLECTING','SENDING','SPEAKING']).flat(),'HOT_LISTEN','IDLE_LISTEN']);
    for(const at of cuts){
      assert.ok(normal.slice(at*fps,at*fps+4).every(f=>f.cut && f.mouth<.01));
    }
    for(const n of [1,2,3])assert.ok(normal.some(f=>f.turnNumber===n && f.speech!=null && f.mouth>.3));
  }else{
    assert.deepEqual(sequence(normal),['IDLE_LISTEN','COLLECTING','SENDING','SPEAKING','HOT_LISTEN','IDLE_LISTEN']);
    assert.deepEqual(sequence(cut),['IDLE_LISTEN','COLLECTING','SENDING','SPEAKING','COLLECTING','IDLE_LISTEN']);
    assert.equal(new Set(normal.map(f=>f.pose)).size,7);
    assert.ok(normal.some(f=>f.state==='SENDING' && f.eye<.01 && f.thought>.99 && f.tilt<-1));
    assert.ok(normal.some(f=>f.state==='COLLECTING' && f.turn>.99 && f.flex>.12 && f.mouth<.01));
    assert.ok(normal.some(f=>f.state==='HOT_LISTEN' && f.gaze<-.18));
    const speech=normal.filter(f=>f.speech!=null);
    assert.ok(speech.some(f=>f.mouth>.4) && speech.every(f=>f.thought<.01));
    assert.ok(cut.filter(f=>f.cut).every(f=>f.speech==null));
    assert.ok(cut.slice(cutAt*fps,cutAt*fps+4).every(f=>f.mouth<.01));
  }
  assert.deepEqual(errors,[]);
  const strip=await p.evaluate(()=>window.sheet.toDataURL('image/jpeg',.96).split(',')[1]);
  await writeFile(reports+(events?'events.jpg':'dialogue.jpg'),Buffer.from(strip,'base64'));
  await writeFile(out+'manifest.json',JSON.stringify(manifest));
  const hash=async file=>createHash('sha256').update(await readFile(file)).digest('hex');
  const result={fps,frames:manifest.length,seconds:manifest.length/fps,...(events?{cuts,replies}:{cutAt,secondTakeFrom:8.5}),
    moc3:await hash('models/v2-anatomy/original.moc3'),audio:await hash('fixtures/audio/demo.wav'),
    normal:sequence(normal),interrupted:cut && sequence(cut),traces};
  await writeFile(reports+(events?'event-frames.json':'dialogue-check.json'),JSON.stringify(result));
  console.log(result.frames,result.normal,result.interrupted);
}finally{await b.close()}
