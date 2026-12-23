"""Prepare the clasp's overlapping sleeve and skin pieces in source coordinates."""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, map_coordinates

lab = Path(__file__).resolve().parents[1]
idle = lab / 'authoring/gesture-g2d'
out = lab / 'authoring/gesture-g2e'
origin = 600
bounds = (931, 1303, 1290, 1640)
left, top, right, bottom = bounds
size = right - left, bottom - top

# Three corresponding landmarks register the generated underpaint to the
# original cuff edges and the middle of the hand back. Keep the visible digits.
repair_points = np.array([[1244, 60], [1285, 293], [677, 470]], dtype=float)
source_points = np.array([[1215, 1324], [1268, 1427], [1128, 1447]], dtype=float)
relative = source_points - (left, top)
inverse = np.linalg.solve(np.column_stack((relative, np.ones(3))), repair_points)
reference = Image.open(out / 'left-hand-imagegen-reference.png').convert('RGBA')
repaired = np.asarray(reference.transform(size, Image.Transform.AFFINE,
    inverse.T.ravel(), Image.Resampling.BICUBIC), dtype=float)

def smooth(a, b, value):
    weight = np.clip((value - a) / (b - a), 0, 1)
    return weight * weight * (3 - 2 * weight)

original = Image.new('RGBA', size)
rect = json.loads((idle / 'parts.json').read_text())['IdleHandBack']
original.paste(Image.open(idle / 'IdleHandBack.png'),
               (rect['left'] + origin - left, rect['top'] - top))
y, x = np.mgrid[top:bottom, left:right]
occlusion = np.interp(x, [931, 1020, 1068, 1102, 1150, 1159, 1290],
                     [1425, 1425, 1434, 1455, 1489, 1506, 1640])
existing = np.asarray(original, dtype=float)
inner = np.interp(y, [1310, 1340, 1370, 1405, 1425, 1450, 1475, 1505],
                  [1208, 1179, 1154, 1120, 1085, 1032, 987, 970])
edge = np.interp(y, [1310, 1418, 1432, 1452, 1470, 1485, 1504, 1520],
                 [1262, 1270, 1261, 1225, 1184, 1154, 1141, 1130])
cuff = y - 1.62 * (x - 1209) - 1318
margin = np.minimum(x - inner, edge - x)
coverage = np.clip(np.minimum(margin, cuff) + .5, 0, 1)
keep_original = smooth(1, 19, y - occlusion)
coverage *= 1 - smooth(1470, 1510, y)

# Use ImageGen's skin shading inside the registered silhouette. Snap the
# semitransparent padding and duplicate generated fingertips to nearby skin.
skin = (repaired[:, :, 3] > 244) & (repaired[:, :, 0] > 233) & (repaired[:, :, 1] > 170) & (y < 1500)
closest = distance_transform_edt(~skin, return_distances=False, return_indices=True)
rgb = repaired[tuple(closest)][:, :, :3]
# Taper the shadow into the cuff's original highlight.
rgb = rgb * smooth(0, 29, cuff)[:, :, None] + np.array([252, 223, 209]) * (1 - smooth(0, 29, cuff))[:, :, None]
edge_ink = (1 - smooth(.5, 3.6, margin)) * smooth(0, 9, cuff)
rgb = rgb * (1 - edge_ink[:, :, None]) + np.array([61, 36, 30]) * edge_ink[:, :, None]
repair = Image.fromarray(np.rint(np.dstack([rgb, 255 * coverage])).astype(np.uint8))
existing[:, :, 3] *= np.maximum(keep_original, smooth(1452, 1480, y) * (x <= 1058))
visible = Image.fromarray(np.rint(existing).astype(np.uint8))
combined = Image.alpha_composite(repair, visible)
release_pixels = np.array(combined)
release_wrist = np.array([1147, 1459])
direction = release_wrist - np.array([1435, 1234])
direction = direction / np.linalg.norm(direction)
distance = (x - release_wrist[0]) * direction[0] + (y - release_wrist[1]) * direction[1]
composite = np.asarray(Image.open(out / 'ChinSupportSource.png').convert('RGBA'))
across = (x - release_wrist[0]) * -direction[1] + (y - release_wrist[1]) * direction[0]
skin_at_wrist = composite[np.clip(np.rint(378.39 - across).astype(int), 0, 799), 289]
match = (1 - smooth(3, 62, distance)) * (skin_at_wrist[:, :, 3] > 221)
match *= smooth(160, 232, release_pixels[:, :, 0]) * smooth(140, 196, skin_at_wrist[:, :, 0])
release_pixels[:, :, :3] = np.rint(release_pixels[:, :, :3] * (1 - match[:, :, None])
    + skin_at_wrist[:, :, :3] * match[:, :, None]).astype(np.uint8)
