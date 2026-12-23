"""Package only reviewed stage 4 evidence and the corresponding read-only stage 3 inputs."""
import hashlib
import json
from pathlib import Path
import re
import zipfile

import av
import numpy as np

lab = Path(__file__).resolve().parents[1]
root = lab / 'reports/v2-r25'
app = lab.parents[1] / 'ai_voice_assistant'
previous, out = root / 'session3', root / 'session4'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def verify_media(path, tracks, count):
    frames = 0
    samples, peaks = [0]*tracks, [0.0]*tracks
    with av.open(str(path)) as movie:
        assert len(movie.streams.audio) == tracks and len(movie.streams.video) == 1
        for packet in movie.demux():
            for frame in packet.decode():
                if packet.stream.type == 'video':
                    frames += 1
                elif packet.stream.type == 'audio':
                    k = movie.streams.audio.index(packet.stream)
                    samples[k] += frame.samples
                    peaks[k] = max(peaks[k], float(np.abs(frame.to_ndarray()).max()))
    assert frames == count and min(peaks) > 0
    return dict(videoFrames=frames, samples=samples, peak=peaks)


a = read(previous / 'manifest.json')
assert sha(root / 'Sophia-r25-Windows-stage3.zip') == 'caada6403306bb1286d374e489c08e01e90865b7b2e14b2319b70ad5e7678fb1'
assert sha(previous / 'native.mp4') == 'fb6b35c45ddcc27f222c3e8d50be0885415924035dac82c56571960598503889'
bundle = sha(app / 'assets/live2d/session.js')
assert sha(out / 'baseline/session.js') == a['bundle']
assert read(out / 'native.json')['sessionSHA256'] == bundle
assert sha(app / 'assets/live2d/original.moc3') == read(out / 'cuffs.json')['moc3'] == a['moc3']
assert sha(app / 'assets/live2d/pose-presets.json') == a['poses']
compare = read(out / 'compare.json')
assert compare['sourceSHA256'] == [sha(p / 'native.mp4') for p in [previous, out]]
assert compare['sha256'] == sha(out / 'compare.mp4')
assert compare['AACPacketsUnchanged'] == [180, 180]
media = {}
for p in [previous, out]:
    check = read(p / 'native-check.json')
    assert check['sha256'] == sha(p / 'native.mp4')
    media[p.name] = verify_media(p / 'native.mp4', 1, check['decodedFrames'])
media['compare'] = verify_media(out / 'compare.mp4', 2, compare['frames'])
assert media['compare']['samples'] == [184320, 184320]
print(media)
files = sorted((root / 'review-references').glob('*.png'))
assert len(files) == 7
for f in files:
    assert sha(f) == sha(app / 'assets/states/layers' / f.name)
files.extend(previous / f for f in ['native.mp4', 'native.json', 'native-check.json', 'cuffs.json', 'manifest.json'])
files.extend(out / f for f in (
    'native.mp4', 'native.json', 'native-check.json', 'compare.mp4', 'compare.json', 'index.html',
    'frames.js', 'results.md', 'background.png', 'contact.png', 'sheets.json', 'endpoints.png',
    'geometry.json', 'cuffs.json', 'wrist.png', 'window-playback.json', 'audit.json'))
for prefix, n in zip(['roll', 'chin'], read(out / 'sheets.json')['counts']):
    files.extend(out / f'{prefix}-{i+1}.png' for i in range((n+11)//12))
code = {path: sha(lab.parents[1] / path) for path in a['code']}
assert {Path(k).name for k in code if code[k] != a['code'][k]} == {'v2-session-hands.mjs', 'v2-finger-curl.mjs'}
manifest = out / 'manifest.json'
manifest.write_text(json.dumps(dict(revision='r25-session-4', source=a['source'], moc3=a['moc3'],
    poses=a['poses'], bundle=bundle, priorBundle=a['bundle'], code=code, decode=media,
    files={f.relative_to(root).as_posix():sha(f) for f in files}), indent=2), encoding='utf-8')
files.append(manifest)
for page, pattern in [('index.html', r'(?:src|href)="([^"]+)"'), ('results.md', r'\]\(([^)]+)\)')]:
    for link in re.findall(pattern, (out / page).read_text(encoding='utf-8')):
        assert (out / link.split('#')[0]).resolve() in files, link
archive = root / 'Sophia-r25-Windows-stage4.zip'
with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=2) as z:
    for f in files:
        z.write(f, f.relative_to(root).as_posix())
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for f in files:
        assert hashlib.sha256(z.read(f.relative_to(root).as_posix())).hexdigest() == sha(f)
print(archive.name, len(files), archive.stat().st_size, sha(archive))
