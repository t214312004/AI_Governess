"""Fit wrist-local ink correspondences from equal-angle, isolated Cubism drawings."""
import base64
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, maximum_filter
from scipy.interpolate import RBFInterpolator
import cv2

folder=Path(sys.argv[1]); target=Path(sys.argv[2])
poses=json.loads((folder/'mesh.json').read_text())['poses']
# The lattice covers only the palm and fingers; all distances use source pixels.
origin=(-16,-144); spacing=4; width,height=81,75
yy,xx=np.mgrid[:1+(height-1)*spacing,:1+(width-1)*spacing].astype('float32')
def remap(field,x,y):
    return cv2.remap(field,x.astype('float32'),y.astype('float32'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
def smooth(a,b,x):
    t=np.clip((x-a)/(b-a),0,1);return t*t*(3-2*t)
def regularize(lattice):
    # In a bilinear cell the Jacobian is a convex combination of its corner
    # values. Bound its spectral norm at all four corners after quantization.
    # Then M + (w-.5)*flow(M) is one-to-one throughout the handoff.
    for iteration in range(40):
        quant=np.rint(lattice*2)/2
        dx=np.diff(quant,axis=1)/spacing;dy=np.diff(quant,axis=0)/spacing
        stretch=np.zeros((height-1,width-1))
        for horizontal in (dx[:-1],dx[1:]):
            for vertical in (dy[:,:-1],dy[:,1:]):
                grad=np.stack((horizontal,vertical),axis=-1)
                stretch=np.maximum(stretch,np.linalg.svd(grad,compute_uv=False)[:,:,0])
        if stretch.max()<=1.25:
            return quant
        if iteration>=24:
            lattice*=min(.95,1.1/stretch.max())
        hot=np.pad(stretch>1.25,((0,1),(0,1)))
        gain=gaussian_filter(maximum_filter(hot,size=3).astype(float),1)[:,:,None]
        lattice+=gain*(gaussian_filter(lattice,(1.2,1.2,0))-lattice)
        lattice[:,origin[0]+np.arange(width)*spacing<=88]=0
        lattice[[0,-1]]=0;lattice[:,[0,-1]]=0
    raise ValueError(f'Ink gradient remains {stretch.max():.3f}')

def landmark_flow(groups):
    """Interpolate the same anatomical stroke on either side of the exposure."""
    pairs=np.asarray([point for points in groups.values() for point in points])
    old,new=pairs[:,:2],pairs[:,2:]
    mid=(old+new)/2
    # Additional stationary points along the wrist prevent the finger controls
    # from rotating the proximal palm. The atlas is also pinned at its border.
    fixed=[(u,v) for u in [60,88] for v in range(-125,126,25)]
    fixed += [(u,v) for u in range(-16,305,16) for v in [-144,152]]
    fixed += [(304,v) for v in range(-128,145,16)]
    positions=np.vstack((mid,fixed))
    displacements=np.vstack((new-old,np.zeros((len(fixed),2))))
    spline=RBFInterpolator(positions,displacements,smoothing=40)
    coords=np.stack((xx[::spacing,::spacing]+origin[0],yy[::spacing,::spacing]+origin[1]),axis=-1)
    return spline(coords.reshape(-1,2)).reshape(height,width,2)

labels=Path(__file__).resolve().parents[1]/'design/clasp-finger-landmarks.json'
landmarks=json.loads(labels.read_text())
maps={}
for time,name in [(.2,'release'),(.245,'chin'),(.774,'elbow')]:
    pose=poses[str(time)][int(time>.5)]
    wx,wy=(np.array(pose['wrist'])-[345,105])*900/1540
    c=math.cos(pose['handAngle'])*900/1540;s=math.sin(pose['handAngle'])*900/1540
    def local(label):
        img=Image.open(folder/f'{label}{time}.png').convert('RGBA')
        return np.asarray(img.transform((xx.shape[1],xx.shape[0]), Image.Transform.AFFINE,
            (c,-s,wx+c*origin[0]-s*origin[1],s,c,wy+s*origin[0]+c*origin[1]),Image.Resampling.BICUBIC))
    cuff=local('cuff')[:,:,3]/255 if time>.5 else 0
    def plate(label):
        rgba=local(label);alpha=rgba[:,:,3]/255
        # A quiet mid-grey ground separates dark ink, light skin and the silhouette.
        tone=rgba[:,:,:3] @ np.array([.299,.587,.114])
        return np.uint8(np.rint((tone*alpha+115*(1-alpha))*(1-cuff)+115*cuff))
    a,b=plate('a'),plate('b')
    def flow(source,dest):
        solver=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        solver.setFinestScale(0);solver.setPatchSize(12);solver.setPatchStride(3)
        value=solver.calc(source,dest,None)
        return gaussian_filter(value,(2.0,2.0,0))
    forward,back=flow(a,b),flow(b,a)
    def midpoint(field):
        v=field.copy()
        for _ in range(5):v=remap(field,xx-.5*v[:,:,0],yy-.5*v[:,:,1])
        return v
    v=(midpoint(forward)-midpoint(back))*.5
    window=smooth(88,145,xx+origin[0])*smooth(0,16,yy)*smooth(0,16,yy[-1]-yy)*smooth(0,16,xx[:,-1:]-xx)
    v*=window[:,:,None]
    lattice=v[::spacing,::spacing].copy()
    if name in landmarks:
        lattice=landmark_flow(landmarks[name])
        lattice*=smooth(88,114,xx[::spacing,::spacing]+origin[0])[:,:,None]
        lattice[[0,-1]]=0;lattice[:,[0,-1]]=0
    lattice=regularize(lattice)
    encoded=np.uint8(np.clip(lattice*2+128,0,255))
    maps[name]=base64.b64encode(encoded.tobytes()).decode('ascii')
target.write_text(json.dumps(dict(origin=origin,spacing=spacing,width=width,height=height,maps=maps),indent=2)+'\n')
