"""Produce source-registered Cubism comparison plates and an OW runtime package."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import numpy as np
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
captures = root/'.cache/g2-native-captures'
report = root/'reports/g2/seven-poses'
model = root/'models/seven-poses'
report.mkdir(parents=True, exist_ok=True)
poses = json.loads((root/'design/transition-endpoints.json').read_text(encoding='utf8'))
font = ImageFont.truetype('arial.ttf', 15)


def plate(keys, size, columns, file, boxes=None):
    width, height = size
    cell = (width*3+16, height+55)
    sheet = Image.new('RGB', (columns*cell[0], ((len(keys)+columns-1)//columns)*cell[1]), '#f3f0eb')
    draw = ImageDraw.Draw(sheet)
    for i, key in enumerate(keys):
        x, y = (i % columns)*cell[0], (i//columns)*cell[1]
        draw.text((x+8, y+2), key, font=font, fill='#25282a')
        pictures = []
        for suffix in ('a', 'b'):
            with Image.open(captures/(key+suffix+'.png')) as image:
                scale = image.width/700
                crop = image.crop(tuple(round(v*scale) for v in boxes[key])) if boxes else image.copy()
                background = Image.new('RGBA', crop.size, '#ede8df')
                background.alpha_composite(crop)
                pictures.append(background.convert('RGB').resize(size, Image.Resampling.LANCZOS))
        pictures.append(Image.blend(*pictures, .5))
        for j, (label, picture) in enumerate(zip(('Cubism', 'Source', '50% overlay'), pictures)):
            sheet.paste(picture, (x+6+j*width, y+26))
            draw.text((x+8+j*width, y+height+28), label, font=font, fill='#454442')
    sheet.save(report/file, quality=94)


plate(list(poses), (168,216), 2, 'seven-endpoints.jpg')
boxes = {'sending_1':(175,410,485,641),'speaking_1':(175,410,485,641),
         'speaking_3':(175,410,485,641),'hot_listen_1':(175,280,485,511),
         'collecting_1':(125,176,435,407),'idle_listen_1':(205,556,515,787),
         'speaking_7':(130,258,440,489)}
plate(list(boxes), (434,323), 1, 'hand-detail.jpg', boxes)
seams={'collecting_1':(453,640,598,790),'speaking_3':(178,344,323,494)}
plate(list(seams),(435,450),1,'cuff-and-chest.jpg',seams)
inventory = json.loads((root/'references/inventory.json').read_text(encoding='utf8'))['states']
unique = {}
for state in inventory.values():
    for entry in state['frames']:
        unique.setdefault(entry['sha256'], Path(entry['path']).stem)
face_boxes = {k:(260,104,442,247) for k in unique.values()}
plate(list(face_boxes), (240,189), 2, 'faces.jpg', face_boxes)
face_errors={}
for key in face_boxes:
    samples=[]
    for suffix in ('a','b'):
        with Image.open(captures/(key+suffix+'.png')) as im:
            samples.append(np.asarray(im.crop((558,246,838,454)).convert('RGB'),dtype=float))
    yy,xx=np.indices(samples[0].shape[:2])
    ellipse=((xx-140)/136)**2+((yy-106)/132)**2<=1
    face_errors[key]=round(float(np.abs(samples[0]-samples[1])[ellipse].mean()),3)
(report/'face-rgb-error.json').write_text(json.dumps(face_errors,indent=2)+'\n')
loops={'collecting_1':(110,145,405,485),'speaking_3':(165,320,460,660),'speaking_7':(120,240,415,580)}
sheet=Image.new('RGB',(3*295,3*372),'#eee9e3')
draw=ImageDraw.Draw(sheet)
for row,(key,box) in enumerate(loops.items()):
    for col,t in enumerate((0,6,12)):
        with Image.open(captures/(key+'-t'+str(t)+'.png')) as image:
            patch=image.crop(box)
            sheet.paste(patch,(col*295,row*372+28),patch.getchannel('A'))
        draw.text((col*295+5,row*372+3),f'{key}  {t/10:.1f}s',font=font,fill='#25282a')
sheet.save(report/'native-loop-detail.jpg',quality=94)
edges = {}
for key in ('sending_1','speaking_1','speaking_3'):
    with Image.open(captures/(key+'a.png')) as native, Image.open(captures/(key+'b.png')) as source:
        sides = [np.asarray(im.getchannel('A'))>120 for im in (native,source)]
    errors = []
    # The actor's left sleeve owns the outer right edge at these common source rows.
    for y in range(870,1331,2):
        source_per_pixel = 1400/sides[0].shape[1]
        row = int((y-145)/source_per_pixel)
        outer = [np.flatnonzero(mask[row]) for mask in sides]
        if all(a.size for a in outer):
            errors.append(source_per_pixel*abs(int(outer[0][-1])-int(outer[1][-1])))
    edges[key] = {'rows':len(errors),'meanSourcePx':float(np.mean(errors)),'maxSourcePx':max(errors)}
(report/'left-sleeve-edge.json').write_text(json.dumps(edges,indent=2)+'\n')
patches={}
for key,box,limit in [('collecting_1',(1450,1490,1470,1520),12),
                      ('speaking_3',(910,879,921,885),30)]:
    box=tuple(v-(412 if i%2==0 else 145) for i,v in enumerate(box))
    samples=[]
    for suffix in ('a','b'):
        with Image.open(captures/(key+suffix+'.png')) as im:
            assert im.size==(1400,1800)
            samples.append(np.array(im.crop(box).convert('RGB'),dtype=float))
    mae=float(np.abs(samples[0]-samples[1]).mean())
    patches[key]={'columns':box[2]-box[0],'rows':box[3]-box[1],'rgbMAE':mae}
    assert mae<limit,(key,mae)
(report/'sleeve-patches.json').write_text(json.dumps(patches,indent=2)+'\n')
references = json.loads((model/'original.model3.json').read_text(encoding='utf8'))['FileReferences']
files = {'original.model3.json', references['Moc'], *references['Textures']}
files.update(references[k] for k in ('Physics','Pose','DisplayInfo','UserData') if k in references)
files.update(e['File'] for e in references.get('Expressions',[]))
files.update(m['File'] for group in references['Motions'].values() for m in group)
target=report/'governess-cubism-runtime.zip'
with ZipFile(target,'w',ZIP_DEFLATED) as bundle:
    for name in sorted(files):
        bundle.write(model/name,name)
with ZipFile(target) as bundle:
    assert bundle.testzip() is None
    for name in files:
        assert bundle.read(name)==(model/name).read_bytes()
    if '--verify-runtime' in sys.argv:
        with tempfile.TemporaryDirectory() as unpacked:
            bundle.extractall(unpacked)
            subprocess.run(['node','tools/check-seven-poses.mjs'],cwd=root,check=True,
                           env={**os.environ,'CUBISM_RUNTIME_PATH':unpacked})
        manifest={'model':'original.model3.json','files':len(files),
                  'moc3Sha256':hashlib.sha256(bundle.read(references['Moc'])).hexdigest(),
                  'runtimeZipSha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                  'validatedWith':'Cubism SDK for Web 5-r.5, loaded from the unpacked runtime ZIP'}
        (report/'package-check.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(f'{len(files)} runtime files verified; seven endpoint and detail plates written')
