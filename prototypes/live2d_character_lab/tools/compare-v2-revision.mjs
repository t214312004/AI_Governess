// Side-by-side source-space checks on the real exported model. The default
// baseline is the local checkpoint taken before the r22 authoring pass.
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
const browser=await chromium.launch({channel:'msedge'});
try {
 const p=await browser.newPage();
 const out='reports/v2-anatomy/';
 const refs=JSON.parse(await readFile(out+'sdk-check.json','utf8')).references;
 const frames=[...new Set(refs.map(x=>x.file))].map(f=>refs.find(r=>r.file===f).frame);
 const poses=Object.keys(JSON.parse(await readFile('models/v2-anatomy/pose-presets.json','utf8')));
 const urls=new Map();
 await p.route('https://capture.invalid/**',route=>{
   const path=urls.get(route.request().url());
   return path ? route.fulfill({path,contentType:'image/png'}) :
     route.fulfill({body:'<body></body>',contentType:'text/html'});
 });
 await p.goto('https://capture.invalid/');
 const results={};
 for(const [kind,keys,rect,cols,scale] of [
   ['relaxed',['collecting_1','collecting_2','collecting_4'],[1210,988,360,568],1,1],
   ['light',['hot_listen_1','collecting_1','speaking_1','idle_listen_1'],[1180,1052,355,352],1,1],
   ['contact',['speaking_1','sending_1','speaking_3','speaking_7'],[755,1150,777,320],1,.69],
   ['join',['collecting_1','idle_listen_1','speaking_1','sending_1','speaking_3','speaking_7','hot_listen_1'],[1200,1020,343,386],1,.92],
   ['join-right',['idle_listen_1','speaking_1','sending_1','speaking_3','speaking_7','hot_listen_1'],[680,1020,343,386],1,.92],
   ['support',['speaking_1','sending_1','speaking_3','speaking_7'],[752,1206,324,222],1,1],
   ['wrist',['speaking_1','speaking_3','sending_1','speaking_7'],[826,1082,660,350],1,.83],
   ['arms',poses,[602,683,1000,783],1,.47],
   ['listening',['collecting_1','collecting_2','collecting_4'],[577,252,1090,1430],1,.42],
   ['sleeve',['collecting_1','collecting_2','collecting_4'],[593,362,416,878],1,.85],
   ['ear',['collecting_1','collecting_2','collecting_4'],[700,293,727,704],1,.66],
   ['chest',poses,[742,744,744,490],1,.62],
   ['faces',frames,[875,245,475,435],2,.55]
 ]){
   const [x,y,w,h]=rect;
   const cw=Math.floor(w*scale),ch=Math.floor(h*scale);
   const width=cw*cols*3,height=(ch+32)*Math.ceil(keys.length/cols);
   const images=keys.map(k=>[
      (process.argv[2]||'.cache/v2-r21-snapshot')+'/.cache/v2-native-captures/ref-'+k+'.png',
      '.cache/v2-native-captures/ref-'+k+'.png','public/generated/references/'+k+'.png'
   ].map(f=>{
     const url='https://capture.invalid/'+urls.size+'.png';
     urls.set(url,f);
     return url;
   }));
   await p.setViewportSize({width,height});
   await p.setContent('<body style="margin:0"><canvas></canvas></body>');
   results[kind]=await p.evaluate(async ({width,height,cw,ch,images,cols,x,y,w,h,keys,kind})=>{
     const out=document.querySelector('canvas');
     out.width=width;out.height=height;
     const c=out.getContext('2d');
     c.fillStyle='#ece7df';c.fillRect(0,0,width,height);
     c.imageSmoothingQuality='high';c.font='bold 15px "Segoe UI","Microsoft JhengHei",sans-serif';
     const report={};
     for(const [i,k] of keys.entries()){
       const a=i%cols*cw*3,b=Math.floor(i/cols)*(ch+32);
       const rows=[];
       const profiles=[];
       for(const [n,url] of images[i].entries()){
         const img=new Image();img.src=url;await img.decode();
         const left=a+n*cw;
         c.fillStyle=n===1?'#185e63':'#3b3836';
         c.fillRect(left,b,cw,32);c.fillStyle='white';
         c.fillText(['調整前  r21    /    '+k,'調整後  r22    /    Live2D','參考原畫'][n],left+10,b+22);
         c.drawImage(img,n===2?x:x-342,n===2?y:y-38,w,h,left,b+32,cw,ch);
         rows.push(c.getImageData(left,b+32,cw,ch).data);
         // A 1:1 strip immediately below the *reference* elbow. Measure
         // the outer knuckle where it emerges from behind the sleeve.
         if(kind==='support' && ['speaking_1','sending_1'].includes(k)){
           const top=k==='speaking_1'?1349:1331;
           if(cw!==w || ch!==h)throw Error('Contact requires native scale');
           const data=rows[n];
           profiles.push(Array.from({length:26},(_,j)=>{
             for(let u=780;u<950;u++){
               const i=4*((top+j-y)*cw+u-x);
               const r=data[i],g=data[i+1],b=data[i+2];
               if(r>150 && r-g>20 && r-b>28)return u;
             }
             throw Error('Missing fist at '+k+' y='+(top+j));
           }));
         }
         if(kind==='join'){
           // Search in the native alpha image, before compositing onto beige.
           // Count rows where the outer sleeve lacks a dark pen stroke.
           const strip=document.createElement('canvas');
           strip.width=381;strip.height=231;
           const ctx=strip.getContext('2d');
           ctx.drawImage(img,n===2?1230:1230-342,n===2?1090:1090-38,381,231,0,0,381,231);
           const rgba=ctx.getImageData(0,0,381,231).data;
           const gaps=[];
           for(let j=0;j<231;j++){
             let u=380;
             const offset=x=>4*(j*381+x);
             while(u>=0 && rgba[offset(u)+3]<128)u--;
             if(u<6 || u===380)throw Error('Sleeve outside sample '+k);
             let dark=false;
             for(let col=u;col>u-6;col--)
               if(rgba[offset(col)+3]>=128 && rgba[offset(col)+1]<120)dark=true;
             if(!dark)gaps.push(1090+j);
           }
           profiles.push(gaps);
         }
         if(kind==='relaxed'){
           // Scan from outside towards the jacket in the original image,
           // before compositing. The empty space may close near the torso.
           const crop=document.createElement('canvas');
           crop.width=w;crop.height=h;
           const ctx=crop.getContext('2d');
           ctx.drawImage(img,n===2?x:x-342,n===2?y:y-38,w,h,0,0,w,h);
           const rgba=ctx.getImageData(0,0,w,h).data;
           const edge=Array.from({length:201},(_,i)=>{
             let j=w-1;
             while(j>=0 && rgba[4*((1140+i-y)*w+j)+3]<128)j--;
             if(j<=0 || j===w-1)throw Error('Missing outer sleeve at '+k+' row '+(1140+i));
             return x+j;
           });
           profiles.push(edge);
         }
         if(kind==='wrist'){
           // The jacket and sleeve are both blue. Track the underside
           // ink from inside the forearm, ahead of the torso shadow.
           const strip=document.createElement('canvas');
           strip.width=21;strip.height=280;
           const ctx=strip.getContext('2d');
           ctx.drawImage(img,n===2?1290:1290-342,n===2?1150:1150-38,21,280,0,0,21,280);
           const pixels=ctx.getImageData(0,0,21,280).data;
           profiles.push(Array.from({length:21},(_,i)=>{
             for(let j=160;j<270;j++){
               const m=4*(j*21+i);
               if(pixels[m+3]>=128 && pixels[m+1]<115)
                 return 1150+j;
             }
             throw Error('No sleeve outline at '+k+' x='+(1290+i));
           }));
         }
         if(kind==='sleeve'){
           // Use the original alpha channel at 1:1 scale, independent of
           // the preview background. Sample the exposed lower elbow edge.
           const alpha=document.createElement('canvas');
           alpha.width=86;alpha.height=265;
           const ctx=alpha.getContext('2d');
           ctx.drawImage(img,n===2?690:690-342,n===2?1000:1000-38,86,265,0,0,86,265);
           const pixels=ctx.getImageData(0,0,86,265).data;
           profiles.push(Array.from({length:86},(_,i)=>{
             let j=264;
             while(j>=0 && pixels[4*(j*86+i)+3]<128)j--;
             if(j<0 || j===264)throw Error('Elbow outside sampling area '+k+' '+i);
             return 1000+j;
           }));
         }
       }
       // RGB mean absolute error, same registered crop, same background.
       const error=(layer)=>{
         let count=0,sum=0;
         for(let j=0;j<ch;j++)for(let q=0;q<cw;q++){
           if(kind==='faces' && ((q/cw-.5)**2/.136+(j/ch-.52)**2/.16)>1)continue;
           for(let channel=0;channel<3;channel++){
             const index=4*(q+j*cw)+channel;
             sum+=Math.abs(layer[index]-rows[2][index]);count++;
           }
         }
         return +(sum/count).toFixed(3);
       };
       report[k]={r21:error(rows[0]),r22:error(rows[1])};
       if(kind==='support' && profiles.length){
         const top=k==='speaking_1'?1349:1331;
         const mae=p=>+(p.reduce((s,u,i)=>s+Math.abs(u-profiles[2][i]),0)/p.length).toFixed(2);
         report[k].knuckles={y:[top,top+25],r21Px:mae(profiles[0]),r22Px:mae(profiles[1]),
           r21:profiles[0],r22:profiles[1],source:profiles[2]};
         if(mae(profiles[1])>mae(profiles[0]))throw Error('Support regressed at '+k);
       }
       if(kind==='join')report[k].inkGaps={y:[1090,1320],r21:profiles[0],r22:profiles[1],source:profiles[2]};
       if(kind==='relaxed'){
         const compare=p=>{
           const errors=p.map((v,i)=>Math.abs(v-profiles[2][i]));
           return {meanPx:+(errors.reduce((a,b)=>a+b,0)/errors.length).toFixed(2),
             maxPx:Math.max(...errors),outerX:p};
         };
         report[k].outerEdge={y:[1140,1340],r21:compare(profiles[0]),r22:compare(profiles[1]),source:profiles[2]};
         if(report[k].outerEdge.r22.meanPx>=report[k].outerEdge.r21.meanPx)
           throw Error('Hanging sleeve contour regressed at '+k);
       }
       if(kind==='wrist'){
         const deviation=p=>+(p.reduce((sum,y,i)=>sum+Math.abs(y-profiles[2][i]),0)/p.length).toFixed(2);
         report[k].sleeveEdge={x:[1290,1310],r21Px:deviation(profiles[0]),r22Px:deviation(profiles[1]),
           centerY:profiles.map(p=>p[10])};
       }
       if(kind==='sleeve'){
         const deviation=p=>+(p.reduce((s,y,i)=>s+Math.abs(y-profiles[2][i]),0)/p.length).toFixed(2);
         report[k].lowerEdge={x:[690,775],r21Px:deviation(profiles[0]),r22Px:deviation(profiles[1]),
           bottomY:profiles.map(p=>Math.max(...p))};
       }
     }
     return report;
   },{width,height,cw,ch,images,cols,x,y,w,h,keys,kind});
   await p.screenshot({path:out+'compare-'+kind+'.jpg',quality:94});
   if(kind==='relaxed')
     await p.screenshot({path:out+'relaxed-sleeve.jpg',clip:{x:0,y:0,width,height:ch+32},quality:97});
   if(kind==='light')
     await p.screenshot({path:out+'elbow-light.jpg',clip:{x:0,y:0,width,height:2*(ch+32)},quality:97});
   if(kind==='join')
     await p.screenshot({path:out+'sleeve-join.jpg',clip:{x:0,y:0,width,height:2*(ch+32)},quality:97});
   if(kind==='sleeve')
     await p.screenshot({path:out+'elbow.jpg',clip:{x:0,y:0,width,height:ch+32},quality:96});
   if(kind==='wrist')
     await p.screenshot({path:out+'index-cuff.jpg',clip:{x:0,y:0,width,height:ch+32},quality:97});
   if(kind==='listening')
     await p.screenshot({path:out+'turn.jpg',clip:{x:0,y:0,width,height:ch+32},quality:96});
 }
 await writeFile(out+'revision-check.json',JSON.stringify(results,null,2)+'\n');
 console.log('Wrote revision-check.json',Object.keys(results));
}finally{await browser.close()}
