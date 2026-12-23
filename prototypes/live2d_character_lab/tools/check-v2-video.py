from pathlib import Path
import json, av, numpy as np
lab=Path(__file__).resolve().parents[1]
out=lab/'reports/v2-r25'
report={}
for slug,folder in [('full-body','full'),('transitions-demo','video'),('speech-60s','speech'),('all-42','all')]:
    manifest=json.loads((lab/'.cache'/('v2-'+folder+'-frames')/'manifest.json').read_bytes())
    n=0
    level=0
    with av.open(str(out/(slug+'.mp4'))) as c:
        assert c.streams.video[0].average_rate==24
        for f in c.decode():
            if isinstance(f,av.VideoFrame):
                assert (f.width,f.height)==(700,900)
                if n%12==0:
                    a=f.to_ndarray(format='rgb24')
                    assert np.std(a)>8,(slug,n)
                n+=1
            else:
                level=max(float(np.abs(f.to_ndarray()).max()),level)
    assert n==len(manifest)
    assert (level>0)==(slug!='all-42')
    report[slug]={'decoded':n,'fps':24,'seconds':round(n/24,3),'peak':level}
    print(slug,report[slug])
(out/'video-check.json').write_text(json.dumps(report,indent=2)+'\n')
