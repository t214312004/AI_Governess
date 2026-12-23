"""Replace five bitmaps in the native project while preserving its existing rig."""
from importlib import import_module
from pathlib import Path

g2 = import_module('rig-gesture-g2a')
lab = g2.lab
folder = lab / 'authoring/standard-hands'
baseline = lab / 'authoring/gesture-g2e/governess-clasp-hand-inbetweens.psd2live'
project = folder / 'governess-standard-clasp.psd2live'
output = lab / '.cache/standard-clasp-candidate'


def build(client, draft):
    client.edit('project_open', path=str(baseline), discard_unsaved=True)
    before = client.call('atlas_get')[0]
    for name in ['IdleHandFront','IdleHandBack','ClaspLiftSkin','ClaspSupportRelease','ClaspCupHalf']:
        parts = client.call('workspace_inspect', dict(scope='layers',query=name,limit=64))[0]['items']
        layer, = [item for item in parts if item['name']==name]
        client.edit('layer_replace_image',layer_id=layer['id'],path=str(folder/'clasp-materials'/(name+'.png')),
                    rebuild_mesh=False)
    client.edit('project_save_as',path=str(draft))
    return dict(before=before, after=client.call('atlas_get')[0])


if __name__=='__main__':
    output.mkdir(exist_ok=True)
    g2.run_editor(build,project,output,baseline,Path(__file__).resolve())
