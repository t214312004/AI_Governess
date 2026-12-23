"""Rebuild the reviewed variant from the retained r22/r23 native projects."""
from importlib import import_module
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import json
import tempfile
import sys

rig = import_module('rig-v2-anatomy')
fmt = import_module('preserve-gesture-face')
base = 'authoring/v2-anatomy'
sources = [rig.LAB / f'.cache/v2-r{v}-snapshot' / base for v in (22, 23)]
irises = {'ArtMeshFaceDetail2': 9, 'ArtMeshFaceDetail3': 6}


def arm_checkpoint(output):
    """Copy just the reviewed upper sleeve. Reject changed IDs or atlas bindings."""
    ids = [json.loads((src/'ids.json').read_bytes())['UpperArmL'] for src in sources]
    assert ids[0] == ids[1]
    name = ids[0]
    old, current = [src/rig.PROJECT.name for src in sources]
    with ZipFile(old) as prev, ZipFile(current) as work:
        _, a = fmt.project_rig(prev)
        idx, b = fmt.project_rig(work)
        for key in ('layers', 'pages', 'bounds'):
            assert a['header'][key][name] == b['header'][key][name]
        original = fmt.object_ids(prev, 'meshes', a['meshes'])[name]
        target = fmt.object_ids(work, 'meshes', b['meshes'])[name]
        b['meshes'][b['meshes'].index(target)] = original
        obj = fmt.object_path(original)
        write = {idx:json.dumps(b,separators=(',', ':')).encode(),obj:prev.read(obj)}
        manifest = json.loads(work.read('manifest.json'))
        manifest['files'].update({k:hashlib.sha256(v).hexdigest() for k,v in write.items()})
        write['manifest.json'] = json.dumps(manifest,separators=(',', ':')).encode()
        with ZipFile(output, 'w', ZIP_DEFLATED, compresslevel=1) as out:
            for path in work.namelist():
                if path not in write:
                    out.writestr(path,work.read(path))
            for path,data in write.items():
                out.writestr(path,data)
        print('Restored upper sleeve', original, flush=True)


def build(client, draft):
    client.edit('project_open', path=str(checkpoint), discard_unsaved=True)
    # A separate, neutral-by-default gaze adjustment leaves every other
    # pose and the approved EyeBall axes unchanged. Move the entire iris
    # under its existing eye window, including its highlight.
    param = 'ParamThoughtGaze'
    client.edit('parameter_create',parameter_id=param,name='Thinking gaze',min=0,max=1,default=0)
    for name, shift in irises.items():
        target = 'mesh:' + name
        axis = 'L' if name=='ArtMeshFaceDetail2' else 'R'
        # author_axis translation uses fractions of the source mesh bounds.
        width = 2 * json.loads((rig.LAB/'design/iris-parts.json').read_bytes())['eyes'][axis]['rx']
        shapes = []
        for opening in (0,.02,1):
            for x in (-1,0,1):
                for y in (-1,0,1):
                    key = {f'ParamEye{axis}Open':opening,'ParamEyeBallX':x,'ParamEyeBallY':y}
                    shapes.append(dict(target=target,value=1,key=key,
                                       operations=[dict(type='translate',delta=[shift/width,0])]))
        client.edit('author_axis',parameter=dict(id=param),shapes=shapes)
        print(name, width, shift, flush=True)
    client.edit('project_save_as',path=str(draft))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='r24-') as tmp:
        checkpoint = Path(tmp)/'approved-arm.psd2live'
        if len(sys.argv)==1:
            arm_checkpoint(checkpoint)
        rig.g2.run_editor(build,rig.PROJECT,rig.OUTPUT,checkpoint,Path(__file__).resolve(),
                          edited_meshes=tuple(irises))
