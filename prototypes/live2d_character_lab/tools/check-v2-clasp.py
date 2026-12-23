"""Measure the marked idle outline and verify r24 timing on the encoded tour."""
import hashlib
import json
from pathlib import Path

import av
import numpy as np
from PIL import Image

lab=Path(__file__).resolve().parents[1]
old=lab/'.cache/v2-r24-snapshot'
out=lab/'reports/v2-r25'
previous=out.parent/'v2-r24'
read=lambda p:json.loads(p.read_bytes())
cache=Path('.cache/v2-all-frames')
manifest=read(lab/cache/'manifest.json')
assert manifest==read(old/cache/'manifest.json')
stills=[i for i,r in enumerate(manifest) if r['label']=='idle_listen_1']
assert 248 in stills and len(stills)==28
a,b=[read(root/cache/'arm-track.json') for root in (old,lab)]
assert len(a)==len(b)==len(manifest)
paths=set()
untouched=0
for x,y in zip(a,b):
    assert x['path']==y['path'] and x['file']==y['file']
    path=y['path']
    if not path:
        continue
    changed={k for k,v in y['arm'].items() if abs(v-x['arm'][k])>.0001}
    if 'idle_listen_1' in path:
        paths.add(path)
        assert all(k.startswith('ParamArmRight') for k in changed), (path,changed)
    else:
        assert not changed,(path,changed)
        untouched+=1
assert len(paths)==12

def measure(luma,scale=1):
    # Trace the first dark line in the lower sleeve and wrist bands.
    def edge(x,start,end):
        column=luma[round(start*scale):round(end*scale),round(x*scale)]
        hits=np.flatnonzero(column<158)
        assert len(hits), (x,start,end)
        return round((round(start*scale)+hits[0])/scale,2)
    elbow=[edge(x,565,639) for x in (205,215,225,235,245)]
    wrist=[edge(x,608,645) for x in (304,308,312,316)]
    return dict(elbow=elbow,wrist=wrist,elbowDrop=round(elbow[-1]-elbow[0],2),
                wristDrop=round(wrist[-1]-wrist[0],2))

def decode(folder):
    rows={}
    with av.open(str(folder/'all-42.mp4')) as movie:
        assert movie.streams.video[0].average_rate==24
        for i,frame in enumerate(movie.decode(video=0)):
            if i in stills:
                rows[i]=measure(frame.to_ndarray(format='rgb24').mean(2))
    assert i+1==len(manifest) and len(rows)==len(stills)
    return rows

art=measure(np.asarray(Image.open(previous/'review-references/idle_listen_1.png'))[38:,342:,:3].mean(2),2.2)
before,after=decode(previous),decode(out)
print(art,before[248],after[248])
for key in ('elbowDrop','wristDrop'):
    print(key,[(min(r[key] for r in rows.values()),max(r[key] for r in rows.values())) for rows in (before,after)])
    assert abs(after[248][key]-art[key])<abs(before[248][key]-art[key])
    assert np.mean([abs(r[key]-art[key]) for r in after.values()])<np.mean([abs(r[key]-art[key]) for r in before.values()])
report=dict(sha256=hashlib.sha256((out/'all-42.mp4').read_bytes()).hexdigest(),idlePaths=sorted(paths),
            otherTransitionFrames=untouched,art=art,r24=before,r25=after)
(out/'clasp-check.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
