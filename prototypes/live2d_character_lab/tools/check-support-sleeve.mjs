import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const out=new URL('../reports/transition-study/calibration/',import.meta.url);
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:5187/transitions.html');
  await page.waitForFunction(()=>!document.querySelector('#zoom').hidden && document.querySelector('#detail').getContext('2d').getImageData(305,280,1,1).data[3]>0);
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const names={sending_1:'托腮',speaking_3:'靠胸',speaking_1:'舉食指'};
  const endpoints=[], animation=[], routes=[];
  for(const from of Object.keys(names)) {
    await page.selectOption('#from',from);await page.click('#reset');await page.selectOption('#to',from);
    await page.clock.runFor(32);
    const endpoint=await page.locator('#detail').evaluate(c=>{
      const {data}=c.getContext('2d').getImageData(0,0,840,690);
      const edge=(start,y)=>{
        for(let x=419;x>=0;x--){
          const n=((y-710)*840+x+start)*4;
          if(Math.max(Math.abs(data[n]-234),Math.abs(data[n+1]-230),Math.abs(data[n+2]-223))>35) return x+1100;
        }
        throw Error('Missing sleeve outline at '+y);
      };
      const rows=[];
      for(let y=820;y<=1280;y++) rows.push({y,trial:edge(0,y),source:edge(420,y)});
      const worst=rows.reduce((a,b)=>Math.abs(a.trial-a.source)>Math.abs(b.trial-b.source)?a:b);
      return {image:c.toDataURL(),worst,meanAbsPx:rows.reduce((sum,r)=>sum+Math.abs(r.trial-r.source),0)/rows.length};
    });
    endpoints.push({pose:from,...endpoint});
    for(const to of Object.keys(names).filter(k=>k!==from)) {
      await page.click('#reset');await page.selectOption('#to',to);
      await page.clock.runFor(32);await page.click('#play');
      const strips=[];
      for(let step=0;step<=24;step++){
        await page.clock.runFor(step?50:0);
        if(step===24) assert.equal(await page.locator('#status').textContent(),'已定位');
        const sample=await page.locator('#detail').evaluate((c,save)=>{
          const {data}=c.getContext('2d').getImageData(0,0,420,690);
          const edge=[];
          for(let y=850;y<=1240;y+=5){
            let x=419;
            while(x>=0){
              const n=((y-710)*420+x)*4;
              if(Math.max(Math.abs(data[n]-234),Math.abs(data[n+1]-230),Math.abs(data[n+2]-223))>35) break;
              x--;
            }
            if(x<100) throw Error('Lost shoulder or elbow at '+y);
            edge.push(x);
          }
          const frame=document.createElement('canvas');frame.width=420;frame.height=690;
          if(save) frame.getContext('2d').drawImage(c,0,0);
          return {edge,image:save?frame.toDataURL():null};
        }, from==='sending_1' && to==='speaking_3' && [0,4,8,12,24].includes(step));
        strips.push(sample.edge);
        if(sample.image) animation.push({label:(step*50)+' ms',image:sample.image});
      }
      let maxStepPx=0;
      for(let i=1;i<strips.length;i++){
        maxStepPx=Math.max(maxStepPx,...strips[i].map((x,j)=>Math.abs(x-strips[i-1][j])));
      }
      routes.push({from,to,samples:strips.length,maxStepPx});
    }
  }
  const sheet=await page.evaluate(async ({endpoints,animation})=>{
    const c=document.createElement('canvas');c.width=1470;c.height=884;
    const ctx=c.getContext('2d');ctx.fillStyle='#f2efeb';ctx.fillRect(0,0,c.width,c.height);
    ctx.font='20px Microsoft JhengHei, sans-serif';ctx.fillStyle='#383532';
    async function cell(src,x,y,w,h,title){
      const img=new Image();img.src=src;await img.decode();
      ctx.fillText(title,x,y+22);ctx.drawImage(img,x,y+32,w,h);
    }
    for(const [i,p] of endpoints.entries()) await cell(p.image,i*490,0,483,397,p.label+'　試裝 ／ 原畫');
    for(const [i,p] of animation.entries()) await cell(p.image,i*294,446,245,402,'托腮到靠胸　'+p.label);
    return c.toDataURL('image/jpeg',.95);
  },{endpoints:endpoints.map(e=>({...e,label:names[e.pose]})),animation});
  const summary={rowRange:[820,1280],sampleIntervalMs:50,endpoints:endpoints.map(({image,...rest})=>rest),routes};
  assert.ok(endpoints.find(p=>p.pose==='speaking_3').meanAbsPx<3,'Rest sleeve should match its original silhouette');
  assert.deepEqual(errors,[]);
  await writeFile(new URL('left-sleeve.jpg',out),Buffer.from(sheet.split(',')[1],'base64'));
  await writeFile(new URL('left-sleeve.json',out),JSON.stringify(summary,null,2)+'\n');
  console.log(JSON.stringify(summary));
} finally {
  await browser.close();
}
