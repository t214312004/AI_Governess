// Search the existing v11 parent controls with the actual SDK projection.
// Candidate changes are evaluated in registered source space, not automatically applied.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
const root=process.argv[2]||'.cache/v2-r6-snapshot/models/v2-anatomy/';
const read=async f=>JSON.parse(await readFile(root+f,'utf8'));
const motions=(await read('original.model3.json')).FileReferences.Motions;
const browser=await chromium.launch({channel:'msedge'});
try{
 const p=await browser.newPage();
 await p.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/v2-anatomy.html');
 await p.waitForFunction(()=>!!window.v2Inspection);
 const report={};
 for(const frame of ['sending_5','collecting_1','speaking_7','idle_listen_8','collecting_2','collecting_4','hot_listen_1','hot_listen_2','hot_listen_3','speaking_3','speaking_5']){
  const base=Object.fromEntries((await read(motions['Reference_'+frame][0].File)).Curves.map(c=>[c.Id,c.Segments[1]]));
  const entry=await p.evaluate(async ({frame,base})=>{
   const v=window.v2Inspection;
   v.beginRecording('idle_listen_1');v.setPoseInstant('idle_listen_1');
   const native=document.querySelector('#native');
   const img=new Image();img.src='/generated/references/'+frame+'.png';await img.decode();
   const ref=document.createElement('canvas');ref.width=700;ref.height=900;
   const c=ref.getContext('2d');
   c.drawImage(img,342,38,1540,1980,0,0,700,900);
   const x=230,y=103,w=240,h=210;
   const src=c.getImageData(x,y,w,h).data;
   const gl=native.getContext('webgl2'),data=new Uint8Array(w*h*4);
   const roi=[];
   const bow=frame==='sending_5';
   for(let j=0;j<h;j++)for(let i=0;i<w;i++){
     const u=(i-120)/80,z=(j-90)/77;
     if(u*u+z*z>1.15)continue;
     if(bow&&j>119)continue;
     roi.push([4*(i+j*w),4*(i+(h-1-j)*w)]);
   }
   const params={...base,ParamBodyAngleX:0,ParamBodyAngleY:0,ParamBodyAngleZ:0,ParamBodyLean:0,ParamProportion:0};
   const pose=(overrides={})=>{v.setParams({...params,...overrides});v.advance(0);};
   function measure(){
      pose();
      gl.readPixels(x,900-y-h,w,h,gl.RGBA,gl.UNSIGNED_BYTE,data);
      let sum=0;
      for (const [a,b] of roi)for(let k=0;k<3;k++)sum+=Math.abs(data[b+k]-src[a+k]);
      return sum/roi.length/3;
   }
   function mouth(){
     const vertices=v.snapshot().meshes.ArtMeshMouthClose.vertices;
     const pairs=vertices.length/2;
     const points=Array.from({length:pairs},(_,i)=>[1112+vertices[i*2]*1024,512-vertices[i*2+1]*1024]);
     const pts=points.sort((a,b)=>a[0]-b[0]);
     const l=pts[0],r=pts.at(-1);
     return [0,1].map(i=>points.reduce((sum,pt)=>sum+pt[i],0)/pairs).concat(Math.atan2(r[1]-l[1],r[0]-l[0])*180/Math.PI);
   }
   measure();await new Promise(requestAnimationFrame);
   const initial=measure();const original=mouth();
   let best=initial;
   const axes=bow?[
     ['Proportion',[-4.5,-4,-3.5,-3,-2.5,-2,-1],.35,-4.5,0],
     ['AngleZ',[-5,-3,-1,0,1],.45,-5,1],
     ['HeadTilt',[-4,-2,0,2,4],.65,-5,5],
     ['AngleX',[-6,-3,0,3,6],.95,-6,6],
     ['BodyAngleY',[-9,-6,-3,0,3,6,9],1,-10,10]
   ]:[
     ['AngleZ',[-6,-4,-2,0,2,4,6],.6,-7,7],
     ['BodyAngleZ',[-6,-4,-2,0,2,4,6],.6,-7,7],
     ['BodyAngleY',[-9,-6,-3,0,3,6,9],1,-10,10],
     ['HeadTilt',[-4,-2,0,2,4],.6,-5,5],
     ['AngleX',[-6,-3,0,3,6],1,-6,6],
     ['EyeBallX',[-.5,-.25,0,.25,.5,.8,1],.1,-1,1],
     ['EyeBallY',[-.4,-.2,0,.2,.4],.1,-.65,.65]
   ];
   for(let pass=0;pass<3;pass++)for(const [axis,grid,step,min,max] of axes){
      const key='Param'+axis,start=params[key];
      let val=start;
      for(const t of (pass?[Math.max(min,start-step),Math.min(max,start+step)]:grid)){
        params[key]=t;
        const e=measure();
        if(e<best-.009){val=t;best=e}
      }
      params[key]=val;
   }
   const final=measure();const after=mouth();
   return {initial,final,change:Object.fromEntries(axes.map(([axis])=>[axis,params['Param'+axis]]).filter(([axis,val])=>val!==(base['Param'+axis]||0))),
    mouthDelta:after.map((u,i)=>+(u-original[i]).toFixed(3)), png:native.toDataURL().split(',')[1]};
  },{frame,base});
  const {png,...result}=entry;
  console.log(frame,JSON.stringify(result));
  report[frame]=result;
  await writeFile('.cache/candidate-'+frame+'.png',Buffer.from(png,'base64'));
 }
 await writeFile('.cache/posture-candidates.json',JSON.stringify(report,null,2));
}finally{await browser.close()}
