"""Compare the visible cuff and curled hand before inferring a hidden wrist."""
from pathlib import Path
from math import dist
import json
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image, ImageDraw, ImageFont

lab = Path(__file__).resolve().parents[1]
out = lab / 'reports/transition-study/calibration'
originals = lab.parents[1] / 'ai_voice_assistant/assets/states/layers'
names = {'sending_1': '托腮', 'speaking_1': '舉食指', 'speaking_3': '靠胸'}
# Manually located centres of the visible dark lower edge of the curled fingers.
# The supporting wrist itself is partly hidden in the first two drawings.
knuckles = {'sending_1': (848, 1389), 'speaking_1': (874, 1389), 'speaking_3': (932, 1389)}
master_corners = [(1178, 1249), (1195, 1390)]
crop = (1090, 1160, 1300, 1460)


def patch(frame):
    with Image.open(originals / (frame + '.png')) as img:
        return np.asarray(img.convert('RGB').crop(crop), dtype=float).mean(axis=2)


def match_corner(image, master, point):
    x, y = point[0] - crop[0], point[1] - crop[1]
    half, radius = 15, 36
    template = master[y-half:y+half+1, x-half:x+half+1]
    window = half + radius
    tiles = sliding_window_view(image[y-window:y+window+1, x-window:x+window+1], template.shape)
    centered = tiles - tiles.mean(axis=(-1, -2), keepdims=True)
    scores = (centered * (template - template.mean())).mean(axis=(-1, -2))
    scores /= np.maximum(5, tiles.std(axis=(-1, -2))) * template.std()
    dy, dx = np.unravel_index(scores.argmax(), scores.shape)
    return [int(point[0] + dx - radius), int(point[1] + dy - radius)], round(float(scores[dy, dx]), 3)


master = patch('speaking_3')
sheet = Image.new('RGB', (820, 3 * 242), '#f0ede8')
font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 19)
results = {}
for row, (frame, label) in enumerate(names.items()):
    matches = [match_corner(patch(frame), master, p) for p in master_corners]
    top, bottom = [m[0] for m in matches]
    visible = knuckles[frame]
    span = dist(visible, bottom)
    baseline = dist(knuckles['speaking_3'], master_corners[1])
    results[frame] = dict(curl=visible, top=top, bottom=bottom, cornerScores=[m[1] for m in matches],
                          spanPx=round(span, 2), rigidMinWorstErrorPx=round(abs(span-baseline)/2, 2))
    with Image.open(originals / (frame + '.png')) as im:
        pic = im.convert('RGBA').crop((720,1190,1510,1400))
    sheet.paste(pic, (12,row*242+30), pic)
    draw = ImageDraw.Draw(sheet)
    draw.text((12,row*242+1), f'{label}　捲指下緣至袖口下角 {span:.1f} px', font=font, fill='#242526')
    def xy(p):
        return (p[0]-720+12, p[1]-1190+row*242+30)
    draw.line((xy(visible),xy(bottom)), fill='#a13862', width=2)
    for p, color in [(visible,'#a13862'), (bottom,'#13735c'), (top,'#13735c')]:
        x, y = xy(p)
        draw.ellipse((x-5,y-5,x+5,y+5), outline=color, width=3)
out.mkdir(parents=True, exist_ok=True)
sheet.save(out/'fist-cuff-landmarks.jpg', quality=95)
(out/'fist-cuff-landmarks.json').write_text(json.dumps(results, indent=2)+'\n', encoding='utf8')
