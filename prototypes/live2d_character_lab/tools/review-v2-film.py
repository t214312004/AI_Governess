"""Dense contact sheets from frames captured by the actual motion clock."""
import json
from pathlib import Path
from PIL import Image, ImageDraw

lab = Path(__file__).resolve().parents[1]
root = lab / ".cache/v2-video-frames"
out = lab / "reports/v2-anatomy"
frames = json.loads((root / "manifest.json").read_bytes())
paths = {}
for i, frame in enumerate(frames):
    if " -> " in frame["label"]:
        paths.setdefault(frame["label"], []).append(i)


def strip(entries, count, name, rect, size, *, at_ear=False):
    w, h = size
    sheet = Image.new("RGB", (count * w, len(entries) * (h + 26)), (248, 245, 238))
    draw = ImageDraw.Draw(sheet)
    for j, label in enumerate(entries):
        ids = paths[label]
        start = max(0, (len(ids) - count) // 2)
        if at_ear:
            start = len(ids) - count if label.endswith(" -> collecting_1") else 0
        y = j * (h + 26)
        draw.text((6, y+5), f"{label}    /    24 fps    /    frames {ids[start]}-{ids[start+count-1]}", (29, 38, 51))
        for n, i in enumerate(ids[start:start+count]):
            im = Image.open(root / frames[i]["file"]).convert("RGBA").crop(rect)
            solid = Image.new("RGBA", im.size, (234, 230, 223, 255))
            solid.alpha_composite(im)
            sheet.paste(solid.convert("RGB").resize((w-2,h), Image.Resampling.LANCZOS), (n*w,y+23))
    sheet.save(out/name, quality=94)


strip(list(paths), 10, "motion-24fps.jpg", (90, 140, 610, 790), (176, 220))
strip([label for label in paths if "collecting_1" in label],
      10, "listening-24fps.jpg", (173, 140, 387, 385), (214, 245), at_ear=True)
strip(["speaking_3 -> speaking_7", "speaking_7 -> speaking_3", "speaking_1 -> speaking_3"],
      8, "hand-turn-24fps.jpg", (110, 248, 390, 564), (238, 269))
strip(["speaking_1 -> speaking_3", "speaking_3 -> speaking_7",
       "speaking_7 -> speaking_3", "speaking_3 -> speaking_1"],
      8, "cuff-24fps.jpg", (195, 440, 538, 650), (285, 174))
