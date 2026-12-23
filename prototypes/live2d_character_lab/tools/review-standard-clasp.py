"""Verify the textures actually sampled by Cubism in the resting clasp pose."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import binary_erosion, distance_transform_edt

lab = Path(__file__).resolve().parents[1]
captures = Path(sys.argv[1])
folder = lab/'authoring/standard-hands'
source = lab/'authoring/gesture-g2e'
report = lab/'reports/g2/g2e'
rects = json.loads((source/'parts.json').read_text())
poses = json.loads((folder/'source-poses.json').read_text(encoding='utf8'))[:2]
scale = 1540/900
sheet = Image.new('RGB',(1200,440),'#eeeae4')
pen = ImageDraw.Draw(sheet)
font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',16)
results = []
for row,(pose,mesh,shot) in enumerate(zip(poses,['ClaspLiftSkin','ClaspSupportRelease'],
                                         ['active-palm-0.png','support-palm-0.png'])):
    r = rects[mesh]
    def texture(directory):
        with Image.open(directory/(mesh+'.png')) as art:
            return art.convert('RGBA').transform((900,900),Image.Transform.AFFINE,
                (scale,0,345-r['left']-600,0,scale,105-r['top']),Image.Resampling.BILINEAR)
    old = texture(source)
    new = texture(folder/'clasp-materials')
    with Image.open(captures/shot) as frame:
        drawn = frame.convert('RGBA')
    a,b,c = [np.asarray(im,dtype=float) for im in (old,new,drawn)]
    y,x = np.mgrid[:900,:900]
    wx,wy = pose['wrist']
    axis = np.array(pose['palmAxis'])/np.linalg.norm(pose['palmAxis'])
    distal = ((x+.5)*scale+345-wx)*axis[0]+((y+.5)*scale+105-wy)*axis[1]
    mask = ((distal>55)&(np.minimum.reduce([a[:,:,3],b[:,:,3],c[:,:,3]])>240)
            &(np.abs(a[:,:,:3]-b[:,:,:3]).max(axis=2)>8))
    def error(reference):
        return float(np.abs(reference[mask,:3]-c[mask,:3]).mean())
    old_error,new_error = error(a),error(b)
    with Image.open(captures/('idle-'+['upper','lower'][row]+'.png')) as frame:
        resting = frame.convert('RGBA')
    resting_alpha = np.asarray(resting)[:,:,3] > 128
    moving_alpha = c[:,:,3] > 128
    edges = [m & ~binary_erosion(m) for m in (resting_alpha,moving_alpha)]
    shifts = np.r_[distance_transform_edt(~edges[0])[edges[1]&(distal>55)],
                   distance_transform_edt(~edges[1])[edges[0]&(distal>55)]]
    results.append(dict(id=pose['id'],pixels=int(mask.sum()),previousTextureError=old_error,
                        standardTextureError=new_error,entryEdgeSamples=int(shifts.size),
                        entryEdgeP95Px=float(np.percentile(shifts,95)),entryEdgeMaxPx=float(shifts.max())))
    centre = (np.array(pose['wrist'])+axis*155-[345,105])/scale
    cx,cy = np.round(centre).astype(int)
    box = (cx-82,cy-54,cx+82,cy+54)
    for col,(label,image) in enumerate([('舊素材',old),('已對位的標準素材',new),
                                        ('待機實拍',resting),('鬆手起點實拍',drawn)]):
        crop = image.crop(box).resize((300,196),Image.Resampling.LANCZOS)
        sheet.paste(crop,(col*300,row*220+24),crop)
        pen.text((col*300+7,row*220+2),pose['zh']+'　'+label,font=font,fill='#243342')
sheet.save(report/'standard-clasp-render.png')
(report/'standard-clasp-render.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results))
if any(r['pixels']<120 or r['standardTextureError']>=r['previousTextureError'] for r in results):
    raise ValueError('The isolated render does not match the new distal hand artwork')
if any(r['entryEdgeSamples']<100 or r['entryEdgeP95Px']>1 for r in results):
    raise ValueError('The distal hand contour moved between rest and the first moving frame')
