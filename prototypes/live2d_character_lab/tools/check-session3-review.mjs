import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';

const root=process.argv.includes('--stage4')?'reports/v2-r25/session4/':'reports/v2-r25/session3/';
const headless=!process.argv.includes('--window');
const browser=await chromium.launch({channel:'msedge',headless,args:['--mute-audio']});
try{
 const page=await browser.newPage({offline:true,viewport:{width:1370,height:1050}});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto(pathToFileURL(root+'index.html').href);
 await page.waitForFunction(()=>v.readyState>=4);
 const stats=await page.evaluate(async()=>{
   const video=document.querySelector('video');
   const start=performance.now();
   await video.play();
   await new Promise(done=>video.addEventListener('ended',done,{once:true}));
   const q=video.getVideoPlaybackQuality();
   return {seconds:(performance.now()-start)/1000,duration:video.duration,
           rate:video.playbackRate,total:q.totalVideoFrames,dropped:q.droppedVideoFrames,
           width:video.videoWidth,height:video.videoHeight};
 });
 assert.ok(stats.rate===1&&Math.abs(stats.duration-7.68)<.05&&stats.width===1920);
 for(const [id,section] of [['roll',0],['chin',1]]){
   await page.click('#'+id);
   await page.waitForFunction(i=>section===i&&!v.paused&&!v.seeking,section);
   await page.click('#next');
   await page.waitForFunction(()=>!document.querySelector('#zoom').hidden);
   await page.click('#prev');
   await page.fill('#note','QA '+id);
   await page.click('#mark');
   await page.click('#resume');
   await page.waitForFunction(()=>!showing&&!v.paused);
 }
 for(const [id,side] of [['left',1],['right',2],['both',0]]){
   await page.click('#'+id);
   await page.waitForFunction(i=>mode===i&&v.readyState>=2&&!v.paused&&!v.seeking,side);
 }
 const download=page.waitForEvent('download');
 await page.click('#save');
 const marks=JSON.parse(await readFile(await (await download).path(),'utf8'));
 assert.deepEqual(marks.bookmarks.map(b=>b.section),[1,2]);
 assert.equal(marks.sha256.length,2);
 assert.deepEqual(errors,[]);
 stats.test='Offline Edge playback and controls, browser muted';
 stats.headless=headless;
 stats.markers=marks.bookmarks.length;
 stats.errors=errors;
 console.log(stats);
 await writeFile(root+(headless?'playback.json':'window-playback.json'),JSON.stringify(stats,null,2));
}finally{await browser.close()}
