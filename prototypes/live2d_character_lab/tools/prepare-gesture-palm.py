"""Register the speaking_7 palm at the raised elbow, in original source pixels."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

lab = Path(__file__).resolve().parents[1]
out = lab / 'authoring/gesture-g2c'
out.mkdir(exist_ok=True)
source = lab.parents[1] / 'ai_voice_assistant/assets/states/layers'
im = np.array(Image.open(source / 'speaking_7.png').convert('RGBA'))
other = np.array(Image.open(source / 'speaking_8.png').convert('RGBA'))
if not np.array_equal(im[710:1348, 605:933], other[710:1348, 605:933]):
    raise ValueError('Recheck both palm references before extracting')

# Trace the outer ink of the foreground limb only where it overlaps other clothing.
right = [(710,710),(742,727),(747,749),(756,758),(770,775),(800,807),(810,818),(820,831),
         (830,842),(840,851),(850,858),(860,862),(870,865),(890,866),(910,868),
         (930,870),(950,871),(975,873),(1000,876),(1020,878),(1029,880),
         (1032,886),(1038,892),(1045,900),(1052,903),(1070,904),(1090,905),
         (1110,908),(1120,909),(1140,911),(1160,913),(1180,919),(1200,926),
         (1220,930),(1240,931),(1260,928),(1280,921),(1300,911),(1320,896),
         (1330,888),(1336,879),(1340,874),(1344,865),(1347,857)]
left = [(710,570),(918,570),(930,784),(940,786),(950,787),(975,788),(1000,788),
        (1025,789),(1033,783),(1038,777),(1045,771),(1052,768),(1070,767),
        (1110,767),(1140,767),(1160,767),(1180,764),(1200,761),(1220,758),
        (1240,761),(1260,767),(1280,776),(1300,789),(1320,803),(1330,812),
        (1336,819),(1340,825),(1344,835),(1347,844)]
x0,y0,x1,y1 = 586,707,935,1348
patch = im[y0:y1,x0:x1].copy()
xx,yy = np.meshgrid(np.arange(x0,x1), np.arange(y0,y1))
def edge(points):
    rows, xs = zip(*points)
    return np.interp(yy, rows, xs)
cover = np.minimum(np.clip(xx-edge(left)+.5,0,1), np.clip(edge(right)-xx+.5,0,1))
# Above the wrist the transparent source owns the silhouette, including the
# gap between the thumb and index finger. Exclude the shoulder beyond this gap.
# Track the original outer thumb tip, which appears before the shoulder.
for y in range(743,755):
    candidates = np.flatnonzero(im[y,735:775,3] > 90) + 735
    if len(candidates):
        cover[y-y0] = (xx[y-y0] <= candidates[-1]+1)
patch[:,:,3] = np.rint(patch[:,:,3]*cover)
# Two fingertips are vertically clipped in both originals at x=615. Continue
# their individual ink and skin bands into rounded caps from the first intact column.
for top,bottom,length,rise in [(720,740,14,8),(739,759,10,8)]:
    for x in range(617-length,618):
        t=(617-x)/length
        half=(bottom-top)/2*math.sqrt(max(0,1-t*t))
        center=(top+bottom)/2-rise*t
        for y in range(math.floor(center-half-1),math.ceil(center+half+1)):
            if half < .01:
                continue
            offset=y-center
            coverage=np.clip(half+.5-abs(offset),0,1)
            if coverage<=0:
                continue
            sy=int(np.clip(round((top+bottom)/2+offset*(bottom-top)/2/half),top,bottom))
            color=im[sy,618,:3].astype(float)
            ink=np.clip((2.2-(half-abs(offset)))*min(1,4*t),0,1)
            patch[y-y0,x-x0]=[*np.rint(color*(1-ink)+np.array([43,23,18])*ink),round(255*coverage)]

spec=json.loads((lab/'design/gesture-g2a.json').read_text())
fit=json.loads((lab/'authoring/gesture-g2a/arm-fit.json').read_text())
elbow=np.array([850.01,1282.30])
src_elbow=np.array([845.,1289.])
src_wrist=np.array([826.,938.])
wrist=elbow+(src_wrist-src_elbow)*fit['forearmLength']/np.linalg.norm(src_wrist-src_elbow)
# Map the printed sleeve to the common bone. Translate the hand rigidly above
# the wrist, preserving palm breadth, thumb-web angle and individual fingertip lengths.
dy=elbow[1]-src_elbow[1]
hand_shift=wrist-src_wrist
dest_top=math.floor(y0+hand_shift[1])
dest_bottom=math.ceil(y1+dy)
dest_left=math.floor(x0+min(hand_shift[0],elbow[0]-src_elbow[0]))-2
dest_right=math.ceil(x1+max(hand_shift[0],elbow[0]-src_elbow[0]))+2
rows=np.arange(dest_top,dest_bottom)
sy=np.interp(rows,[dest_top,wrist[1],elbow[1],dest_bottom],
             [dest_top-hand_shift[1],src_wrist[1],src_elbow[1],dest_bottom-dy])
sx=np.interp(rows,[wrist[1],elbow[1]],[hand_shift[0],elbow[0]-src_elbow[0]])
sprite=Image.fromarray(patch)
# Per-strip inverse affine mapping keeps the elbow cap and hand at their source size.
planes=[]
for y,src_y,shift in zip(rows,sy,sx):
    plane=sprite.transform((dest_right-dest_left,1), Image.Transform.AFFINE,
                           (1,0,dest_left-shift-x0,0,1,src_y-y0),Image.Resampling.BICUBIC)
    planes.append(plane)
art=Image.new('RGBA',(dest_right-dest_left,len(rows)))
for j,plane in enumerate(planes):
    art.paste(plane,(0,j))
axis=spec['mirrorAxis']
rects={}
for side in ('Right','Left'):
    name='GesturePalmUp'+side
    mirrored=side=='Left'
    sprite=art.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if mirrored else art
    # PSD2Live imports the alpha bounding box, not the padded PNG dimensions.
    # Keep each source pixel at the same canvas scale after trimming.
    l,t,r,b=sprite.getchannel('A').getbbox()
    sprite.save(out/(name+'.png'))
    rects[name]=dict(left=(2*axis-dest_right if mirrored else dest_left)+l-spec['coordinateOrigin'][0],
                     top=dest_top+t,width=r-l,height=b-t)
(out/'registration.json').write_text(json.dumps(dict(parts=rects, elbow=elbow.tolist(),
    wrist=wrist.tolist(), sourceWrist=src_wrist.tolist(),sourceElbow=src_elbow.tolist(),
    handTranslation=hand_shift.tolist()),indent=2)+'\n')
