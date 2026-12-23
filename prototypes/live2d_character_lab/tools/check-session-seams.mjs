import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--mute-audio']});
try {
const p=await browser.newPage({viewport:{width:1420,height:870},offline:true});
await p.goto(pathToFileURL('reports/v2-r25/session/index.html').href);
await p.waitForFunction(()=>document.querySelector('video').readyState>=2);
for(const [set,starts] of [[0,[2.42,6.02,9.03]],[1,[12.20,15.50,19.32]],[2,[22.02,26.72,32.02]]]){
 await p.evaluate(async starts=>{
  const v=document.querySelector('video');
  document.querySelector('main').style.display='none';
  const container=document.querySelector('article')||document.body.appendChild(document.createElement('article'));
  container.replaceChildren();
  container.style='display:grid;grid-template-columns:repeat(5,1fr);gap:3px;';
  for(const start of starts) for(const offset of [.09,.23,.37,.51,.69]){
   const time=start+offset;
   await new Promise(done=>{v.onseeked=done;v.currentTime=time});
   const block=document.createElement('div');container.appendChild(block);
   block.style='position:relative';
   const c=document.createElement('canvas');c.width=280;c.height=278;
   c.getContext('2d').drawImage(v,301,341,699,694,0,0,c.width,c.height);
   block.appendChild(c);
   const num=document.createElement('small');num.textContent=time.toFixed(2);
   num.style='position:absolute;top:0;right:0;padding:0 5px;background:#fffd';block.appendChild(num);
  }
 },starts);
 await p.screenshot({path:'reports/v2-r25/session/seams-'+set+'.png'});
}
}finally{await browser.close()}
