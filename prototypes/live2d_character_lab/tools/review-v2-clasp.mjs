// Synchronized half-speed playback of all twelve paths involving the clasp.
import {chromium} from 'playwright';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const folder='.cache/r25-clasp-film/';
await mkdir(folder,{recursive:true});
const read=async name=>JSON.parse(await readFile(name,'utf8'));
const shots=await read('.cache/v2-all-frames/manifest.json');
assert.deepEqual(shots,await read('.cache/v2-r24-snapshot/.cache/v2-all-frames/manifest.json'));
const poses=await read('models/v2-anatomy/pose-presets.json');
const paths=new Set();
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  await page.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/reports/v2-r24/review.html');
  await page.evaluate(async()=>{
    const videos=await Promise.all(['r24','r25'].map(async version=>{
      const v=document.createElement('video');
      v.muted=true;v.src=URL.createObjectURL(await (await fetch('../v2-'+version+'/all-42.mp4')).blob());
      await new Promise((r,e)=>{v.onloadedmetadata=r;v.onerror=e});
      return v;
    }));
    const c=document.createElement('canvas'),g=c.getContext('2d');
    c.width=1280;c.height=800;
    window.frame=async({i,label,index,total})=>{
      await Promise.all(videos.map(v=>new Promise((r,e)=>{
        v.onseeked=r;v.onerror=e;v.currentTime=(i+.35)/24;
      })));
      g.fillStyle='#f6f3ee';g.fillRect(0,0,1280,800);
      const text=(s,x,y,font,color)=>{g.font=font;g.fillStyle=color;g.fillText(s,x,y)};
      const title='bold 25px Microsoft JhengHei, sans-serif';
      text('腕線與肘部　／　'+label,24,45,title,'#233e48');
      g.textAlign='right';
      text('0.5×   /   #'+String(i).padStart(3,'0'),1256,45,'bold 23px Consolas','#11665f');
      g.textAlign='left';
      for(const [j,v] of videos.entries()){
        const x=24+j*624;
        g.fillStyle=j?'#13665f':'#324951';g.fillRect(x,70,608,49);
        text(j?'r25　修正後':'r24　修正前',x+19,103,title,'white');
        g.drawImage(v,108,234,480,518,x,119,608,656);
      }
      g.fillStyle='#cbd5d0';g.fillRect(24,781,1232,5);
      g.fillStyle='#148278';g.fillRect(24,781,1232*index/total,5);
      return c.toDataURL().split(',')[1];
    };
  });
  // Loop at outstretched palms. Start with the marked return from the chest.
  const seq=[...Array.from({length:50},(_,i)=>224+i),
             ...Array.from({length:26},(_,i)=>930+i),...Array.from({length:224},(_,i)=>i)];
  const manifest=[];
  for(const [index,i] of seq.entries()){
    const parts=shots[i].label.split(' -> ');
    if(parts.length===2){
      assert.ok(parts.includes('idle_listen_1'));
      paths.add(shots[i].label);
    }
    const label=parts.map(k=>poses[k].label).join('  →  ');
    const png=await page.evaluate(args=>window.frame(args),
      {index:index+1,total:seq.length,i,label});
    const file='compare-'+i+'.png';
    await writeFile(folder+file,Buffer.from(png,'base64'));
    const repeats=i===248?18:parts[0]==='idle_listen_1' && parts.length===1 && i%2===0?3:1;
    for(let j=0;j<repeats;j++)manifest.push({file,label,source:i});
  }
  assert.equal(paths.size,12);
  await writeFile(folder+'manifest.json',JSON.stringify(manifest,null,2));
  console.log(paths.size,manifest.length);
}finally{await browser.close()}
