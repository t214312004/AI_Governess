"""Register ImageGen hand art to the original frames and export wrist-centred sprites."""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt, label, map_coordinates
from scipy.optimize import least_squares

lab = Path(__file__).resolve().parents[1]
folder = lab / 'authoring/standard-hands'
originals = lab.parents[1] / 'ai_voice_assistant/assets/states/layers'
poses = json.loads((folder / 'source-poses.json').read_text())
font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 17)
size = 768
pivot = size / 2
samples = folder / 'sprites'
samples.mkdir(exist_ok=True)
proof = Image.new('RGB', (1008, 6 * 230), '#eeeae4')
library = Image.new('RGB', (1080, 780), '#f0eae3')
atlas = Image.new('RGBA', (4 * size, 3 * size))
stats = []


def extract(row):
    with Image.open(folder / row['atlas']) as im:
        a = np.array(im.convert('RGBA').crop(row['cell']))
    regions, _ = label(a[:, :, 3] > 92)
    main = regions == np.argmax(np.bincount(regions.ravel())[1:]) + 1
    alpha = np.clip((a[:, :, 3].astype(float) - 90) / 130, 0, 1)
    a[:, :, 3] = np.rint(255 * alpha * binary_dilation(main)).astype(np.uint8)
    return Image.fromarray(a).crop(row['inkBox'])


def complex_points(points):
    return np.array([complex(*point) for point in points])


def transform(image, output_size, gain, origin):
    inv = 1 / gain
    delta = -origin / gain
    return image.transform(output_size, Image.Transform.AFFINE,
                           (inv.real, -inv.imag, delta.real, inv.imag, inv.real, delta.imag),
                           Image.Resampling.BICUBIC)


def foreground(row, box):
    origin = np.array(box[:2])
    mask = Image.new('L', (box[2] - box[0], box[3] - box[1]))
    pen = ImageDraw.Draw(mask)
    for polygon in row.get('occluders', []):
        pen.polygon([tuple(pt - origin) for pt in np.array(polygon)], fill=255)
    if row['id'] == 'clasp-under':
        parts = lab / 'authoring/gesture-g2d'
        part = json.loads((parts / 'parts.json').read_text())['IdleHandFront']
        with Image.open(parts / 'IdleHandFront.png') as front:
            mask.paste(front.getchannel('A'), (part['left']+600-box[0], part['top']-box[1]))
    return mask


def fit_visible_ink(art, original, row, gain, origin):
    """Refine a similarity using the nearby visible ink on the palm and digits."""
    box = row['sourceBox']
    corner = complex(*box[:2])
    def outlines(image):
        rgba = np.asarray(image)
        dark = (rgba[:, :, :3] @ [.299,.587,.114] < 150) & (rgba[:, :, 3] > 190)
        return dark & ~binary_erosion(dark)
    rendered = transform(art, original.size, gain, origin-corner)
    ref, drawn = outlines(original), outlines(rendered)
    y, x = np.indices(ref.shape)
    axis = np.array(row['palmAxis'])/np.linalg.norm(row['palmAxis'])
    distal = (x+box[0]-row['wrist'][0])*axis[0]+(y+box[1]-row['wrist'][1])*axis[1]
    visible = (distal > 20) & ~binary_dilation(np.asarray(foreground(row,box))>0,iterations=2)
    def samples(mask, other):
        sy, sx = np.where(mask & visible & (distance_transform_edt(~other)<9))
        return (sx+1j*sy)[::2]
    pa, pb = samples(drawn,ref), samples(ref,drawn)
    if min(len(pa),len(pb))<25:
        return gain,origin
    da, db = distance_transform_edt(~ref), distance_transform_edt(~drawn)
    centre = pa.mean()
    def residuals(parameters):
        dx,dy,angle,log_scale = parameters
        k = np.exp(log_scale+1j*angle)
        forward = (pa-centre)*k+centre+complex(dx,dy)
        inverse = (pb-centre-complex(dx,dy))/k+centre
        a = map_coordinates(da,[forward.imag,forward.real],order=1,mode='nearest')
        b = map_coordinates(db,[inverse.imag,inverse.real],order=1,mode='nearest')
        return np.r_[a,b]
    limits = np.array([8.,8.,.075,.055])
    fit = least_squares(residuals,[0.,0.,0.,0.],bounds=(-limits,limits),loss='soft_l1',
                        f_scale=2.,xtol=1e-5)
    dx,dy,angle,log_scale = fit.x
    k = np.exp(log_scale+1j*angle)
    centre += corner
    return gain*k, (origin-centre)*k+centre+complex(dx,dy)


