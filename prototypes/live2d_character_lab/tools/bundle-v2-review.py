"""Pack local review files from the approved v2 output list. No repo checkout needed."""
import hashlib
import json
import zipfile
from pathlib import Path

lab = Path(__file__).resolve().parents[1]
out = lab / 'reports/v2-r25'
read = lambda p: json.loads(p.read_bytes())
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
build = read(out/'offline-build.json')
assert sha(out/'Sophia.html') == build['viewer']
spec = read(lab/'models/v2-anatomy/pose-presets.json')
poses = {key: entry['label'] for key, entry in spec.items()}
# File, label, title, guide, video height, origin of the per-frame pose labels.
clips = [
    ('dialogue', '五狀態對話', '五狀態對話與插話', '第二段約在 31.5 秒插話，注意嘴型和重新聆聽的時機。', 996, 'dialogue'),
    ('all-42', '七姿勢轉場', '七個姿勢 · 42 條轉場', '這段無聲。可用慢速檢查掌形切換、手肘和袖口。', 900, 'all'),
    ('speech-60s', '一分鐘說話', '一分鐘連續說話', '留意停頓時的嘴型、自然眨眼和手勢節奏。', 900, 'speech'),
    ('explanation', '思考與說明', '思考、指示與攤掌', '觀察眉眼先動、頭部再跟上的表情變化。', 970, 'explanation'),
    ('events','連續插話','快速回應與連續插話','插話點在 4.75 和 10.25 秒，第三輪播放至結束。',996,'event'),
]
members = ['Sophia.html'] + ['review-references/'+key+'.png' for key in poses]
records=[]
for slug,short,title,guide,height,src in clips:
    file = slug+'.mp4'
    members.append(file)
    if src == 'dialogue':
        log = read(out/'dialogue-check.json')
        first,second = log['traces']
        rows = [f['pose'] for f in first+second[int(log['secondTakeFrom']*24):]]
    elif src == 'event':
        log = read(out/'event-frames.json')
        rows = [f['pose'] for f in log['traces'][0]]
    elif src == 'explanation':
        log = read(out/'explanation.json')
        rows = [f['pose'] for f in log['normal']]
    else:
        manifest = read(lab/'.cache'/('v2-'+src+'-frames')/'manifest.json')
        rows = [row['label'].split(' -> ')[-1] for row in manifest]
        log = {'frames':read(out/'video-check.json')[slug]['decoded']}
    assert log.get('moc3',build['moc3']) == build['moc3']
    assert len(rows) == log['frames'] and set(rows)<=poses.keys(),slug
    cues = [(i,p) for i,p in enumerate(rows) if not i or p != rows[i-1]]
    records.append(dict(file=file,short=short,title=title,guide=guide,height=height,frames=len(rows),cues=cues))

files = {name:sha(out/name) for name in members}
data = dict(revision=build['revision'],poses=poses,clips=records,
            fingerprint=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest())
template=(lab/'viewer/review.html').read_text(encoding='utf8')
assert template.count('__REVIEW_DATA__')==1
page=template.replace('__REVIEW_DATA__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
(out/'review.html').write_text(page,encoding='utf8')
files['review.html']=sha(out/'review.html')
report=dict(**build,fingerprint=data['fingerprint'],files=files)
archive=out/'Sophia-r25-review.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
    for path in files:
        z.write(out/path,path)
    z.writestr('manifest.json',json.dumps(report,indent=2)+'\n')
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for name,digest in files.items():
        assert hashlib.sha256(z.read(name)).hexdigest()==digest
report['zipSha256']=sha(archive)
(out/'review-package.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
print(len(files),'verified files plus manifest',round(archive.stat().st_size/1048576,2),'MiB')
