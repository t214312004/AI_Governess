// Run the same UI controls as a manual review. Drive frames at 24 fps
// during the test so the two short intermediate views cannot be skipped.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'msedge'});
try {
  const p=await browser.newPage();
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html?loop=hands');
  await p.waitForFunction(()=>window.v2Inspection && document.querySelector('#hand-loop').getAttribute('aria-pressed')==='true');
  const result=await p.evaluate(()=>{
    const v=window.v2Inspection,loop=document.querySelector('#hand-loop'),tour=document.querySelector('#demo-tour');
    const initial=v.snapshot().currentPoseKey;
    v.beginRecording('speaking_1');
    loop.click();
    const track=[],views=[];
    for(let j=0;j<185;j++){
      v.advance(1/24);
      const {params,currentPoseKey:key}=v.snapshot();
      if(track.at(-1)!==key)track.push(key);
      const view=params.ParamArmRightHandShape;
      if(views.at(-1)!==view)views.push(view);
    }
    loop.click();
    const stopKey=v.snapshot().currentPoseKey;
    for(let i=0;i<48;i++)v.advance(1/24);
    const stopped=v.snapshot().currentPoseKey===stopKey;
    tour.click();
    const tourOnly=tour.classList.contains('active') && !loop.classList.contains('active');
    loop.click();
    const loopOnly=loop.classList.contains('active') && !tour.classList.contains('active');
    document.querySelector('#pose-buttons button').click();
    return {initial,track,views,stopped,tourOnly,loopOnly,manual:loop.getAttribute('aria-pressed')};
  });
  assert.equal(result.initial,'speaking_1');
  assert.deepEqual(result.track.slice(0,5),['speaking_1','speaking_3','speaking_7','speaking_3','speaking_1']);
  assert.deepEqual(result.views.slice(0,11),[3,7,4,8,6,5,6,8,4,7,3]);
  assert.ok(result.stopped&&result.tourOnly&&result.loopOnly);
  assert.equal(result.manual,'false');
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html?loop=clasp');
  await p.waitForFunction(()=>window.v2Inspection && document.querySelector('#clasp-loop').getAttribute('aria-pressed')==='true');
  const clasp=await p.evaluate(()=>{
    const v=window.v2Inspection;
    const button=document.querySelector('#clasp-loop');
    v.beginRecording('idle_listen_1');
    button.click();
    const views=[];
    for(let i=0;i<117;i++){
      v.advance(1/24);
      const view=v.snapshot().params.ParamArmRightHandShape;
      if(views.at(-1)!==view)views.push(view);
    }
    document.querySelector('#hand-loop').click();
    return {views,stopped:button.getAttribute('aria-pressed')};
  });
  assert.deepEqual(clasp.views.slice(0,5),[0,6,5,6,0]);
  assert.equal(clasp.stopped,'false');
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html?loop=sleeves');
  await p.waitForFunction(()=>window.v2Inspection && document.querySelector('#sleeve-loop').getAttribute('aria-pressed')==='true');
  const sleeves=await p.evaluate(()=>{
    const v=window.v2Inspection,button=document.querySelector('#sleeve-loop');
    const initial=v.snapshot().currentPoseKey;
    v.beginRecording('hot_listen_1');
    button.click();
    const poses=[],open=[];
    for(let i=0;i<248;i++){
      v.advance(1/24);
      const {params,currentPoseKey}=v.snapshot();
      if(poses.at(-1)!==currentPoseKey)poses.push(currentPoseKey);
      const roll=params.ParamArmRightOpenCuff;
      if(open.at(-1)!==roll)open.push(roll);
    }
    button.click();
    return {initial,poses,open,stopped:button.getAttribute('aria-pressed')};
  });
  assert.equal(sleeves.initial,'hot_listen_1');
  assert.deepEqual(sleeves.poses.slice(0,7),['hot_listen_1','sending_1','hot_listen_1','collecting_1','idle_listen_1','speaking_1','hot_listen_1']);
  assert.ok(sleeves.open.length>50);
  assert.ok(sleeves.open.slice(1).every((x,i)=>Math.abs(x-sleeves.open[i])<.25));
  assert.deepEqual(sleeves.open.filter(v=>v===0||v===1).slice(0,7),[0,1,0,1,0,1,0]);
  assert.equal(sleeves.stopped,'false');
  const half=await p.evaluate(()=>{
    const v=window.v2Inspection,slider=document.querySelector('#ParamArmRightOpenCuff');
    v.setPoseInstant('hot_listen_1');
    slider.value='0.5';
    slider.dispatchEvent(new Event('input'));
    v.advance(0);
    const mid=v.snapshot().params.ParamArmRightOpenCuff;
    document.querySelector('#reset').click();
    v.advance(0);
    return [mid,v.snapshot().params.ParamArmRightOpenCuff];
  });
  assert.deepEqual(half,[.5,0]);
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html?loop=elbows');
  await p.waitForFunction(()=>window.v2Inspection && document.querySelector('#magnify').open &&
    document.querySelector('#native').width===1540 && document.querySelector('#reference').dataset.frame==='speaking_1');
  const elbows=await p.evaluate(()=>{
    const v=window.v2Inspection,button=document.querySelector('#elbow-loop');
    const initial=v.snapshot().currentPoseKey;
    v.beginRecording('speaking_1');
    button.click();
    const poses=[];
    v.advance(0);
    const point=()=>document.querySelector('#point').textContent;
    const tracked=point();
    for(let i=0;i<277;i++){
      v.advance(1/24);
      const key=v.snapshot().currentPoseKey;
      if(poses.at(-1)!==key)poses.push(key);
    }
    const target=document.querySelector('#native'),box=target.getBoundingClientRect();
    target.dispatchEvent(new PointerEvent('pointerdown',{clientX:box.left+box.width/2,clientY:box.top+box.height/2}));
    v.advance(0);
    const picked=point();
    v.advance(.25);
    const held=point();
    button.click();
    return {initial,poses,tracked,picked,held,stopped:button.getAttribute('aria-pressed')};
  });
  assert.equal(elbows.initial,'speaking_1');
  assert.deepEqual(elbows.poses.slice(0,8),['speaking_1','speaking_7','speaking_3','sending_1','hot_listen_1','collecting_1','idle_listen_1','speaking_1']);
  assert.match(elbows.tracked,/860, 1303/);
  assert.notEqual(elbows.picked,elbows.tracked);
  assert.equal(elbows.picked,elbows.held);
  assert.equal(elbows.stopped,'false');
  assert.deepEqual(errors,[]);
  console.log('Hand, clasp, sleeve and elbow loops, reverse views, stop, tour and manual pose passed');
}finally{await browser.close()}
