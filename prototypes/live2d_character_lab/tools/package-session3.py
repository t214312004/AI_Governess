"""Opt-in offline review archive. Never writes to the A directory or to its ZIP."""
import hashlib
import json
from pathlib import Path
import zipfile

lab=Path(__file__).resolve().parents[1]
root=lab/'reports/v2-r25'
app=lab.parents[1]/'ai_voice_assistant'
out=root/'session3'
def sha(f):
    with f.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def read(f):
    return json.loads(f.read_bytes())

a=read(root/'session/manifest.json')
assert sha(root/'Sophia-r25-Windows-review.zip')=='64e240d863c9d03010f97db0a1ff46a88268ebc7243383d6e80cfd7bed3fa998'
assert sha(root/'session/native.mp4')=='4803c954e6b434b45508846a48ed188fb5848525e07c531a8ad152ad7c97b6ea'
assert sha(out/'baseline/session.js')==a['bundle']
assert sha(app/'assets/live2d/original.moc3')==a['moc3']
assert sha(app/'assets/live2d/pose-presets.json')==a['poses']
refs=sorted((root/'review-references').glob('*.png'))
assert len(refs)==7
for ref in refs:
    assert sha(ref)==sha(app/'assets/states/layers'/ref.name)
for f in ['native.json','switches.json','foreground.json','stream-fixture.json','gestures.json']:
    assert read(out/f)['sessionSHA256']==sha(app/'assets/live2d/session.js')
assert read(out/'compare.json')['sourceSHA256']==[sha(root/'session/native.mp4'),sha(out/'native.mp4')]
assert read(out/'compare.json')['sha256']==sha(out/'compare.mp4')
assert read(out/'native-check.json')['sha256']==sha(out/'native.mp4')
assert read(out/'cuffs.json')['moc3']==a['moc3']
files=refs+[root/'session'/f for f in ('native.mp4','native.json','native-check.json','manifest.json')]
files += [out/name for name in (
    'native.mp4','native.json','native-check.json','compare.mp4','compare.json','index.html','frames.js',
    'results.md','background.png','sheets.json','endpoints.png','geometry.json','cuffs.json','wrist.png',
    'switches.json','stream-fixture.json','foreground.json','foreground-frames.csv','gestures.json',
    'clock.json','playback.json','window-playback.json','repeats.json','sync-audit.json')]
assert read(out/'clock.json')['mismatches']==0
assert read(out/'foreground.json')['seconds']>=1800
assert read(out/'switches.json')['complete'] and read(out/'stream-fixture.json')['complete']
assert len(read(out/'repeats.json')['runs'])==8
for run in read(out/'repeats.json')['runs']:
    take=out/'repeats'/run['run']
    assert sha(take/'native.mp4')==run['sha256']
    files.extend([take/'native-check.json',take/'native.json'])
for prefix,n in zip(['roll','chin'],read(out/'sheets.json')['counts']):
    files.extend(out/f'{prefix}-{i+1}.png' for i in range((n+11)//12))
code=[lab/'viewer'/f for f in ('v2-session.ts','v2-session-hands.mjs','v2-finger-curl.mjs','v2-motion.mjs','v2-voice.mjs')]
code.extend(app/f for f in ('core/audio_player.py','ui/live2d_controller.py','ui/live2d_renderer.py'))
for f in ('core/audio_player.py','ui/live2d_renderer.py'):
    assert sha(app/f)==a['code']['ai_voice_assistant/'+f]
for f in ('v2-motion.mjs','v2-voice.mjs'):
    assert sha(lab/'viewer'/f)==a['code']['prototypes/live2d_character_lab/viewer/'+f]
inventory=dict(revision='r25-session-3',source=a['source'],moc3=a['moc3'],poses=a['poses'],
    bundle=sha(app/'assets/live2d/session.js'),priorBundle=a['bundle'],
    code={f.relative_to(lab.parents[1]).as_posix():sha(f) for f in code},
    files={f.relative_to(root).as_posix():sha(f) for f in files})
manifest=out/'manifest.json'
manifest.write_text(json.dumps(inventory,indent=2))
files.append(manifest)
archive=root/'Sophia-r25-Windows-stage3.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
    for f in files:
        z.write(f,f.relative_to(root).as_posix())
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for f in files:
        assert hashlib.sha256(z.read(f.relative_to(root).as_posix())).hexdigest()==sha(f)
print(archive.name,len(files),archive.stat().st_size,sha(archive))
