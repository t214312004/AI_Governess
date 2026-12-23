"""Measure onset and release from separate WebM audio and rendered video PTS."""
import hashlib
import json
from pathlib import Path

import av
import numpy as np

lab = Path(__file__).resolve().parents[1]
reports = lab / "reports/v2-r25"
cache = lab / ".cache/v2-sync"
fixture = json.loads((cache / "sync.json").read_bytes())
# Fixed thresholds from the r22 700x900 portrait. The dark inner mouth expands
# while the thin line of a closed smile stays below the area threshold.
# On the independent r22 events.mp4, all 78 speech frames with openness below
# .07 have <=35 such pixels, and all 205 with openness >=.25 have >=64.
pixels = 50
audio_rms = .012


def decode(file):
    frames, windows = [], []
    with av.open(str(file)) as stream:
        for frame in stream.decode():
            if isinstance(frame, av.VideoFrame):
                assert (frame.width, frame.height) == (700, 966)
                assert frame.format.name == "yuv420p"
                plane = frame.planes[0]
                luma = np.frombuffer(plane, dtype=np.uint8).reshape(-1,plane.line_size)
                assert luma[80:340, 220:480].std() > 10
                dark = int((luma[230:261, 322:378] < 168).sum())
                flash = bool(luma[922:944, 23:43].mean() > 180)
                frames.append((frame.time, dark, flash))
            else:
                # Preserve the audio PTS, including any initial recorder delay.
                signal = frame.to_ndarray().reshape(-1)
                step = frame.sample_rate // 200 * len(frame.layout.channels)
                assert frame.format.is_planar or len(frame.layout.channels) == 1
                if len(frame.layout.channels) > 1:
                    signal = signal[:frame.samples]
                    step = frame.sample_rate // 200
                for i in range(0, len(signal), step):
                    chunk = signal[i:i+step]
                    if len(chunk) >= step//2 and np.mean(chunk**2) > audio_rms**2:
                        windows.append(frame.time + i/frame.sample_rate)
    return frames, np.array(windows)


def measure(mode):
    meta = json.loads((cache / (mode+".json")).read_bytes())
    file = reports / ("sync-"+mode+".webm")
    assert meta["webm"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert meta["wav"] == hashlib.sha256((cache / "sync.wav").read_bytes()).hexdigest()
    frames, sound = decode(file)
    flashes = [t for i,(t,_,flash) in enumerate(frames) if flash and (i == 0 or not frames[i-1][2])]
    # First/last two chirps are isolated by silence from each other and speech.
    groups = np.split(sound, np.where(np.diff(sound) > .35)[0]+1)
    assert len(flashes) == 4 and len(groups) >= len(fixture["segments"])+4
    markers = [float(g[0]) for g in groups[:2]+groups[-2:]]
    bias = np.subtract(flashes, markers)*1000
    correction = float(np.median(bias))
    base = float(groups[2][0])-fixture["segments"][0]["start"]
    active_times = [t for t,_,_ in frames if flashes[0] <= t <= flashes[-1]]
    max_gap = float(np.diff(active_times).max())
    assert max_gap < .1, ("Recorder gap in measurement", max_gap)
    onsets = []
    for part in fixture["segments"]:
        start, end = base+part["start"], base+part["end"]
        audio = sound[(sound >= start-.20) & (sound < end+.20)]
        assert len(audio), part["label"]
        openings = [t for t,n,_ in frames if start-.20 <= t < end+.34 and n>=pixels]
        assert openings, (mode, part["label"], "no visible mouth opening")
        silence = [n for t,n,_ in frames if end+.34 <= t < end+.64]
        assert len(silence) >= 3
        raw = (openings[0]-audio[0])*1000
        # Bound the closing instant by the last visibly open frame and
        # the following one. Audio timestamps refer to 5 ms RMS windows.
        audio_end = float(audio[-1])+.005
        closed = next(t for t,n,_ in frames if t>openings[-1] and n<pixels)
        release = [round((t-audio_end)*1000-correction,1) for t in (openings[-1],closed)]
        onsets.append(dict(label=part["label"], sound=round(float(audio[0]),4),
            mouth=round(openings[0],4), rawMs=round(float(raw),1),
            lastSoundEnd=round(audio_end,4), releaseIntervalMs=release,
            adjustedMs=round(float(raw-correction),1), quietMaxPixels=max(silence)))
    trace = meta.pop("frames")
    assert all(x["pose"]=="speaking_1" for x in trace if mode=="player" and x["t"]>2)
    # Evaluate delivery over exactly the same four-marker interval in the
    # source and recording. Keep the strict 100 ms gap limit throughout it.
    marked = [i for i,x in enumerate(trace) if x["mark"] and (not i or not trace[i-1]["mark"])]
    assert len(marked) == 4
    expected = marked[-1]-marked[0]+1
    assert len(active_times) > expected*.90
    result = dict(**meta, decodedFrames=len(frames), flashPTS=flashes, chirpPTS=markers,
        maxVideoGapMs=round(1000*max_gap,1),
        recorderOffsetsMs=bias.round(1).tolist(), medianCorrectionMs=round(correction,1),
        onsets=onsets, pausesClosed=all(x["quietMaxPixels"]<pixels for x in onsets),
        within100ms=all(abs(x["adjustedMs"])<=100 for x in onsets))
    print(mode, result["decodedFrames"], result["recorderOffsetsMs"])
    for event in onsets:
        print(event["label"], event["rawMs"], event["adjustedMs"], event["releaseIntervalMs"], event["quietMaxPixels"])
    return result


runs = [measure(mode) for mode in ("dialogue","player")]
summary = dict(scope="Edge MediaRecorder / canvas + Web Audio graph, not physical devices",
    pixels=pixels, audioRms=audio_rms, fixture=fixture, runs=runs)
(reports/"sync.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8")
assert all(r["pausesClosed"] and r["within100ms"] for r in runs)
