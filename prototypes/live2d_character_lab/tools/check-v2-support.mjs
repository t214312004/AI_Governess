// Reproduce the two measurements from the r22 review in original art pixels.
// Use the reference poses captured by check-v2-anatomy, never align limbs by hand.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';

const out='reports/v2-r25/';
const snapshot=process.argv[2]||'.cache/v2-r22-snapshot';
const browser=await chromium.launch({channel:'msedge'});
try{
  const p=await browser.newPage();
  await p.route('https://support.invalid/**',route=>{
    const [,version,name]=new URL(route.request().url()).pathname.split('/');
    if(!name)return route.fulfill({body:'<canvas></canvas>',contentType:'text/html'});
    const path=version==='art'?'public/generated/references/'+name:
      (version==='r22'?snapshot+'/':'')+'.cache/v2-native-captures/ref-'+name;
    return route.fulfill({path,contentType:'image/png'});
  });
  await p.goto('https://support.invalid/');
  const {png,measurements}=await p.evaluate(async()=>{
    const c=document.querySelector('canvas'),g=c.getContext('2d');
    const w=403,h=259;
    c.width=w*3;c.height=(h+34)*4;
    g.fillStyle='#eee9e0';g.fillRect(0,0,c.width,c.height);
    g.font='bold 16px Microsoft JhengHei, sans-serif';
    const source=document.createElement('canvas');
    source.width=2236;source.height=2024;
    const ctx=source.getContext('2d',{willReadFrequently:true});
    const measurements={};
    for(const [i,[key,title]] of [
      ['speaking_1','舉食指'],['sending_1','托腮'],['speaking_3','靠胸'],['speaking_7','攤掌']
    ].entries()){
      for(const [j,version] of ['r22','r25','art'].entries()){
        const img=new Image();img.src='/'+version+'/'+key+'.png';await img.decode();
        ctx.clearRect(0,0,2236,2024);
        ctx.drawImage(img,version==='art'?0:342,version==='art'?0:38);
        const y=i*(h+34);
        g.fillStyle=['#605950','#116662','#243944'][j];g.fillRect(j*w,y,w,34);
        const note=j===1 && key==='sending_1'?'　·　肘尖較原畫突出':'';
        g.fillStyle='white';g.fillText((j===2?'參考原畫':version)+'　'+title+note,j*w+14,y+23);
        g.drawImage(source,689,923,862,554,j*w,y+34,w,h);
        if(i)continue;
        const span=(x,y,dx,dy,n)=>{
          const a=ctx.getImageData(x,y,dx?n:1,dy?n:1).data;
          const edges=[];
          for(let k=0;k<n;k++)if(a[4*k+1]<96 && a[4*k+3]>=128){
            if(!edges.length || k-edges.at(-1).at(-1)>2)edges.push([]);
            edges.at(-1).push(k);
          }
          if(edges.length<2)throw Error('Missing contour '+version+' '+x+' '+y);
          const mid=row=>(row[0]+row.at(-1))*.5;
          return mid(edges[1])-mid(edges[0]);
        };
        const widths={
          upper:[1050,1083,1110].map(y=>span(1290,y,1,0,242)),
          fore:[1255,1266,1277].map(x=>span(x,1160,0,1,231))
        };
        const meanPx=a=>+(a.reduce((s,n)=>s+n,0)/a.length/2.2).toFixed(2);
        measurements[version]={...widths,upperPx:meanPx(widths.upper),forePx:meanPx(widths.fore)};
      }
    }
    return {png:c.toDataURL().split(',')[1],measurements};
  });
  const moc3=createHash('sha256').update(await readFile('models/v2-anatomy/original.moc3')).digest('hex');
  await writeFile(out+'support.png',Buffer.from(png,'base64'));
  await writeFile(out+'support.json',JSON.stringify({moc3,measurements},null,2)+'\n');
  console.log(measurements);
  const previous=JSON.parse(await readFile('reports/v2-r23/support.json','utf8')).measurements.r23;
  assert.ok(Math.abs(measurements.r25.upperPx-measurements.r22.upperPx)<1,'r22 upper sleeve');
  assert.ok(Math.abs(measurements.r25.forePx-previous.forePx)<1,'r23 forearm');
}finally{await browser.close()}