release_pixels[:, :, 3] = np.rint(release_pixels[:, :, 3] * np.clip(distance+8, 0, 1)).astype(np.uint8)
combined = Image.fromarray(release_pixels)
box = combined.getchannel('A').getbbox()
combined.crop(box).save(out / 'ClaspSupportRelease.png')
parts = {'ClaspSupportRelease': {
    'left': left + box[0] - origin, 'top': top + box[1],
    'width': box[2] - box[0], 'height': box[3] - box[1],
}}

# Separate the existing, posed support sleeve at its cuff opening. Both pieces
# retain the same scale and pixel origin. The skin extends under the cuff.
row, col = np.mgrid[:800, :800]
opening = np.interp(row, [285, 297, 318, 350, 381, 412, 452],
                    [446, 447, 453, 460, 463, 464, 467])
wrist = 280.88 + (row - 378.39) * .028
for part, coverage in {
    'ChinSupportSleeve': np.clip(col - opening + 1, 0, 1),
    'ChinSupportSkin': np.clip(opening + 7 - col, 0, 1) * np.clip(col - wrist + 3, 0, 1),
    'ChinSupportGrip': np.clip(wrist + 5 - col, 0, 1),
}.items():
    rgba = composite.copy()
    rgba[:, :, 3] = np.rint(rgba[:, :, 3] * coverage).astype(np.uint8)
    image = Image.fromarray(rgba)
    l,t,r,b = image.getchannel('A').getbbox()
    image.crop((l,t,r,b)).save(out / (part + '.png'))
    parts[part] = dict(left=130+l, top=930+t, width=r-l, height=b-t)

# Merge the shoulder and upper sleeve, with a round fabric overlap at the
# joint. The visible elbow folds belong to the rotating forearm sleeve.
def upper_sleeve(name, first, last, row_sample, center, start, tip, ink_side):
    rgba = np.array(Image.open(out / (name + 'Source.png')).convert('RGBA'), dtype=float)
    row, col = np.mgrid[:rgba.shape[0], :rgba.shape[1]]
    height = np.clip((row - start) / (tip - start), 0, 1)
    arc = np.sqrt(1 - height**2)
    inner = center - (center - first) * arc
    outer = center + (last - center) * arc
    fraction = (col - inner) / np.maximum(1, outer - inner)
    source_col = np.rint(first + np.clip(fraction, 0, 1) * (last - first)).astype(int)
    # Take the texture from the clean fabric above the elbow.
    source_row = np.rint(row_sample - 19 * height).astype(int)
    lining = rgba[source_row, source_col, :3]
    margin = np.minimum(col - inner, outer - col)
    rim = col - inner if ink_side < 0 else outer - col
    ink_end = .72 if ink_side > 0 else .48
    ink = (1 - smooth(.25, 3, rim)) * (1 - smooth(ink_end, .98, height))
    lining = lining * (1 - ink[:, :, None]) + np.array([49, 57, 64]) * ink[:, :, None]
    matte = np.clip(margin + .5, 0, 1) * (row < tip)
    fill = Image.fromarray(np.rint(np.dstack([lining, 255 * matte])).astype(np.uint8))
    rgba[:, :, 3] *= 1 - smooth(start - 26, start + 1, row)
    # Tuck the extension underneath the old visible silhouette.
    alpha = np.asarray(fill.getchannel('A'), dtype=float) * smooth(start - 42, start - 23, row)
    fill.putalpha(Image.fromarray(np.rint(alpha).astype(np.uint8)))
    if ink_side < 0:
        # Feather the original horizontal join from the imported shoulder patch.
        for y in range(302, 335):
            blend = smooth(301, 314, y) * (1 - smooth(320, 335, y))
            texture = rgba[301, 174:240, :3] * (1 - (y - 301) / 34) + rgba[335, 174:240, :3] * (y - 301) / 34
            rgba[y, 174:240, :3] = rgba[y, 174:240, :3] * (1 - blend) + texture * blend
    else:
        # The source's inner sleeve had two separated strips where it was
        # cut away from the torso. Carry the blue fabric under the seam.
        inner = np.interp(row, [319, 391, 425, 475, 510], [686, 679, 666, 654, 674])
        underlap = np.clip(col - inner + .5, 0, 1) * (1 - smooth(705, 722, col))
        underlap *= smooth(318, 391, row) * (1 - smooth(489, 525, row))
        shade = np.broadcast_to(np.array([111, 147, 178]), rgba[:, :, :3].shape)
        underpaint = Image.fromarray(np.rint(np.dstack([shade, 255*underlap])).astype(np.uint8))
        fill = Image.alpha_composite(underpaint, fill)
    image = Image.alpha_composite(fill, Image.fromarray(np.rint(rgba).astype(np.uint8)))
    l,t,r,b = image.getchannel('A').getbbox()
    image.crop((l,t,r,b)).save(out / (name + '.png'))
    parts[name] = dict(left=80+l, top=705+t, width=r-l, height=b-t)


