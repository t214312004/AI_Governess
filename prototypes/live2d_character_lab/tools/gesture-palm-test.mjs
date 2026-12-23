import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const report = 'reports/g2/g2c';
const authoring = 'authoring/gesture-g2c';
const json = async path => JSON.parse(await readFile(path, 'utf8'));
const registration = await json(authoring + '/registration.json');
const parts = {...await json('authoring/gesture-g2a/runtime-map.json'), ...await json(authoring + '/runtime-map.json')};
const inspected = Object.entries(parts).filter(([name]) =>
  /^(GesturePalmUp|GestureUpperSleeve|GesturePassiveShoulder|GestureSupport(Left)?$|GestureCuff|GestureForearm|GestureindexHand|GesturechinHand)/.test(name)
).map(([,handle])=>handle.slice(5));
const design = await json('design/gesture-g2a.json');
const expectedLength = (await json('authoring/gesture-g2a/arm-fit.json')).forearmLength;
const mesh = (snapshot, name) => snapshot.meshes[parts[name].slice(5)];
const frame = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
const progress = async (page, t) => {
  await page.locator('#GestureProgress').evaluate((input, value) => {
    input.value = String(value);
    input.dispatchEvent(new Event('input'));
  }, t);
  await frame(page);
  return page.evaluate(ids => {
    const {meshes,loads}=window.__sharedSnapshot();
    return {loads,meshes:Object.fromEntries(ids.map(id=>[id,meshes[id]]))};
  }, inspected);
};

