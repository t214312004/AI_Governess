// Atlas registration for the hand cut directly from the complete character.
// Keep the five fingertips and the original palm intact. Only extend the
// straight forearm hidden inside the cuff to allow for changes of depth.
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
const base = new URL('../authoring/v2-anatomy/', import.meta.url);
const raw = await readFile(new URL('raw/sophia-full-turn-r5.png', base));
const release = await readFile(new URL('raw/sophia-full-release-r6.png', base));
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage();
  const profile = await readFile(new URL('raw/sophia-full-edge-r7.png',base));
  const edge = await page.evaluate(async data=>{
    const art=new Image();
    art.src='data:image/png;base64,'+data;
    await art.decode();
    if(art.width!==916||art.height!==1717)throw Error('Recalibrate Hand15 wrist');
    const c=document.createElement('canvas');
    const ctx=c.getContext('2d');
    c.width=352;c.height=1032;
    ctx.fillStyle='#d0cac4';ctx.fillRect(0,0,c.width,c.height);
    ctx.drawImage(art,222,250,88,258,0,0,c.width,c.height);
    const review=c.toDataURL().split(',')[1];
    c.width=94;c.height=492;
    ctx.translate(47,183);ctx.scale(-1.86,-1.86);ctx.translate(-265,-425);
    ctx.clip(new Path2D('M238 259H293V411L285 443V528H243V436Z'));
    ctx.drawImage(art,244,473,41,21,244,493,41,35);
    ctx.drawImage(art,238,259,55,235,238,259,55,235);
    return {review,part:c.toDataURL().split(',')[1]};
  },profile.toString('base64'));
  await writeFile(new URL('refs/edge-full-crop-4x.png',base),Buffer.from(edge.review,'base64'));
  await writeFile(new URL('parts/Hand15.png',base),Buffer.from(edge.part,'base64'));
  const packed = await page.evaluate(async data => {
    const img = new Image();
    img.src = 'data:image/png;base64,' + data;
    await img.decode();
    if (img.width !== 916 || img.height !== 1717) throw Error('Recalibrate Hand13 wrist');
    const tile = document.createElement('canvas');
    tile.width = 186;
    tile.height = 480;
    const ctx = tile.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    ctx.translate(56, 186);
    ctx.scale(-1.86, -1.86);
    ctx.translate(-266, -445);
    // Follow the inner half of the common ink line where hand touches jacket.
    ctx.clip(new Path2D('M199 290 H298 V396 L294 404 L294.5 416 L293 424 L289 439 L289 465 L292 504 V545 H245 V505 H232 V432 H199 Z'));
    ctx.drawImage(img, 244, 489, 49, 13, 244, 501, 49, 44);
    ctx.drawImage(img, 199, 290, 100, 213, 199, 290, 100, 213);
    return tile.toDataURL().split(',')[1];
  }, raw.toString('base64'));
  await writeFile(new URL('parts/Hand13.png', base), Buffer.from(packed, 'base64'));
  // The folded fingers overlap the shoulder. Trace along the ink and
  // keep both triangular openings between the fingers transparent.
  const result = await page.evaluate(async data => {
    const img = new Image();
    img.src = 'data:image/png;base64,' + data;
    await img.decode();
    if (img.width !== 916 || img.height !== 1717) throw Error('Recalibrate Hand14 wrist');
    const tile = document.createElement('canvas');
    tile.width = 206;
    tile.height = 472;
    const ctx = tile.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    ctx.translate(133, 187);
    ctx.scale(-1.86, -1.86);
    ctx.translate(-284, -459);
    ctx.save();
    ctx.translate(232,305);
    ctx.scale(.25,.25);
    ctx.clip(new Path2D(
      'M32 0H370V180L328 216Q421 232 420 289L429 308L427 312Q441 329 436 359'+
      'Q469 389 425 450Q415 455 400 436L388 449Q370 482 357 530Q340 588 291 637'+
      'Q277 702 279 822V960H72L91 819L63 765V186Z'+
      ' M294 349L348 279L364 285Z M344 396L392 344L403 350Z'), 'evenodd');
    ctx.scale(4,4);
    ctx.translate(-232,-305);
    ctx.drawImage(img, 253, 313, 94, 195, 253, 313, 94, 195);
    ctx.drawImage(img, 253, 494, 56, 14, 253, 507, 56, 53);
    ctx.restore();
    return tile.toDataURL().split(',')[1];
  }, release.toString('base64'));
  await writeFile(new URL('parts/Hand14.png', base), Buffer.from(result, 'base64'));
} finally {
  await browser.close();
}
