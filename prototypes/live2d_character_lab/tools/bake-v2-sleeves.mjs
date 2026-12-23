import {chromium} from 'playwright';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import utils from 'playwright-core/lib/utilsBundle';
const root='models/v2-anatomy/';
const json=async f=>JSON.parse(await readFile(f,'utf8'));
const {FileReferences:files}=await json(root+'original.model3.json');
const ids=await json('authoring/v2-anatomy/ids.json');
const {anatomy}=await json('authoring/v2-anatomy/parts-spec.json');
const hash=data=>createHash('sha256').update(data).digest('hex');
const moc=await readFile(root+files.Moc);
async function readGeometry(){
 const browser=await chromium.launch({channel:'msedge'});
 try{
  const page=await browser.newPage();
  await page.route('https://material.invalid/**',r=>r.fulfill({body:'<body></body>',contentType:'text/html'}));
  await page.goto('https://material.invalid/');
  await page.addScriptTag({path:'vendor/cubism/CubismSdkForWeb-5-r.5/Core/live2dcubismcore.min.js'});
  return await page.evaluate(({ids,bytes})=>{
    const core=window.Live2DCubismCore;
    const moc=core.Moc.fromArrayBuffer(Uint8Array.from(atob(bytes),s=>s.charCodeAt(0)).buffer);
    const m=core.Model.fromMoc(moc);
    m.update();
    const d=m.drawables;
    const meshes={};
    const {CanvasOriginX:cx,CanvasOriginY:cy,PixelsPerUnit:ppu}=m.canvasinfo;
    for(const [key,id] of Object.entries(ids)){
      const i=d.ids.indexOf(id);
      if(i<0)continue;
      meshes[key]={atlas:d.textureIndices[i],uv:[...d.vertexUvs[i]],indices:[...d.indices[i]],xy:Array.from(d.vertexPositions[i],(v,j)=>j%2?cy-v*ppu:cx+600+v*ppu)};
    }
    m.release();moc._release();
    return meshes;
  },{ids,bytes:moc.toString('base64')});
 }finally{await browser.close()}
}


// Bake a soft two-tone falloff over a rounded cloth surface in bind space.
// A shared light field crosses the separate cap, ink and fold drawables.
// No dependence on screen position, motion time, or the preview renderer.
const smooth=(a,b,v)=>{
  const t=Math.min(1,Math.max(0,(v-a)/(b-a)));
  return t*t*(3-2*t);
};
function clothLight(x,y,side,upper){
  // Carry the outer sleeve's shade up past the overlap instead of
  // stopping an isolated dark arc at the top of the forearm mesh.
  if(upper){
    const t=smooth(-165,-39,y);
    const sideLight=smooth(31,77,-x);
    const u=t*(sideLight*(side==='L' ? .49 : .6)+.065);
    return [1-.245*u,1-.187*u,1-.103*u];
  }
  // The fold follows the inner seam. Use a pointed crest so that the
  // shading does not visually round off the extended elbow on a bent arm.
  const inset=6+6*smooth(-55,30,y)-9*smooth(30,142,y);
  const crest= -59 + .5*Math.hypot(x-inset,9) + .002*(x-inset)**2;
  const cap=1-smooth(crest-8,crest+15,y);
  const seam=smooth(27,64,inset-x);
  const rim=smooth(45,85,x);
  const fade=1-smooth(58,205,y);
  let shade=(.87*(cap+seam-cap*seam)+.08*seam)*fade;
  // +x faces the inner crease on either side. The left sleeve must
  // also blend when the arm hangs straight in the listening gesture.
  const join=side==='L' ? .42*smooth(-20,-72,x) : smooth(47,1,x);
  const blend=smooth(-73,-6,y);
  shade*=join+(1-join)*blend;
  if(side==='L'){
    const tip=smooth(-78,-48,y)*smooth(2,-34,x);
    shade=Math.min(1,shade*(.84+.16*smooth(-32,22,y))+.38*cap*tip);
  }
  return [1-.245*shade+.087*rim*fade,1-.187*shade+.054*rim*fade,1-.103*shade+.033*rim*fade];
}

