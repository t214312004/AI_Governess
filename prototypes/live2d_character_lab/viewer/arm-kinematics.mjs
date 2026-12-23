function pitch(dx, dy, length) {
  const ratio = Math.hypot(dx, dy) / length;
  // Mirroring source coordinates can move a fully extended bone by a few ULPs.
  return ratio >= 1 - 8 * Number.EPSILON ? 0 : Math.acos(ratio);
}

/** Orthographic projection of a fixed-length bone. Angles are in radians. */
export function projectBone(fromRoot, fromTip, toRoot, toTip, length, turnProgress, depthProgress) {
  const dx0 = fromTip[0] - fromRoot[0], dy0 = fromTip[1] - fromRoot[1];
  const dx1 = toTip[0] - toRoot[0], dy1 = toTip[1] - toRoot[1];
  const yaw0 = Math.atan2(dy0, dx0);
  const turn = Math.atan2(dy1, dx1) - yaw0;
  const yaw = yaw0 + turnProgress * Math.atan2(Math.sin(turn), Math.cos(turn));
  const pitch0 = pitch(dx0, dy0, length);
  const pitch1 = pitch(dx1, dy1, length);
  const depth = pitch0 + depthProgress * (pitch1 - pitch0);
  const radius = length * Math.cos(depth);
  return {dx:radius * Math.cos(yaw), dy:radius * Math.sin(yaw), depth, yaw};
}

export function sampleArm(from, to, lengths, upperProgress, lowerProgress, depthProgress = lowerProgress) {
  const upper = projectBone(from.shoulder, from.elbow, to.shoulder, to.elbow,
    lengths.upperLength, upperProgress, upperProgress);
  const lower = projectBone(from.elbow, from.wrist, to.elbow, to.wrist,
    lengths.forearmLength, lowerProgress, depthProgress);
  const shoulder = from.shoulder.map((coordinate, i) =>
    coordinate + (to.shoulder[i] - coordinate) * upperProgress);
  const elbow = [shoulder[0] + upper.dx, shoulder[1] + upper.dy];
  const wrist = [elbow[0] + lower.dx, elbow[1] + lower.dy];
  return {shoulder, elbow, wrist, upperDepth:upper.depth, lowerDepth:lower.depth, lowerAngle:lower.yaw};
}
