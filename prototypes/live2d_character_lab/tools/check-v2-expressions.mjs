// Compare the same nine combinations without changing the model or textures.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const reports='reports/v2-r25/';
const hash=async path=>createHash('sha256').update(await readFile(path)).digest('hex');
const pkg=JSON.parse(await readFile(reports+'package-check.json','utf8'));
const errors=[];
const browser=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
  const p=await browser.newPage();
  p.on('pageerror',err=>errors.push(err.message));
  await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
  await p.waitForFunction(()=>window.v2Inspection);
  await p.waitForFunction(()=>{
    const gl=document.querySelector('#native').getContext('webgl2'),pix=new Uint8Array(4);
    gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pix);
    return pix[3]>200;
  });
  const {sheet,tests}=await p.evaluate(()=>{
    const v=window.v2Inspection, raw=document.querySelector('#native');
    const select=document.querySelector('#expression');
    const poses=['sending_1','speaking_1','speaking_7'];
    const styles=['smile','intent','curious'];
    const sheet=document.createElement('canvas');
    sheet.width=1080;sheet.height=1218;
    const g=sheet.getContext('2d');
    g.imageSmoothingQuality='high';
    g.fillStyle='#f8f6f1';g.fillRect(0,0,1080,1218);
    g.fillStyle='#163e3d';g.fillRect(0,0,1080,62);
    g.font='bold 23px Microsoft JhengHei, sans-serif';g.textAlign='center';
    g.fillStyle='#fff';
    for(const [j,title] of ['微笑','專注','疑問'].entries())g.fillText(title,180+j*360,40);
    const tests=[];
    for(const [r,pose] of poses.entries())for(const [c,style] of styles.entries()){
      const change=name=>{select.value=name;select.dispatchEvent(new Event('change'))};
      v.beginRecording(pose);
      change(style);
      for(let i=0;i<18;i++)v.advance(1/24);
      const {params,loads}=v.snapshot();
      const arms=Object.fromEntries(Object.entries(params).filter(([k])=>k.startsWith('ParamArm')));
      const face=Object.fromEntries(Object.entries(params).filter(([k])=>/^Param(Eye|Brow|Angle|Mouth|Head)/.test(k)));
      tests.push({pose,style,face,arms,loads});
      const x=c*360+4,y=r*384+68;
      g.fillStyle='#eae6de';g.fillRect(x,y,352,376);
      g.drawImage(raw,65,12,550,587,x,y,352,376);
      if(g.getImageData(x+170,y+108,24,24).data.every((n,i)=>i%4!==1 || n>215))
        throw Error('No eyes rendered in '+pose+' / '+style);
      change('auto');
      for(let i=0;i<12;i++)v.advance(1/24);
    }
    return {tests,sheet:sheet.toDataURL('image/jpeg',.96).split(',')[1]};
  });
  for(let i=0;i<9;i+=3){
    const group=tests.slice(i,i+3);
    for(const t of group){
      assert.equal(t.loads,1);
      assert.equal(t.face.ParamMouthOpenY,0);
      assert.deepEqual(t.arms,group[0].arms);
    }
    assert.equal(new Set(group.map(t=>t.face.ParamBrowRY)).size,3);
  }
  // The reference picker must restore the authored pose even mid-fade.
  await p.selectOption('#expression','smile');
  await p.selectOption('#frame','sending_5');
  assert.equal(await p.inputValue('#expression'),'auto');
  assert.deepEqual(errors,[]);
  for(const [file,sha] of Object.entries(pkg.files)){
    if(file.endsWith('.moc3') || file.endsWith('.png'))assert.equal(await hash('models/v2-anatomy/'+file),sha);
  }
  await writeFile(reports+'expression-grid.jpg',Buffer.from(sheet,'base64'));
  await writeFile(reports+'expression-grid.json',JSON.stringify({moc3:pkg.moc3_sha256,tests,errors},null,2)+'\n');
  console.log('Nine expressive combinations, identical arm parameters, reference reset OK');
}finally{await browser.close()}