const raw='original.4096/texture_00.png',lit='original.4096/sleeve-light.png';
assert.ok([raw,lit].includes(files.Textures[0]));
const input=await readFile(root+raw);
const {width:w,height:h,data}=utils.PNG.sync.read(input);
const meshes=await readGeometry();
const covered=new Uint8Array(w*h);
const counts={};
for(const side of ['R','L']){
  const sign=side==='R'?1:-1;
  const ox=anatomy.x_mid-sign*anatomy.shoulder_half_span;
  const oy=anatomy.shoulder_y+anatomy.l_upper;
  const parts=['UpperArm','ForearmSide','ElbowTip','ElbowInk','ElbowFold'];
  if(side==='L')parts.push('ElbowShade');
  for(const part of parts){
    const name=part+side;
    const {atlas,uv,indices,xy}=meshes[name];
    assert.equal(atlas,0,name);
    const vertex=i=>[uv[i*2]*w,(1-uv[i*2+1])*h,sign*(xy[i*2]-ox),xy[i*2+1]-oy];
    let pixels=0;
    for(let i=0;i<indices.length;i+=3){
      const [[u,v,x,y],[u1,v1,x1,y1],[u2,v2,x2,y2]]=indices.slice(i,i+3).map(vertex);
      const det=(u1-u)*(v2-v)-(u2-u)*(v1-v);
      if(Math.abs(det)<1e-6)continue;
      for(let j=Math.max(0,Math.floor(Math.min(v,v1,v2)));j<Math.min(h,Math.max(v,v1,v2));j++){
        for(let k=Math.max(0,Math.floor(Math.min(u,u1,u2)));k<Math.min(w,Math.max(u,u1,u2));k++){
          const s=k+.5-u,t=j+.5-v;
          const a=(s*(v2-v)-t*(u2-u))/det,b=(t*(u1-u)-s*(v1-v))/det;
          if(a<0||b<0||a+b>1)continue;
          const p=j*w+k;
          if(covered[p]||data[4*p+3]===0)continue;
          covered[p]=1;
          const lx=x+a*(x1-x)+b*(x2-x),ly=y+a*(y1-y)+b*(y2-y);
          assert.ok(Math.abs(lx)<115 && ly>=-495 && ly<335,name+' '+[lx,ly]);
          // The straight sleeve no longer contributes a dark cap. Restore
          // that part of the penumbra on the angle-controlled pass alone.
          if(part==='ElbowShade'){
            data[4*p]=52;
            data[4*p+1]=98;
            data[4*p+2]=151;
            pixels++;
            continue;
          }
          const light=clothLight(lx,ly,side,part==='UpperArm');
          if(part==='UpperArm' ? ly<=-195 : ly>=222 && side==='R')continue;
          // Strengthen the existing inside crease only where it rolls into
          // shadow. Its native opacity follows elbow bend on both sides.
          if(part==='ElbowFold'){
            const valley=smooth(24,53,lx)*smooth(90,63,lx);
            for(let ch=0;ch<3;ch++)light[ch]*=1-[.31,.26,.19][ch]*valley;
          }
          // Taper the glare at the lower jacket edge into a narrow rim.
          // Keep the cream cuff clear and the elbow join unchanged.
          if(part==='ForearmSide' && side==='L'){
            const fall=smooth(32,104,ly)*smooth(226,214,ly)*smooth(-23,-63,lx);
            const turn=smooth(215,234,ly)*smooth(-14,-34,lx);
            for(let ch=0;ch<3;ch++)light[ch]*=1-[.19,.145,.086][ch]*fall-[.114,.142,.14][ch]*turn;
          }
          // Limit the old white specular band on the side in shade.
          const spec=smooth(191,226,data[4*p])*(part==='UpperArm'?smooth(-195,-66,ly):smooth(.996,.925,light[0])*smooth(221,209,ly));
          // The side drawing already carries a dark stripe. Add reflected
          // cloth light only on the cap, leaving the crease ink untouched.
          const bounce=part==='ForearmSide'
            ? .79*smooth(27,63,lx)*smooth(11,-24,ly)*smooth(145,183,data[p*4+1]) : 0;
          for(let ch=0;ch<3;ch++){
            const value=(data[4*p+ch]*(1-spec)+[196,224,236][ch]*spec)*light[ch];
            data[4*p+ch]=Math.round(Math.min(255,value*(1-bounce)+[189,215,233][ch]*bounce));
          }
          // On a straight sleeve the top of the forearm is interior cloth.
          // Continue the upper sleeve's diffuse light through it, preserving
          // the dark piping, the inside crease and the rolled edge highlight.
          if(side==='L' && (part==='ForearmSide'||part==='UpperArm')){
            const arm=part==='UpperArm';
            const band=arm ? smooth(-222,-84,ly) : 1-smooth(5,106,ly);
            const inner=smooth(49,70,lx);
            const outer=smooth(22,55,-lx);
            const shade=inner*.64 + outer*(.22+.22*smooth(-70,0,ly));
            const blue=[191-45*shade,220-35*shade,233-20*shade];
            const weight=(arm ? .84 : .94-.44*outer*smooth(-42,26,ly))*band*smooth(127,171,data[4*p+1]);
            for(let ch=0;ch<3;ch++){
              const current=data[4*p+ch];
              const goal=blue[ch]+smooth(54,65,-lx)*(ch===2?9:18);
              data[4*p+ch]=Math.round(current+weight*(goal-current));
            }
          }
          // Match the diffuse blue on either side of the moving seam.
          // Use an identical finish on the two pieces, retaining the
          // existing ink, white piping, cream cuff and deep fold shadows.
          if(part==='UpperArm'||part==='ForearmSide'){
            const g=data[4*p+1],b=data[4*p+2],r=data[4*p];
            const band=part==='UpperArm'? smooth(-192,-75,ly) : 1-smooth(55,182,ly);
            const cloth=smooth(128,181,g)*smooth(245,227,g)*smooth(8,28,b-r);
            const mix=band*cloth*(part==='UpperArm'?.46:.40);
            const diffuse=219+.55*(g-219);
            const target=[diffuse-28,diffuse,diffuse+14];
            for(let ch=0;ch<3;ch++){
              const index=4*p+ch;
              data[index]=Math.round(data[index]+mix*(target[ch]-data[index]));
            }
          }
          // The inside edge is exposed where the upper sleeve recedes.
          // Continue the outline only along that short edge of the cap.
          if(side==='L' && part==='ForearmSide' && lx>45 && ly<0){
            const fade=smooth(-49,-39,ly)*smooth(-3,-19,ly);
            const edge=1-Math.min(data[4*(p-2)+3],data[4*(p-1-w)+3])/255;
            for(let ch=0;ch<3;ch++){
              const cur=data[4*p+ch];
              data[4*p+ch]=Math.round(cur+.90*edge*fade*(Math.min(cur,[31,28,42][ch])-cur));
            }
          }
          pixels++;
        }
      }
    }
    counts[name]=pixels;
    assert.ok(pixels>50,name);
  }
}
const rendered=utils.PNG.sync.write({width:w,height:h,data});
await writeFile(root+lit,rendered);
console.log('Baked sleeve lighting',counts);
await writeFile('reports/v2-r25/sleeve-material.json',JSON.stringify({
  moc3:hash(moc),source:raw,sourceSha256:hash(input),material:lit,materialSha256:hash(rendered),counts
},null,2)+'\n');
