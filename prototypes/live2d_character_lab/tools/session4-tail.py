"""Offline English replay. Uses AudioPlayer callbacks in memory with no audio device."""
from pathlib import Path
import hashlib
import importlib.util
import json
import logging
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

lab = Path(__file__).resolve().parents[1]
root = lab / 'reports/v2-r25'
out = root / 'session4-tail'
out.mkdir(exist_ok=True)
app = lab.parents[1] / 'ai_voice_assistant'
rate, block, hop = 24000, 512, 120


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


check = load('metrics', lab / 'tools/check-session.py')
manifest = read(root / 'session4/manifest.json')
assert digest(app/'core/audio_player.py') == manifest['code']['ai_voice_assistant/core/audio_player.py']
with patch.dict(sys.modules, {'utils.logger': SimpleNamespace(get_logger=logging.getLogger)}):
    player = load('audio_mock_clock', app / 'core/audio_player.py')


def rms5(pcm):
    return np.sqrt(np.mean(np.square(pcm.reshape(-1, hop)), axis=1))


def original():
    recordings = {}
    for name in ['session3', 'session4', 'session']:
        check.out = root / name
        cut = name == 'session'
        file = 'cut' if cut else 'native'
        meta, info, ts, pixels, sound, pcm = check.decode(file)
        e = next(t for t, action, *_ in meta['events'] if action == 'interrupt') if cut else None
        last = sound[sound < (e+.6 if cut else 19.3)][-1]+.005
        origin = e if cut else last
        ref = read(check.out/(file+'-check.json'))
        start = e if cut else 17
        j = np.flatnonzero((ts > start) & (ts < origin+.4) & (pixels >= info['darkThreshold']))[-1]+1
        delta = (ts[j]-origin)*1000
        assert abs(delta-(ref['cuts'][1] if cut else ref['segments'][2])['closeMs']) < .051
        n = round(last*200)
        recordings[name] = dict(sha256=info['sha256'], referenceSec=origin, lastActiveEndSec=last,
            firstClosedFrame=int(j), closedMs=delta,
            pixels=[[i, round(float((ts[i]-origin)*1000),2), int(pixels[i])] for i in range(j-5, j+3)],
            rms5StartMs=-50, rms5=rms5(pcm)[n-10:n+10].tolist())
        if cut:
            recordings[name].update(callbackStopMs=(meta['callbackStoppedAt']-origin)*1000,
                                    submittedEndMs=(meta['submittedUntil']-origin)*1000,
                                    lastActiveEndMs=(last-origin)*1000)
    return recordings


def replay(samples, delay, cut_phase=None):
    # t=0 is DAC presentation of sample 0. The callback and all polling use
    # the same synthetic monotonic clock. No stream is created or started.
    p = player.AudioPlayer(sample_rate=rate, blocksize=block)
    p.enable_output_levels(True)
    p.playback_queue.put(samples)
    p.stream = object() if cut_phase is not None else None
    blocks, queries = [], []
    stop = None
    cut = (64+cut_phase)*block/rate-delay if cut_phase is not None else None
    events = [(i*block/rate-delay,'callback') for i in range(100)]
    events += [(i*.001,'query') for i in range(-250, 2010)]
    if cut is not None:
        events.append((cut,'interrupt'))
    clock = SimpleNamespace(monotonic=lambda: 100+now)
    with patch.object(player,'time',clock):
        for now, event in sorted(events):
            if event == 'query':
                rms, epoch = p.output_level(display_latency=.030)
                queries.append((rms,epoch))
            elif event == 'interrupt':
                p.interrupt()
                assert p.playback_queue.empty() and p._residual_data is None
            elif stop is None:
                output = np.empty((block,1),np.int16)
                try:
                    p._output_callback(output,block,SimpleNamespace(currentTime=100+now,
                        outputBufferDacTime=100+now+delay),None)
                    blocks.append(output[:,0].copy())
                except player.sd.CallbackStop:
                    assert cut is not None and not np.any(output)
                    stop = now
    pcm = np.concatenate(blocks)
    pad = np.pad(pcm.astype(float)/32768,(0,(-len(pcm))%hop))
    nonzero = np.flatnonzero(rms5(pad)>.012)
    result = dict(delayMs=delay*1000, onsetMs=int(nonzero[0])*5, lastActiveEndMs=(int(nonzero[-1])+1)*5,
                  queryStartMs=-250, queries=queries)
    if cut is not None:
        assert stop is not None and len(pcm)==65*block
        assert np.array_equal(pcm,samples[:len(pcm)])
        assert all(rms==0 for rms,epoch in queries[int(np.ceil(cut*1000))+250:])
        result.update(cutMs=cut*1000,stopAfterMs=(stop-cut)*1000,
                      alreadySubmittedMs=(len(pcm)/rate-cut)*1000,
                      activeAfterMs=result['lastActiveEndMs']-cut*1000)
    else:
        assert np.array_equal(pcm[:len(samples)],samples) and not np.any(pcm[len(samples):])
    return result


if __name__ == '__main__':
    src = check.cache / 'english.wav'
    pcm, sr = sf.read(src)
    x = resample_poly(pcm,rate,sr)
    x *= .78/np.max(abs(x))
    v = np.flatnonzero(abs(x)>.005)
    x = (x[v[0]:v[-1]+1]*32767).astype(np.int16)
    delay = read(root/'session4/native.json')['dacDelayMs']['p50']/1000
    normal = replay(x,delay)
    k = normal['lastActiveEndMs']*rate//1000
    control = x.copy()
    control[k:] = 0
    cases = dict(full=normal, withoutQuietTail=replay(control,delay), interrupt=replay(x,delay,.05))
    for key,case in cases.items():
        print(key,{k:round(v,3) for k,v in case.items() if k!='queries'})
    sweep = []
    for d in (delay,.020):
        for phase in (.05,.25,.50,.75,.95):
            r = replay(x,d,phase)
            del r['queries']
            sweep.append(dict(phase=phase,**r))
    result = dict(recordings=original(), fixture=dict(sha256=digest(src),samples=len(x),rate=rate,
        lastBlockEnd=k,postActiveSamples=len(x)-k,postActivePeak=float(np.max(abs(x[k:]))/32768)),
        stage4=manifest['bundle'],cases=cases,interruptSweep=sweep)
    (out/'inputs.json').write_text(json.dumps(result),encoding='utf8')