// Carry an anatomical landmark through the actual exported triangle that contains it.
function landmark(rest, posed, [x,y]) {
  const v = rest.sourceVertices, p = posed.sourceVertices;
  for (let i = 0; i < rest.indices.length; i += 3) {
    const [a,b,c] = rest.indices.slice(i,i+3).map(j => 2*j);
    const det = (v[b+1]-v[c+1])*(v[a]-v[c]) + (v[c]-v[b])*(v[a+1]-v[c+1]);
    if (Math.abs(det) < .0001) continue;
    const u = ((v[b+1]-v[c+1])*(x-v[c]) + (v[c]-v[b])*(y-v[c+1]))/det;
    const w = ((v[c+1]-v[a+1])*(x-v[c]) + (v[a]-v[c])*(y-v[c+1]))/det;
    if (Math.min(u,w,1-u-w) >= -.001)
      return [0,1].map(j => u*p[a+j]+w*p[b+j]+(1-u-w)*p[c+j]);
  }
  throw Error('Landmark outside exported palm mesh at ' + [x,y]);
}
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
const canvasPng = async page => Buffer.from(await page.locator('#avatar').evaluate(canvas => canvas.toDataURL().split(',')[1]),'base64');
const phases = Array.from({length:51},(_,i)=>i/50);
await mkdir(report,{recursive:true});
const browser = await chromium.launch({channel:'msedge',args:['--autoplay-policy=no-user-gesture-required']});
try {
  const page = await browser.newPage();
  if (process.env.G2C_CANDIDATE) {
    await page.route('**/generated/models/gesture-face/**', route => {
      const relative=new URL(route.request().url()).pathname.split('/gesture-face/')[1];
      return route.fulfill({path:'.cache/gesture-palm-candidate/'+relative});
    });
  }
  await page.goto('http://127.0.0.1:5187/shared-face.html?gesture=1&pose=palm');
  await page.waitForFunction(()=>window.__shared?.ready);
  let maxRadiusError=0, maxElbowDrift=0, maxPalmLengthChange=0, maxMirrorError=0;
  let maxUpperArmDrift=0, maxSupportingArmDrift=0, maxReverseError=0;
  const worst={};
  const record=(segment,error,side,t)=>{
    if(!worst[segment]||error>worst[segment].errorPx) worst[segment]={errorPx:error,side,t};
  };
  const angles=[];
  for (const side of [0,1]) {
    await page.selectOption('#gesture-side',String(side));
    const name=side?'GesturePalmUpLeft':'GesturePalmUpRight';
    const endpoint=await progress(page,1);
    const rest=mesh(endpoint,name);
    const inModel=([x,y])=>[(side?2*design.mirrorAxis-x:x)-design.coordinateOrigin[0],y];
    const elbow=inModel(registration.elbow), wrist=inModel(registration.wrist);
    const handPoint=([x,y])=>inModel([x+registration.handTranslation[0],y+registration.handTranslation[1]]);
    const knuckle=handPoint([721,811]), thumb=handPoint([748,763]);
    const shoulder=inModel(design.chest.shoulderJoint);
    const farShoulder=inModel([1383,821]), farElbow=inModel([1440,1295]), farWrist=inModel([1205,1305]);
    const length=distance(knuckle,thumb);
    const frames=[];
    for (const t of phases) {
      const snapshot=await progress(page,t), part=mesh(snapshot,name);
      assert.equal(snapshot.loads,1);
      assert.equal(part.opacity,1);
      assert.equal(mesh(snapshot,side?'GesturePalmUpRight':'GesturePalmUpLeft').opacity,0);
      for (const hidden of ['GestureCuff','GestureForearm','GestureindexHand','GesturechinHand']) {
        assert.equal(mesh(snapshot,hidden+(side?'Left':'')).opacity,0,hidden);
      }
      const center=landmark(rest,part,elbow), joint=landmark(rest,part,wrist);
      const k=landmark(rest,part,knuckle), tip=landmark(rest,part,thumb);
      const fixedPoint=(id,p)=>{
        const n=id+(side?'Left':'');
        return landmark(mesh(endpoint,n),mesh(snapshot,n),p);
      };
      const s=fixedPoint('GestureUpperSleeve',shoulder);
      const fs=fixedPoint('GesturePassiveShoulder',farShoulder);
      const fe=fixedPoint('GestureSupport',farElbow),fw=fixedPoint('GestureSupport',farWrist);
      record('shoulderToElbow',Math.abs(distance(s,center)-distance(shoulder,elbow)),side,t);
      record('supportShoulderToElbow',Math.abs(distance(fs,fe)-distance(farShoulder,farElbow)),side,t);
      record('supportElbowToWrist',Math.abs(distance(fe,fw)-distance(farElbow,farWrist)),side,t);
      record('elbowToWrist',Math.abs(distance(center,joint)-expectedLength),side,t);
      record('wristToKnuckle',Math.abs(distance(joint,k)-distance(wrist,knuckle)),side,t);
      record('thumbToKnuckle',Math.abs(distance(k,tip)-length),side,t);
      for(const [finger,base,end] of [
        ['thumb',[785,802],[747,764]],['index',[700,778],[651,733]],
        ['middle',[696,790],[627,736]],['ring',[687,797],[634,757]],['little',[685,814],[645,782]]
      ]) {
        const a=handPoint(base),b=handPoint(end);
        record(finger,Math.abs(distance(landmark(rest,part,a),landmark(rest,part,b))-distance(a,b)),side,t);
      }
      maxRadiusError=Math.max(maxRadiusError,Math.abs(distance(center,joint)-expectedLength));
      maxElbowDrift=Math.max(maxElbowDrift,distance(center,elbow));
      maxPalmLengthChange=Math.max(maxPalmLengthChange,Math.abs(distance(k,tip)-length));
      frames.push([center,joint,k,tip]);
      // Both upper arms and the supporting hand stay in the raised drawing.
      // Compare every exported vertex, including both ends of each fixed segment.
      for (const fixed of ['GestureUpperSleeve','GesturePassiveShoulder','GestureSupport']) {
        const id=fixed+(side?'Left':'');
        const a=mesh(snapshot,id), b=mesh(endpoint,id);
        assert.equal(a.opacity,1,id+' must remain visible');
        let drift=0;
        for(let j=0;j<a.sourceVertices.length;j+=2)
          drift=Math.max(drift,Math.hypot(a.sourceVertices[j]-b.sourceVertices[j],a.sourceVertices[j+1]-b.sourceVertices[j+1]));
        if(fixed==='GestureUpperSleeve') maxUpperArmDrift=Math.max(maxUpperArmDrift,drift);
        else maxSupportingArmDrift=Math.max(maxSupportingArmDrift,drift);
        record(fixed,drift,side,t);
      }
      if (side) for (let j=0;j<4;j++) {
        const a=angles[0][frames.length-1][j], b=frames.at(-1)[j];
        maxMirrorError=Math.max(maxMirrorError,distance([2*(design.mirrorAxis-design.coordinateOrigin[0])-a[0],a[1]],b));
      }
      if ([0,.5,1].includes(t)) await writeFile(report+'/'+(side?'left':'right')+'-'+t+'.png',await canvasPng(page));
    }
    const outward=frames[Math.round(.65*(phases.length-1))];
    assert.ok(distance(frames[0][1],outward[1])>55,'Expected outward elbow-driven presentation');
    assert.ok(distance(outward[1],frames.at(-1)[1])>15,'Expected a smaller settle');
    for(let j=phases.length-1;j>=0;j--) {
      const posed=mesh(await progress(page,phases[j]),name);
      const actual=[elbow,wrist,knuckle,thumb].map(p=>landmark(rest,posed,p));
      actual.forEach((p,i)=>{maxReverseError=Math.max(maxReverseError,distance(p,frames[j][i]));});
    }
    angles.push(frames);
  }
  assert.ok(maxElbowDrift<2,'Elbow drift '+maxElbowDrift);
  assert.ok(maxRadiusError<2,'Forearm length error '+maxRadiusError);
  assert.ok(maxPalmLengthChange<1,'Thumb-to-knuckle change '+maxPalmLengthChange);
  assert.ok(maxMirrorError<2,'Side mismatch '+maxMirrorError);
  assert.ok(Math.max(maxUpperArmDrift,maxSupportingArmDrift,maxReverseError)<.1,'Fixed arm or replay mismatch');
  for(const [name,measurement] of Object.entries(worst))
    assert.ok(measurement.errorPx<2,name+' '+JSON.stringify(measurement));
  for (const source of ['speaking_7','speaking_8']) {
    await page.locator('#reference-state').selectOption(source,{force:true});
    await page.waitForFunction(n=>window.__sharedReference?.ready && window.__sharedReference.source===n,source);
    await page.locator('#apply-reference').evaluate(b=>b.click());
    await frame(page);
    assert.equal(await page.locator('#gesture-target').inputValue(),'palm');
    await page.locator('#reference-mode').selectOption('overlay',{force:true});
    await page.locator('#stage').screenshot({path:report+'/'+source+'-overlay.png'});
  }
  await page.locator('#reference-mode').selectOption('model',{force:true});
  await progress(page,0);
  await page.locator('#audio').evaluate(a=>a.play());
  await page.locator('#gesture-motion').evaluate(b=>b.click());
  await page.waitForFunction(()=>window.__shared.audioDriven && window.__shared.values.ParamMouthOpenY>.1 &&
    window.__shared.values.GestureProgress>.01 && window.__shared.values.GestureProgress<1);
  await page.waitForFunction(()=>window.__shared.values.GestureProgress===1);
  await page.selectOption('#gesture-target','point');
  const point=await progress(page,1);
  assert.equal(point.loads,1);
  assert.equal(mesh(point,'GesturePalmUpRight').opacity,0);
  assert.equal(mesh(point,'GestureindexHand').opacity,1);
  const result={samplesPerSidePerDirection:phases.length,maxElbowDrift,maxRadiusError,maxPalmLengthChange,maxMirrorError,
    maxUpperArmDrift,maxSupportingArmDrift,maxReverseError,simultaneousSpeech:true,modelLoads:point.loads,worst};
  await writeFile(report+'/results.json',JSON.stringify(result,null,2)+'\n');
  console.log(result);
} finally {
  await browser.close();
}
