// Locate each neutral landmark in the Core ArtMesh and follow its triangle in the rendered pose.
export function track(reference, posed, [x,y]) {
  const {indices,sourceVertices:v}=reference;
  const q=posed.sourceVertices;
  for (let i=0;i<indices.length;i+=3) {
    const [a,b,c]=indices.slice(i,i+3).map(j=>2*j);
    const dx=v[b]-v[a], dy=v[b+1]-v[a+1], ex=v[c]-v[a], ey=v[c+1]-v[a+1];
    const det=dx*ey-dy*ex;
    if(Math.abs(det)<1e-6) continue;
    const u=((x-v[a])*ey-(y-v[a+1])*ex)/det;
    const w=(dx*(y-v[a+1])-dy*(x-v[a]))/det;
    if(Math.min(u,w,1-u-w)>=-.001)
      return [q[a]+u*(q[b]-q[a])+w*(q[c]-q[a]),q[a+1]+u*(q[b+1]-q[a+1])+w*(q[c+1]-q[a+1])];
  }
  throw Error('Unbound landmark at '+[x,y]);
}
