"""Add the original waist clasp and native, fixed-length settle to the shared rig."""
import json
import math
from importlib import import_module
from pathlib import Path

g2 = import_module('rig-gesture-g2a')
folder = g2.lab / 'authoring/gesture-g2d'
baseline = g2.lab / 'authoring/gesture-g2c/governess-palm-flow.psd2live'
project = folder / 'governess-idle-clasp.psd2live'
output = g2.lab / '.cache/idle-clasp-candidate'
source = json.loads((g2.lab / 'design/idle-clasp.json').read_text())
parts = json.loads((folder / 'parts.json').read_text())
pose = 'ParamGestureIdleClasp'
settle = 'ParamGestureIdleSettle'
origin = g2.spec['coordinateOrigin'][0]
order = {'SharedTorso': 0, 'IdleSleeveRight': 4, 'IdleSleeveLeft': 5,
         'IdleHandBack': 883, 'IdleHandFront': 884}


def in_canvas(point):
    return point[0] - origin, point[1]


def sleeve_offset(side, progress):
    arm = source['arms'][side]
    shoulder, elbow, wrist = (in_canvas(arm[name]) for name in ('shoulder', 'elbow', 'wrist'))
    next_wrist = g2.addition(wrist, tuple(delta * progress for delta in source['settle']))
    next_elbow = g2.solve_support_elbow(shoulder, elbow, next_wrist, math.dist(wrist, elbow))
    upper = g2.polar_angle(g2.difference(next_elbow, shoulder)) - g2.polar_angle(g2.difference(elbow, shoulder))
    lower = g2.polar_angle(g2.difference(next_wrist, next_elbow)) - g2.polar_angle(g2.difference(wrist, elbow))

    def move(x, y):
        old = (x, y)
        a = g2.addition(shoulder, g2.turned(g2.difference(old, shoulder), upper))
        b = g2.addition(next_elbow, g2.turned(g2.difference(old, elbow), lower))
        weight = g2.smoothstep(elbow[1] - 42, elbow[1] + 54, y)
        return tuple(g2.interpolate(upper_edge, lower_edge, weight) - previous
                     for upper_edge, lower_edge, previous in zip(a, b, old))

    return move


def build(client, draft):
    client.edit('project_open', path=str(baseline), discard_unsaved=True)
    before = client.call('atlas_get')[0]
    for name in ('GestureBody', 'GestureBodyLeft', 'GestureChestBody', 'GestureChestBodyLeft'):
        layers = client.call('workspace_inspect', dict(scope='layers', query=name, limit=64))[0]['items']
        layer, = [item for item in layers if item['name'] == name]
        client.edit('layer_replace_image', layer_id=layer['id'], path=str(folder / (name + '.png')),
                    rebuild_mesh=False)
    client.edit('parameter_create', parameter_id=pose, name='Waist clasp', min=0, max=1, default=0)
    client.edit('parameter_create', parameter_id=settle, name='Waist clasp settle', min=0, max=1, default=0)
    ids = {}
    for name, rect in parts.items():
        drawing = folder / (name + '.png')
        mesh_input = g2.lab / '.cache/idle-hand-topology' / drawing.name if name == 'IdleHandFront' else drawing
        client.edit('layer_import_images', paths=[str(mesh_input)])
        objects = client.call('workspace_inspect', dict(scope='objects', query=name, limit=64))[0]['items']
        mesh, = [item['target'] for item in objects if item['target'].startswith('mesh:')]
        ids[name] = mesh.removeprefix('mesh:')
        layers = client.call('workspace_inspect', dict(scope='layers', query=name, limit=64))[0]['items']
        layer, = [item for item in layers if item['name'] == name]
        if mesh_input != drawing:
            client.edit('layer_replace_image', layer_id=layer['id'], path=str(drawing), rebuild_mesh=False)
        client.edit('layer_set_canvas_rect', layer_id=layer['id'], rect=rect)
        client.edit('layer_draw_order', target=mesh, order=order[name])
        topo = client.call('mesh_get_topology', dict(target=mesh, limit=4096))[0]
        # One keyform for the outline at rest, plus quarter-spaced keyforms
        # along the same fixed-radius wrist path. Keep the torso in its rest form.
        keys = [0] if name == 'SharedTorso' else [0, .25, .5, .75, 1]
        edits = []
        deforms = []
        for visible in (0, 1):
            for key in keys:
                coordinate = {pose: visible}
                if len(keys) > 1:
                    coordinate[settle] = key
                edits.extend([dict(op='seed', target=mesh, key=coordinate),
                              dict(op='set', target=mesh, key=coordinate,
                                   channels={'opacity': 1 if name == 'SharedTorso' else visible})])
                if not visible or not key:
                    continue
                if name.startswith('IdleSleeve'):
                    move = sleeve_offset(name.removeprefix('IdleSleeve'), key)
                else:
                    displacement = tuple(delta * key for delta in source['settle'])
                    def move(_x, _y):
                        return displacement
                deforms.extend(g2.offset_surface(mesh, coordinate, topo, move))
        client.edit('keyform_apply', changes=edits)
        for i in range(0, len(deforms), 100):
            client.edit('rig_deform', changes=deforms[i:i + 100])

    client.edit('project_save_as', path=str(draft))
    (folder / 'runtime-map.json').write_text(json.dumps(ids, indent=2) + '\n')
    return {'before': before, 'after': client.call('atlas_get')[0]}


if __name__ == '__main__':
    output.mkdir(parents=True, exist_ok=True)
    g2.run_editor(build, project, output, baseline, Path(__file__).resolve())
