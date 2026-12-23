"""Extract the clasp, common garment, and legacy sleeve patches in source coordinates."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
import numpy as np
from scipy.ndimage import distance_transform_edt

root = Path(__file__).resolve().parents[1]
design = json.loads((root / 'design/idle-clasp.json').read_text())
out = root / 'authoring/gesture-g2d'
out.mkdir(parents=True, exist_ok=True)
source = root.parents[1] / f"ai_voice_assistant/assets/states/layers/{design['source']}.png"
image = Image.open(source).convert('RGBA').crop((735, 730, 1494, 1894))
rgba = np.array(image)
crop_x, crop_y = 735, 730
height, width = rgba.shape[:2]
y, x = np.mgrid[crop_y:crop_y+height, crop_x:crop_x+width]


def polygon(points):
    mask = Image.new('L', (width, height))
    ImageDraw.Draw(mask).polygon([(x-crop_x, y-crop_y) for x,y in points], fill=255)
    return np.array(mask) > 0


def smooth(start, end, value):
    t = np.clip((value - start) / (end - start), 0, 1)
    return t * t * (3 - 2 * t)


parts = {name: polygon(points) for name, points in design['parts'].items()
         if name != 'IdleTorsoEnvelope'}
front = parts['IdleHandFront']
back = parts['IdleHandBack']
hands = front | back
sleeves = {name: mask & ~hands for name, mask in parts.items() if name.startswith('IdleSleeve')}
# The edge of a shoulder belongs to its sleeve. Leaving it on the underlying
# vest would expose a fixed corner when the arm turns inward.
edge = 947 - 119 * smooth(753, 869, y)
sleeves['IdleSleeveRight'] |= (y < 869) & (x < edge)
sleeves['IdleSleeveLeft'] |= (y < 869) & (x > 2224-edge)
garment = rgba[:, :, 3] > 0
visible_torso = garment & ~(hands | sleeves['IdleSleeveRight'] | sleeves['IdleSleeveLeft'])

# Keep the original neckline and upper garment. Reconstruct the waist from
# the unobstructed collecting source, aligned to the two lapels, and the skirt
# from the open-waist source. Their arms are outside the reconstruction.
inner = polygon(design['parts']['IdleTorsoEnvelope'])
upper = visible_torso & (y <= 1250)
nearest = distance_transform_edt(~upper, return_distances=False, return_indices=True)
torso = rgba[tuple(nearest)]
torso[upper] = rgba[upper]
sample = np.rint(np.interp(x, [735, 890, 990, 1032, 1194, 1237, 1343, 1493],
                              [733, 874, 931, 968, 1133, 1175, 1308, 1439])).astype(int)
cloth = np.asarray(Image.open(source.with_name('collecting_1.png')).convert('RGBA'))[y, sample]
hot = np.asarray(Image.open(source.with_name('hot_listen_1.png')).convert('RGBA'))[y, x]
waist_weight = smooth(1190, 1260, y)
skirt_weight = smooth(1336, 1405, y)
torso_rgb = torso[:, :, :3] * (1-waist_weight[:, :, None]) + cloth[:, :, :3] * waist_weight[:, :, None]
torso_rgb = torso_rgb * (1-skirt_weight[:, :, None]) + hot[:, :, :3] * skirt_weight[:, :, None]
torso[:, :, :3] = np.rint(torso_rgb)
under_yoke = (y >= 869) | ((x >= edge) & (x <= 2224-edge))
top_mask = (upper | (inner & (y >= 755))) & under_yoke & (y < 1340) & (garment | (y >= 1160))
bottom_mask = (hot[:, :, 3] > 0) & (y >= 1340)
torso_mask = top_mask | bottom_mask
torso[:, :, 3] = np.where(y >= 1340, hot[:, :, 3], np.where(torso_mask, 255, 0))
torso[upper & (y < 1190), 3] = rgba[upper & (y < 1190), 3]

manifest = {}


def save(name, pixels, mask):
    layer = pixels.copy()
    layer[~mask] = 0
    if name == 'IdleHandFront':
        # Preserve the atlas trim of the shared, already-keyed hand mesh.
        # The retraced fingertip ends two pixels inside the original tile.
        layer[1390-crop_y, 1268-crop_x] = [0, 0, 0, 1]
    part = Image.fromarray(layer)
    l,t,r,b = part.getchannel('A').getbbox()
    part.crop((l,t,r,b)).save(out / (name + '.png'))
    manifest[name] = dict(left=crop_x+l-600, top=crop_y+t, width=r-l, height=b-t)


save('SharedTorso', torso, torso_mask)
save('IdleHandBack', rgba, back)
save('IdleHandFront', rgba, front)
# Build the hand mesh with space outside its ink. The exporter's outline
# simplification can otherwise clip a rounded fingertip along a triangle edge.
mesh_input = root / '.cache/idle-hand-topology/IdleHandFront.png'
mesh_input.parent.mkdir(parents=True, exist_ok=True)
with Image.open(out / mesh_input.name) as palm:
    envelope = Image.new('RGBA', palm.size, 'white')
    envelope.putalpha(palm.getchannel('A').filter(ImageFilter.MaxFilter(25)))
    envelope.save(mesh_input)
for name, mask in sleeves.items():
    distance, nearest = distance_transform_edt(~(mask & garment), return_indices=True)
    cuff_overlap = hands & (distance <= 7) & (y >= 1306) & (y <= 1440)
    pixels = rgba.copy()
    pixels[cuff_overlap] = rgba[tuple(nearest[:, cuff_overlap])]
    save(name, pixels, mask | cuff_overlap)
(out / 'parts.json').write_text(json.dumps(manifest, indent=2) + '\n')

# Preserve the existing sleeve mesh UVs and animation keyforms. The old
# torso layers supply only the far sleeve, the supporting forearm and their
# immediate join. Keep the original texture size including its atlas trim.
legacy = root / 'authoring/gesture-g2a'
legacy_parts = json.loads((legacy / 'parts.json').read_text())
gesture = json.loads((root / 'design/gesture-g2a.json').read_text())
patch_names = ('GestureBody', 'GestureChestBody')
far_sleeve = [(1335,950),(1510,950),(1510,1380),(1390,1390),(1228,1410),
              (1222,1310),(1294,1269),(1324,1225),(1318,1190),(1330,1140),
              (1336,1090),(1343,1040),(1342,1000)]
for name in patch_names:
    for side in ('', 'Left'):
        full_name = name + side
        art = np.array(Image.open(legacy / (full_name + '.png')).convert('RGBA'))
        rect = legacy_parts[full_name]
        ox, oy = rect['left'] + 600, rect['top']
        matte = Image.new('L', (art.shape[1], art.shape[0]))
        contours = (far_sleeve, gesture['support']['polygon']) if name == 'GestureBody' else (far_sleeve,)
        for contour in contours:
            points = [(2*gesture['mirrorAxis']-a if side else a,b) for a,b in contour]
            ImageDraw.Draw(matte).polygon([(a-ox,b-oy) for a,b in points],fill=255)
        distance = distance_transform_edt(np.asarray(matte) == 0)
        weight = 1-smooth(2, 12, distance)
        if name == 'GestureChestBody':
            weight *= 1-smooth(1255, 1370, np.arange(oy,oy+art.shape[0]))[:, None]
        art[:, :, 3] = np.rint(art[:, :, 3] * weight).astype(np.uint8)
        # Retain the same trim box as the legacy tile.
        art[0,0,3] = max(art[0,0,3],1)
        art[-1,-1,3] = max(art[-1,-1,3],1)
        Image.fromarray(art).save(out / (full_name + '.png'))
