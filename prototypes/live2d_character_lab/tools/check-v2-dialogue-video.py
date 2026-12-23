"""Check the encoded five-state review against its scheduled speech windows."""
import json
import sys
from pathlib import Path
import av
import numpy as np

lab = Path(__file__).resolve().parents[1]
root = lab / "reports/v2-r25"
events = "--events" in sys.argv
prefix = "events" if events else "dialogue"
checks = "event-frames.json" if events else "dialogue-check.json"
runs = json.loads((root / checks).read_bytes())
manifest = json.loads((lab / (".cache/v2-event-frames/manifest.json" if events else ".cache/v2-dialogue-frames/manifest.json")).read_bytes())
rate = 22050
samples = []
frames = 0
with av.open(str(root / f"{prefix}.mp4")) as movie:
    assert movie.streams.video[0].average_rate == runs["fps"] == 24
    assert movie.streams.audio[0].rate == rate
    for frame in movie.decode():
        if isinstance(frame, av.VideoFrame):
            assert frame.width == 700 and frame.height == 996
            if frames % 12 == 0:
                # Check the character itself above the caption bar.
                assert frame.to_ndarray(format="rgb24")[80:870, 140:560].std() > 10
            frames += 1
        else:
            samples.append(frame.to_ndarray().reshape(-1))

assert frames == runs["frames"] == len(manifest)
signal = np.concatenate(samples)
assert abs(len(signal) - frames*rate/24) < 2048
starts = [i for i, item in enumerate(manifest) if item["sample"] >= 0
          and (i == 0 or manifest[i-1]["sample"] < 0)]
assert len(starts) == (3 if events else 2)
windows = []
for start in starts:
    end = next(i for i in range(start, frames) if manifest[i]["sample"] < 0)
    active = signal[start*rate//24:end*rate//24]
    # Leave a short margin for AAC window overlap on either side.
    silence = signal[(end+3)*rate//24:(end+48)*rate//24]
    peak = float(np.max(np.abs(active)))
    tail = float(np.max(np.abs(silence)))
    assert peak > .05 and tail < .003, (peak, tail)
    windows.append(dict(start=start/24, end=end/24, peak=peak, tailPeak=tail))
if events:
    assert [w["end"] for w in windows[:2]] == runs["cuts"]
    for w, cue in zip(windows, [2.55] + [t+.9 for t in runs["replies"]]):
        assert 0 <= w["start"] - cue < 1/24
else:
    assert (windows[1]["end"]-windows[1]["start"]) < (windows[0]["end"]-windows[0]["start"])
report = dict(decoded=frames, fps=24, seconds=frames/24, audioRate=rate, windows=windows)
(root / f"{prefix}-video.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
print(report)
