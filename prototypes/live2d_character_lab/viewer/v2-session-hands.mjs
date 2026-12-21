import {ease, planMove as plan, sampleMove as sample} from './v2-motion.mjs';

export function planMove(from, to) {
  const move = plan(from, to);
  const a = from.ParamArmRightHandShape, b = to.ParamArmRightHandShape;
  if (a === 4 && b === 5) move.roll = true;
  if (a === 5 && b === 2 && to.ParamArmLeftHandShape === 2) move.chin = true;
  if (move.roll || move.chin) {
    move.base = {...move};
    move.duration = move.roll ? .92 : 1.06;
  }
  return move;
}

function hand(out, shape, flex, wrist) {
  out.ParamArmRightHandShape = shape;
  out.ParamArmRightFlex = flex;
  out.ParamArmRightWristAngle = wrist;
}

export function sampleMove(move, seconds) {
  if (!move.base) {
    const out = sample(move, seconds);
    if (move.from.fingerBend && seconds<move.duration &&
        out.ParamArmRightHandShape===move.from.ParamArmRightHandShape) {
      const start=move.from.fingerBend, end=out.ParamArmRightHandShape===2 ? 1 : 0;
      out.fingerBend=start+(end-start)*ease(seconds,0,.19);
    }
    return out;
  }
  const {from,to,base,duration} = move;
  if (seconds >= duration) return {...to};
  const t = Math.max(0,seconds / duration);
  const out = sample(base, Math.min(1,move.chin ? t/.80 : t)*base.duration);
  const start = from.ParamArmRightFlex, wrist = from.ParamArmRightWristAngle;
  const end = to.ParamArmRightWristAngle;
  if (move.roll) {
    // The forearm starts moving while the back of the hand is still visible.
    // Hand13 keeps the thenar pad visible as the palm comes around.
    const enter = ease(t,.06,.395), turn = ease(t,.33,.74), open = ease(t,.65,.98);
    if (t < .37) hand(out,4,start+(.879-start)*enter,wrist-6*enter);
    else if (t < .69) hand(out,6,.88-.225*turn,1-16*turn);
    else hand(out,5,.76*(1-open),21+(end-21)*open);
  } else {
    // Stagger the supporting arm, including its cuff and depth keys.
    const support = sample(base,Math.max(0,(t-.145)/.855)*base.duration);
    for (const id of Object.keys(support)) if (id.startsWith('ParamArmLeft')) out[id]=support[id];
    const enter = ease(t,.015,.32), curl = ease(t,.22,.56), land = ease(t,.53,.78);
    if (t < .27) hand(out,5,start+(.765-start)*enter,wrist+(19-wrist)*enter);
    else if (t < .54) {
      hand(out,6,.69+.185*curl,-12+16*curl+4*ease(t,.42,.56));
    } else hand(out,2,.99*(1-land),5+(end-5)*land);
    if (t>.27 && t<.75) out.fingerBend = (t-.27)/.48;
  }
  return out;
}
