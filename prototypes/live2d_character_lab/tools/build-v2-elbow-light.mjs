// A material pass for the angle-controlled left elbow mesh. The shape is
// clipped by the active forearm in Cubism, including its tapered tip.
import {readFile,writeFile} from 'node:fs/promises';
import utils from 'playwright-core/lib/utilsBundle';
const root='authoring/v2-anatomy/';
const {parts:{ForearmSideL:part}}=JSON.parse(await readFile(root+'parts-spec.json','utf8'));
const {w:width,h:height}=part;
const data=Buffer.alloc(width*height*4);
function ramp(lo,hi,x){
  const t=Math.min(1,Math.max(0,(x-lo)/(hi-lo)));
  return t*t*(3-2*t);
}
for(let j=0;j<height;j++)for(let i=0;i<width;i++){
  const x=part.pivot[0]-part.x-i-.5,y=j+.5+part.y-part.pivot[1];
  const fold=-48+.38*Math.hypot(x-8,11);
  const hem=1-ramp(fold-9,fold+9,y);
  const inner=ramp(18,52,-x)*(1-ramp(-25,75,y));
  const shade=(hem+inner-hem*inner)*(1-.61*ramp(28,65,x));
  data.set([92,139,185,Math.round(255*.39*shade)],4*(j*width+i));
}
await writeFile(root+'parts/ElbowShadeL.png',utils.PNG.sync.write({width,height,data}));
