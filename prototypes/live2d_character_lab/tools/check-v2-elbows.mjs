// Compare the raised sleeves in source coordinates at 1:1 scale.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const out='reports/v2-r25/';
const root=process.argv[2]||'.cache/v2-r17-snapshot';
// crop left, top, centre of the original elbow and approximate bottom.
// The same 61 columns are used for all three versions including the old
// off-centre elbows. Never translate an elbow to fit the reference.
const shots=[
 ['speaking_1','舉食指',716,1110,865,1345],
 ['speaking_7','攤掌',716,1110,850,1341],
 ['sending_1','單手托腮',746,1090,859,1327],
 ['speaking_3','手放胸前',706,1110,805,1358],
 ['collecting_1','靠耳',565,953,720,1192],
 ['hot_listen_1','雙手托腮 · 右',713,1050,866,1333],
 ['hot_listen_1','雙手托腮 · 左',1197,1050,1365,1332]
];
const b=await chromium.launch({channel:'msedge'});
try{
 const p=await b.newPage();
 await p.route('https://elbow.invalid/**',r=>{
   const [,version,key]=new URL(r.request().url()).pathname.split('/');
   if(!key)return r.fulfill({body:'<canvas></canvas>',contentType:'text/html'});
   const path=version==='2'?'public/generated/references/'+key+'.png':
     (version==='0'?root+'/':'')+'.cache/v2-native-captures/ref-'+key+'.png';
   return r.fulfill({path,contentType:'image/png'});
 });
 await p.goto('https://elbow.invalid/');
 const result=await p.evaluate(async shots=>{
   const c=document.querySelector('canvas'),g=c.getContext('2d');
   const w=319,h=233;
   c.width=w*3;c.height=(h+35)*shots.length;
   g.fillStyle='#eee9e0';g.fillRect(0,0,c.width,c.height);
   g.font='bold 17px Microsoft JhengHei, sans-serif';
   const strip=document.createElement('canvas');
   strip.width=61;strip.height=145;
   const ctx=strip.getContext('2d',{willReadFrequently:true});
   const rows=[];
   for(const [i,[key,title,x,y,mx,my]] of shots.entries()){
     const top=(h+35)*i;
     const row={key,title,x:[mx-30,mx+30],scanFrom:my-115};
     for(const n of [0,1,2]){
       const im=new Image();im.src='/'+n+'/'+key;await im.decode();
       g.fillStyle=['#5a534e','#145c62','#1d3447'][n];
       g.fillRect(n*w,top,w,35);g.fillStyle='white';
       g.fillText(['r17　'+title,'r25　'+title,'參考原畫'][n],n*w+14,top+24);
       const dx=n===2?0:342,dy=n===2?0:38;
       g.drawImage(im,x-dx,Math.max(y,my-184)-dy,w,h,n*w,top+35,w,h);
       ctx.clearRect(0,0,61,145);
       ctx.drawImage(im,mx-30-dx,row.scanFrom-dy,61,145,0,0,61,145);
       const data=ctx.getImageData(0,0,61,145).data;
       const edge=Array.from({length:61},(_,j)=>{
         for(let i=0;i<145;i++){
           const offset=4*(61*i+j);
           // The dark sleeve outline separates cloth from either the
           // supporting hand, the jacket or the transparent background.
           if(data[offset+3]<128 || data[offset+1]<105){
             if(i===0)throw Error('Outside sleeve at '+title+' '+j);
             return row.scanFrom+i;
           }
         }
         throw Error('Missing hem at '+title+' '+j);
       });
       const sag=edge[30]-(edge[0]+edge[60])/2;
       // Follow the cloth 9–36 px above its own contour. Avoid outline
       // anti-aliasing and measure the light falloff independently of shape.
       let light=0,count=0;
       for(const [x,y] of edge.entries())for(let d=9;d<=36;d++){
         const i=4*((y-row.scanFrom-d)*61+x);
         if(i<0 || data[i+3]<128)continue;
         light+=.2126*data[i]+.7152*data[i+1]+.0722*data[i+2];
         count++;
       }
       if(!count)throw Error('Missing cloth '+title);
       row[['r17','r25','source'][n]]={edge,sag,centre:edge[30],hemLuma:+(light/count).toFixed(2)};
     }
     for(const k of ['r17','r25']){
       const diffs=row[k].edge.map((y,i)=>Math.abs(row.source.edge[i]-y));
       row[k].mae=+(diffs.reduce((a,b)=>a+b,0)/diffs.length).toFixed(2);
     }
     rows.push(row);
   }
   const point=document.createElement('canvas');
   point.width=c.width;point.height=h+35;
   point.getContext('2d').drawImage(c,0,0);
   return {rows,png:c.toDataURL().split(',')[1],point:point.toDataURL().split(',')[1]};
 },shots);
 const hash=async path=>createHash('sha256').update(await readFile(path+'models/v2-anatomy/original.moc3')).digest('hex');
 const report={previous:await hash(root+'/'),moc3:await hash(''),
   units:'Original px. First dark or transparent pixel at each registered x. Sag = centre minus mean of both ends. MAE compares all 61 columns against the original.',rows:result.rows};
 await writeFile(out+'elbow-profile.png',Buffer.from(result.png,'base64'));
 await writeFile(out+'elbow-point.png',Buffer.from(result.point,'base64'));
 await writeFile(out+'elbow-profile.json',JSON.stringify(report,null,2)+'\n');
 for(const r of result.rows){
   console.log(r.title,r.r17.mae,r.r25.mae,'sag',r.r17.sag,r.r25.sag,r.source.sag);
   assert.ok(r.r25.mae<r.r17.mae,r.title);
 }
}finally{await b.close()}
