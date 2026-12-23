"""Encode captured Cubism WebGL PNG frames into a clean H.264 MP4 video using PyAV."""
import json
import sys
import wave
from pathlib import Path

import av
import numpy as np
from PIL import Image

frames_dir = Path(sys.argv[1])
out_mp4 = Path(sys.argv[2])
fps = int(sys.argv[3]) if len(sys.argv) > 3 else 24

manifest = json.loads((frames_dir / "manifest.json").read_text(encoding="utf-8"))
first = Image.open(frames_dir / manifest[0]["file"]).convert("RGBA")
w, h = first.size
# Ensure even dimensions for yuv420p
w -= w % 2
h -= h % 2

out_mp4.parent.mkdir(parents=True, exist_ok=True)
container = av.open(str(out_mp4), mode="w")
stream = container.add_stream("libx264", rate=fps)
stream.width = w
stream.height = h
stream.pix_fmt = "yuv420p"
stream.options = {"crf": "20", "preset": "fast"}

bg_base = Image.new("RGBA", (w, h), (234, 230, 223, 255))

with wave.open(str(Path(__file__).resolve().parents[1] / "fixtures/audio/demo.wav")) as wav:
    assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (22050, 1, 2)
    pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
audio = None
if any(e.get("sample", -1) >= 0 for e in manifest):
    audio = container.add_stream("aac", rate=22050)
    audio.layout = "mono"

for i, entry in enumerate(manifest):
    im = Image.open(frames_dir / entry["file"]).convert("RGBA")
    if im.size != (w, h):
        im = im.resize((w, h), Image.Resampling.LANCZOS)
    frame_im = bg_base.copy()
    frame_im.alpha_composite(im)
    rgb = frame_im.convert("RGB")
    if audio:
        first_sample = i * 22050 // fps
        n = (i + 1) * 22050 // fps - first_sample
        samples = np.zeros((1, n), dtype=np.int16)
        if entry["sample"] >= 0:
            src = pcm[entry["sample"]:entry["sample"] + n]
            samples[0, :len(src)] = src
        aframe = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        aframe.sample_rate = 22050
        aframe.pts = first_sample
        for packet in audio.encode(aframe):
            container.mux(packet)
    vframe = av.VideoFrame.from_ndarray(np.asarray(rgb), format="rgb24")
    for packet in stream.encode(vframe):
        container.mux(packet)

for packet in stream.encode():
    container.mux(packet)
if audio:
    for packet in audio.encode():
        container.mux(packet)
container.close()
print(f"Encoded {len(manifest)} frames -> {out_mp4} ({len(manifest)/fps:.1f}s @ {fps}fps)")
