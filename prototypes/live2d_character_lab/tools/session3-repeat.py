"""Replay the two archived session bundles in alternating order. No installed files are replaced."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median
import json
import subprocess
import sys
from unittest.mock import patch


def load(name):
    spec=spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    mod=module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test(label):
    camera=load('record-session')
    check=load('check-session')
    from ui import live2d_renderer as host
    root=camera.OUT
    source=root/'baseline/session.js' if label[0]=='A' else host.PACKAGE/'session.js'
    meta=read((root.parent/'session' if label[0]=='A' else root)/'native.json')
    assert camera.digest(source)==meta['sessionSHA256']
    camera.OUT=check.out=root/'repeats'/label
    camera.OUT.mkdir(parents=True,exist_ok=True)
    original=host.load_assets
    delivered=[]
    def assets(folder,offset):
        data=original(folder,offset)
        data['/session.js']=source.read_bytes()
        delivered.append(camera.digest(source))
        return data
    with patch.object(host,'load_assets',assets):
        camera.run('native')
    assert delivered==[meta['sessionSHA256']]
    f=camera.OUT/'native.json'
    info=read(f)
    info.update(sessionSHA256=delivered[0],arm=label)
    f.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    check.native()


def read(path):
    return json.loads(path.read_bytes())


if __name__=='__main__':
    if len(sys.argv)>1:
        test(sys.argv[1])
    else:
        out=Path(__file__).resolve().parents[1]/'reports/v2-r25/session3'
        runs=[]
        for n,arm in enumerate('ABBABAAB',1):
            name=arm+str(n)
            dest=out/'repeats'/name
            if not (dest/'native-check.json').exists():
                subprocess.run([sys.executable,'-B','-X','utf8',__file__,name],check=True)
            meta=read(dest/'native.json')
            data=read(dest/'native-check.json')
            assert meta['sha256']==data['sha256'] and not meta['status']
            runs.append(dict(run=name,sessionSHA256=meta['sessionSHA256'],sha256=data['sha256'],
                frameMs=meta['frameMs'],dacFitAbsMs=meta['dacFitAbsMs'],segments=data['segments']))
        result=dict(runs=runs,unit='ms',summary={})
        for arm in 'AB':
            takes=[row for row in runs if row['run'].startswith(arm)]
            summary=result['summary'][arm]={}
            for field in ['onsetMs','closeMs']:
                for key in ['all','short','long','english','quiet']:
                    v=[s[field] for take in takes for s in take['segments'] if key in ('all',s['label'])]
                    summary[key+'_'+field]=[min(v),median(v),max(v)]
        print(result['summary'])
        (out/'repeats.json').write_text(json.dumps(result,indent=2))
