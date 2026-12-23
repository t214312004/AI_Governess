// Pure-JS 2nd-order damped spring-pendulum physics for Sophia v3 secondary motion.
// Think of each channel as a simple C struct { float x, v, k, c, limit; } stepped via symplectic Euler.

const clamp = (x, lo = -1, hi = 1) => Math.min(hi, Math.max(lo, x));

const CHANNELS = {
  ParamHairFront:    { k: 115, c: 14.5, gainVelX: -0.020, gainTilt: 0.022, gainBodyZ: 0.014, gainBreath: 0.04,  wind: 0.022 },
  ParamHairSideR:    { k: 78,  c: 10.8, gainVelX: -0.036, gainTilt: 0.050, gainBodyZ: 0.032, gainBreath: 0.06,  wind: 0.038 },
  ParamHairSideL:    { k: 72,  c: 10.4, gainVelX: -0.038, gainTilt: 0.052, gainBodyZ: 0.034, gainBreath: -0.05, wind: 0.040 },
  ParamHairBack:     { k: 48,  c: 8.6,  gainVelX: -0.030, gainTilt: 0.038, gainBodyZ: 0.042, gainBreath: 0.05,  wind: 0.028 },
  ParamEarringSwing: { k: 150, c: 12.0, gainVelX: -0.042, gainTilt: 0.072, gainBodyZ: 0.036, gainBreath: 0.02,  wind: 0.018 },
};

export function createPhysics() {
  const state = Object.fromEntries(
    Object.keys(CHANNELS).map((id) => [id, { x: 0, v: 0 }])
  );
  let prev = null;
  let time = 0;

  function reset() {
    for (const s of Object.values(state)) {
      s.x = 0;
      s.v = 0;
    }
    prev = null;
    time = 0;
  }

  function step(rawDt, inputs = {}) {
    const dt = Number.isFinite(rawDt) ? Math.min(0.05, Math.max(0, rawDt)) : 0;
    const ax = Number(inputs.ParamAngleX ?? 0);
    const ay = Number(inputs.ParamAngleY ?? 0);
    const tilt = Number(inputs.ParamHeadTilt ?? 0);
    const bz = Number(inputs.ParamBodyAngleZ ?? 0);
    const breath = Number(inputs.ParamBreath ?? 0);
    const armShift = Number(inputs.ParamArmRightUpperAngle ?? 0);

    // Estimate instantaneous angular velocity safely
    let velX = 0;
    let velTilt = 0;
    if (prev && dt > 1e-4) {
      velX = clamp((ax - prev.ax) / dt, -45, 45);
      velTilt = clamp((tilt - prev.tilt) / dt, -35, 35);
    }
    prev = { ax, ay, tilt, bz, armShift };

    if (dt === 0) {
      return Object.fromEntries(
        Object.entries(state).map(([id, s]) => [id, clamp(s.x)])
      );
    }

    const subSteps = Math.max(1, Math.ceil(dt / 0.01));
    const h = dt / subSteps;
    for (let i = 0; i < subSteps; i++) {
      time += h;
      // Gentle multi-harmonic ambient breeze (zero jitter, organic calm)
      const breeze = Math.sin(time * 1.13) * 0.6 + Math.sin(time * 0.59 + 1.1) * 0.4;
      for (const [id, cfg] of Object.entries(CHANNELS)) {
        const s = state[id];
        const phase = id === 'ParamHairSideL' ? 0.45 : id === 'ParamHairBack' ? -0.6 : 0;
        const localBreeze = breeze * Math.cos(phase) + Math.sin(time * 0.87 + phase) * 0.25;
        const target = clamp(
          velX * cfg.gainVelX
          + (tilt + velTilt * 0.14) * cfg.gainTilt
          + bz * cfg.gainBodyZ
          + (breath - 0.5) * cfg.gainBreath
          + localBreeze * cfg.wind
          + (id === 'ParamHairSideR' ? Number(inputs.ParamTorsoTurn ?? 0) * 0.08 : 0)
        );
        const accel = cfg.k * (target - s.x) - cfg.c * s.v;
        s.v += accel * h;
        s.x = clamp(s.x + s.v * h, -1, 1);
      }
    }

    return Object.fromEntries(
      Object.entries(state).map(([id, s]) => [id, Number(clamp(s.x).toFixed(5))])
    );
  }

  return { step, reset };
}