for i, row in enumerate(poses):
    # Fit only three visible landmarks with one translation, rotation and uniform scale.
    # The fourth visible landmark is held out for an independent spot check.
    a, b = complex_points(row['sourcePoints']), complex_points(row['artPoints'])
    da, db = a[:3]-a[:3].mean(), b[:3]-b[:3].mean()
    gain = np.vdot(db, da) / np.vdot(db, db)
    origin = a[:3].mean() - gain*b[:3].mean()
    wrist = complex(*row['wrist'])
    art = extract(row)
    box = row['sourceBox']
    with Image.open(originals / (row['frame']+'.png')) as frame:
        original = frame.convert('RGBA').crop(box)
    gain,origin = fit_visible_ink(art,original,row,gain,origin)
    sprite = transform(art, (size, size), gain, origin-wrist+complex(pivot, pivot))
    y, x = np.mgrid[:size, :size]
    shaft = row.get('forearmAxis',row['palmAxis'])
    axis = np.array(shaft) / np.linalg.norm(shaft)
    depth = (x+.5-pivot)*axis[0] + (y+.5-pivot)*axis[1]
    alpha = np.asarray(sprite.getchannel('A')) * np.clip(depth+48.5, 0, 1)
    sprite.putalpha(Image.fromarray(np.rint(alpha).astype(np.uint8)))
    bounds = sprite.getchannel('A').getbbox()
    assert bounds and min(bounds[:2]) > 0 and max(bounds[2:]) < size, row['id']
    side = row['side']
    other = 'left' if side == 'right' else 'right'
    filename = row['id']+'-'+side+'.png'
    sprite.save(samples / filename)
    opposite = sprite.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    opposite.save(samples / (row['id']+'-'+other+'.png'))
    with Image.open(samples / (row['id']+'-'+other+'.png')) as saved:
        assert np.array_equal(np.array(sprite)[:,::-1],np.array(saved)), row['id']
    atlas.alpha_composite(sprite, ((i%4)*size, (i//4)*size))
    tile = sprite.crop(bounds)
    tile = tile.resize(tuple(round(d*.58) for d in tile.size), Image.Resampling.LANCZOS)
    lx, ly = i%4*270, i//4*260
    library.paste(tile,(lx+(270-tile.width)//2,ly+(231-tile.height)//2),tile)
    ImageDraw.Draw(library).text((lx+10,ly+234),f'{i+1:02d}  {row["zh"]}',font=font,fill='#25303a')

    cut = transform(sprite, original.size, 1, wrist-complex(*box[:2])-complex(pivot, pivot))
    vis = 1 - np.asarray(foreground(row, box)).astype(float)/255
    cut.putalpha(Image.fromarray(np.rint(np.asarray(cut.getchannel('A'))*vis*.5).astype(np.uint8)))
    overlay = Image.alpha_composite(original, cut)
    dx, dy = i%2*504, i//2*230
    for col, img in enumerate([original, overlay]):
        img.thumbnail((246, 197), Image.Resampling.LANCZOS)
        proof.paste(img, (dx+col*252+(252-img.width)//2, dy+(197-img.height)//2), img)
    pen = ImageDraw.Draw(proof)
    pen.text((dx+7, dy+202), f'{i+1:02d} {row["id"]}　原圖', font=font, fill='#25303a')
    pen.text((dx+259, dy+202), '原圖＋素材 50%', font=font, fill='#25303a')
    stats.append(dict(id=row['id'], side=side, sourceWrist=row['wrist'],
                      spriteWrist=[pivot,pivot], alphaAtPivot=int(alpha[size//2, size//2]),
                      sourceSimilarity=[gain.real,gain.imag,origin.real,origin.imag],
                      fitRmsPx=round(float(np.sqrt(np.mean(np.abs(a[:3]-gain*b[:3]-origin)**2))),2),
                      heldOutPx=round(abs(a[3]-gain*b[3]-origin),2)))

atlas.save(folder / 'standard-hands.png')
library.save(folder / 'hand-library.jpg', quality=95)
proof.save(folder / 'source-overlays.jpg', quality=95)
(folder / 'registration.json').write_text(json.dumps(stats, indent=2)+'\n', encoding='utf8')
inventory = json.loads((lab/'references/inventory.json').read_text())
coverage = {}
for state, record in inventory['states'].items():
    for frame in record['frames']:
        name = Path(frame['path']).stem
        match = [r for r in poses if state in r['usedBy'] or name in r['usedBy']]
        assert {r['side'] for r in match} == {'right','left'} and len(match)==2, name
        coverage[name] = {r['side']:r['id'] for r in match}
(folder/'frame-hands.json').write_text(json.dumps(coverage, indent=2)+'\n', encoding='utf8')
if any(s['alphaAtPivot'] < 180 for s in stats):
    raise ValueError('A sprite does not cover its registered wrist. See registration.json')
