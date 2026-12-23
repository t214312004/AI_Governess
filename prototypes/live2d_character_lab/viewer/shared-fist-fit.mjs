// Bind the fist once in the waist pose. Both wrist and internal elbow pivots
// then move with the very same image, including at partial sleeve occlusion.
export function fitSharedFist(poses, frameHands, registration) {
  const byId=new Map(registration.map(r=>[r.id.slice(3),r]));
  const master=byId.get('waist-loose-fist');
  const rest=poses.speaking_3.left;
  const dx=rest.elbow[0]-rest.wrist[0],dy=rest.elbow[1]-rest.wrist[1];
  const fitted={};
  for(const [frame,pose] of Object.entries(poses)){
    const art=byId.get(frameHands[frame].left);
    if(art.texture!==master.texture) { fitted[frame]=pose; continue; }
    const placement=art.indexPreview?.frame===frame?art.indexPreview:art;
    const wrist=placement.sourceWrist;
    const angle=(placement.rotationDegrees-master.rotationDegrees)*Math.PI/180;
    const elbow=[wrist[0]+dx*Math.cos(angle)-dy*Math.sin(angle),
                 wrist[1]+dx*Math.sin(angle)+dy*Math.cos(angle)];
    fitted[frame]={...pose,left:{shoulder:pose.left.shoulder,elbow,wrist},
      contact:art.id===master.id?'free':'elbow-on-fist'};
  }
  return fitted;
}
