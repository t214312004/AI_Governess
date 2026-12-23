"""Compare full Cubism renders at the same progress, registered on the wrist."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import map_coordinates

before, after, out, previous_measurements = map(Path, sys.argv[1:])
font = ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 17)
samples = [(0, "0.12"), (0, "0.223"), (1, "0.48"), (1, "0.72")]
sheet = Image.new("RGB", (1000, 378), "#efeee8")
draw = ImageDraw.Draw(sheet)
metrics = {}
for row, (label, folder) in enumerate([("修正前", before), ("修正後", after)]):
    poses = json.loads((folder / "mesh.json").read_text())["poses"]
    for col, (arm, t) in enumerate(samples):
        p = poses[t][arm]
        direction = np.subtract(p["wrist"], p["elbow"])
        angle = math.atan2(direction[1], direction[0])
        wx, wy = (np.array(p["wrist"]) - [345, 105]) * 900 / 1540
        co, si = math.cos(angle)/1.65, math.sin(angle)/1.65
        px, py = 88, 80
        matrix = (co, -si, wx-co*px+si*py, si, co, wy-si*px-co*py)
        image = Image.open(folder / f"0-{t}.png").convert("RGBA")
        crop = image.transform((250, 157), Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC)
        x, y = col*250, row*189
        sheet.paste(crop, (x, y+30), crop)
        draw.text((x+6, y+3), f"{label}　{['抬手','支撐手'][arm]} {float(t):.1%}", font=font, fill="#26323c")

    # Sample the silhouette, excluding overlapping clothes. Compare adjacent
    # one-pixel steps along the wrist axis in a 36-pixel-wide moving window.
    steps = {}
    for t in ["0.24", "0.34", "0.48", "0.64", "0.72"]:
        p = poses[t][1]
        axis = np.subtract(p["wrist"], p["elbow"])
        axis /= np.linalg.norm(axis)
        wrist = (np.array(p["wrist"])-[345, 105])*900/1540
        u, v = np.meshgrid(np.arange(-18,19), np.arange(-80,81,.25))
        xy = wrist + u[...,None]*axis + v[...,None]*[-axis[1],axis[0]]
        layers = [np.asarray(Image.open(folder / f"{part}-{t}.png").getchannel("A"))/255
                  for part in ["support-palm", "support-skin", "grip"]]
        opacity = 1 - np.prod(1 - np.array(layers), axis=0)
        foreground = map_coordinates(opacity, xy[...,::-1].transpose(2,0,1), order=1) > .5
        if not foreground.any(axis=0).all():
            raise ValueError(f"Open wrist silhouette at {t}")
        edges = np.array([v[0,0]+foreground.argmax(axis=0)*.25,
                          v[-1,0]-foreground[::-1].argmax(axis=0)*.25])
        steps[t] = float(np.abs(np.diff(edges)).max())
    metrics[["before", "after"][row]] = steps
sheet.save(out / "wrist-continuity.png")
comparison = {"outlineStepPixels": metrics, "palmAxis": {}}
for key, path in [("before", previous_measurements), ("after", out / "results.json")]:
    axes = json.loads(path.read_text())["palmAxes"]
    comparison["palmAxis"][key] = {
        "samples": axes,
        "maxAngleDifferenceDegrees": max(abs(p["degrees"]) for p in axes),
        "maxSpeedDifferenceDegreesPerSecond": max(abs(p["speed"]) for p in axes),
    }
(out / "wrist-continuity.json").write_text(json.dumps(comparison, indent=2)+"\n")

# Real-time comparison in screen coordinates so the shoulder and forearm
# rotation remain visible. The lower strip follows the support-side wrist.
frames = []
paths = [(folder, json.loads((folder / "mesh.json").read_text())["poses"])
         for folder in (before, after)]
for i in range(76):
    page = Image.new("RGBA", (720, 510), "#efeee8")
    pen = ImageDraw.Draw(page)
    for col, (folder, poses) in enumerate(paths):
        t = min(poses, key=lambda k: abs(float(k)-i/75))
        if abs(float(t)-i/75) > 1e-9:
            raise ValueError("A frame is missing from the normal-speed sequence")
        image = Image.open(folder / f"0-{t}.png").convert("RGBA")
        x = 360*col
        pen.text((x+9,4), f"{['修正前','修正後'][col]}　{i/75:.0%}", font=font, fill="#26323c")
        figure = image.crop((172, 235, 732, 899)).resize((280,332), Image.Resampling.LANCZOS)
        page.alpha_composite(figure, (x+40,30))
        wx, wy = np.rint((np.array(poses[t][1]["wrist"])-[345,105])*900/1540).astype(int)
        detail = image.crop((wx-110,wy-44,wx+110,wy+44)).resize((360,144), Image.Resampling.LANCZOS)
        page.alpha_composite(detail, (x,366))
    frames.append(page.convert("RGB"))
times = [round((i+1)*1240/75)-round(i*1240/75) for i in range(75)] + [550]
frames[0].save(out / "wrist-motion-before-after.webp", save_all=True, append_images=frames[1:],
               duration=times, loop=0, quality=90, method=2)
