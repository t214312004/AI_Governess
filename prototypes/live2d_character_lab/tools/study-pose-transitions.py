"""Offline feasibility study of portrait pose transitions, in source-image pixels."""
import cmath
import itertools
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LAB = Path(__file__).resolve().parents[1]
ART = LAB / 'authoring/standard-hands/elbow-length'
OUT = LAB / 'reports/transition-study'


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


rig = read(LAB / 'design/palm-transition.json')
idle = read(LAB / 'design/idle-clasp.json')['arms']
lengths = (rig['upperLength'], rig['forearmLength'])
hands = {row['id'][3:]: row for row in read(ART / 'registration.json')}
frames = read(ART.parent / 'frame-hands.json')
poses = {}
for frame, pair in frames.items():
    if pair not in poses.values():
        poses[frame] = pair


def anchors(frame, side):
    hand = hands[poses[frame][side]]
    shoulder = complex(*idle[side.title()]['shoulder'])
    wrist = complex(*hand['sourceWrist'])
    elbow = complex(*hand['sourceElbow'])
    if frame == hand.get('indexPreview', {}).get('frame'):
        shift = complex(*hand['indexPreview']['sourceWrist']) - wrist
        wrist += shift
        elbow += shift
    return shoulder, elbow, wrist


def bone(vector, length):
    # Single-image depth is ambiguous. Use the positive depth branch in this study.
    return cmath.phase(vector), math.acos(min(1, abs(vector) / length))


def sample(vector_a, vector_b, length, u):
    yaw_a, pitch_a = bone(vector_a, length)
    yaw_b, pitch_b = bone(vector_b, length)
    delta = math.remainder(yaw_b - yaw_a, 2*math.pi)
    pitch = pitch_a + u*(pitch_b - pitch_a)
    projected = cmath.rect(length*math.cos(pitch), yaw_a + u*delta)
    return projected, length*math.sin(pitch)


def ease(t):
    return t**3*(10+t*(-15+6*t))


def evaluate(start, end):
    worst_drift = 0
    worst_endpoint = 0
    worst_linear_loss = 0
    same_art = []
    for side in ('right', 'left'):
        a, b = anchors(start, side), anchors(end, side)
        if hands[poses[start][side]]['texture'] == hands[poses[end][side]]['texture']:
            same_art.append(side)
        for frame in range(101):
            u = ease(frame/100)
            point = a[0]
            for j, length in enumerate(lengths):
                va, vb = a[j+1]-a[j], b[j+1]-b[j]
                baseline = (1-u)*abs(va)+u*abs(vb)
                loss = 1-abs((1-u)*va+u*vb)/baseline
                worst_linear_loss = max(worst_linear_loss, loss)
                vector, depth = sample(va, vb, length, u)
                point += vector
                worst_drift = max(worst_drift, abs(math.hypot(abs(vector),depth)-length))
                if frame in (0,100):
                    target = a if frame == 0 else b
                    worst_endpoint = max(worst_endpoint, abs(point-target[j+1]))
    return dict(start=start, end=end, sharedTextureSides=same_art,
                maxPhysicalBoneDriftPx=worst_drift, maxEndpointResidualPx=round(worst_endpoint,2),
                maxLinearInterpolationLossPct=round(100*worst_linear_loss,2))


def render_fist():
    # Isolate the actual registered forearm. Its measured length is kept intact.
    start, end = 'sending_1','speaking_3'
    a, b = (anchors(frame,'left') for frame in (start,end))
    row = hands[poses[end]['left']]
    im = Image.open(ART / row['texture']).convert('RGBA')
    box = (650,1140,1540,1470)
    origin = complex(*box[:2])
    size = (box[2]-box[0],box[3]-box[1])
    font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc',20)
    native_vector = b[2]-b[1]
    images = []
    for i in range(31):
        u = ease(i/30)
        upper,_ = sample(a[1]-a[0], b[1]-b[0], lengths[0], u)
        lower_angle = cmath.phase(a[2]-a[1])+u*math.remainder(cmath.phase(native_vector)-cmath.phase(a[2]-a[1]),2*math.pi)
        lower = cmath.rect(abs(native_vector),lower_angle)
        wrist = a[0]+upper+lower
        inv = cmath.rect(1, cmath.phase(native_vector)-lower_angle)
        offset = complex(768,768)+inv*(origin-wrist)
        part = im.transform(size,Image.Transform.AFFINE,(inv.real,-inv.imag,offset.real,inv.imag,inv.real,offset.imag),Image.Resampling.BICUBIC)
        bg = Image.new('RGB',size,'#e9e6df')
        bg.paste(part,mask=part.getchannel('A'))
        ImageDraw.Draw(bg).text((12,5),'托肘與腰前　｜　左拳與前臂單件　｜　'+str(round(100*u))+'%',font=font,fill='#484038')
        images.append(bg)
    sequence = images + images[-2:0:-1]
    sequence[0].save(OUT/'shared-fist.webp',save_all=True,append_images=sequence[1:],
                     duration=[350]+[33]*29+[350]+[33]*29,loop=0,quality=90,method=3)
    images[15].save(OUT/'shared-fist-midpoint.png')


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rows = [evaluate(a,b) for a,b in itertools.permutations(poses,2)]
    forearms = {key:round(abs(complex(*row['sourceWrist'])-complex(*row['sourceElbow'])),2)
                for key,row in hands.items()}
    summary = dict(poseCount=len(poses), directedPairs=len(rows), samplesPerPair=101,
                   referenceForearmPx=lengths[1], projectedForearmsPx=forearms,
                   maxBoneDriftPx=max(r['maxPhysicalBoneDriftPx'] for r in rows),
                   pairsWithinOnePixelAtEndpoints=sum(r['maxEndpointResidualPx']<=1 for r in rows),
                   worstEndpointResidualPx=max(r['maxEndpointResidualPx'] for r in rows),
                   worstLinearInterpolation=max(rows,key=lambda r:r['maxLinearInterpolationLossPct']))
    assert len(rows)==42 and summary['maxBoneDriftPx']<1e-8
    assert 'left' in next(r for r in rows if r['start']=='sending_1' and r['end']=='speaking_3')['sharedTextureSides']
    (OUT/'geometry.json').write_text(json.dumps({'summary':summary,'pairs':rows},indent=2)+'\n',encoding='utf8')
    render_fist()
    print(json.dumps(summary,indent=2))


if __name__ == '__main__':
    main()
