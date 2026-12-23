// Fit stock Cubism parameters against the source image in registered screen coordinates.
import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
const root=new URL('../',import.meta.url);
const inventory=JSON.parse(await readFile(new URL('references/inventory.json',root),'utf8')).states;
const seen=new Set(),frames=[];
for(const state of Object.values(inventory))for(const row of state.frames){
  const frame=row.path.split('/').at(-1).slice(0,-4);
  if(!seen.has(row.sha256)&&!['idle_listen_1','idle_listen_4','speaking_1'].includes(frame))frames.push(frame);
  seen.add(row.sha256);
}
const browser=await chromium.launch({channel:'msedge'});
try{
  const page=await browser.newPage();
  await page.goto((process.env.LAB_URL||'http://127.0.0.1:5187')+'/seven-poses.html');
  await page.waitForFunction(()=>window.sevenPoseInspection);
  const result={};
  for(const key of frames){
    await page.selectOption('#frame',key);
    await page.locator('#progress').evaluate(e=>{e.value='0';e.dispatchEvent(new Event('input'));});
    await page.waitForFunction(k=>document.querySelector('#reference').dataset.frame===k,key);
    result[key]=await page.evaluate(async key=>{
      const params=window.sevenPoseInspection().params;
      const core=window.Live2DCubismCore,proto=core.Model.prototype,original=proto.update;
      const values=Object.fromEntries(['ParamHeadTilt','ParamAngleX','ParamAngleY','ParamEyeBallX',
        'ParamMouthOpenY','ParamMouthForm','ParamMouthWidth'].map(id=>[id,params[id]||0]));
      const canvas=document.querySelector('#native'),gl=canvas.getContext('webgl2');
      const x=279,y=123,w=140,h=104,pixels=new Uint8Array(4*w*h);
      const reference=document.querySelector('#reference').getContext('2d').getImageData(x,y,w,h).data;
      proto.update=function(){
        for(const [id,v] of Object.entries(values))this.parameters.values[this.parameters.ids.indexOf(id)]=v;
        return original.call(this);
      };
      async function score(){
        await new Promise(r=>requestAnimationFrame(r));
        gl.readPixels(x,canvas.height-y-h,w,h,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        let sum=0,count=0;
        for(let j=0;j<h;j++)for(let i=0;i<w;i++){
          const dx=(i-70)/68,dy=(j-53)/66;
          if(dx*dx+dy*dy>1)continue;
          const a=4*(j*w+i),b=4*((h-1-j)*w+i);
          for(let c=0;c<3;c++)sum+=Math.abs(pixels[b+c]-reference[a+c]);
          count+=3;
        }
        return sum/count;
      }
      try{
        let best=await score();const initial=best;
        const axes=[
          ['ParamHeadTilt',[-6,-3,0,3,6],1.25,-6,6],
          ['ParamAngleX',[-6,-3,0,3,6],1.5,-6,6],
          ['ParamAngleY',[-4,-2,0,2,4],1,-4,4],
          ['ParamEyeBallX',[-.8,-.4,0,.4,.8],.15,-1,1]
        ];
        if(key.startsWith('sending')||key==='collecting_2')axes.push(
          ['ParamMouthForm',[-1,-.5,0,.5,1],.2,-1,1],
          ['ParamMouthWidth',[-1,-.5,0,.5,1],.2,-1,1],
          ['ParamMouthOpenY',key==='collecting_2'?[.15,.3,.45,.6]:[0,.05,.12],.05,0,key==='collecting_2'?.65:.12]);
        for(let pass=0;pass<2;pass++)for(const [id,grid,step,min,max] of axes){
          let selected=values[id];
          const choices=pass?[Math.max(min,selected-step),Math.min(max,selected+step)]:grid;
          for(const v of choices){
            values[id]=v;const error=await score();
            if(error<best-.001){selected=v;best=error;}
          }
          values[id]=selected;
        }
        const confirmed=await score();
        return {initial,final:confirmed,parameters:{...values}};
      }finally{proto.update=original;}
    },key);
    console.log(key,result[key].initial.toFixed(2),result[key].final.toFixed(2));
  }
  await writeFile(new URL('design/seven-pose-face-fit.json',root),JSON.stringify(result,null,2)+'\n');
}finally{await browser.close();}
