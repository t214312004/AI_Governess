"""Hide chest drawings on the native no-chest selector used by other gestures."""
from importlib import import_module
from pathlib import Path

palm = import_module('rig-gesture-palm')
rig = palm.g2

def build(client, draft):
    client.edit('project_open', path=str(palm.project), discard_unsaved=True)
    changes = []
    for side in ('Right', 'Left'):
        for drawing in range(1, 5):
            target = f'rotation:ChestDrawing{drawing}{side}'
            key = {'ParamGestureChestShape': 0}
            changes.append(dict(op='set', target=target, key=key, channels={'opacity': 0}))
    client.edit('keyform_apply', changes=changes)
    client.edit('project_save_as', path=str(draft))

if __name__ == '__main__':
    # Only these eight deformers are touched. All drawable and atlas geometry
    # comes from the existing authoring project.
    rig.run_editor(build, palm.folder/'governess-palm-flow.psd2live',
                   rig.lab/'.cache/gesture-flow-candidate', None, Path(__file__).resolve())
