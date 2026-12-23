import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';

const out = new URL('../reports/transition-study/calibration/', import.meta.url);
await mkdir(out, {recursive:true});
const browser = await chromium.launch({channel:'msedge'});
try {
  const page = await browser.newPage({viewport:{width:1120,height:890}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('http://127.0.0.1:5187/transitions.html');
  await page.waitForLoadState('networkidle');
  // Keep the original two-piece contact study comparable across sleeve revisions.
  await page.uncheck('#sleeve');await page.check('#bones');
  await page.clock.install();
  await page.clock.pauseAt(new Date(Date.now()+1000));
  const times = [0,100,280,510,1260];
  const rows = [];
  for (const [from,to] of [['sending_1','speaking_3'],['speaking_3','sending_1']]) {
    await page.selectOption('#from',from);
    await page.click('#reset');
    await page.selectOption('#to',to);
    await page.clock.runFor(20);
    const row = [];
    for (const [index,time] of times.entries()) {
      if (index===1) await page.click('#play');
      if (index>0) await page.clock.runFor(time-times[index-1]);
      row.push(await page.locator('#stage').evaluate(canvas => {
        const crop = document.createElement('canvas');
        crop.width=192; crop.height=128;
        crop.getContext('2d').drawImage(canvas,90,310,192,128,0,0,192,128);
        return crop.toDataURL();
      }));
    }
    assert.notEqual(row[0],row[2],'The elbow should move clear of the fist');
    rows.push(row);
  }
  const data = await page.evaluate(async ({rows,times}) => {
    const sheet = document.createElement('canvas');
    sheet.width=1320; sheet.height=410;
    const ctx=sheet.getContext('2d');
    ctx.fillStyle='#f0ede8';ctx.fillRect(0,0,sheet.width,sheet.height);
    ctx.fillStyle='#303030';ctx.font='16px Microsoft JhengHei, sans-serif';
    for(const [r,row] of rows.entries()) {
      for(const [i,src] of row.entries()) {
        const img=new Image();img.src=src;await img.decode();
        const x=i*264+4,y=r*205;
        ctx.fillText((r?'腰前到托肘':'托肘到腰前')+'　'+times[i]+' ms',x,y+21);
        ctx.drawImage(img,x,y+29,256,171);
      }
    }
    return sheet.toDataURL('image/jpeg',.96);
  }, {rows,times});
  await writeFile(new URL('fist-contacts.jpg',out),Buffer.from(data.split(',')[1],'base64'));
  await page.screenshot({path:fileURLToPath(new URL('player.png',out))});
  assert.deepEqual(errors,[]);
} finally {
  await browser.close();
}
