import {sampleArm} from './arm-kinematics.mjs';

const sides = ['right','left'];
const ease = t => t*t*t*(10+t*(-15+6*t));
const phase = t => ease(Math.max(0,Math.min(1,t)));

// A replacement request brakes along the current curve first. The integral
// of 1 - ease(t) starts at unit speed and reaches zero without a speed jump.
const brakingDistance = t => t - 2.5*t**4 + 3*t**5 - t**6;

export class ArmTransition {
  constructor(initial, lengths) {
    this.current = initial;
    this.restTarget = initial;
    this.lengths = lengths;
    this.motion = null;
    this.brake = null;
    this.pending = null;
  }

  start(target, now) {
    const departure = this.restTarget?.contact;
    const reach = Math.max(...sides.map(side => Math.hypot(
      target[side].wrist[0]-this.current[side].wrist[0],
      target[side].wrist[1]-this.current[side].wrist[1])));
    // Preview timing, measured in original pixels and seconds.
    this.restTarget = null;
    this.motion = {from:this.current, target, departure, start:now, duration:0.45+Math.min(0.85,reach/800)};
  }

  request(target, now) {
    this.at(now);
    if (this.brake) { this.pending = target; return; }
    if (this.motion?.target === target || this.restTarget === target) return;
    if (!this.motion) { this.start(target,now); return; }
    const elapsed = now-this.motion.start;
    this.brake = {start:now, elapsed, duration:Math.min(.14,2*(this.motion.duration-elapsed))};
    this.pending = target;
  }

  at(now) {
    if (!this.motion) return this.current;
    const {from,target,departure,start,duration} = this.motion;
    let elapsed = now-start;
    if (this.brake) {
      const b = this.brake;
      const t = Math.max(0,Math.min(1,(now-b.start)/b.duration));
      elapsed = b.elapsed+b.duration*brakingDistance(t);
    }
    const t = Math.max(0,Math.min(1,elapsed/duration));
    this.current = Object.fromEntries(sides.map(side => {
      // Release the right sleeve first when leaving contact. On approach
      // the supporting left fist leads. Both movements finish at rest.
      let local=t;
      const release=departure==='elbow-on-fist' && target.contact==='free';
      const approach=target.contact==='elbow-on-fist' && departure==='free';
      if(release) local=side==='right'?t/.82:(t-.26)/.74;
      if(approach) local=side==='left'?t/.74:(t-.18)/.82;
      const u=phase(local);
      const arm=sampleArm(from[side],target[side],this.lengths,u,u);
      if(side==='right' && (release||approach)){
        // Clear the supporting knuckles first, then settle at the endpoint.
        // Swing the upper arm about its root and lift the clavicle slightly.
        const s=release?t:1-t;
        const clearance=phase(s/.32)*(1-phase((s-.34)/.48));
        const turn=.22*clearance,lift=20*clearance;
        const x=arm.elbow[0]-arm.shoulder[0],y=arm.elbow[1]-arm.shoulder[1];
        const dx=x*(Math.cos(turn)-1)-y*Math.sin(turn);
        const dy=x*Math.sin(turn)+y*(Math.cos(turn)-1)-lift;
        arm.shoulder[1]-=lift;
        for(const joint of [arm.elbow,arm.wrist]){joint[0]+=dx;joint[1]+=dy;}
      }
      return [side,arm];
    }));
    if (this.brake && now >= this.brake.start+this.brake.duration) {
      const resume = this.brake.start+this.brake.duration;
      const next = this.pending;
      this.brake = this.pending = null;
      this.start(next,resume);
      return this.at(now);
    }
    if (!this.brake && t===1) {
      // Keep the sampled endpoint (including any projection residual).
      this.motion = null;
      this.restTarget = target;
    }
    return this.current;
  }
}
