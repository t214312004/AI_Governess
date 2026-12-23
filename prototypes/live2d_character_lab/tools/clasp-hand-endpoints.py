"""Compare the original visible hands and the Cubism render at the same scale."""

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt

lab = Path(__file__).resolve().parents[1]
reports = lab / "reports/g2/g2e"
references = lab / "public/generated/references"
font = ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 18)
paper = "#eeede8"
sheet = Image.new("RGB", (900, 678), paper)
draw = ImageDraw.Draw(sheet)
regions = [
    ("鬆手前・交握", "idle_listen_1", 0, (331, 708, 556, 852)),
    ("托腮・拇指與彎起的食指", "sending_1", 1, (311, 297, 536, 441)),
    ("托肘・指尖與袖肘", "sending_1", 1, (236, 622, 461, 766)),
]

for row, (label, reference, t, region) in enumerate(regions):
    with Image.open(references / f"{reference}.png") as source:
        original = source.convert("RGBA").crop((345, 105, 1885, 1645))
        original = original.resize((900, 900), Image.Resampling.LANCZOS).crop(region)
    with Image.open(reports / f"clasp-to-chin-0-{t}.png") as frame:
        assert frame.size == (900, 900)
        model = frame.convert("RGBA").crop(region)
    views = []
    for image in (original, model):
        background = Image.new("RGBA", image.size, paper)
        background.alpha_composite(image)
        views.append(background.convert("RGB"))
    views.append(Image.blend(*views, 0.5))
    for col, (title, image) in enumerate(zip(("原畫", "模型", "50% 疊圖"), views)):
        x, y = 300 * col, 226 * row
        draw.text((x + 7, y + 3), f"{label}｜{title}", font=font, fill="#26323c")
        sheet.paste(image.resize((300, 192), Image.Resampling.LANCZOS), (x, y + 30))

sheet.save(reports / "original-hand-endpoints.png")

# Probe the black outlines around the three lower knuckles in source pixels.
# Isolating the ink avoids counting a filled but visibly clipped fingertip.
with Image.open(references / "idle_listen_1.png") as source:
    original = source.convert("RGB").crop((345, 105, 1885, 1645)).resize((900, 900), Image.Resampling.LANCZOS)
with Image.open(reports / "clasp-to-chin-0-0.png") as frame:
    rendered = np.asarray(frame.convert("RGBA"))
outline = json.loads((lab / "design/idle-clasp.json").read_text())["parts"]["IdleHandFront"]
knuckles = [((x-345)*900/1540, (y-105)*900/1540) for x,y in outline if 1138 < x < 1265 and y >= 1444]
region = Image.new("1", original.size)
ImageDraw.Draw(region).line(knuckles, fill=1, width=5)
source_ink = (np.asarray(original).max(axis=2) < 115) & np.asarray(region)
model_ink = (rendered[:, :, :3].max(axis=2) < 115) & (rendered[:, :, 3] > 180)
distances = distance_transform_edt(~model_ink)[source_ink]
result = {
    "canvasPixels": 900, "sourceInkSamples": int(distances.size),
    "matchedWithin1p5Pixels": int(np.count_nonzero(distances <= 1.5)),
    "medianDistancePixels": float(np.median(distances)),
    "maxDistancePixels": float(distances.max()),
}
(reports / "fingertip-ink.json").write_text(json.dumps(result, indent=2) + "\n")
if distances.size == 0 or result["matchedWithin1p5Pixels"] < 0.95 * distances.size:
    raise RuntimeError("The clasp no longer preserves the original fingertip ink")
