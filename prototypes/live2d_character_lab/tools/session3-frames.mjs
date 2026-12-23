// Print frames at the native VFR clock using Edge. Reject mismatched decoded timestamps.
import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
import {copyFile,readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';

const stage4=process.argv.includes('--stage4');
const version=stage4?'session4':'session3';
const root='reports/v2-r25/', out=root+version+'/', cache='.cache/r25-'+version+'/';
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
try{
 const p=await browser.newPage({offline:true,viewport:{width:1680,height:1330}});
 if(stage4){
   const page=(await readFile('tools/session3-review.html','utf8'))
     .replaceAll('../session/','../session3/').replaceAll('stage3','stage4')
     .replaceAll('r25-session-3','r25-session-4').replace('R25.03','R25.04')
     .replaceAll('第三階段','第四階段').replaceAll('第二階段','第三階段')
     .replace('翻掌與收手　動作對照','指節接觸　收拳對照')
     .replace('第二、三階段端點','第三、四階段端點')
     .replace('19.55–19.75 s　看畫面左手四指的彎曲，再看另一手接觸的時間。','19.71–20.01 s　觀察畫面左手的指尖、拇指接觸與收拳。第三階段原片第 597–598 格在此區間內。')
     .replace(/<p>第四階段原片.*?<\/p>/,'<p>兩側各保留 231 格，第四階段英文收口 +106.2 ms。未改動聲畫時鐘。<a href="native-check.json">同步量測</a></p>')
     .replace(/<p>正式對話視窗.*?<\/p>/,'<p>第三階段已完成 30 分鐘前景測試。第四階段沿用渲染流程，另測指節位移與腕部接合。<a href="wrist.png">腕點疊圖</a></p>')
     .replace('<b>逐格圖</b>','<a href="contact.png"><b>590–601 格放大</b></a>　<b>逐格圖</b>')
     .replace('284,375,592,592','...(section?[389,448,379,379]:[284,375,592,592])');
   await writeFile(out+'index.html',page);
 }else await copyFile('tools/session3-review.html',out+'index.html');
 await copyFile(root+'session/background.png',out+'background.png');
 await p.goto(pathToFileURL(out+'index.html').href);
 await p.evaluate(flag=>window.four=flag,stage4);
 const header=await p.evaluate(()=>{
   const c=document.createElement('canvas');c.width=1920;c.height=56;
   const g=c.getContext('2d');g.fillStyle='#142035';g.fillRect(0,0,1920,56);
   g.font='bold 25px Segoe UI,Microsoft JhengHei';
   for(const i of [0,1]){
     g.fillStyle=i?'#93ecd8':'#f5ce94';
     const names=four?['A     第三階段     /     原版','B     第四階段     /     修訂']:['A     第二階段     /     原版','B     第三階段     /     修訂'];
     g.fillText(names[i],32+960*i,37);
     g.fillStyle='#d2dae7';g.fillText('SOPHIA   ·   r25    /    1×',675+960*i,37);
   }
   return Array.from(g.getImageData(0,0,1920,56).data).filter((_,i)=>i%4!==3);
 });
 await writeFile(cache+'header.rgb',Buffer.from(header));
 const counts=await p.evaluate(async()=>{
   document.querySelector('main').hidden=true;
   const c=window.pageCanvas=document.createElement('canvas');
   document.body.style='margin:0;background:#f5f1ea';
   document.body.prepend(c);
   for(const m of hidden){
     document.body.append(m);m.style='position:fixed;top:0;left:0;width:80px;height:50px;opacity:.001';
   }
   window.errors=[];
   window.getFrame=async (i,n)=>{
     const m=hidden[i];
     if(m.dataset.index!==String(n)){
       const stamp=at(i,n);
       await seek(m,(stamp+at(i,n+1))/2);
       await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
       m.dataset.index=n;
       if(m.dataset.pts!==undefined)errors.push(Math.abs(+m.dataset.pts-stamp));
     }
     return m;
   };
   for(const m of hidden){
     const cb=(_,info)=>{m.dataset.pts=info.mediaTime;m.requestVideoFrameCallback(cb)};
     m.requestVideoFrameCallback(cb);
   }
   return take.groups.map(g=>g.length)
 });
 const save=async name=>{
   // Local video files have opaque origins. Capture the rendered sheet through
   // Edge's screenshot API without disabling the browser's origin protection.
   await p.locator('body > canvas').screenshot({path:out+name+'.png',style:'video{opacity:0!important}'});
 };
 for(const [idx,count] of counts.entries())for(let start=0;start<count;start+=12){
   await p.evaluate(async({idx,start})=>{
     const items=take.groups[idx].slice(start,start+12);
     const c=pageCanvas,g=c.getContext('2d');
     c.width=1680;c.height=94+Math.ceil(items.length/3)*306;
     g.fillStyle='#eeeae1';g.fillRect(0,0,c.width,c.height);
     g.fillStyle='#142035';g.fillRect(0,0,c.width,74);
     g.fillStyle='#fff';g.font='bold 26px Microsoft JhengHei';
     g.fillText(idx?'02    攤掌 → 雙手托腮':'01    扶胸 → 攤掌',24,47);
     g.font='20px Microsoft JhengHei';
     g.fillText((four?'A  第三階段       B  第四階段':'A  第二階段       B  第三階段')+'       /       原片格號與時間（秒）       /       由左至右',740,46);
     for(const [j,row] of items.entries()){
       const x=12+j%3*556,y=87+Math.floor(j/3)*306;
       const views=await Promise.all(row.map((k,i)=>getFrame(i,k)));
       for(const [i,m] of views.entries()){
         const dx=x+269*i;
         g.fillStyle=i?'#155d55':'#714727';g.fillRect(dx,y,268,31);
         g.fillStyle='white';g.font='bold 18px Consolas';
         g.fillText((i?'B':'A')+'   #'+row[i]+'    '+at(i,row[i]).toFixed(4)+' s',dx+12,y+22);
         g.drawImage(m,295,396,528,528,dx,y+31,268,268);
       }
     }
   },{idx,start});
   await save((idx?'chin':'roll')+'-'+(start/12+1));
 }
 if(stage4){
   await p.evaluate(async()=>{
     const c=pageCanvas,g=c.getContext('2d');
     c.width=1728;c.height=1392;
     g.fillStyle='#efede6';g.fillRect(0,0,c.width,c.height);
     g.fillStyle='#142035';g.fillRect(0,0,c.width,72);
     g.fillStyle='white';g.font='bold 26px Microsoft JhengHei';
     g.fillText('收拳    /    指節接觸與拇指疊合',24,46);
     g.font='21px Microsoft JhengHei';g.fillText('A    第三階段        B    第四階段        /        原片格號與時間（秒）',960,46);
     for(let j=0;j<12;j++){
       const row=take.groups[1].find(([k])=>k===590+j);
       const views=await Promise.all(row.map((k,i)=>getFrame(i,k)));
       for(const [i,m] of views.entries()){
         const x=j%3*574+10+i*280, y=84+Math.floor(j/3)*326;
         g.fillStyle=i?'#155d55':'#714727';g.fillRect(x,y,279,34);
         g.fillStyle='white';g.font='bold 19px Consolas';
         g.fillText((i?'B':'A')+'   #'+row[i]+'    '+at(i,row[i]).toFixed(4)+' s',x+14,y+24);
         g.drawImage(m,444,457,270,270,x,y+34,279,279);
       }
     }
   });
   await save('contact');
 }
 await p.evaluate(async()=>{
   const c=pageCanvas,g=c.getContext('2d');
   c.width=1440;c.height=1554;
   g.fillStyle='#142035';g.fillRect(0,0,c.width,c.height);
   const load=async src=>{const im=new Image();im.src=src;await im.decode();return im};
   const bg=await load('background.png');
   const scale=1074/1909,left=25+(1277-2109*scale)/2,top=103;
   const frames=[['speaking_3',14.5],['speaking_7',17.8],['hot_listen_1',20.7]];
   for(const [row,[name,t]] of frames.entries()){
     const y=518*row;
     for(const [i,label] of ['原畫   /   '+name,four?'A    第三階段':'A    第二階段',four?'B    第四階段':'B    第三階段'].entries()){
       const x=i*480;
       g.fillStyle=['white','#ffda9d','#99ebd5'][i];
       g.font='bold 22px Segoe UI,Microsoft JhengHei';
       if(i===0){
         g.fillText(label,14,y+32);
         const fg=await load('../review-references/'+name+'.png');
         const sx=(218-left)/scale,sy=(194-top)/scale,w=880/scale;
         g.drawImage(bg,sx,sy,w,w,x+4,y+46,470,470);
         g.drawImage(fg,sx+64,sy-42,w,w,x+4,y+46,470,470);
       } else {
         const n=take.times[i-1].findLastIndex(v=>v<=t);
         const m=await getFrame(i-1,n);
         g.fillText(label+'    /    '+at(i-1,n).toFixed(3)+' s',x+14,y+32);
         g.drawImage(m,218,194,880,880,x+4,y+46,470,470);
       }
     }
   }
 });
 await save('endpoints');
 const errors=await p.evaluate(()=>errors);
 console.log({counts,checks:errors.length,maxError:Math.max(...errors)});
 assert.ok(errors.length>=counts.reduce((a,b)=>a+b,0));
 assert.ok(Math.max(...errors)<.002);
 await writeFile(out+'sheets.json',JSON.stringify({counts,checks:errors.length,maxPtsErrorSeconds:Math.max(...errors)},null,2));
} finally {await browser.close()}
