// Matched-camera slow replay of the 24 fps SDK capture. The two columns
// use identical crops and timing, with holds at the end of shorter takes. No interpolation between hand drawings.
import {chromium} from 'playwright';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const out='reports/v2-anatomy/',dest='.cache/v2-palm-frames/';
const roots=['.cache/r21-all-frames/','.cache/v2-all-frames/'];
const [old,now]=await Promise.all(roots.map(async r=>JSON.parse(await readFile(r+'arm-track.json'))));
const cuts=[
  ['collecting_1__hot_listen_1','靠耳 → 雙手托腮','左臂從垂放到屈肘的輪廓',310,352,.75],
  ['speaking_1__speaking_3','舉食指 → 手放胸前','腹前左袖的垂墜與投影',152,330,.96],
  ['speaking_3__speaking_1','手放胸前 → 舉食指','肘尖回到支撐拳上',146,455,.85],
  ['hot_listen_1__sending_1','雙手托腮 → 單手托腮','檢查腰間的投影',144,324,1.03],
  ['sending_1__hot_listen_1','單手托腮 → 雙手托腮','支撐手解除時的投影',144,324,1.03],
  ['hot_listen_1__speaking_3','雙手托腮 → 手放胸前','托腮手先鬆指再靠胸',121,169],
  ['speaking_3__hot_listen_1','手放胸前 → 雙手托腮','反向收指與袖口',121,169],
  ['hot_listen_1__collecting_1','雙手托腮 → 靠耳','袖子隨手肘伸直而收窄',310,352,.75],
  ['idle_listen_1__speaking_7','雙手交疊 → 攤掌','手指鬆開再翻出掌心',71,250,1.1],
  ['speaking_7__idle_listen_1','攤掌 → 雙手交疊','掌心轉回收指',71,250,1.1],
  ['speaking_3__collecting_1','手放胸前 → 靠耳','腕點與掌根對齊',44,134],
  ['collecting_1__sending_1','靠耳 → 思考','左手從垂放轉到腹前',205,411],
  ['hot_listen_1__speaking_7','雙手托腮 → 攤掌','左手移到腹前',180,205],
  ['speaking_3__speaking_7','手放胸前 → 攤掌','右手翻向側面再攤開',4,110],
  ['speaking_7__speaking_3','攤掌 → 手放胸前','右手由掌心翻回手背',4,110]
];
const browser=await chromium.launch({channel:'msedge'});
try{
  const p=await browser.newPage({viewport:{width:1112,height:668}});
  await mkdir(dest,{recursive:true});
  await p.route('https://film.invalid/**',r=>{
    const file=new URL(r.request().url()).pathname.slice(1);
    if(!file)return r.fulfill({contentType:'text/html',body:'<canvas width="1112" height="668"></canvas>'});
    if(file.startsWith('palm-'))return r.fulfill({path:out+file});
    const [column,name]=file.split('/');
    return r.fulfill({path:roots[+column]+name});
  });
  await p.goto('https://film.invalid/');
  const frames=[];
  for(const [key,title,note,x,y,scale=1] of cuts){
    const indices=now.flatMap((f,i)=>f.path===key?[i]:[]);
    const prior=old.flatMap((f,i)=>f.path===key?[i]:[]);
    assert.ok(indices.length>8,key);
    assert.ok(prior.length>8,key);
    const first=indices[0]-2,last=indices[0]+Math.max(prior.length,indices.length)+2;
    for(let i=first;i<=last;i++){
      const data=await p.evaluate(async ({names,title,note,x,y,scale,t})=>{
        const c=document.querySelector('canvas'),g=c.getContext('2d');
        g.fillStyle='#182c3a';g.fillRect(0,0,c.width,c.height);
        g.fillStyle='#fff';g.font='bold 24px Microsoft JhengHei';g.fillText(title,22,34);
        g.fillStyle='#c8ddd9';g.font='17px Microsoft JhengHei';g.fillText(note,350,32);
        g.fillText('1/3 慢速    ·    24 fps 取樣',874,32);
        for(const col of [0,1]){
          const a=new Image();a.src='/'+col+'/'+names[col];await a.decode();
          const left=col*548+12;
          g.fillStyle=col?'#126662':'#564b43';g.fillRect(left,52,540,38);
          g.fillStyle='white';g.font='bold 18px Microsoft JhengHei';
          g.fillText(col?'r22    調整後':'r21    調整前',left+15,78);
          g.fillStyle='#f6f3ec';g.fillRect(left,90,540,552);
          g.drawImage(a,x,y,450*scale,460*scale,left,90,540,552);
        }
        g.fillStyle='#41606a';g.fillRect(12,653,1088,4);
        g.fillStyle='#78dbcd';g.fillRect(12,653,1088*t,4);
        return c.toDataURL().split(',')[1];
      },{names:[old[Math.min(prior.at(-1)+3,prior[0]+i-indices[0])].file,now[Math.min(indices.at(-1)+3,i)].file],title,note,x,y,scale,t:(i-first)/(last-first)});
      const file='p'+frames.length+'.png';
      await writeFile(dest+file,Buffer.from(data,'base64'));
      frames.push({file,label:key,sample:-1});
    }
  }
  await writeFile(dest+'manifest.json',JSON.stringify(frames));
  await p.evaluate(async ()=>{
    const c=document.querySelector('canvas'),g=c.getContext('2d');
    c.width=976;c.height=992;
    g.fillStyle='#172f3e';g.fillRect(0,0,976,992);g.fillStyle='#fff';
    g.font='bold 23px Microsoft JhengHei';g.fillText('換手前後的輪廓重疊',19,36);
    g.font='16px Microsoft JhengHei';
    for(const [i,[color,title]] of [['#e78a46','前一格'],['#23aaa3','後一格'],['#42667c','重疊處'],['#c82542','腕點']].entries()){
      const x=478+i*122;g.fillStyle=color;g.fillRect(x,21,16,16);g.fillStyle='#fff';g.fillText(title,x+23,35);
    }
    for(const [i,tag] of ['before','check'].entries()){
      const a=new Image();a.src='/palm-24fps-'+tag+'.png';await a.decode();
      const y=56+i*466;
      g.fillStyle=i?'#126662':'#564b43';g.fillRect(8,y,960,37);
      g.fillStyle='#fff';g.font='bold 17px Microsoft JhengHei';
      g.fillText(i?'r22    調整後':'r21    調整前',24,y+25);
      g.drawImage(a,8,y+37);
    }
  });
  await writeFile(out+'palm-overlay.png',Buffer.from(await p.evaluate(()=>document.querySelector('canvas').toDataURL().split(',')[1]),'base64'));
  // Align the stills to each version's own sleeve change. The video
  // above stays aligned to the beginning of the gesture instead.
  const key='hot_listen_1__sending_1';
  const strips=await Promise.all(['before','check'].map(async (tag,n)=>{
    const f=(n?now:old).filter(x=>x.path===key);
    const rows=JSON.parse(await readFile(out+'cuff-24fps-'+tag+'.json')).frames[key];
    assert.equal(f.length,rows.length);
    const i=rows.findIndex((r,j)=>j>0&&(r[1][6]>=.5)!==(rows[j-1][1][6]>=.5));
    assert.ok(i>=2&&i+2<f.length);
    return [-2,-1,0,1,2].map(j=>({name:f[i+j].file,length:rows[i+j][1][3],light:rows[i+j][1][10],roll:rows[i+j][1][6]}));
  }));
  const strip=await p.evaluate(async strips=>{
    const c=document.querySelector('canvas'),g=c.getContext('2d');
    c.width=1272;c.height=936;
    g.fillStyle='#152e3d';g.fillRect(0,0,c.width,c.height);
    g.fillStyle='#fff';g.font='bold 26px Microsoft JhengHei';g.fillText('雙手托腮 → 單手托腮　｜　右袖翻轉',22,39);
    g.fillStyle='#cbdcdf';g.font='17px Microsoft JhengHei';g.fillText('兩版袖口半開時　·　24 fps　·　開口程度與肘點到袖緣長度',720,38);
    for(const [n,values] of strips.entries()){
      const top=60+432*n;
      g.fillStyle=n?'#116762':'#5b5048';g.fillRect(12,top,1248,44);
      g.font='bold 20px Microsoft JhengHei';g.fillStyle='#fff';
      g.fillText(n?'r22　修正後':'r21　修正前',26,top+29);
      g.fillText('右肘平均亮度差  '+values[2].light.toFixed(2),675,top+29);
      g.fillText('相鄰格相差 '+Math.abs(values[2].length-values[1].length).toFixed(2)+' px',1007,top+29);
      for(const [j,item] of values.entries()){
        const im=new Image();im.src='/'+n+'/'+item.name;await im.decode();
        const x=12+j*250;
        g.fillStyle='#faf6ef';g.fillRect(x,top+44,248,332);
        g.drawImage(im,152,253,248,332,x,top+44,248,332);
        g.fillStyle=j===2?'#95e5cc':'#edf4fa';g.font='bold 17px Microsoft JhengHei';
        g.fillText(['前 2 格','前 1 格',n?'翻轉中點':'切換當格','後 1 格','後 2 格'][j],x+10,top+405);
        g.font='16px Segoe UI';
        g.fillText(Math.round(item.roll*100)+'%',x+98,top+405);
        g.fillText(item.length.toFixed(2)+' px',x+154,top+405);
      }
    }
    return c.toDataURL().split(',')[1];
  },strips);
  await writeFile(out+'sleeve-switch.png',Buffer.from(strip,'base64'));
  console.log(frames.length,'paired frames');
}finally{await browser.close()}
