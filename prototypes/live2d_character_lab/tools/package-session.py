"""Bundle only review media and original poses. Do not include SDKs or profiles."""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import zipfile
import av

lab=Path(__file__).resolve().parents[1]
app=lab.parents[1]/'ai_voice_assistant'
assets=app/'assets/states/layers'
root=lab/'reports/v2-r25'
out=root/'session'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
meta=json.loads((out/'native.json').read_bytes())
assert meta['sha256']==sha(out/'native.mp4')
assert meta['sessionSHA256']==sha(app/'assets/live2d/session.js')
assert meta['scene']==[25,103,1277,1074] and meta['size']==[1920,1200]
with av.open(str(out/'native.mp4')) as video:
    pts=[round(frame.time,6) for frame in video.decode(video=0)]
assert len(pts)==len(meta['videoTimes'])
(out/'frames.js').write_text('const sha256='+json.dumps(meta['sha256'])+',pts='+json.dumps(pts)+';\n')
shutil.copyfile(assets/'background.png',out/'background.png')
if '--preview' in sys.argv:
    sys.exit(0)
names=['native','sync','baseline-sync','cut','baseline-cut']
files=[out/(name+suffix) for name in names for suffix in ('.mp4','.json','-check.json')]
files.extend(out/name for name in ['index.html','frames.js','background.png','results.md',
    'seams-0.png','seams-1.png','seams-2.png',
    'soak-1800.json','windows-performance.json','windows-frames-ms.csv'])
files.extend(out/name for name in ['foreground-performance.json','foreground-frames-ms.csv',
    'initial-foreground-performance.json','initial-foreground-frames-ms.csv'])
for name in names:
    assert sha(out/(name+'.mp4'))==json.loads((out/(name+'-check.json')).read_bytes())['sha256']
refs=sorted((root/'review-references').glob('*.png'))
assert len(refs)==7
for ref in refs:
    assert sha(ref)==sha(assets/ref.name)
files+=refs
inventory=dict(revision='r25-session-2',source='ai_voice_assistant/assets/states/layers',
    moc3=sha(app/'assets/live2d/original.moc3'),bundle=meta['sessionSHA256'],
    code={f.relative_to(lab.parents[1]).as_posix():sha(f) for f in (
        lab/'viewer/v2-session.ts',lab/'viewer/v2-motion.mjs',lab/'viewer/v2-voice.mjs',
        app/'core/audio_player.py',app/'ui/live2d_controller.py',app/'ui/live2d_renderer.py')},
    poses=sha(app/'assets/live2d/pose-presets.json'),
    files={f.relative_to(root).as_posix():sha(f) for f in files})
manifest=out/'manifest.json'
manifest.write_text(json.dumps(inventory,indent=2))
files.append(manifest)
archive=root/'Sophia-r25-Windows-review.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
    for f in files:
        z.write(f,f.relative_to(root).as_posix())
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for name,expected in inventory['files'].items():
        assert hashlib.sha256(z.read(name)).hexdigest()==expected
print(archive,archive.stat().st_size,sha(archive))
