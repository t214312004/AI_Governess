"""Build a timestamp-preserving two-up video. No interpolation or audio re-timing."""
from bisect import bisect_right
from contextlib import ExitStack
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import importlib.util
import json
import sys
import av
import numpy as np

lab=Path(__file__).resolve().parents[1]
root=lab/'reports/v2-r25'
stage4='--stage4' in sys.argv
out=root/('session4' if stage4 else 'session3')
work=lab/'.cache'/('r25-session4' if stage4 else 'r25-session3')
work.mkdir(exist_ok=True)
sources=[root/('session3/native.mp4' if stage4 else 'session/native.mp4'),out/'native.mp4']
timebase=Fraction(1,90000)
start,end=14.08,21.76
ranges=[(15.46,16.58),(19.25,20.48)]
ticks=lambda t:round(t/timebase)
digest=lambda path:sha256(path.read_bytes()).hexdigest()


def pts(source):
    with av.open(str(source)) as container:
        assert container.streams.video[0].time_base==timebase
        return sorted(p.pts for p in container.demux(video=0) if p.pts is not None)


def prepare():
    spec=importlib.util.spec_from_file_location('check',lab/'tools/check-session.py')
    check=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    check.out=out
    check.native()
    all_pts=[pts(f) for f in sources]
    for f,times in zip(sources,all_pts):
        meta=json.loads(f.with_suffix('.json').read_bytes())
        assert meta['sha256']==digest(f) and len(times)==len(meta['videoTimes'])
        assert meta['scene']==[25,103,1277,1074] and meta['size']==[1920,1200]
    # Include both recordings' complete frame sequences. Pair by nearest PTS,
    # including a second row when one take needs two frames to match the other.
    groups=[]
    for low,high in ranges:
        pairs=set()
        for n,clock in enumerate(all_pts):
            other=all_pts[1-n]
            for i,t in enumerate(clock):
                if ticks(low)<=t<=ticks(high):
                    j=bisect_right(other,t)
                    if t-other[j-1]<=other[j]-t: j-=1
                    pairs.add((i,j) if n==0 else (j,i))
        groups.append(sorted(pairs))
    times=[[round(t/90000,6) for t in clock] for clock in all_pts]
    data=dict(times=times,groups=groups,start=start,end=end,ranges=ranges,
              sha=[digest(f) for f in sources])
    (out/'frames.js').write_text('const take='+json.dumps(data,separators=(',',':'))+';\n')
    print('pairs',list(map(len,groups)))


def audio_packets(src,stream,hashes):
    for pkt in src.demux(audio=0):
        if pkt.pts is None or pkt.pts<round(start*24000): continue
        if pkt.pts>=round(end*24000): break
        hashes.append(sha256(bytes(pkt)).digest())
        pkt.pts-=round(start*24000)
        pkt.dts=pkt.pts
        pkt.stream=stream
        yield pkt


def compose():
    with ExitStack() as stack:
        readers=[stack.enter_context(av.open(str(f))) for f in sources]
        audio=[stack.enter_context(av.open(str(f))) for f in sources]
        mux=stack.enter_context(av.open(str(out/'compare.mp4'),'w',options={'movflags':'+faststart'}))
        v=mux.add_stream('libx264',rate=30)
        v.width,v.height,v.pix_fmt=1920,1080,'yuv420p'
        v.codec_context.time_base=timebase
        v.time_base=timebase
        v.options={'preset':'veryfast','crf':'14','tune':'zerolatency','threads':'2'}
        audio_hashes=[[],[]]
        tracks=[]
        for i,src in enumerate(audio):
            a=mux.add_stream_from_template(src.streams.audio[0])
            a.metadata['handler_name']=(['A - Stage 3','B - Stage 4'] if stage4 else ['A - Stage 2','B - Stage 3'])[i]
            tracks.append(iter(audio_packets(src,a,audio_hashes[i])))
        pending=[next(it) for it in tracks]
        # Both takes have a one-to-one sequence in this interval. Use a shared
        # 30 Hz clock to avoid a second presentation only 1 ms later.
        # Every source frame is used once, including the one already on screen.
        clocks=[]
        for source in sources:
            ts=pts(source)
            clocks.append(ts[bisect_right(ts,ticks(start))-1:bisect_right(ts,ticks(end)-1)])
        assert len(clocks[0])==len(clocks[1])==231
        pairs=list(zip(*clocks))
        shared=[ticks(start)+n*3000 for n in range(len(pairs))]
        skew=max(abs(t-k) for t,pair in zip(shared,pairs) for k in pair)
        assert skew<ticks(1/60) and min(np.diff(shared))>ticks(.020)
        header=np.fromfile(work/'header.rgb',dtype=np.uint8).reshape(56,1920,3)
        frame=np.empty((1080,1920,3),dtype=np.uint8)
        frame[:56]=header
        for src in readers: src.seek(ticks(start),stream=src.streams.video[0])
        streams=[iter(src.decode(video=0)) for src in readers]
        queued=[next(s) for s in streams]
        stamps=[]
        for clock,pair in zip(shared,pairs):
            stamps.append(clock-ticks(start))
            for j,q in enumerate(queued):
                latest=None
                while q.pts<=pair[j]:
                    latest=q
                    q=next(streams[j])
                queued[j]=q
                assert latest is not None and latest.pts==pair[j]
                frame[56:,960*j:960*(j+1)]=latest.to_ndarray(format='rgb24')[124:1148,180:1140]
            for j,pkt in enumerate(pending):
                while pkt is not None and pkt.pts/24000<=stamps[-1]/90000+.05:
                    mux.mux(pkt)
                    pkt=next(tracks[j],None)
                pending[j]=pkt
            vf=av.VideoFrame.from_ndarray(frame,format='rgb24')
            vf.time_base=timebase
            vf.pts=stamps[-1]
            for packet in v.encode(vf): mux.mux(packet)
            # Audio packets stay on their original sample clock.
        assert not any(pending)
        for packet in v.encode(): mux.mux(packet)
    movie=out/'compare.mp4'
    assert pts(movie)==stamps
    for j,hashes in enumerate(audio_hashes):
        with av.open(str(movie)) as check:
            packets=[p for p in check.demux(audio=j) if p.pts is not None]
            assert len(hashes)==180 and hashes==[sha256(bytes(p)).digest() for p in packets]
            assert [p.pts for p in packets]==list(range(0,180*1024,1024))
    report=dict(start=start,end=end,crop=[180,124,960,1024],frames=len(stamps),
                sourceSHA256=[digest(f) for f in sources],sha256=digest(movie),
                AACPacketsUnchanged=[len(h) for h in audio_hashes],sourceTimeBase='1/90000',
                maxPresentationShiftMs=round(skew/90,4),columns=['A','B','shared'],
                sourcePTS=[[*pair,clock] for pair,clock in zip(pairs,shared)])
    (out/'compare.json').write_text(json.dumps(report,indent=2))
    print({k:v for k,v in report.items() if k!='sourcePTS'})


if __name__=='__main__':
    if '--compose' in sys.argv: compose()
    else: prepare()
