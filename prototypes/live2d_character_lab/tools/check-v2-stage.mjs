// Check the offline portrait at the three specified CSS widths. The 960px
// fixture explicitly widens the first column beyond the default split view.
import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const root='reports/v2-r25/';
const poses=Object.keys(JSON.parse(await readFile('models/v2-anatomy/pose-presets.json')));
const b=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
  const p=await b.newPage({offline:true});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto(pathToFileURL(resolve(root,'Sophia.html')).href);
  await p.waitForFunction(()=>{
    if(!window.v2Inspection)return false;
    const gl=document.querySelector('#native').getContext('webgl2'),one=new Uint8Array(4);
    gl.readPixels(350,700,1,1,gl.RGBA,gl.UNSIGNED_BYTE,one);
    return one[3]>200;
  });
  await p.evaluate(()=>window.v2Inspection.beginRecording('idle_listen_1'));
  const results=[];
  for(const [width,viewport,height] of [[320,340,680],[640,660,900],[960,1280,820]]){
    await p.setViewportSize({width:viewport,height});
    if(width===960)await p.evaluate(()=>document.querySelector('main').style.gridTemplateColumns='960px 1fr');
    const rows=await p.evaluate(poses=>{
      const v=window.v2Inspection,c=document.querySelector('#native');
      const gl=c.getContext('webgl2'),pixels=new Uint8Array(4*c.width*c.height);
      return poses.map(pose=>{
        v.setPoseInstant(pose);v.advance(0);
        gl.readPixels(0,0,c.width,c.height,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        let left=c.width,right=0,top=c.height;
        for(let y=0;y<c.height;y++)for(let x=0;x<c.width;x++){
          if(pixels[4*(y*c.width+x)+3]<64)continue;
          left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,c.height-1-y);
        }
        const r=c.getBoundingClientRect();
        return {pose,width:r.width,height:r.height,left,right,top};
      });
    },poses);
    for(const row of rows){
      assert.ok(Math.abs(row.width-width)<1 && Math.abs(row.height-width*9/7)<1);
      assert.ok(row.top>0 && row.left>0 && row.right<699 && row.right>row.left);
    }
    results.push(rows);
  }
  const sheet=await p.evaluate(()=>{
    const v=window.v2Inspection,c=document.querySelector('#native');
    const bg=document.querySelector('#bg'),frame=document.querySelector('#framing');
    const grid=document.createElement('canvas');grid.width=1080;grid.height=1432;
    const g=grid.getContext('2d');
    g.imageSmoothingQuality='high';
    const choices=['idle_listen_1','speaking_1','speaking_7','sending_1'];
    for(const [col,option] of Array.from(bg.options).entries()){
      bg.value=option.value;bg.dispatchEvent(new Event('change'));
      const x=col*270;
      g.fillStyle='#173b3c';g.fillRect(x,0,270,44);
      g.fillStyle='white';g.font='bold 16px Microsoft JhengHei';g.fillText(option.textContent,x+16,28);
      for(const [r,pose] of choices.entries()){
        const y=44+r*347;
        frame.value=r===0?'full':'portrait';frame.dispatchEvent(new Event('change'));
        v.setPoseInstant(pose);v.advance(0);
        g.fillStyle=getComputedStyle(c).backgroundColor;
        if(option.value==='bg-checker'){
          for(let i=0;i<23;i++)for(let j=0;j<29;j++){
            g.fillStyle=(i+j)%2?'#d8d8d8':'#b8b8b8';
            g.fillRect(x+i*12,y+j*12,12,12);
          }
        }else g.fillRect(x,y,270,347);
        g.drawImage(c,x,y,270,347);
      }
    }
    return grid.toDataURL('image/jpeg',.96).split(',')[1];
  });
  assert.deepEqual(errors,[]);
  await writeFile(root+'stage-backgrounds.jpg',Buffer.from(sheet,'base64'));
  await writeFile(root+'stage-check.json',JSON.stringify({browser:b.version(),results,errors},null,2)+'\n');
  console.log(results.length*poses.length,'stage extents verified');
}finally{await b.close()}
