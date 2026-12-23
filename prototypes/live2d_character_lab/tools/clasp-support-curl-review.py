"""Register the support hand and its half-curl at their native wrist point."""
from pathlib import Path
import json
import math
from PIL import Image, ImageDraw, ImageFont
import numpy as np

lab=Path(__file__).resolve().parents[1]
folder=lab/'authoring/gesture-g2e'
out=lab/'reports/g2/g2e'
rects=json.loads((folder/'parts.json').read_text())
rects.update(json.loads((folder/'inbetween-parts.json').read_text()))
angle=math.atan2(1548-1459,1013-1147)
c,s=math.cos(angle),math.sin(angle)
def canonical(name):
    rect=rects[name]
    x=1147-600-rect['left'];y=1459-rect['top']
    return Image.open(folder/(name+'.png')).convert('RGBA').transform((400,258),Image.Transform.AFFINE,
        (c,-s,x-90*c+124*s,s,c,y-90*s-124*c),Image.Resampling.BICUBIC)
opened=canonical('ClaspSupportRelease');curled=canonical('ClaspCupHalf')
font=ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',20)
sheet=Image.new('RGB',(900,300),'#eeede8');pen=ImageDraw.Draw(sheet)
for i,(title,im) in enumerate([('原畫支撐手',opened),('托肘前的中間手型',curled),('同腕點、同角度疊圖',None)]):
    def on_paper(rgba):
        paper=Image.new('RGBA',rgba.size,'#eeede8');paper.alpha_composite(rgba);return paper.convert('RGB')
    panel=on_paper(im) if im else Image.blend(on_paper(opened),on_paper(curled),.5)
    sheet.paste(panel.crop((40,26,363,250)).resize((300,218),Image.Resampling.LANCZOS),(300*i,42))
    pen.text((8+300*i,9),title,font=font,fill='#26323c')
pen.text((10,260),'腕部、掌根與拇指根沿用原圖。重疊的指尖顯示繞指節彎曲的方向。',font=font,fill='#26323c')
out.mkdir(parents=True,exist_ok=True)
sheet.save(out/'support-curl-proportions.png')
# Compare the actual prepared bitmaps in their common native pixel grid.
a,b=rects['ClaspSupportRelease'],rects['ClaspCupHalf']
imgs=[]
for name,rect in [('ClaspSupportRelease',a),('ClaspCupHalf',b)]:
    plane=Image.new('RGBA',(600,560))
    plane.paste(Image.open(folder/(name+'.png')),(rect['left']-250,rect['top']-1200))
    imgs.append(np.asarray(plane,dtype=int))
y,x=np.mgrid[:560,:600]
u=(x+850-1147)*c+(y+1200-1459)*s
mask=(u<135)&(imgs[0][:,:,3]>200)
delta=np.abs(imgs[0]-imgs[1])[mask]
result={'nativeOpaqueWristAndPalmPixels':int(mask.sum()),'maxChannelDifference':int(delta.max()),
        'meanAbsoluteChannelDifference':float(delta.mean()),'knuckleRotationDegrees':math.degrees(.36)}
# Compare painted ink near the four visible tips after rotating back. Their
# anatomical names are ambiguous where the thumb is hidden by the palm.
from scipy.spatial import cKDTree
def ink_points(image):
    rgba=np.asarray(image)
    yy,xx=np.where((rgba[:,:,:3].max(axis=2)<150)&(rgba[:,:,3]>150))
    return np.column_stack((xx-90,yy-124))
source_tree=cKDTree(ink_points(opened))
target_tree=cKDTree(ink_points(curled))
pivot=np.array([153,14])
rotation=np.array([[math.cos(.36),-math.sin(.36)],[math.sin(.36),math.cos(.36)]])
landmarks=[]
for x,y in [(302,106),(324,122),(339,135),(344,154)]:
    tip=source_tree.data[source_tree.query([x-95,y-170])[1]]
    expected=pivot+rotation@(tip-pivot)
    distance,index=target_tree.query(expected)
    observed=target_tree.data[index]
    landmarks.append(dict(source=tip.tolist(),expected=expected.tolist(),observed=observed.tolist(),
        inkDistancePx=float(distance),radiusErrorPx=float(abs(np.linalg.norm(observed-pivot)-np.linalg.norm(tip-pivot)))))
result['visibleTipInk']=landmarks
(out/'support-curl-proportions.json').write_text(json.dumps(result,indent=2)+'\n')
if result['maxChannelDifference']>1:raise ValueError(result)
if max(p['inkDistancePx'] for p in landmarks)>2:raise ValueError(landmarks)
