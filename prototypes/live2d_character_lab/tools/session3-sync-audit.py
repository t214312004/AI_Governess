"""Keep the phase-2 thresholds, and expose the two frames that bracket final mouth closure."""
import importlib.util
import json
from pathlib import Path
import numpy as np
from statistics import median
from scipy.signal import resample_poly,correlate
import soundfile as sf

spec=importlib.util.spec_from_file_location('metrics',Path(__file__).with_name('check-session.py'))
check=importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
out=check.out.parent/'session3'

def measure(path):
    check.out=path
    meta,info,times,counts,sound,pcm=check.decode('native')
    rate=meta['rate']
    ref=json.loads((path/'native-check.json').read_bytes())
    assert info['sha256']==ref['sha256']
    rows=[]
    for event,s in zip([e for e in meta['events'] if e[1]=='play'],ref['segments'],strict=True):
        name=event[2]
        assert name==s['label']
        src,sr=sf.read(check.cache/(name+'.wav'))
        signal=resample_poly(src,rate,sr)
        voiced=np.where(np.abs(signal)>.005/.78*np.max(np.abs(signal)))[0]
        signal=signal[voiced[0]:voiced[-1]+1]
        start=correlate(pcm,signal,mode='valid',method='fft').argmax()/rate
        end=start+len(signal)/rate
        active=sound[(sound>=start-.1)&(sound<=end+.1)]
        opened=np.flatnonzero((times>=start-.18)&(times<=end+.33)&(counts>=info['darkThreshold']))
        first,last=opened[0],opened[-1]
        assert counts[last+1]<info['darkThreshold']
        onset=(times[first]-active[0])*1000
        close=(times[last+1]-active[-1]-.005)*1000
        assert abs(onset-s['onsetMs'])<=.051 and abs(close-s['closeMs'])<=.051
        rows.append(dict(**s,firstFrame=int(first),lastOpen=int(last),firstClosed=int(last+1),
                         audioEndSeconds=round(float(active[-1]+.005),5),
                         lastOpenSeconds=round(float(times[last]),6),closedSeconds=round(float(times[last+1]),6),
                         closingBracketMs=[round(float((times[i]-active[-1]-.005)*1000),1) for i in (last,last+1)],
                         darkPixels=[int(counts[i]) for i in (last,last+1)]))
    return dict(segments=rows,source=info['sha256'],bundle=meta['sessionSHA256'],threshold=info['darkThreshold'])

if __name__=='__main__':
    report={'A':measure(out.parent/'session'),'B':measure(out)}
    for path in sorted((out/'repeats').glob('*/native-check.json')):
        k=path.parent.name
        report[k]=measure(path.parent)
        assert report[k]['bundle']==report[k[0]]['bundle']
    assert len(report)==10
    for k,row in report.items(): print(k,row['segments'][2]['closingBracketMs'])
    stats={}
    for arm in 'AB':
        takes=[r for k,r in report.items() if k.startswith(arm) and k!=arm]
        assert len(takes)==4
        allseg=[s for r in takes for s in r['segments']]
        stats[arm]=dict(absoluteOnsetMedian=median(abs(s['onsetMs']) for s in allseg),
            onsetOutliers=sum(abs(s['onsetMs'])>100 for s in allseg),
            closeOver100=sum(s['closeMs']>100 for s in allseg))
    print(stats)
    (out/'sync-audit.json').write_text(json.dumps(dict(takes=report,repeatsOnly=stats),indent=2))