upper_sleeve('ClaspUpperActive', 104, 244, 479, 173, 505, 602, -1)
upper_sleeve('ClaspUpperSupport', 654, 813, 469, 725, 497, 613, 1)

# Assemble each released hand and its forearm in the same rest space. The
# artist's fingers stay untouched. In the short palm-root band, correspond
# the two ink edges before mixing the skin tones, so the ink stays solid.
def continuous_skin(name, palm_folder, palm_name, palm_rect, skin_folder, skin_name, skin_rect,
                    open_arm, chin_arm):
    def sampler(folder, part, rect, arm):
        rgba = np.asarray(Image.open(folder / (part + '.png')).convert('RGBA'), dtype=float)
        rgba[:, :, :3] *= rgba[:, :, 3:] / 255
        wrist = np.array(arm['wrist'])
        axis = wrist - arm['elbow']
        axis = axis / np.linalg.norm(axis)
        normal = np.array([-axis[1], axis[0]])
        offset = wrist - [origin + rect['left'], rect['top']]

        def sample(u, v):
            xy = offset + u[..., None]*axis + v[..., None]*normal
            coords = [xy[..., 1], xy[..., 0]]
            return np.stack([map_coordinates(channel, coords, order=1)
                             for channel in rgba.transpose(2, 0, 1)], axis=-1)
        return sample, wrist, axis, normal

    palm, wrist, axis, normal = sampler(palm_folder, palm_name, palm_rect, open_arm)
    skin, *_ = sampler(skin_folder, skin_name, skin_rect, chin_arm)
    along, lateral = np.meshgrid(np.arange(0, 81), np.arange(-160, 161))

    def borders(samples):
        opaque = samples[:, :, 3] >= 128
        if not opaque.any(axis=0).all():
            raise ValueError(f'Missing wrist cross-section for {name}')
        return lateral[0, 0] + opaque.argmax(axis=0), lateral[-1, 0] - opaque[::-1].argmax(axis=0)

    # Sample inside both paintings, clear of their original cut edges.
    palm_low, palm_high = borders(palm(np.maximum(16, along), lateral))
    skin_low, skin_high = borders(skin(np.full_like(along, -10), lateral))
    yy, xx = np.mgrid[-360:361, -360:361]
    u, v = xx*axis[0] + yy*axis[1], xx*normal[0] + yy*normal[1]
    wp = smooth(0, 76, u)
    lo, hi = (np.interp(u, along[0], edge) for edge in (palm_low, palm_high))
    low = skin_low[0]*(1-wp) + lo*wp
    high = skin_high[0]*(1-wp) + hi*wp
    across = (v-low)/(high-low)
    shaft = skin(np.minimum(-10, u), skin_low[0] + across*(skin_high[0]-skin_low[0]))
    hand = palm(np.maximum(16, u), lo+across*(hi-lo))
    rgba = shaft*(1-wp[..., None]) + hand*wp[..., None]
    rgba[:, :, :3] /= np.maximum(rgba[:, :, 3:], .001)/255
    if name == 'ClaspSupportRelease':
        # The occluded side of the clasp carries a thin strip of the original
        # garment outside the palm ink. Follow the ink, then span the exposed
        # wrist with the colours of the clean shaft and palm cross-sections.
        def section(u, v):
            xy = u[..., None]*axis + v[..., None]*normal + 360
            return np.stack([map_coordinates(channel, [xy[..., 1], xy[..., 0]], order=1)
                             for channel in rgba.transpose(2, 0, 1)], axis=-1)

        ux, vy = np.meshgrid(np.arange(-44, 143), np.arange(-110, 111))
        band = section(ux, vy)
        opaque = band[:, :, 3] >= 190
        bottom = 110 - opaque[::-1].argmax(axis=0)
        top = opaque.argmax(axis=0) - 110
        dark = (band[:, :, 0] < 148) & opaque
        outlines = []
        for outside, inside in [(top, 1), (bottom, -1)]:
            near = dark & ((vy-outside)*inside >= 0) & ((vy-outside)*inside <= 13)
            edge = near.argmax(axis=0)-110 if inside==1 else 110-near[::-1].argmax(axis=0)
            good = near.any(axis=0)
            edge = np.interp(ux[0], ux[0,good], edge[good])
            guides = [-44, -24, 0, 24, 58, 85, 112, 142]
            clean = np.interp(guides, ux[0], gaussian_filter1d(edge, 5))
            outlines.append(PchipInterpolator(guides, clean)(ux[0]))
        low, high = [np.interp(u, ux[0], edge) for edge in outlines]
        fraction = np.clip((v-low)/(high-low), 0, 1)
        def colours(at):
            lower, upper = [np.interp(at, ux[0], edge) for edge in outlines]
            return section(np.full_like(u, at), lower+5 + fraction*(upper-lower-10))[:, :, :3]
        tone = smooth(-24, 110, u)[..., None]
        colour = colours(-24)*(1-tone) + colours(110)*tone
        distance = np.minimum(v-low, high-v)
        ink = 1-smooth(.3, 2.4+tone[:, :, 0], distance)
        colour = colour*(1-ink[..., None]) + np.array([44, 28, 28])*ink[..., None]
        repaired = np.dstack([colour, 255*np.clip(distance+.5, 0, 1)])
        blend = (smooth(-42, -22, u)*(1-smooth(104, 140, u)))[..., None]
        # Mix premultiplied colour where the repaired edge trims a pale fringe.
        alpha = rgba[:, :, 3:]*(1-blend) + repaired[:, :, 3:]*blend
        rgba[:, :, :3] = (rgba[:, :, :3]*rgba[:, :, 3:]*(1-blend)
                          + repaired[:, :, :3]*repaired[:, :, 3:]*blend)/np.maximum(alpha,.001)
        rgba[:, :, 3:] = alpha
    image = Image.fromarray(np.clip(rgba.round(), 0, 255).astype('uint8'))
    l,t,r,b = image.getchannel('A').getbbox()
    image = image.crop((l,t,r,b))
    image.save(out / (name + '.png'))
    # Give the triangle boundary a margin around the recovered fingertip ink.
    envelope = Image.new('RGBA', image.size, 'white')
    envelope.putalpha(image.getchannel('A').filter(ImageFilter.MaxFilter(25)))
    mesh_dir = lab / '.cache/clasp-skin-topology'
    mesh_dir.mkdir(exist_ok=True, parents=True)
    envelope.save(mesh_dir / (name + '.png'))
    parts[name] = dict(left=int(wrist[0])-360+l-origin, top=int(wrist[1])-360+t, width=r-l, height=b-t)

g2a = lab / 'authoring/gesture-g2a'
g2a_parts = json.loads((g2a / 'parts.json').read_text())
idle_parts = json.loads((idle / 'parts.json').read_text())
arms = json.loads((lab / 'design/idle-clasp.json').read_text())['arms']
chin = json.loads((lab / 'design/palm-transition.json').read_text())['chin']
continuous_skin('ClaspLiftSkin', idle, 'IdleHandFront', idle_parts['IdleHandFront'],
                g2a, 'GestureChestClosed', g2a_parts['GestureChestClosed'], arms['Right'], chin)
continuous_skin('ClaspSupportRelease', out, 'ClaspSupportRelease', parts['ClaspSupportRelease'],
                out, 'ChinSupportSkin', parts['ChinSupportSkin'],
                dict(wrist=[1147,1459], elbow=arms['Left']['elbow']),
                dict(wrist=chin['supportWrist'], elbow=chin['supportElbow']))

(out / 'parts.json').write_text(json.dumps(parts, indent=2) + '\n')
