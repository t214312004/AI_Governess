"""Build r25 stage 4 locally from explicitly supplied inputs. No downloads or license actions."""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ASSETS = ROOT / 'ai_voice_assistant/assets'
DEST = ASSETS / 'live2d'
VIEWER = ROOT / 'prototypes/live2d_character_lab/viewer'
LOCK = json.loads((HERE / 'stage4.lock.json').read_bytes())


def check(data, digest, label):
    value = hashlib.sha256(data).hexdigest()
    if value != digest:
        raise ValueError(f'SHA-256 不符 {label} ({value})')
    return data


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def verified_file(folder, name, digest):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError(f'檔案不在預期目錄中 {name}')
    check(path.read_bytes(), digest, name)


def verify(folder):
    verified_file(folder, 'manifest.json', LOCK['manifestSHA256'])
    files = LOCK['runtime']['files']
    actual = {f.relative_to(folder).as_posix() for f in folder.rglob('*') if f.is_file()}
    if actual != set(files) | {'manifest.json'}:
        raise ValueError('執行目錄的檔案清單不符，請先關閉主程式並將舊目錄另存備份。')
    for name, digest in files.items():
        verified_file(folder, name, digest)
    verified_file(ASSETS, 'states/layers/background.png', LOCK['background'])


def sdk_inputs(source, temp, runtime):
    folder = LOCK['sdkFolder']
    if source.is_dir():
        source = source / folder if (source / folder).is_dir() else source
        handle = nullcontext(None)
    else:
        check(source.read_bytes(), LOCK['sdkZip'], folder + '.zip')
        handle = ZipFile(source)
    with handle as archive:
        # Never extract archive members by their own names. Only read the pinned subset.
        for name, digest in LOCK['sdkInputs'].items():
            data = archive.read(folder + '/' + name) if archive else (source / name).read_bytes()
            check(data, digest, name)
            put(temp / 'sdk' / name, data)
            if name.endswith(('.vert', '.frag')):
                put(runtime / 'shaders' / Path(name).name, data)
            if name == 'Core/live2dcubismcore.min.js':
                put(runtime / 'core.js', data)
    notices = [name.encode() + b'\n\n' + (temp / 'sdk' / name).read_bytes() for name in LOCK['notices']]
    put(runtime / 'NOTICES.txt', b'\n\n'.join(notices))


def project_inputs(character, temp, runtime):
    for name, digest in LOCK['character'].items():
        data = (character / name).read_bytes()
        if name.endswith('.json'):
            data = data.replace(b'\r\n', b'\n')
        path = temp / 'design' / name if name == 'clasp-ink-flow.json' else runtime / name
        put(path, check(data, digest, name))
    for folder, target, pins in [(HERE, temp, 'builder'), (VIEWER, temp / 'viewer', 'viewer')]:
        for name, digest in LOCK[pins].items():
            data = (folder / name).read_bytes().replace(b'\r\n', b'\n')
            put(target / name, check(data, digest, name))
    refs = dict(Moc='original.moc3', Textures=[n for n in LOCK['character'] if n.endswith('.png')])
    put(runtime / 'model.json', json.dumps(dict(FileReferences=refs), separators=(',', ':')).encode())
    put(runtime / 'index.html', b'<!doctype html><meta charset="utf-8"><title>Sophia</title>'
        b'<link rel="stylesheet" href="/stage.css"><canvas></canvas><script src="/core.js"></script>'
        b'<script src="/session.js"></script>')
    put(runtime / 'stage.css', b'body{margin:0;background:#fffdfa;display:grid;place-items:center;height:100vh;overflow:hidden}'
        b'canvas{width:min(100vw,100vh * 2109 / 1909);aspect-ratio:2109/1909;background:center/100% 100% url(/background.png)}')
    put(runtime / 'manifest.json', json.dumps(LOCK['runtime'], indent=2).encode())


def build(temp):
    engines = json.loads((temp / 'package.json').read_bytes())['engines']
    node, npm = shutil.which('node.exe'), shutil.which('npm.cmd')
    if not node or not npm:
        raise ValueError('請備妥 Node.js 24.14.0 和 npm 11.21.2。')
    for name, exe in [('node', node), ('npm', npm)]:
        version = subprocess.check_output([exe, '--version'], cwd=temp, text=True).strip().lstrip('v')
        if version != engines[name]:
            raise ValueError(f"請使用 {name} {engines[name]}，目前為 {version}")
    # Isolated ci never reuses a project's node_modules. npm verifies the lockfile SRI values.
    status = subprocess.run([npm, 'ci', '--offline', '--ignore-scripts', '--no-audit',
                             '--no-fund', '--no-update-notifier'], cwd=temp, check=False)
    if status.returncode:
        raise ValueError('離線 npm 相依套件不足或不符，請見 live2d/README.md 的一次性準備步驟。')
    subprocess.run([node, 'build.mjs'], cwd=temp, check=True)


def main():
    parser = argparse.ArgumentParser(description='Sophia r25.04　僅使用自行取得的 SDK 與有權使用的角色檔。')
    parser.add_argument('--sdk', type=Path, help='Cubism SDK for Web 5-r.5 ZIP 或解壓目錄')
    parser.add_argument('--character', type=Path, default=HERE / 'character', help='角色目錄，預設使用隨附的 live2d/character')
    parser.add_argument('--verify', action='store_true', help='只檢查已安裝版本')
    args = parser.parse_args()
    if DEST.exists():
        verify(DEST)
        print('已安裝 r25.04，24 個檔案、manifest 與背景均相符。未重建或覆寫。')
        return
    if args.verify:
        raise ValueError('尚未安裝。請執行 live2d\\install.cmd --sdk "SDK 路徑"。')
    missing = [name for name in LOCK['character'] if not (args.character / name).is_file()]
    if missing:
        raise ValueError(f'角色目錄缺少 {missing[0]}。請從同一版本還原 live2d/character，詳見 live2d/README.md。')
    if args.sdk is None or not args.sdk.exists():
        raise ValueError('請自行至 Live2D 官方取得 Cubism SDK for Web 5-r.5 並確認條款，再用 --sdk 指定 ZIP 或解壓目錄。')
    if not (ASSETS / 'states/layers/background.png').is_file():
        raise ValueError('找不到正式程式背景，請從完整專案執行。')
    with TemporaryDirectory(prefix='sophia-r25-') as tmp:
        temp = Path(tmp)
        runtime = temp / 'runtime'
        project_inputs(args.character, temp, runtime)
        sdk_inputs(args.sdk, temp, runtime)
        build(temp)
        verify(runtime)
        # Copy only verified runtime files onto the destination volume. Windows rename
        # refuses an existing destination, including a parallel installation.
        with TemporaryDirectory(dir=ASSETS, prefix='.live2d-build-') as work:
            stage = Path(work) / 'verified'
            shutil.copytree(runtime, stage)
            verify(stage)
            stage.rename(DEST)
    print('Sophia r25.04 安裝完成。請重新啟動 start.bat。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.CalledProcessError) as exc:
        print(f'Live2D 安裝或驗證未完成。{exc}\n未覆寫既有安裝。可使用原動圖，詳見 live2d/README.md。', file=sys.stderr)
        sys.exit(1)
