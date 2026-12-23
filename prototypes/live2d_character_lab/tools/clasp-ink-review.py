"""Check recorded WebGL frames against independently composited native hand layers."""
import base64
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt, map_coordinates

folder = Path(sys.argv[1])
root = Path(__file__).resolve().parents[1]
reports = root / 'reports/g2/g2e'
captures = json.loads((folder / 'mesh.json').read_text())
field = json.loads((root / 'design/clasp-ink-flow.json').read_text())
scale = 900 / 1540


def rgba(filename, box):
    with Image.open(filename) as image:
        image = np.asarray(image.convert('RGBA').crop(box), dtype=float) / 255
    image[:, :, :3] *= image[:, :, 3:]
    return image


def over(front, back):
    return front + (1 - front[:, :, 3:]) * back


def sample(values, y, x):
    return np.stack([map_coordinates(v, [y, x], order=1, mode='constant')
                     for v in values.transpose(2, 0, 1)], axis=-1)


def ink(image):
    alpha = image[:, :, 3]
    luminance = image[:, :, :3] @ [.299, .587, .114]
    return (alpha > .65) & (luminance < .62 * alpha)


def edge_distance(a, b, visible):
    a, b = ink(a) & visible, ink(b) & visible
    distances = np.r_[distance_transform_edt(~a)[b], distance_transform_edt(~b)[a]]
    return dict(samples=len(distances), meanPx=round(float(distances.mean()), 3),
                p95Px=round(float(np.percentile(distances, 95)), 3))


def bitmap(values):
    background = np.array([.94, .93, .91])
    rgb = values[:, :, :3] + (1 - values[:, :, 3:]) * background
    return Image.fromarray(np.uint8(np.clip(rgb * 255, 0, 255))).resize((360, 188), Image.Resampling.LANCZOS)


font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 16)
sheet = Image.new('RGB', (720, 220 * 4), '#efede8')
pen = ImageDraw.Draw(sheet)
checks = []
for side in [0, 1]:
    for t, key in [(.2, 'release'), (.245, 'chin'), (.774, 'elbow')]:
        name = f'{side}-{t}'
        pose = captures['poses'][str(t)][int(t > .5)]
        wx, wy = pose['wrist']
        c, s = np.cos(pose['handAngle']), np.sin(pose['handAngle'])
        sign = 1 - 2 * side
        origin_x = (wx if not side else 2 * captures['mirror'] - wx)
        cx = int(round((origin_x + sign * 165 * c - 345) * scale))
        cy = int(round((wy + 165 * s - 105) * scale))
        # Include padding for sampling shifted contours near the displayed crop.
        box = (cx - 125, cy - 100, cx + 125, cy + 100)
        y, x = np.mgrid[:200, :250]
        local_x = sign * ((x + box[0] + .5) / scale + 345 - origin_x)
        local_y = (y + box[1] + .5) / scale + 105 - wy
        u, v = c * local_x + s * local_y, -s * local_x + c * local_y
        lattice = np.frombuffer(base64.b64decode(field['maps'][key]), dtype=np.uint8)
        lattice = (lattice.reshape(field['height'], field['width'], 2).astype(float) - 128) / 2
        offset = sample(lattice, (v - field['origin'][1]) / field['spacing'],
                        (u - field['origin'][0]) / field['spacing'])
        dx, dy = offset.transpose(2, 0, 1)
        sx, sy = sign * scale * (c * dx - s * dy), scale * (s * dx + c * dy)
        a, b, back, front = [rgba(folder / f'{layer}-{name}.png', box)
                             for layer in ['outgoing', 'incoming', 'under', 'over']]
        a1, b1 = sample(a, y - .5 * sy, x - .5 * sx), sample(b, y + .5 * sy, x + .5 * sx)
        actual = rgba(folder / f'{name}.png', box)
        expected = over(front, over((a1 + b1) / 2, back))
        visible = (front[:, :, 3] < .25) & (u > 95)
        region = visible & (np.maximum(a1[:, :, 3], b1[:, :, 3]) > .1)
        error = np.abs(actual - expected)[region] * 255
        checks.append(dict(side=side, t=t, nativeMix=edge_distance(a,b,visible),
                           registeredMix=edge_distance(a1,b1,visible),
                           visiblePixels=int(region.sum()), meanChannelError=round(float(error.mean()), 3),
                           p95ChannelError=round(float(np.percentile(error, 95)), 3)))
        if t in (.245, .774):
            row = 2 * side + int(t > .5)
            for col, (label, pixels) in enumerate([('同姿勢直接疊化', over(front, over((a + b) / 2, back))),
                                                  ('播放器實拍', actual)]):
                sheet.paste(bitmap(pixels[53:147, 35:215]), (360 * col, 220 * row + 30))
                pen.text((360 * col + 7, 220 * row + 3),
                         f'{"左右"[1-side]}側　{t:.1%}　{label}', font=font, fill='#20252d')

reverse = []
for path in sorted(folder.glob('reverse-*.png')):
    original = folder / path.name.removeprefix('reverse-')
    with Image.open(original) as a, Image.open(path) as b:
        delta = np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16))
        reverse.append(dict(frame=original.stem, maxDifference=int(delta.max())))
adjacent = []
for side in [0, 1]:
    for start, end in [(190, 255), (707, 784)]:
        worst = (0, start)
        for tick in range(start, end):
            key = f'{tick / 1000:g}'
            pose = captures['poses'][key][int(start > 500)]
            c, s = np.cos(pose['handAngle']), np.sin(pose['handAngle'])
            wx, wy = pose['wrist']
            cx = wx + 165 * c
            if side:
                cx = 2 * captures['mirror'] - cx
            x, y = round((cx - 345) * scale), round((wy + 165 * s - 105) * scale)
            box = (x - 75, y - 46, x + 75, y + 46)
            a = rgba(folder / f'{side}-{key}.png', box)
            b = rgba(folder / f'{side}-{(tick + 1) / 1000:g}.png', box)
            p95 = edge_distance(a, b, True)['p95Px']
            if p95 > worst[0]:
                worst = (p95, tick)
        adjacent.append(dict(side=side, interval=[start/1000, end/1000], pairs=end-start,
                             worstP95Px=worst[0], at=worst[1]/1000))
result = dict(canvasWidthPx=900, pairs=checks, reversePlayback=reverse, adjacentFrames=adjacent)
(reports / 'clasp-ink-checks.json').write_text(json.dumps(result, indent=2) + '\n')
sheet.save(reports / 'clasp-ink-before-after.png')
print(json.dumps(result))
if len(reverse) != 18 or max(r['maxDifference'] for r in reverse) > 1:
    raise ValueError('Forward and reverse playback produced different frames')
if any(p['p95ChannelError'] > 5 or p['visiblePixels'] < 200 for p in checks):
    raise ValueError('WebGL does not match the independent local hand composite')
if any(p['registeredMix']['meanPx'] >= p['nativeMix']['meanPx'] for p in checks):
    raise ValueError('Registration did not bring visible finger ink closer together')
