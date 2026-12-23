import { ease } from './v2-motion.mjs';

// One clock for the Web Audio source and the offline 24 fps review.
// Start the arm lift before the first syllable so the thinking lips can close.
export const speechStart = 10.5;
const replyLead = .9;
export const phases = ['待機','收音','思考','說話','等待回覆'];
const states = ['IDLE_LISTEN','COLLECTING','SENDING','SPEAKING','HOT_LISTEN'];
const poses = ['idle_listen_1','collecting_1','sending_1','speaking_1','hot_listen_1'];

// All times are seconds on one AudioContext timeline. A fast response
// intentionally arrives before the hand reaches the chin.
export const scenarios = {
  normal: { listen:1.5, think:6.25, start:speechStart, wait:4.5, tail:2 },
  fast: { listen:.5, think:1.65, start:2.55, wait:1.5, tail:1.25 },
  long: { listen:1.5, think:6.25, start:52, wait:4.5, tail:2 },
};

export function dialogueFrame(t, duration, interruptedAt = null, cues = scenarios.normal) {
  const end = cues.start + duration;
  const cut = interruptedAt != null && t >= interruptedAt;
  const returnAt = cut ? interruptedAt + 4.5 : end + cues.wait;
  let phase = 0;
  if (t < returnAt) {
    if (cut) phase = 1;
    else if (t >= end) phase = 4;
    else if (t >= cues.start - .75) phase = 3;
    else if (t >= cues.think) phase = 2;
    else if (t >= cues.listen) phase = 1;
  }
  const speech = phase === 3 && t >= cues.start ? t - cues.start : null;
  const pose = speech == null ? poses[phase] : speech >= duration*.65 ? 'speaking_7'
    : speech >= duration*.32 ? 'speaking_3' : 'speaking_1';
  return {phase, state:states[phase], pose, speech, cut, time:t, done:t >= returnAt+cues.tail,
    canReply:phase===1 || (phase===2 && t+replyLead<cues.start), canInterrupt:phase===2 || phase===3 || phase===4};
}

// A single replaceable turn. Reuse the clip, never a stopped source node.
// There are no queued timers that can start a previous response later.
export class DialogueSession {
  cut = null;
  turn = 1;
  constructor(duration, scenario = 'normal') {
    if (!Object.hasOwn(scenarios,scenario)) throw Error('Unknown dialogue scenario');
    this.duration = duration;
    this.cues = scenarios[scenario];
  }
  at(t) { return dialogueFrame(t,this.duration,this.cut,this.cues); }
  interrupt(t) {
    if (!this.at(t).canInterrupt) return false;
    this.cut = t;
    return true;
  }
  reply(t) {
    if (!this.at(t).canReply) return false;
    this.cues = {...this.cues,listen:t,think:t,start:t+replyLead};
    this.cut = null;
    this.turn++;
    return true;
  }
}

// Use the same reference keys as the art comparison, leaving the rig's
// arm, hand, breathing and voice controls with their respective drivers.
export function expressionCue(pose, settled) {
  const hold = (a,b,c,d) => ease(settled,a,b) - ease(settled,c,d);
  switch (pose) {
    case 'collecting_1': return ['collecting_4',hold(.43,1.38,2.1,3.32)];
    case 'sending_1': return ['sending_5',hold(.23,.82,1.35,2.12)];
    case 'hot_listen_1': return settled < 1.74
      ? ['hot_listen_2',hold(.15,.83,1.12,1.74)]
      : ['hot_listen_3',hold(1.74,2.35,2.62,3.33)];
    default: return [pose,0];
  }
}
