"""Compare the final MP4 pixels to the final AAC samples on their presentation clock."""
import hashlib
import json
from pathlib import Path

import av
import numpy as np
import soundfile as sf
from scipy.signal import correlate, resample_poly

lab = Path(__file__).resolve().parents[1]
out = lab/'reports/v2-r25/session'
cache = lab/'.cache/v2-sync'


def decode(name):
    movie=out/(name+'.mp4')
    meta=json.loads((out/(name+'.json')).read_bytes())
    assert meta['sha256']==hashlib.sha256(movie.read_bytes()).hexdigest()
    # Same source-space region as check-v2-sync.py. Portrait (-258,38),
    # production (-536,-42); account for the different render pixel area.
    x,y,w,h=meta['scene']
    scale=min(w/2109,h/1909)
    left,top=x+(w-2109*scale)/2,y+(h-1909*scale)/2
    x0,x1=[round(left+scale*(p*2.2+278)) for p in (322,378)]
    y0,y1=[round(top+scale*(p*2.2+80)) for p in (230,261)]
    threshold=round(50*(2.2*scale)**2)
    video=[]
    rate=meta['rate']
    pcm=np.zeros(rate*45)
    with av.open(str(movie)) as media:
        for f in media.decode():
            if isinstance(f,av.AudioFrame):
                assert f.sample_rate==rate and len(f.layout.channels)==1
                start=round(f.time*rate)
                assert start>=0
                pcm[start:start+f.samples]=f.to_ndarray().reshape(-1)
            else:
                plane=f.planes[0]
                luma=np.frombuffer(plane,dtype=np.uint8).reshape(-1,plane.line_size)
                assert luma[y0-120:y1+80,x0-100:x1+100].std()>12, f.time
                video.append((f.time,int((luma[y0:y1,x0:x1]<168).sum())))
    assert len(video)==len(meta['videoTimes'])
    times,counts=np.array(video).T
    errors=np.abs(times-np.array(meta['videoTimes']))*1000
    step=rate//200
    voiced=np.flatnonzero(np.mean(pcm.reshape(-1,step)**2,axis=1)>.012**2)*.005
    print(name,'pts err',errors.max(),'threshold',threshold,'range',counts.min(),counts.max())
    info={'region':[x0,y0,x1,y1],'darkThreshold':threshold,'file':movie.name,'sha256':meta['sha256'],
          'maxVideoStampErrorMs':float(errors.max()),'decodedFrames':len(times)}
    return meta,info,times,counts,voiced,pcm

def sync(name='sync'):
    meta,info,times,counts,sound,pcm=decode(name)
    track,sr=sf.read(cache/'sync.wav')
    fixture=json.loads((cache/'sync.json').read_bytes())
    target=resample_poly(track,meta['rate'],sr)
    base=int(correlate(pcm,target,mode='valid',method='fft').argmax())/meta['rate']
    info['fixtureStart']=base
    info['segments']=[]
    threshold=info['darkThreshold']
    for item in fixture['segments']:
        a,b=base+item['start'],base+item['end']
        active=sound[(sound>=a-.18)&(sound<=b+.18)]
        opens=times[(times>=a-.18)&(times<b+.34)&(counts>=threshold)]
        assert len(active) and len(opens), item
        closed=times[(times>opens[-1])&(counts<threshold)][0]
        quiet=counts[(times>b+.34)&(times<b+.64)]
        sample=dict(label=item['label'],audio=round(active[0],4),open=round(opens[0],4),
                    onsetMs=round((opens[0]-active[0])*1000,1),
                    closeMs=round((closed-active[-1]-.005)*1000,1),quietMax=int(quiet.max()))
        info['segments'].append(sample)
        print(sample)
    info['within100ms']=all(bool(abs(s['onsetMs'])<=100) for s in info['segments'])
    info['quietClosed']=all(s['quietMax']<threshold for s in info['segments'])
    (out/(name+'-check.json')).write_text(json.dumps(info,indent=2))


def native():
    meta,info,times,counts,sound,pcm=decode('native')
    rate=meta['rate']
    info['segments']=[]
    for event in meta['events']:
        if event[1]!='play':
            continue
        name=event[2]
        src,sr=sf.read(cache/(name+'.wav'))
        signal=resample_poly(src,rate,sr)
        voiced=np.where(np.abs(signal)>.005/.78*np.max(np.abs(signal)))[0]
        signal=signal[voiced[0]:voiced[-1]+1]
        start=correlate(pcm,signal,mode='valid',method='fft').argmax()/rate
        end=start+len(signal)/rate
        assert 0<=start-event[0]<.5
        active=sound[(sound>=start-.1)&(sound<=end+.1)]
        visible=times[(times>=start-.18)&(times<=end+.33)&(counts>=info['darkThreshold'])]
        assert len(visible) and len(active)
        closed=times[(times>visible[-1])&(counts<info['darkThreshold'])][0]
        sample=dict(label=name,audio=round(active[0],4),open=round(visible[0],4),
                    onsetMs=round((visible[0]-active[0])*1000,1),
                    closeMs=round((closed-active[-1]-.005)*1000,1))
        print(sample)
        info['segments'].append(sample)
    (out/'native-check.json').write_text(json.dumps(info,indent=2))


def cuts(name):
    meta,info,times,counts,sound,pcm=decode(name)
    info['cuts']=[]
    for t,action,*_ in meta['events']:
        if action not in ('mute','interrupt'):
            continue
        opened=(counts>=info['darkThreshold'])
        assert opened[(times>=t-.20)&(times<t)].all()
        closed=times[(times>=t)&(~opened)][0]
        audio_end=sound[(sound>=t-.1)&(sound<t+.7)][-1]+.005
        # Leave SPEAKING in effect after the command to expose stale envelopes.
        stale=int(opened[(times>closed)&(times<t+1.45)].sum())
        row=dict(event=action,t=t,closed=round(closed,4),closeMs=round((closed-t)*1000,1),
                 queuedAudioEndMs=round((audio_end-t)*1000,1),reopenedFrames=stale)
        print(row)
        info['cuts'].append(row)
    (out/(name+'-check.json')).write_text(json.dumps(info,indent=2))


if __name__=='__main__':
    sync('baseline-sync')
    sync()
    native()
    cuts('cut')
    cuts('baseline-cut')
