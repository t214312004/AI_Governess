"""Extend the accepted G2b project with an elbow-driven speaking palm on both sides."""
import json
from importlib import import_module
from pathlib import Path

g2 = import_module('rig-gesture-g2a')
folder = g2.lab / 'authoring/gesture-g2c'
registered = json.loads((folder / 'registration.json').read_text())
previous = json.loads((g2.folder / 'runtime-map.json').read_text())
baseline = g2.folder / 'governess-g2b.psd2live'
project = folder / 'governess-g2c.psd2live'
output = g2.lab / '.cache/gesture-palm-candidate'
mode = 'ParamGesturePalmUp'
accent = 'ParamGesturePalmAccent'
wrist_parameter = 'ParamGesturePalmWrist'
old_parts = [previous[name + suffix] for suffix in ('', 'Left') for name in
             ('GestureForearm', 'GestureCuff', 'GestureElbowUnderlay')]


def seed_set(target, key, **kwargs):
    return [dict(op='seed', target=target, key=key), dict(op='set', target=target, key=key, **kwargs)]


def rotation(client, name, mesh, pivot):
    client.edit('canvas_rotation', id=name, name=name, meshes=[mesh.removeprefix('mesh:')],
                add_to='parent_of_selected', origin=pivot, angle=0, preservePose=True)
    return 'rotation:' + name


def build(client, draft):
    client.edit('project_open', path=str(baseline), discard_unsaved=True)
    before=client.call('atlas_get')[0]
    for parameter, label in [(mode, 'Open palm drawing'), (accent, 'Open palm elbow accent'),
                             (wrist_parameter, 'Open palm wrist follow')]:
        client.edit('parameter_create', parameter_id=parameter, name=label, min=0, max=1, default=0)
    ids = {}
    for side, suffix in enumerate(('Right', 'Left')):
        sign = 1 - 2 * side
        def reflect(x):
            return g2.spec['mirrorAxis'] + sign * (x - g2.spec['mirrorAxis']) - g2.spec['coordinateOrigin'][0]
        ex, ey = registered['elbow']
        wx, wy = registered['wrist']
        pivot = [reflect(ex), ey]
        for old_name in ('GestureForearm', 'GestureCuff', 'GestureElbowUnderlay'):
            old = previous[old_name + ('Left' if side else '')]
            obj = rotation(client, old_name + 'PalmGate' + suffix, old, pivot)
            client.edit('keyform_apply', changes=[
                edit for k in (0, 1) for edit in seed_set(obj, {mode: k}, channels={'opacity': 1-k})])
        name = 'GesturePalmUp' + suffix
        client.edit('layer_import_images', paths=[str(folder / (name + '.png'))])
        items = client.call('workspace_inspect', dict(scope='objects', query=name, limit=64))[0]['items']
        mesh, = [item['target'] for item in items if item['target'].startswith('mesh:')]
        ids[name] = mesh
        layers = client.call('workspace_inspect', dict(scope='layers', query=name, limit=64))[0]['items']
        layer, = [item for item in layers if item['name'] == name]
        client.edit('layer_set_canvas_rect', layer_id=layer['id'], rect=registered['parts'][name])
        client.edit('layer_draw_order', target=mesh, order=881)
        changes=[]
        deforms=[]
        topo=client.call('mesh_get_topology', dict(target=mesh, limit=4096))[0]
        xyz=topo['items']
        if not min(v[2] for v in xyz)<wy<max(v[2] for v in xyz) or not min(v[1] for v in xyz)<reflect(wx)<max(v[1] for v in xyz):
            raise ValueError('Wrist landmark outside the unparented skin in canvas coordinates')
        for visible in (0,1):
            for arm in (0,1):
                for follow in (0,1):
                    key={mode:visible, g2.side_parameter:arm, wrist_parameter:follow}
                    changes.extend(seed_set(mesh,key,channels={'opacity':int(visible and arm==side)}))
                    if visible and arm==side and follow:
                        def move(x,y):
                            delta=(x-reflect(wx),y-wy)
                            weight=1-g2.smoothstep(wy-20,wy+46,y)
                            rotated=g2.turned(delta,sign * -4 * weight)
                            return g2.difference(rotated,delta)
                        deforms.extend(g2.offset_surface(mesh,key,topo,move))
        client.edit('keyform_apply',changes=changes)
        if deforms:
            client.edit('rig_deform',changes=deforms)
        # Author the wrist in canvas coordinates, then parent the finished
        # skin to the elbow. A parent-local topology has a different origin.
        rot = rotation(client, 'PalmElbow' + suffix, mesh, pivot)
        client.edit('keyform_apply', changes=[edit for k in (0,1) for edit in
            seed_set(rot, {accent:k}, geometry={'angle':sign * (-4 + 12*k),'scale':1})])
    after=client.call('atlas_get')[0]
    (g2.lab/'.cache/palm-atlas.json').write_text(json.dumps({'before':before,'after':after}))
    print('Saving native palm keyforms',flush=True)
    client.edit('project_save_as',path=str(draft))
    (folder/'runtime-map.json').write_text(json.dumps(ids,indent=2)+'\n')
    return {'before':before, 'after':after}


if __name__ == '__main__':
    g2.run_editor(build, project, output, baseline, Path(__file__).resolve(),
                  [handle.removeprefix('mesh:') for handle in old_parts],
                  draft_path=g2.lab/'.cache/gesture-palm-draft.psd2live')
