// Compare the marked clasp in the final movies and all six returns to idle.
import { chromium } from 'playwright';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';

const out='reports/v2-r25/';
const frames=JSON.parse(await readFile('.cache/v2-all-frames/manifest.json','utf8'));
const stills=frames.flatMap(({label},i)=>label==='idle_listen_1' &&
  frames[i-1]?.label===label && frames[i-2]?.label===label && frames[i-3]?.label!==label ? [i] : []);
assert.deepEqual(stills,[2,54,102,148,200,248,954]);
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage({viewport:{width:1280,height:940}});
  await page.goto(pathToFileURL(resolve(out+'review.html')).href);
  await page.evaluate(async stills=>{
    const canvas=document.createElement('canvas'),g=canvas.getContext('2d');
    canvas.width=1264;canvas.height=809;
    g.fillStyle='#f6f2ec';g.fillRect(0,0,canvas.width,canvas.height);
    function bar(x,y,w,t,accent=false){
      g.fillStyle=accent?'#10665e':'#263f4a';g.fillRect(x,y,w,34);
      g.fillStyle='white';g.font='bold 17px Microsoft JhengHei, sans-serif';g.fillText(t,x+13,y+23);
    }
    function seek(v,n){
      return new Promise((r,e)=>{v.onseeked=r;v.onerror=e;v.currentTime=(n+.4)/24});
    }
    const ref=new Image();ref.src='review-references/idle_listen_1.png';await ref.decode();
    const box=[163,474,308,224];
    bar(844,12,408,'參考原畫　／　idle_listen_1');
    g.drawImage(ref,342+box[0]*2.2,38+box[1]*2.2,box[2]*2.2,box[3]*2.2,844,46,408,297);
    for(const [j,version] of ['r24','r25'].entries()){
      const v=document.createElement('video');v.muted=true;
      v.src='../v2-'+version+'/all-42.mp4';
      await new Promise((r,e)=>{v.onloadedmetadata=r;v.onerror=e});
      await seek(v,248);
      const x=12+416*j;
      bar(x,12,408,version+'　待機交握　／　第 248 格',j===1);
      g.drawImage(v,...box,x,46,408,297);
      if(!j)continue;
      for(const [i,n] of [...stills,254].entries()){
        await seek(v,n);
        const x=12+312*(i%4),y=355+224*Math.floor(i/4);
        bar(x,y,304,'#'+n+'　'+(i===7?'開始攤掌':(i===0?'起始待機':'回到待機')),n===248);
        g.drawImage(v,174,495,268,163,x,y+34,304,185);
      }
    }
    document.body.replaceChildren(canvas);
    canvas.id='evidence';document.body.style='margin:0;padding:0';
  },stills);
  await page.locator('#evidence').screenshot({path:out+'marks.png'});
}finally{await browser.close()}
