"""Add the support sleeve and hand pieces to the shared model's atlas."""
import json
from importlib import import_module
from pathlib import Path

g2 = import_module('rig-gesture-g2a')
folder = g2.lab / 'authoring/gesture-g2e'
baseline = g2.lab / 'authoring/gesture-g2d/governess-idle-clasp.psd2live'
project = folder / 'governess-continuous-wrist.psd2live'
output = g2.lab / '.cache/clasp-continuous-wrist-candidate'
orders = {'ClaspSupportRelease': 871, 'ChinSupportSleeve': 872,
          'ChinSupportSkin': 873, 'ChinSupportGrip': 871,
          'ClaspUpperActive': 817, 'ClaspUpperSupport': 818, 'ClaspLiftSkin': 884}
visibility = 'ParamGestureClaspTransition'


def build(client, draft):
    client.edit('project_open', path=str(baseline), discard_unsaved=True)
    before = client.call('atlas_get')[0]
    client.edit('parameter_create', parameter_id=visibility, name='Clasp transition pieces',
                min=0, max=1, default=0)
    parts = json.loads((folder / 'parts.json').read_text())
    ids = {name: import_part(client, name, parts[name], order) for name, order in orders.items()}
    client.edit('project_save_as', path=str(draft))
    (folder / 'runtime-map.json').write_text(json.dumps(ids, indent=2) + '\n')
    return {'before': before, 'after': client.call('atlas_get')[0]}


def import_part(client, name, rect, order):
    drawing = folder / (name + '.png')
    mesh_input = (g2.lab / '.cache/clasp-skin-topology' / drawing.name
                  if name in ('ClaspLiftSkin', 'ClaspSupportRelease') else drawing)
    client.edit('layer_import_images', paths=[str(mesh_input)])
    objects = client.call('workspace_inspect', dict(scope='objects', query=name, limit=64))[0]['items']
    mesh, = [item['target'] for item in objects if item['target'].startswith('mesh:')]
    layers = client.call('workspace_inspect', dict(scope='layers', query=name, limit=64))[0]['items']
    layer, = [item for item in layers if item['name'] == name]
    if mesh_input != drawing:
        client.edit('layer_replace_image', layer_id=layer['id'], path=str(drawing), rebuild_mesh=False)
    client.edit('layer_set_canvas_rect', layer_id=layer['id'], rect=rect)
    client.edit('layer_draw_order', target=mesh, order=order)
    changes = []
    for opacity in (0, 1):
        state = {visibility: opacity}
        changes.extend([dict(op='seed', target=mesh, key=state),
                        dict(op='set', target=mesh, key=state, channels={'opacity': opacity})])
    client.edit('keyform_apply', changes=changes)
    return mesh.removeprefix('mesh:')


if __name__ == '__main__':
    output.mkdir(parents=True, exist_ok=True)
    g2.run_editor(build, project, output, baseline, Path(__file__).resolve())
