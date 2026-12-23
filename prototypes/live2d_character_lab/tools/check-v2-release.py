"""Check the user's marked weak syllables and releases in the encoded review."""
from pathlib import Path
import hashlib
import json

import av
import numpy as np

root = Path(__file__).resolve().parents[1] / 'reports'
prior, current = root/'v2-anatomy', root/'v2-r25'


def examine(folder, clip):
    log = 'event-frames' if clip == 'events' else 'dialogue-check'
    meta = json.loads((folder/(log+'.json')).read_bytes())
    trace = meta['traces'][0]
    if clip == 'dialogue':
        trace = trace + meta['traces'][1][round(meta['secondTakeFrom']*24):]
    assert len(trace) == meta['frames']
    source = folder/(clip+'.mp4')
    rate = 22050
    samples = np.zeros(len(trace)*rate//24 + 2048)
    dark, edge = [], []
    with av.open(str(source)) as video:
        for frame in video.decode():
            if isinstance(frame, av.VideoFrame):
                assert abs(frame.time*24-len(dark)) < .01
                y = frame.planes[0]
                plane = np.frombuffer(y, dtype=np.uint8).reshape(-1,y.line_size)
                dark.append(int((plane[230:261,322:378]<168).sum()))
                if clip == 'events' and 53 <= len(dark)-1 <= 58:
                    # Same scanline used to identify the reversed upper sleeve motion.
                    edge.append(485 + int(plane[475,485:520].argmin()))
            else:
                assert frame.sample_rate == rate and len(frame.layout.channels)==1
                i = round(frame.time*rate)
                samples[i:i+frame.samples] = frame.to_ndarray().ravel()
    assert len(dark) == len(trace)
    rms = [float(np.sqrt(np.mean(samples[i*rate//24:(i+1)*rate//24]**2)))
           for i in range(len(trace))]
    def row(n):
        return dict(frame=n,rms=round(rms[n],5),openY=round(trace[n]['mouth'],4),darkPixels=dark[n])
    tails = []
    for n in range(len(trace)-6):
        if rms[n] < .012 or max(rms[n+1:n+6]) >= .012:
            continue
        if any(e['cut'] for e in trace[n:n+6]):
            continue
        # Record the last audible frame and first near-closed lip line.
        # This is a parameter proxy, not a claim about listener perception.
        closed = next((k for k in range(n,n+6) if trace[k]['mouth'] < .25),None)
        tails.append(dict(last=row(n),belowQuarter=closed))
    onsets = []
    if clip == 'events':
        starts = [i for i,x in enumerate(trace) if x['speech'] is not None and trace[i-1]['speech'] is None]
        assert len(starts)==3
        for n in starts:
            # 5 ms bins on the decoded audio timeline, with no change to the AAC track.
            k = next(i for i in range(round(n/24*200),round(n/24*200)+100)
                     if np.mean(samples[i*rate//200:(i+1)*rate//200]**2) > .012**2)
            visible = next(i for i in range(n-2,n+12) if dark[i]>=50)
            onsets.append(dict(audioMs=k*5,frame=visible,offsetMs=round(visible*1000/24-k*5,1)))
    return dict(moc3=meta['moc3'],sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                onsets=onsets,edgeX=edge,
                marked=[row(i) for i in (84,85)] if clip=='events' else [],
                tails=tails),samples


results = {}
for clip in ('events','dialogue'):
    before, a = examine(prior,clip)
    after, b = examine(current,clip)
    assert before['moc3'] != after['moc3']
    assert len(a)==len(b) and np.max(np.abs(a-b)) < .001
    assert [x['last']['frame'] for x in before['tails']] == [x['last']['frame'] for x in after['tails']]
    assert len(after['tails'])>=3
    for x,y in zip(before['marked'],after['marked']):
        assert y['openY']>.35 and y['darkPixels']>x['darkPixels'], (x,y)
    for t in after['tails']:
        assert t['belowQuarter'] is not None and 0 < t['belowQuarter']-t['last']['frame'] <= 5, t
    results[clip]=dict(r22=before,r25=after)
    if clip=='events':
        previous, audio = examine(root/'v2-r23',clip)
        assert np.max(np.abs(audio-b))<.001
        results[clip]['r23']=previous
        print('Upper sleeve', before['edgeX'], previous['edgeX'], after['edgeX'])
        assert max(abs(x-y) for x,y in zip(before['edgeX'],after['edgeX']))<=1
        print('Decoded onsets',previous['onsets'],after['onsets'])
        for x,y in zip(previous['onsets'],after['onsets']):
            assert x['audioMs']==y['audioMs'] and 0<=y['offsetMs']<=85, (x,y)
    print(clip,len(after['tails']),'releases',after['marked'])
(current/'release-check.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf8')
