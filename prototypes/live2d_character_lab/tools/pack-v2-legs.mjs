// All right/left labels are anatomical. Register every cut from the same
// full illustration. Keep the original edge pixels on the skirt and shoes.
import {chromium} from 'playwright';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
const dir=new URL('../authoring/v2-anatomy/',import.meta.url);
const raw=await readFile(new URL('raw/sophia-full-turn-r5.png',dir));
await mkdir(new URL('../../.cache/v2-anatomy-envelopes/',dir),{recursive:true});
const browser=await chromium.launch({channel:'msedge'});
try {
  const page=await browser.newPage();
  // Reuse the visible ear from the supplied listening artwork. Crop only
  // the pinna, its stud and a narrow strip of hair, excluding the fingers.
  const ear=await page.evaluate(async png=>{
    const a=new Image();a.src='data:image/png;base64,'+png;await a.decode();
    if(a.width!==2236)throw Error('Check listening reference registration');
    const tile=document.createElement('canvas');
    tile.width=94;tile.height=132;
    const g=tile.getContext('2d');
    const envelope=()=>tile.toDataURL().split(',')[1];
    g.fillRect(0,0,94,132);
    const mesh=envelope();
    g.clearRect(0,0,94,132);
    g.translate(-898,-430);
    g.clip(new Path2D('M909 453Q928 445 947 438L948 457Q954 492 976 532L975 544L965 549L963 556Q956 561 944 556L941 536L938 529L925 517L920 514Q907 503 906 478Z'));
    g.drawImage(a,0,0);
    return {mesh,part:envelope()};
  },(await readFile(new URL('../../../../ai_voice_assistant/assets/states/layers/collecting_4.png',dir))).toString('base64'));
  await writeFile(new URL('parts/ListeningEar.png',dir),Buffer.from(ear.part,'base64'));
  await writeFile(new URL('../../.cache/v2-anatomy-envelopes/ListeningEar.png',dir),Buffer.from(ear.mesh,'base64'));
  // The full collar already exists on Torso. Keep the head and neck on
  // the approved skin mesh, fading out its duplicate collar before the
  // two plackets meet it. Retain the source registration and UV bounds.
  const neck=await page.evaluate(async png=>{
    const skin=new Image();skin.src='data:image/png;base64,'+png;await skin.decode();
    const c=document.createElement('canvas');c.width=skin.width;c.height=skin.height;
    const g=c.getContext('2d');g.drawImage(skin,0,0);
    const fade=g.createLinearGradient(0,597,0,632);
    fade.addColorStop(0,'black');fade.addColorStop(1,'transparent');
    g.globalCompositeOperation='destination-in';
    g.fillStyle=fade;g.fillRect(0,0,c.width,c.height);
    return c.toDataURL().split(',')[1];
  },(await readFile(new URL('parts/SharedSkinV2.png',dir))).toString('base64'));
  await writeFile(new URL('../../.cache/v2-anatomy-envelopes/HeadNeck.png',dir),Buffer.from(neck,'base64'));
  // Prepare the torso's occlusion boundary at the final assembly stage.
  // Register the existing sleeve seam on the jacket, so it stays on the
  // armhole when the upper arm swings behind it. Retain the source tiles.
  const jacket=await page.evaluate(async layers=>{
    const [body,idle]=await Promise.all(layers.map(async png=>{
      const img=new Image();img.src='data:image/png;base64,'+png;await img.decode();return img;
    }));
    if(body.width!==675||body.height!==1185||idle.width!==2236)throw Error('Re-register armholes');
    const tile=document.createElement('canvas');
    tile.width=body.width;tile.height=body.height;
    const c=tile.getContext('2d');
    c.drawImage(body,0,0);
    // Center line x=1114 in reference space, x=330 in Torso. Only clip
    // overlap inside the shoulder caps. Keep the full bust and waist outline.
    for(const mirror of [false,true]){
      c.save();
      if(mirror){c.translate(660,0);c.scale(-1,1);}
      c.globalCompositeOperation='destination-out';
      c.fill(new Path2D('M0 55H58Q61 114 78 159Q94 209 100 231L100 244Q95 267 89 277H0Z'));
      // Take the two armhole folds directly from the corresponding sides
      // of idle_listen_1. Align at y=1000 with the torso outline and pivot
      // the cut by six degrees into the existing shoulder cap, at 1:1 scale.
      const patch=document.createElement('canvas');
      patch.width=145;patch.height=330;
      const g=patch.getContext('2d');
      g.filter='blur(3px)';
      g.fill(new Path2D('M52 62L71 61Q105 120 119 245L108 304L90 304Q88 264 65 170Z'));
      g.filter='none';
      g.globalCompositeOperation='source-in';
      g.translate(mirror?90:92,295);
      g.rotate(Math.PI/30);
      if(mirror)g.scale(-1,1);
      g.drawImage(idle,mirror?-1343:-882,-1000);
      c.globalCompositeOperation='source-over';
      c.drawImage(patch,0,0);
      c.restore();
    }
    return tile.toDataURL().split(',')[1];
  },await Promise.all(['parts/Torso.png','../../../../ai_voice_assistant/assets/states/layers/idle_listen_1.png']
    .map(async file=>(await readFile(new URL(file,dir))).toString('base64'))));
  await writeFile(new URL('../../.cache/v2-anatomy-envelopes/Jacket.png',dir),Buffer.from(jacket,'base64'));
  const tiles=await page.evaluate(async png=>{
    const art=new Image();
    art.src='data:image/png;base64,'+png;
    await art.decode();
    if(art.width!==916||art.height!==1717)throw Error('Re-register the full figure');
    const result={};
    function slice(name,x,y,w,h,paint,zoom=1){
      const tile=document.createElement('canvas');
      tile.width=w*zoom;tile.height=h*zoom;
      const c=tile.getContext('2d');
      c.scale(zoom,zoom);c.translate(-x,-y);
      c.imageSmoothingQuality='high';
      paint(c);
      result[name]={x,y,w,h,png:tile.toDataURL().split(',')[1]};
    }
    const full=c=>c.drawImage(art,0,0);
    slice('refs/hem-detail-3x',309,1130,313,111,full,3);
    slice('refs/feet-detail-3x',375,1510,178,207,full,3);
    slice('parts/SkirtHem',286,839,370,349,c=>{
      c.clip(new Path2D('M286 839H656V1140L613 1152Q548 1179 464 1179Q377 1178 321 1155L286 1150Z'));
      full(c);
      c.globalCompositeOperation='destination-in';
      const fade=c.createLinearGradient(0,839,0,902);
      fade.addColorStop(0,'transparent');fade.addColorStop(.98,'#000');
      c.fillStyle=fade;c.fillRect(286,839,370,349);
    });
    for(const right of [true,false]){
      const tag=right?'R':'L',x=right?350:464,w=right?114:113;
      slice('parts/Thigh'+tag,x,1076,w,151,c=>{
        // The extra material above the hem and behind the kneecap is
        // never visible at rest. The bottom edge is a rounded joint.
        c.clip(new Path2D(right?
          'M350 1076H464V1182Q455 1227 415 1226Q374 1227 350 1185Z':
          'M464 1076H577V1182Q555 1227 513 1226Q472 1227 464 1182Z'));
        c.drawImage(art,x,1183,w,1,x,1077,w,107);
        c.drawImage(art,x,1183,w,46,x,1183,w,46);
      });
      slice('parts/Calf'+tag,x,1181,w,397,c=>{
        c.clip(new Path2D(right?
          'M350 1181H464V1556Q432 1594 393 1555H350Z':
          'M464 1181H577V1556H532Q493 1594 464 1556Z'));
        full(c);
      });
      slice('parts/Shoe'+tag,x,1530,w,187,c=>{
        c.clip(new Path2D(right?
          'M350 1552Q432 1514 463 1552L463 1640L464 1717H350Z':
          'M464 1552Q492 1514 577 1552V1717H464Z'));
        full(c);
      });
    }
    for (const [key,part] of Object.entries(result)) {
      if(!key.startsWith('parts/'))continue;
      slice(key.replace('parts/','envelope/'),0,0,part.w,part.h,c=>c.fillRect(0,0,part.w,part.h));
    }
    return result;
  },raw.toString('base64'));
  const spec={};
  const place=(x,y)=>[1121+(x-470)*1.93,1870+(y-900)*1.93].map(t=>+t.toFixed(2));
  for(const [key,{x,y,w,h,png}] of Object.entries(tiles)){
    if(key.startsWith('envelope/')){
      await writeFile(new URL('../../.cache/v2-anatomy-envelopes/'+key.slice(9)+'.png',dir),Buffer.from(png,'base64'));
      continue;
    }
    await writeFile(new URL(key+'.png',dir),Buffer.from(png,'base64'));
    if(key.startsWith('refs/'))continue;
    const name=key.slice(6);
    const [sx,sy]=place(x,y);
    const side=name.endsWith('R')?'right':'left',right=side==='right';
    const [order,pivot]=name.startsWith('Thigh')?[2,place(right?411:520,830)]
       :name.startsWith('Calf')?[1,place(right?415:512,1204)]
       :name.startsWith('Shoe')?[0,place(right?433:494,1555)]:[6,place(470,900)];
    spec[name]={file:name+'.png',x:sx,y:sy,w:+(w*1.93).toFixed(2),h:+(h*1.93).toFixed(2),order,pivot,sourceRect:[x,y,w,h]};
  }
  await writeFile(new URL('legs-spec.json',dir),JSON.stringify(spec,null,2)+'\n');
} finally {await browser.close()}
