import {ease} from './v2-motion.mjs';

// Coefficients for the existing v11 face. Angle values are offsets in
// degrees. The eye opening is a multiplier so a blink stays fully closed.
const styles = {
  smile: {
    ParamBrowLY:.38,ParamBrowRY:.38,ParamBrowLAngle:.08,ParamBrowRAngle:-.06,
    ParamEyeLForm:.34,ParamEyeRForm:.34,ParamBrowLForm:.23,ParamBrowRForm:.27,
    ParamMouthForm:.95,ParamMouthWidth:.65,ParamMouthThink:0,
    ParamEyeLOpen:.72,ParamEyeROpen:.72,ParamHeadTilt:-3.2,ParamAngleX:-1,ParamAngleY:.6,
  },
  intent: {
    ParamBrowLY:-.54,ParamBrowRY:-.52,ParamBrowLAngle:.54,ParamBrowRAngle:-.54,
    ParamEyeLForm:-.16,ParamEyeRForm:-.16,ParamBrowLForm:-.14,ParamBrowRForm:-.14,
    ParamMouthForm:-.54,ParamMouthWidth:-.25,ParamMouthThink:1,
    ParamEyeLOpen:.88,ParamEyeROpen:.88,ParamHeadTilt:.25,ParamAngleX:.3,ParamAngleY:-1.5,
  },
  curious: {
    ParamBrowLY:-.16,ParamBrowRY:.92,ParamBrowLAngle:-.08,ParamBrowRAngle:.48,
    ParamEyeLForm:.08,ParamEyeRForm:.54,ParamBrowLForm:-.14,ParamBrowRForm:.52,
    ParamMouthForm:-.34,ParamMouthWidth:-.47,ParamMouthThink:0,
    ParamEyeLOpen:.95,ParamEyeROpen:1,ParamHeadTilt:4.6,ParamAngleX:1.7,ParamAngleY:1,
  },
};

// One-shot acting study. Change the expression ahead of the hand, then
// let the open palm settle before releasing the shoulders.
export const explanation = [
  {at:0, pose:'idle_listen_1', style:'auto'},
  {at:.5, pose:'sending_1', style:'intent'},
  {at:1.75, style:'curious'},
  {at:2.875, style:'intent'},
  {at:3.125, pose:'speaking_1'},
  {at:4.75, style:'smile'},
  {at:6.75, style:'curious'},
  {at:7.875, pose:'speaking_7'},
  {at:9.625, style:'smile'},
  {at:12.5, pose:'idle_listen_1'},
  {at:13.375, style:'auto'},
  {at:14.25, done:true},
];

const angles={ParamHeadTilt:6,ParamAngleX:6,ParamAngleY:4};
const keys=Object.keys(styles);
const params=Object.keys(styles.smile);

export class FaceLayer {
  reset(){
    this.name='auto';
    this.elapsed=0;
    this.contact=0;
    this.headStart=this.head=this.from=this.weight=keys.map(()=>0);
  }
  constructor(){this.reset()}
  select(name){
    if(name!=='auto' && !keys.includes(name))throw Error('Unknown expression');
    if(name===this.name)return;
    this.name=name;
    this.elapsed=0;
    this.from=this.weight;
    this.headStart=this.head;
  }
  // Read from this frame's gesture, never from the previous blended pose.
  // An interrupted expression starts at the current weights, even mid-fade.
  apply(dt,read,write,contact=false,voicing=false){
    if(this.name==='auto' && this.weight.every(w=>w===0) && this.head.every(w=>w===0))return;
    this.elapsed+=dt;
    this.contact+=Math.max(-dt/.45,Math.min(dt/.45,Number(contact)-this.contact));
    const freedom=1-.72*ease(this.contact);
    const fade=(from,u)=>keys.map((key,i)=>(1-u)*from[i]+u*Number(key===this.name));
    this.weight=fade(this.from,ease(this.elapsed,0,.38));
    // Eyebrows lead. Delay the rotation and let the heavier head settle last.
    this.head=fade(this.headStart,ease(this.elapsed,.05,.60));
    for(const id of params){
      const base=read(id);
      const limit=angles[id];
      let value=base;
      for(const [i,key] of keys.entries()){
        const target=styles[key][id];
        const delta=limit ? target*freedom :
          id==='ParamEyeLOpen'||id==='ParamEyeROpen' ? base*(target-1) : target-base;
        value+=(limit?this.head:this.weight)[i]*delta;
      }
      if(id==='ParamMouthThink'){
        // The focus lip line is a separate drawable. Avoid double lines
        // during a fade, and keep it hidden for the entire voice track.
        value=voicing ? 0 : ease(value,.35,.65);
      }
      write(id,limit?Math.max(-limit,Math.min(limit,value)):value);
    }
  }
}
