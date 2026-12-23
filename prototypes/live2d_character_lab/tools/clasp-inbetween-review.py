"""Review the exported hand poses, including the elbow that occludes the grip."""
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont

folder=Path(sys.argv[1])
report=Path(__file__).resolve().parents[1]/'reports/g2/g2e'
data=json.loads((folder/'mesh.json').read_text());font=ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',16)
sheet=Image.new('RGB',(1000,584),'#eeede8');pen=ImageDraw.Draw(sheet)
for side in [0,1]:
    for arm,(name,times) in enumerate([('鬆手',[.19,.2,.222,.245,.255]),('托肘',[.707,.718,.754,.774,.784])]):
        for i,t in enumerate(times):
            key=f'{t:g}';pose=data['poses'][key][arm]
            a=pose['handAngle'];cx,cy=np.array(pose['wrist'])+164*np.array([math.cos(a),math.sin(a)])
            if side:cx=2*data['mirror']-cx
            x,y=np.rint((np.array([cx,cy])-[345,105])*900/1540).astype(int)
            img=Image.open(folder/f'{side}-{key}.png').convert('RGBA')
            cut=img.crop((x-84,y-49,x+84,y+49)).resize((200,117),Image.Resampling.LANCZOS)
            dx,dy=i*200,(2*arm+side)*146
            sheet.paste(cut,(dx,dy+26),cut.getchannel('A'))
            pen.text((dx+6,dy+2),f"{['右','左'][side]}側{name}　{t:.1%}",font=font,fill='#26323c')
sheet.save(report/'clasp-inbetween-sequence.png')

frames=[]
for index in range(78):
    page=Image.new('RGB',(680,462),'#eeede8')
    pen=ImageDraw.Draw(page)
    for arm,(name,start,end) in enumerate([('鬆手',190,255),('托肘',707,784)]):
        t=min(start+index,end)/1000
        key=f'{t:g}';pose=data['poses'][key][arm];a=pose['handAngle']
        for side in (0,1):
            cx,cy=np.array(pose['wrist'])+155*np.array([math.cos(a),math.sin(a)])
            if side:cx=2*data['mirror']-cx
            x,y=np.rint((np.array([cx,cy])-[345,105])*900/1540).astype(int)
            with Image.open(folder/f'{side}-{key}.png') as image:
                crop=image.crop((x-88,y-52,x+88,y+52)).resize((340,200),Image.Resampling.LANCZOS)
            dx,dy=340*arm,231*side
            page.paste(crop,(dx,dy+26),crop.getchannel('A'))
            pen.text((dx+6,dy+3),f"{['右','左'][side]}側{name}　{t:.1%}",font=font,fill='#26323c')
    frames.append(page)
frames[0].save(report/'clasp-inbetween-slow.webp',save_all=True,append_images=frames[1:],
               duration=[25]*77+[350],loop=0,quality=94,method=3)

summary={key:data[key] for key in ['holds','blendChecks']}
summary['invertedFrames']=len(data['stats'])
(report/'clasp-inbetween-checks.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8')
