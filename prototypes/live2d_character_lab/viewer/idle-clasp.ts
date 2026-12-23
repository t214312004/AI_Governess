import art from '../design/idle-clasp.json';
import {phase} from './palm-transition';

export const idleClaspSeconds=art.seconds;

export function idleClaspMotion(enabled:boolean,progress:number){
  // A quiet settle, a brief pause, then a slower return.
  const weight=phase(.09,.39,progress)*(1-phase(.53,.96,progress));
  return {ParamGestureIdleClasp:Number(enabled),ParamGestureIdleSettle:enabled?weight:0};
}

type Drawables={ids:string[];opacities:Float32Array;dynamicFlags:Uint8Array};

export function bindHiddenDrawables(drawables:Drawables,hidden:readonly string[]){
  const body=new Set(hidden);
  const indices=drawables.ids.flatMap((id,index)=>body.has(String(id))?[index]:[]);
  return ()=>{
    const visible=indices.filter(i=>drawables.opacities[i]!==0);
    const opacity=visible.map(i=>drawables.opacities[i]);
    const flags=visible.map(i=>drawables.dynamicFlags[i]);
    for(const i of visible){
      drawables.opacities[i]=0;
      drawables.dynamicFlags[i]&=~1;
    }
    return ()=>visible.forEach((i,j)=>{
      drawables.opacities[i]=opacity[j];
      drawables.dynamicFlags[i]=flags[j];
    });
  };
}

export function bindIdleClasp(drawables:Drawables){
  return bindHiddenDrawables(drawables,art.previousBodyParts);
}
