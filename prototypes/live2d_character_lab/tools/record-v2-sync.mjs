// Capture the rendered WebGL pixels and a parallel tap of the viewer's output.
// No access to the microphone, system loopback, screen or other applications.
import {chromium} from 'playwright';
import {preview} from 'vite';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const cache='.cache/v2-sync/', report='reports/v2-r25/';
const fixture=await readFile(cache+'sync.wav');
const timing=JSON.parse(await readFile(cache+'sync.json','utf8'));
const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
const dist=process.env.LAB_DIST||'dist';
const server=await preview({configFile:false,build:{outDir:dist},preview:{host:'127.0.0.1',port:0,open:false}});
try{
  const url='http://127.0.0.1:'+server.httpServer.address().port+'/v2-anatomy.html';
  for(const mode of ['dialogue','player']){
    const page=await browser.newPage();
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/generated/audio/demo.wav',route=>route.fulfill({contentType:'audio/wav',body:fixture}));
    await page.addInitScript(()=>{
      const connect=AudioNode.prototype.connect;
      AudioNode.prototype.connect=function(dest,...rest){
        const result=connect.call(this,dest,...rest);
        if(dest===this.context.destination){
          window.tap??=this.context.createMediaStreamDestination();
          if(window.tap.context!==this.context)throw Error('Unexpected audio context');
          connect.call(this,window.tap);
        }
        return result;
      };
    });
    await page.goto(url);
    await page.waitForFunction(()=>!!window.v2Inspection);
    await page.selectOption('#fps','30');
    await page.selectOption('#scenario','fast');
    // Resume AudioContext and decode the fixture before the recorder starts.
    await page.click('#dialogue-start');
    await page.waitForFunction(()=>window.tap && window.v2Inspection.dialogueStatus().active);
    await page.click('#dialogue-start');
    const chunks=[];
    await page.exposeFunction('pushWebm',data=>{chunks.push(Buffer.from(data,'base64'))});
    const data=await page.evaluate(async({mode,duration,segments})=>{
      const v=window.v2Inspection, ctx=window.tap.context, player=document.querySelector('#audio');
      const raw=document.querySelector('#native'), stage=document.createElement('canvas');
      stage.width=700;stage.height=966;
      const g=stage.getContext('2d',{alpha:false});
      if(mode==='player'){
        const blob=await (await fetch('/generated/audio/demo.wav')).blob();
        player.src=URL.createObjectURL(blob);
        player.preload='auto';
        player.load();
        await new Promise((resolve,reject)=>{player.oncanplay=resolve;player.onerror=reject});
        document.querySelector('#pose-buttons button:nth-of-type(5)').click();
      }
      const stream=stage.captureStream(0), video=stream.getVideoTracks()[0];
      stream.addTrack(window.tap.stream.getAudioTracks()[0]);
      const recorder=new MediaRecorder(stream,{mimeType:'video/webm;codecs=vp8,opus',
        videoBitsPerSecond:4500000,audioBitsPerSecond:128000});
      const parts=[];
      recorder.ondataavailable=e=>parts.push(e.data);
      const stopped=new Promise((ok,fail)=>{recorder.onstop=ok;recorder.onerror=fail});
      // Keep the output clock alive between otherwise disconnected sources.
      const clock=ctx.createConstantSource();
      clock.offset.value=0;
      clock.connect(window.tap);
      clock.start();
      recorder.start();
      // A cold video encoder can drop several seconds of requested frames
      // even while the canvas updates. Keep the pre-roll in the WebM for
      // inspection and start both calibration pairs after it has warmed up.
      const t0=ctx.currentTime+5;
      // The same Web Audio instant drives a calibration chirp and a separate
      // white patch. Neither feeds the mouth analyser or the speakers.
      const flash=[];
      function calibrate(t){
        flash.push(t);
        const tone=ctx.createOscillator(),gain=ctx.createGain();
        tone.frequency.value=1200;
        gain.gain.value=.12;
        tone.connect(gain).connect(window.tap);
        tone.start(t0+t);
        tone.stop(t0+t+.15);
      }
      calibrate(1.65); calibrate(2.32);
      let start,finish,last=-1;
      const frames=[];
      while(true){
        await new Promise(r=>requestAnimationFrame(r));
        const t=ctx.currentTime-t0;
        if(t>duration+14)throw Error('No complete playback');
        if(v.frameCount()===last)continue;
        last=v.frameCount();
        if(start==null && t>=3.1){
          start=t;
          if(mode==='dialogue')document.querySelector('#dialogue-start').click();
          else await player.play();
        }
        const f=v.dialogueStatus();
        const speech=mode==='dialogue'?f.speech:player.currentTime;
        if(start!=null && !finish && t>start+duration && (mode==='dialogue'?!f.active:player.ended)){
          finish=t;
          calibrate(t+.4);calibrate(t+1.08);
        }
        const mark=flash.some(c=>t>=c && t<c+.15);
        g.fillStyle='#ece7df';g.fillRect(0,0,700,900);
        g.drawImage(raw,0,0);
        g.fillStyle='#173b3c';g.fillRect(0,900,700,66);
        g.fillStyle=mark?'#fff':'#081d1e';g.fillRect(16,916,34,34);
        g.font='bold 20px Microsoft JhengHei, sans-serif';g.fillStyle='#fff';
        g.fillText(mode==='dialogue'?'對話試播':'音檔播放',70,941);
        const index=speech==null?-1:segments.findIndex(s=>speech>=s.start && speech<s.end);
        const names=['起音','輕聲起音','短句','長句','英文','低音量','快語速','末段起音'];
        g.fillStyle='#ffe2a9';
        g.fillText(mark?'錄製校正':index>=0?names[index]:'',248,941);
        g.font='18px Consolas';g.fillStyle='#b8dbd4';
        g.fillText(t.toFixed(2).padStart(5)+' s',585,940);
        video.requestFrame();
        frames.push({t,mouth:f.mouth,mark,speech,pose:f.currentPoseKey});
        if(finish && t>finish+1.65)break;
      }
      recorder.stop();
      clock.stop();
      await stopped;
      stream.getTracks().forEach(track=>track.stop());
      const bytes=new Uint8Array(await new Blob(parts).arrayBuffer());
      for(let i=0;i<bytes.length;i+=32768){
        await window.pushWebm(btoa(String.fromCharCode(...bytes.subarray(i,i+32768))));
      }
      return {mode,rate:ctx.sampleRate,baseLatency:ctx.baseLatency,outputLatency:ctx.outputLatency,
        bundle:document.querySelector('script[type=module]').src.split('/').pop(),flash,start,finish,frames};
    },{mode,...timing});
    assert.deepEqual(errors,[]);
    const hash=buf=>createHash('sha256').update(buf).digest('hex');
    const webm=Buffer.concat(chunks);
    const meta={...data,browser:browser.version(),wav:hash(fixture),webm:hash(webm),
      moc3:hash(await readFile(dist+'/generated/models/v2-anatomy/original.moc3'))};
    await writeFile(report+'sync-'+mode+'.webm',webm);
    await writeFile(cache+mode+'.json',JSON.stringify(meta));
    console.log(mode,data.frames.length,'frames',webm.length,'bytes');
    await page.close();
  }
}finally{
  await server.close();
  await browser.close();
}
