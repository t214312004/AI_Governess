"""Compare the original pose with the native Cubism render in source coordinates."""
from pathlib import Path
import json
import math
import numpy as np
from PIL import Image,ImageDraw,ImageFont

lab=Path(__file__).resolve().parents[1]
out=lab/'reports/g2/g2c'
art=lab/'authoring/gesture-g2c'
reg=json.loads((art/'registration.json').read_text())
ref=Image.open(lab.parents[1]/'ai_voice_assistant/assets/states/layers/speaking_7.png').convert('RGBA')
model=Image.open(out/'right-1.png').convert('RGBA')
scale=model.width/1540
def crop_model(im,box,size):
    b=[(v-(345 if i%2==0 else 105))*scale for i,v in enumerate(box)]
    return im.transform(size,Image.Transform.EXTENT,b,Image.Resampling.BICUBIC)
def flatten(im):
    base=Image.new('RGBA',im.size,'#e7e6e3')
    base.alpha_composite(im)
    return base.convert('RGB')
def label(canvas,at,label):
    ImageDraw.Draw(canvas).text(at,label,font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',19),fill='#27344a')
arm=(545,605,1005,1405)
size=(276,480)
original=flatten(ref.crop(arm).resize(size,Image.Resampling.LANCZOS))
endpoint=flatten(crop_model(model,arm,size))
compare=Image.new('RGB',(3*size[0],size[1]+40),'#faf9f6')
for n,(im,title) in enumerate([(original,'speaking_7'),(endpoint,'Cubism'),(Image.blend(original,endpoint,.5),'50% overlay')]):
    compare.paste(im,(n*size[0],40));label(compare,(n*size[0]+12,8),title)
compare.save(out/'source-overlay.png')
# Detail panel compares shapes after applying the measured wrist translation.
# Keep the same scale for both images; the first sheet above retains the absolute placement.
bounds=(590,700,898,1008);size=(308,308)
origin=flatten(ref.crop(bounds))
dx,dy=reg['handTranslation']
world=[v+(dx if i%2==0 else dy) for i,v in enumerate(bounds)]
detail=flatten(crop_model(model,world,size))
panel=Image.new('RGB',(3*size[0],size[1]+40),'#faf9f6')
for n,(im,title) in enumerate([(origin,'Original hand'),(detail,'Wrist-aligned Cubism'),(Image.blend(origin,detail,.5),'50% overlay')]):
    panel.paste(im,(n*size[0],40));label(panel,(n*size[0]+12,8),title)
panel.save(out/'hand-overlay.png')

# Match local colour/ink patches against the final composite. This detects a
# trimmed PNG being fitted to its padded rectangle even when bone lengths pass.
source=np.asarray(flatten(ref),dtype=float)
registered=model.transform((1100,1400),Image.Transform.AFFINE,
                          (scale,0,-345*scale,0,scale,-105*scale),Image.Resampling.BICUBIC)
render=np.asarray(flatten(registered),dtype=float)
matches={}
for name,(x,y) in dict(thumbTip=(745,758),fingerOutline=(646,724),
                       palmCrease=(710,817),thumbBase=(791,860),wrist=(815,927)).items():
    patch=source[y-12:y+13,x-12:x+13]
    cx,cy=round(x+dx),round(y+dy)
    def error(v):
        vx,vy=v
        difference=patch-render[cy+vy-12:cy+vy+13,cx+vx-12:cx+vx+13]
        return np.abs(difference).mean()
    shift=min(((i,j) for i in range(-20,21) for j in range(-20,21)),key=error)
    matches[name]=dict(offsetPx=shift,errorPx=math.hypot(*shift))
(out/'hand-registration.json').write_text(json.dumps(matches,indent=2)+'\n')
if max(m['errorPx'] for m in matches.values())>3:
    raise ValueError(f'Wrist-aligned source and model differ: {matches}')
