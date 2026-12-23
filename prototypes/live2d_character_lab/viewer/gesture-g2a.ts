import art from '../design/gesture-g2a.json';
import {idleClaspSeconds} from './idle-clasp';
import {claspToChinSeconds} from './clasp-to-chin';

function ease(value: number) {
  const t = Math.max(0, Math.min(1, value));
  return t * t * (3 - 2 * t);
}

const angle = ([x, y]: number[], [elbowX, elbowY]: number[]) => Math.atan2(y - elbowY, x - elbowX);
const elbow = art.chin.elbow;
const lowerAngle = angle(art.inbetween.targetWrist, elbow);
const neutralAngle = angle(art.chin.wrist, elbow);
const pointAngle = angle(art.index.wrist, art.index.elbow);
const returnArc = neutralAngle - lowerAngle;
const pointingArc = pointAngle - neutralAngle;
const timing = art.motion;
const liftAngle = -timing.lift.startDegrees * Math.PI / 180;
const liftReach = (liftAngle - lowerAngle) / returnArc;
const chest = art.chest.motion;

export type GestureTarget = 'point' | 'chest' | 'palm' | 'palm-transition' | 'idle' | 'clasp-to-chin';

export function readGestureTarget(value: string | null): GestureTarget {
  return value === 'palm' || value === 'chest' || value === 'palm-transition' || value === 'idle' ||
    value === 'clasp-to-chin' ? value : 'point';
}

// A brief outward presentation, followed by a smaller settle. Both ends
// have zero velocity and acceleration. The wrist follows the elbow slightly later.
function accent(progress: number, peak: number, start: number, top: number, rest: number) {
  const outward = progress <= peak;
  const t = Math.max(0, Math.min(1, outward ? progress / peak : (progress - peak) / (1 - peak)));
  const weight = t ** 3 * (10 + t * (-15 + 6 * t));
  return outward ? start + (top - start) * weight : top + (rest - top) * weight;
}
export function gestureSeconds(target: GestureTarget) {
  if(target==='idle') return idleClaspSeconds;
  if(target==='clasp-to-chin') return claspToChinSeconds;
  if (target === 'palm-transition') return 1.08;
  if (target === 'palm') return .92;
  return target === 'chest' ? chest.durationSeconds : timing.durationSeconds;
}

/** Share the low arc, then use the elbow-centered pointing arc from 45 degrees. */
export function gestureG2a(progress: number, flex: number, side = 0, target: GestureTarget = 'point') {
  if(target==='clasp-to-chin') return gestureG2a(0,0,side,'chest');
  const transitioning = target === 'palm-transition';
  if (transitioning) progress = 0;
  const palmPose = target === 'palm';
  const palm = {
    ParamGesturePalmUp: Number(palmPose),
    ParamGesturePalmAccent: transitioning ? 1/3 : palmPose ? accent(progress, .65, 1, 0, 1/3) : 0,
    ParamGesturePalmWrist: palmPose ? accent(progress, .76, .35, 1, 0) : 0,
  };
  if (palmPose) {
    // G2c starts with a raised, open hand. Borrow the raised upper sleeve and supporting arm.
    progress = 1;
    flex = 0;
  }
  if (target === 'chest' || transitioning) {
    const t = Math.max(0, Math.min(1, progress / chest.reachEnd));
    const reach = t ** 3 * (10 + t * (-15 + 6 * t));
    const elbowFollow = 1 - 2 * reach;
    const fingers = ease((progress - chest.fingerStart) / (1 - chest.fingerStart));
    const drawing = 1 + chest.fingerKeys.slice(1).filter((key, i) =>
      fingers >= (key + chest.fingerKeys[i] + chest.blendWidth) / 2).length;
    return {
      ...palm,
      ParamGestureReach: chest.keyStart + progress,
      ParamGestureVariant: -1,
      ParamGestureChestShape: drawing,
      ParamGestureIndexFlex: 0,
      ParamGestureBodyFit: -1,
      ParamGestureChinSupport: elbowFollow,
      ParamGestureContact: elbowFollow,
      ParamGestureSupportSettle: -1,
      ParamGestureSide: side,
    };
  }
  const liftProgress = ease((progress - timing.raiseStart) / (timing.raiseEnd - timing.raiseStart));
  const raised = (pointAngle - lowerAngle) *
    liftProgress;
  const reach = progress < timing.raiseStart
    ? 1 - ease(progress / timing.lowerEnd)
    : raised >= returnArc ? raised / returnArc : 1 + (raised - returnArc) / pointingArc;
  const pointing = ease((progress - timing.pointStart) / timing.pointBlend);
  const extension = ease((progress - .893) / .059);
  const lift = (lowerAngle + raised - liftAngle) / (pointAngle - liftAngle);
  const poseReach = progress < timing.raiseStart ? reach
    : lift > 0 ? timing.lift.keyStart + Math.min(1, lift) : reach;
  const chinFit = progress < timing.raiseStart ? Math.max(0, (reach - liftReach) / (1 - liftReach)) : 0;
  return {
    ...palm,
    ParamGestureReach: poseReach,
    ParamGestureVariant: palmPose ? -1 : pointing,
    ParamGestureChestShape: 0,
    ParamGestureIndexFlex: Math.max(flex, 1 - extension),
    ParamGestureBodyFit: 2 * ease(reach - 1) - 1,
    ParamGestureChinSupport: chinFit,
    ParamGestureContact: 1 - ease((reach - .34) / .31),
    ParamGestureSupportSettle: ease((progress - timing.pointStart) / .068),
    ParamGestureSide: side,
  };
}
