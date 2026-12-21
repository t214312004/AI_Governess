// The v11 lip drawing looks like a closed line below roughly 0.25.
// Lift quiet syllables above that region without amplifying room noise
// or changing the full-open end of the range.
export function rmsToMouth(samples, volume = 1) {
  if (!samples.length || volume <= 0) return 0;
  let energy = 0;
  for (const x of samples) energy += x * x;
  const rms = Math.sqrt(energy / samples.length) * volume;
  if (rms <= .006) return 0;
  if (rms < .024) return .36 * (rms - .006) / .018;
  if (rms < .085) return .36 + .25 * (rms - .024) / .061;
  return Math.min(1, .61 + 8 * (rms - .085));
}

// Use only samples already played. A forward window anticipated each onset.
export function dialogueLevel(samples, rate, seconds) {
  const end = Math.min(samples.length, Math.floor(seconds * rate));
  if (end <= 0) return 0;
  return rmsToMouth(samples.subarray(Math.max(0, end - Math.ceil(rate / 24)), end));
}

export function approachMouth(current, target, dt) {
  // Allow a vowel to taper while it is audible. Release promptly in silence.
  // Explicit interruption, seek and mute still bypass this filter.
  const tau = target > current ? .035 : target > 0 ? .093 : .063;
  return target + (current - target) * Math.exp(-Math.max(0, dt) / tau);
}
