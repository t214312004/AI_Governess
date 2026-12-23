"""Generate local test signals with clean pauses. No microphone or private recordings."""
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

cache = Path(__file__).resolve().parents[1] / ".cache/v2-sync"
cache.mkdir(parents=True, exist_ok=True)
rate = 22050
phrases = [
    ("short", "zh-TW", 0, "午安。"),
    ("long", "zh-TW", 0, "我們今天先整理行事曆，接著確認明天的會議時間。"),
    ("english", "en-US", 0, "Are you ready for the next meeting?"),
    ("quiet", "zh-TW", 0, "我會小聲一點。"),
    ("fast", "zh-TW", 5, "請幫我快速檢查今天的工作進度。"),
]
(cache / "phrases.json").write_text(json.dumps(phrases, ensure_ascii=False), encoding="utf8")
subprocess.run(["powershell.exe", "-NoProfile", "-Command", r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=[System.Speech.Synthesis.SpeechSynthesizer]::new()
try{
    $phrases=ConvertFrom-Json ([IO.File]::ReadAllText((Resolve-Path 'phrases.json')))
    foreach($row in $phrases){
        $name=$voice.GetInstalledVoices().VoiceInfo | Where-Object {$_.Culture.Name -eq $row[1]} | Select-Object -First 1
        if(!$name){throw "Missing SAPI voice $($row[1])"}
        $voice.SelectVoice($name.Name)
        $voice.Rate=[int]$row[2]
        $voice.SetOutputToWaveFile((Join-Path $pwd ($row[0]+'.wav')))
        $voice.Speak($row[3])
        $voice.SetOutputToNull()
    }
}finally{$voice.Dispose()}
"""], cwd=cache, check=True)

samples = [np.zeros(int(.7*rate))]
segments = []


def append(label, pcm):
    start = sum(map(len, samples)) / rate
    segments.append(dict(label=label, start=start, end=start+len(pcm)/rate))
    samples.extend([pcm, np.zeros(int(.8*rate))])


def burst(label, hz, level):
    t = np.arange(int(.30*rate))/rate
    fade = np.clip(np.minimum(t, t[-1]-t)/.005, 0, 1)
    append(label, level*fade*np.sin(2*np.pi*hz*t))


burst("pulse", 440, .20)
burst("soft pulse", 660, .07)
for key, *_ in phrases:
    with wave.open(str(cache / (key+".wav"))) as f:
        assert (f.getsampwidth(), f.getnchannels()) == (2, 1)
        src = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(float)
        data = np.interp(np.arange(0, len(src), f.getframerate()/rate), np.arange(len(src)), src)
    data *= (.25 if key == "quiet" else .84) / np.max(np.abs(data))
    voiced = np.where(np.abs(data)>.005)[0]
    append(key, data[voiced[0]:voiced[-1]+1])
burst("last pulse", 520, .20)
track = np.concatenate(samples)
with wave.open(str(cache / "sync.wav"), "wb") as out:
    out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
    out.writeframes((track*32767).astype("<i2").tobytes())
metadata = dict(segments=segments, duration=len(track)/rate, rate=rate)
(cache / "sync.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
print(f"{len(segments)} segments, {metadata['duration']:.2f}s")
