"""Build the two hand inbetweens in the original clasp registration (source pixels)."""
import json
import numpy as np
from pathlib import Path
from PIL import Image
from scipy.ndimage import map_coordinates
from scipy.interpolate import PchipInterpolator

lab = Path(__file__).resolve().parents[1]
folder = lab / 'authoring/gesture-g2e'
rects = json.loads((folder / 'parts.json').read_text())
def smooth(low, high, value):
    t = np.clip((value-low)/(high-low), 0, 1)
    return t*t*(3-2*t)

def sample(picture, x, y):
    rgba = np.asarray(picture.convert('RGBA'), dtype=float)
    rgba[:,:,:3] *= rgba[:,:,3:]/255
    return np.stack([map_coordinates(plane,[y,x],order=1) for plane in rgba.transpose(2,0,1)],axis=-1)

def rotate(x,y,a):
    return np.cos(a)*x-np.sin(a)*y,np.sin(a)*x+np.cos(a)*y

out = {}
for arm,name,source,wrist,marker in [
    (0,'ClaspLiftHalf','ClaspLiftSkin',(991,1370),(1134,1447)),
    (1,'ClaspCupHalf','ClaspSupportRelease',(1147,1459),(1013,1548))]:
    rect = rects[source]
    base = Image.open(folder / (source+'.png'))
    x0,y0 = rect['left']+600-70,rect['top']-70
    y,x = np.mgrid[:base.height+140,:base.width+140]
    dx,dy = x+x0-wrist[0],y+y0-wrist[1]
    angle = np.arctan2(marker[1]-wrist[1],marker[0]-wrist[0])
    u,v = rotate(dx,dy,-angle)
    def original(a,b):
        dx,dy=rotate(a,b,angle)
        return sample(base,dx+wrist[0]-rect['left']-600,dy+wrist[1]-rect['top'])
    rgba=original(u,v)
    if arm==0:
        # One similarity transform from the drawing's wrist and knuckle row.
        # Match the shared palm width once; use the original proximal wrist.
        redraw=Image.open(folder/'ClaspLiftHalfSource.png')
        def lifted(a,b):
            gu,gv=rotate(a,b,.10)
            return sample(redraw,630+gu/.2605,407+gv/.2605)
        # Align the two boundary strokes through the wrist overlap before
        # mixing skin colour. Keep the incoming digits at their uniform scale.
        cols,rows=np.meshgrid(np.arange(-1,85),np.arange(-150,151))
        def edges(img):
            inside=img[:,:,3]>127
            return (rows[0,0]+np.argmax(inside,axis=0),rows[-1,0]-np.argmax(inside[::-1],axis=0))
        def borders(img):
            return [np.interp(u,cols[0],r) for r in edges(img)]
        lo,hi=borders(original(cols,rows));newlo,newhi=borders(lifted(cols,rows))
        w=smooth(15,80,u)
        edge_lo=(1-w)*lo+w*newlo;edge_hi=(1-w)*hi+w*newhi
        cross=(v-edge_lo)/np.maximum(1,edge_hi-edge_lo)
        orig=original(u,np.where(u<80,lo+cross*(hi-lo),v))
        new=lifted(u,np.where(u<80,newlo+cross*(newhi-newlo),v))
        rgba=orig*(1-w[...,None])+new*w[...,None]
    else:
        # The far thumb is occluded in the original. Keep its root and the
        # palm untouched. Curl the visible distal fingers around the knuckles.
        # A rotation around one centre preserves each point's pivot radius.
        pivot=(153,14)
        a,b=u-pivot[0],v-pivot[1]
        dst_angle=np.arctan2(b,a)
        radius=np.hypot(a,b)
        # Solve the angular inverse. The transition is confined to the joints.
        src_angle=dst_angle.copy()
        for _ in range(16):
            local_x=radius*np.cos(src_angle)
            src_angle=dst_angle-.36*smooth(-10,31,local_x)
        pu=pivot[0]+radius*np.cos(src_angle)
        pv=pivot[1]+radius*np.sin(src_angle)
        rgba=original(pu,pv)
        # The open clasp carries a sliver of the opposite garment outside
        # the existing ink. Trace its real lower outline in wrist coordinates.
        cx,cy=pu+95,pv+170
        trace_x=[228,240,250,260,270,280,290,300,310,320,330,340,346]
        trace_y=[242,238,234,231,226,222,217,211,201,189,175,164,157]
        bottom=PchipInterpolator(trace_x,trace_y)(np.clip(cx,trace_x[0],trace_x[-1]))
        col,row=np.meshgrid(np.arange(222,347),np.arange(80,251))
        source_pixels=original(col-95,row-170)
        ink=(source_pixels[:,:,3]>140)&(source_pixels[:,:,0]<140)
        valid=ink.any(axis=0)
        top=np.interp(cx,col[0,valid],row[0,0]+np.argmax(ink,axis=0)[valid])
        coverage=np.clip(np.minimum(cy-top+.9,bottom-cy+1.1),0,1)
        keep=1-smooth(135,149,pu)*(1-coverage)
        rgba*=keep[...,None]
    alpha=rgba[:,:,3:]
    rgb=rgba[:,:,:3]*255/np.maximum(alpha,1e-9)
    result=Image.fromarray(np.clip(np.dstack((rgb,alpha)).round(),0,255).astype('uint8'))
    bounds=result.getchannel('A').getbbox()
    result.crop(bounds).save(folder/(name+'.png'))
    out[name]=dict(left=x0+bounds[0]-600,top=y0+bounds[1],width=bounds[2]-bounds[0],height=bounds[3]-bounds[1])
(folder/'inbetween-parts.json').write_text(json.dumps(out,indent=2)+'\n')
