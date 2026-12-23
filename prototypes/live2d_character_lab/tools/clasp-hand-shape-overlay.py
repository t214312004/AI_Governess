"""Compare each visible hand drawing at its endpoint and during the same movement."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

folder, out = map(Path, sys.argv[1:])
poses = json.loads((folder / 'mesh.json').read_text())['poses']
font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 17)
sheet = Image.new('RGB', (900, 872), '#eeede8')
pen = ImageDraw.Draw(sheet)

def sample(part, arm, t):
    pose = poses[t][arm]
    angle = pose['handAngle']
    dx, dy = np.array([math.cos(angle), math.sin(angle)]) / 1.55
    wrist = (np.array(pose['wrist']) - [345,105])*900/1540
    # The wrist is at (22,92) in every panel; keep one scale for all hands.
    x, y = wrist - [dx*22-dy*92, dy*22+dx*92]
    with Image.open(folder / f'{part}-{t}.png') as image:
        image = image.convert('RGBA').transform((300,184),Image.Transform.AFFINE,
            (dx,-dy,x,dy,dx,y),Image.Resampling.BICUBIC)
    paper = Image.new('RGBA', image.size, '#eeede8')
    paper.alpha_composite(image)
    return paper.convert('RGB')

rows = [('抬手・交握','active-palm',0,'0','0.205'),('抬手・托腮','active-skin',0,'1','0.44'),
        ('支撐手・鬆開','support-palm',1,'0','0.69'),('托肘・袖後分件','grip',1,'1','0.82')]
for row, (label,part,arm,a,b) in enumerate(rows):
    original, moving = sample(part,arm,a), sample(part,arm,b)
    motion = '指節彎曲中' if part=='support-palm' else '移動中'
    for col,(caption,image) in enumerate([(f'{label}　端點',original),
           (f'{motion}　{float(b):.1%}',moving),('同腕點、同角度　50% 疊圖',Image.blend(original,moving,.5))]):
        pos=(300*col,218*row)
        pen.text((pos[0]+6,pos[1]+4),caption,font=font,fill='#26323c')
        sheet.paste(image,(pos[0],pos[1]+32))
out.mkdir(exist_ok=True,parents=True)
sheet.save(out/'hand-shape-overlay.png')
