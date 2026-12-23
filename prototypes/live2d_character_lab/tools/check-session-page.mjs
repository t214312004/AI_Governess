import {chromium} from 'playwright';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const b=await chromium.launch({channel:'msedge',args:['--mute-audio']});
try{
const p=await b.newPage({viewport:{width:1240,height:870},offline:true});
const errors=[];
p.on('pageerror',e=>errors.push(String(e)));p.on('requestfailed',r=>{if(!r.url().includes('.mp4'))errors.push(r.url())});
await p.goto(pathToFileURL(process.argv[2]||'reports/v2-r25/session/index.html').href);
await p.waitForFunction(()=>document.querySelector('video').readyState>=2);
await p.click('#play');
await p.waitForFunction(()=>document.querySelector('video').currentTime>.35);
await p.click('#play');
for(let n=0;n<7;n++){
 await p.locator('#chapters button').nth(n).click();
 await p.waitForFunction(()=>{let v=document.querySelector('video'),img=document.querySelector('#art');return !v.seeking&&img.complete&&img.naturalWidth===2236});
 console.log(await p.locator('#source').innerText());
}
await p.locator('#chapters button').nth(3).click();
await p.waitForFunction(()=>!document.querySelector('video').seeking);

await p.click('#match');
const before=await p.locator('#clock').innerText();
await p.click('#next');
await p.waitForFunction(()=>!document.querySelector('video').seeking);
const after=await p.locator('#clock').innerText();
console.log(before,after);
assert.equal(+before.split('#')[1]+1,+after.split('#')[1]);
await p.click('#prev');
await p.waitForFunction(()=>!document.querySelector('video').seeking);

await p.fill('#note','test');
await p.click('#add');
const [dl]=await Promise.all([p.waitForEvent('download'),p.click('#save')]);
const obj=JSON.parse(fs.readFileSync(await dl.path(),'utf8'));
assert.equal(obj.records[0].frame,+before.split('#')[1]);
assert.equal(obj.records[0].note,'test');
assert.equal(obj.sha256,JSON.parse(fs.readFileSync('reports/v2-r25/session/native.json')).sha256);
assert.deepEqual(errors,[]);
} finally{await b.close()}
