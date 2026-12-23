import art from '../design/palm-transition.json';
import gesture from '../design/gesture-g2a.json';
import {phase} from './palm-transition';

type Drawables={ids:string[];vertexPositions:Float32Array[];indices:Uint16Array[]};
type CanvasInfo={CanvasOriginX:number;CanvasOriginY:number;PixelsPerUnit:number};
const {left,top,size,pixels}=gesture.pointSleeveFit.viewport;
const scale=pixels/size;

// Last-key shoulder outline and the rounded cloth drop, in the inspection view.
// The collar end, anatomical shoulder and middle sleeve sit outside the correction.
const shoulderEdge=[
  [553,364,0],[565,364,2],[575,363,5],[585,363,8],
  [595,364,10],[605,366,11],[615,367,14],[625,368,17],
  [630,370,19],[635,378,19],[640,395,15],[648,424,5],[658,460,0],
];

function keepTriangleWinding(vertices:Float32Array,base:Float32Array,triangles:Uint16Array){
  // X is fixed, so each triangle's signed area is linear in the Y offsets.
  // Reduce only the offsets responsible for a fold before damping the whole mesh.
  let retained=1;
  for(let pass=0;pass<5;pass++){
    retained=1;
    for(let i=0;i<triangles.length;i+=3){
      const a=triangles[i]*2,b=triangles[i+1]*2,c=triangles[i+2]*2;
      const ax=base[c]-base[b],bx=base[a]-base[c],cx=base[b]-base[a];
      const area=ax*(base[a+1]-base[c+1])+bx*(base[b+1]-base[c+1]);
      if(area===0)continue;
      const sign=Math.sign(area);
      const da=ax*sign*(vertices[a+1]-base[a+1]);
      const db=bx*sign*(vertices[b+1]-base[b+1]);
      const dc=cx*sign*(vertices[c+1]-base[c+1]);
      const budget=.9*Math.abs(area);
      const loss=-(da+db+dc);
      if(loss<=budget)continue;
      retained=Math.min(retained,budget/loss);
      if(pass===4)continue;
      const negative=Math.min(0,da)+Math.min(0,db)+Math.min(0,dc);
      const factor=1-(loss-budget)/-negative;
      if(da<0)vertices[a+1]=base[a+1]+(vertices[a+1]-base[a+1])*factor;
      if(db<0)vertices[b+1]=base[b+1]+(vertices[b+1]-base[b+1])*factor;
      if(dc<0)vertices[c+1]=base[c+1]+(vertices[c+1]-base[c+1])*factor;
    }
    if(retained===1)return;
  }
  for(let i=1;i<vertices.length;i+=2)vertices[i]=base[i]+(vertices[i]-base[i])*retained;
}

export function bindChestShoulder(drawables:Drawables,canvas:CanvasInfo){
  const byId=new Map(drawables.ids.map((id,i)=>[String(id),i]));
  const sleeves=['GesturePassiveYoke','GesturePassiveShoulder'] as const;
  const indices=[0,1].map(side=>sleeves.flatMap(name=>{
    const index=byId.get(art.ids[name][side]);
    return index===undefined?[]:[index];
  }));
  return (progress:number,side:number)=>{
    const weight=phase(.36,gesture.chest.motion.reachEnd,progress);
    if(weight===0)return ()=>{};
    const originals=indices[side].map(i=>[drawables.vertexPositions[i],drawables.vertexPositions[i].slice(),drawables.indices[i]] as const);
    for(const [vertices,saved,triangles] of originals){
      for(let i=0;i<vertices.length;i+=2){
        const absoluteX=art.originX+canvas.CanvasOriginX+vertices[i]*canvas.PixelsPerUnit;
        const x=((side?2*art.mirrorAxis-absoluteX:absoluteX)-art.originX-left)*scale;
        const y=(canvas.CanvasOriginY-vertices[i+1]*canvas.PixelsPerUnit-top)*scale;
        const next=shoulderEdge.findIndex(key=>key[0]>x);
        if(next<1)continue;
        const [x0,y0,dy0]=shoulderEdge[next-1], [x1,y1,dy1]=shoulderEdge[next];
        const local=(x-x0)/(x1-x0);
        const edge=y0+(y1-y0)*local;
        const drop=dy0+(dy1-dy0)*local;
        if(drop<=0)continue;
        // Compress the rim gradually into the cloth. The fade interval keeps
        // the vertical displacement gradient below one even at the largest drop.
        const depth=1.7*drop;
        const t=Math.max(0,Math.min(1,(y-edge-1)/depth));
        const falloff=1-t*t*(3-2*t);
        vertices[i+1]-=drop*falloff*weight/(scale*canvas.PixelsPerUnit);
      }
      keepTriangleWinding(vertices,saved,triangles);
    }
    return ()=>originals.forEach(([vertices,saved])=>vertices.set(saved));
  };
}
