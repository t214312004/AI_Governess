"""Draw source-space joint overlays at the same scale for every representative pose."""
from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont

lab = Path(__file__).resolve().parents[1]
out = lab / 'reports/transition-study/calibration'
out.mkdir(exist_ok=True, parents=True)
poses = json.loads((lab/'design/transition-endpoints.json').read_text(encoding='utf8'))
placements = json.loads((out/'results.json').read_text(encoding='utf8'))['placements']
mounted = {(r['frame'],r['side']):r['mountedJoints'] for r in placements}
registration = json.loads((lab/'authoring/standard-hands/elbow-length/registration.json').read_text())
textures = {r['id'][3:]:r for r in registration}
pairs = json.loads((lab/'authoring/standard-hands/frame-hands.json').read_text())
font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',18)
green, pink = '#007863','#b61963'
sheet = Image.new('RGB',(4*353,2*563+55),'#f0ede8')
for i,(frame,pose) in enumerate(poses.items()):
    src = Image.open(lab.parents[1]/'ai_voice_assistant/assets/states/layers'/(frame+'.png')).convert('RGBA')
    bg = Image.new('RGB',src.size,'#e0dcd6')
    bg.paste(src,mask=src.getchannel('A'))
    pen = ImageDraw.Draw(bg)
    for side in ('left','right'):
        skin = textures[pairs[frame][side]]
        warp = skin.get('indexPreview',{})
        wrist = warp['sourceWrist'] if warp.get('frame')==frame else skin['sourceWrist']
        delta = [x-y for x,y in zip(wrist,skin['sourceWrist'])]
        arm = [tuple(mounted[frame,side][k]) for k in ('shoulder','elbow','wrist')]
        pen.line(arm,fill=green,width=5)
        for x,y in arm:
            pen.ellipse((x-10,y-10,x+10,y+10),outline=green,width=5)
        if pose[side]['elbow']!=mounted[frame,side]['elbow'] and side=='left':
            x,y=pose[side]['elbow']
            pen.rectangle((x-12,y-12,x+12,y+12),outline='#855012',width=5)
        for x,y in (wrist,tuple(a+b for a,b in zip(skin['sourceElbow'],delta))):
            pen.line((x-12,y,x+12,y),fill=pink,width=4)
            pen.line((x,y-12,x,y+12),fill=pink,width=4)
    if frame=='collecting_1':
        detail=bg.crop((1240,720,1540,1795))
        detail.save(out/'04-hanging.png')
    thumb=bg.crop((510,390,1560,1940)).resize((350,517),Image.Resampling.LANCZOS)
    x=i%4*353;y=i//4*563
    sheet.paste(thumb,(x,y+38))
    ImageDraw.Draw(sheet).text((x+8,y+6),pose['label'],font=font,fill='#303030')
pen=ImageDraw.Draw(sheet)
pen.text((15,1130),'綠線為試裝關節，桃紅十字為材質定位，棕框為共用拳試裝前的袖肘參考點。袖內關節為估計。',font=font,fill='#303030')
sheet.save(out/'seven-poses.jpg',quality=95)
