"""Compare two sets of Cubism frames captured by clasp-finger-handoffs.mjs."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt

before, after, output = map(Path, sys.argv[1:])
font = ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 19)
captures = [(p, json.loads((p / "mesh.json").read_text())) for p in (before, after)]
windows = [("鬆手", 201), ("托肘", 733)]
output.mkdir(parents=True, exist_ok=True)

frames = []
for index in range(41):
    page = Image.new("RGB", (760, 462), "#eeece5")
    draw = ImageDraw.Draw(page)
    for row, (folder, data) in enumerate(captures):
        for arm, (label, start) in enumerate(windows):
            t = f"{(start+index)/1000:g}"
            pose = data["poses"][t][arm]
            angle = pose["handAngle"]
            fingertip = np.array(pose["wrist"]) + 164*np.array([math.cos(angle), math.sin(angle)])
            x,y = np.rint((fingertip-[345,105])*900/1540).astype(int)
            with Image.open(folder / f"0-{t}.png") as image:
                crop = image.crop((x-95,y-50,x+95,y+50)).resize((380,200),Image.Resampling.LANCZOS)
            px,py = arm*380,row*231
            page.paste(crop,(px,py+30),crop.getchannel("A"))
            draw.text((px+8,py+3),f"{['修正前','修正後'][row]}　{label}　{float(t):.1%}",
                      font=font,fill="#26323c")
    frames.append(page)
frames[21].save(output / "finger-handoff-detail.png")
duration = [round((i+1)*24.8)-round(i*24.8) for i in range(40)] + [350]
frames[0].save(output / "finger-handoff-slow.webp", save_all=True, append_images=frames[1:],
               duration=duration, loop=0, quality=95, method=2)

report = {}
yy,xx = np.indices((900,900))
for stage, (folder, data) in zip(("before","after"),captures):
    samples = []
    for arm, times in enumerate([(.215,.218,.221,.224),(.746,.749,.752,.755)]):
        for phase in times:
            t = f"{phase:g}"
            pose = data["poses"][t][arm]
            w = (np.array(pose["wrist"])-[345,105])*900/1540
            for side in (0,1):
                dx = (2*(data["mirror"]-345)*900/1540-xx if side else xx)-w[0]
                axis = dx*math.cos(pose["handAngle"])+(yy-w[1])*math.sin(pose["handAngle"])
                cuff = np.asarray(Image.open(folder / f"cuff-{side}-{t}.png").getchannel("A"))
                # Measure visible fingers only, after normalizing both drawings to full opacity.
                region = (axis*1540/900 >= 90) & (cuff<128)
                shapes, inks = [], []
                for part in ("out","in"):
                    image = np.asarray(Image.open(folder / f"{part}-{side}-{t}.png").convert("RGBA"))
                    shape = (image[:,:,3]>=128) & region
                    ink = shape & (image[:,:,:3] @ [.2126,.7152,.0722] < 150)
                    if not ink.any():
                        raise ValueError(f"Missing {part} ink at {phase} on side {side}")
                    shapes.append(shape)
                    inks.append(ink)
                distance = np.r_[distance_transform_edt(~inks[0])[inks[1]],
                                 distance_transform_edt(~inks[1])[inks[0]]]
                mismatch = np.count_nonzero(shapes[0]^shapes[1])/np.count_nonzero(shapes[0]|shapes[1])
                samples.append(dict(arm=arm,side=side,phase=phase,meanInkPixels=float(distance.mean()),
                                    silhouetteMismatch=float(mismatch)))
    report[stage] = dict(samples=samples, foldedFrames=len(data["stats"]),
                         poseBlendChecks=data.get("blendChecks",[]))
(output / "finger-handoff-detail.json").write_text(json.dumps(report, indent=2)+"\n")
# The ink difference describes the handoff. Anatomical rigidity has a separate
# measurement against the native source in clasp-hand-rigidity.mjs.
if report["after"]["foldedFrames"]:
    raise ValueError("A finger triangle folded during a handoff")
