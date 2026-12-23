"""Add the two registered hand drawings to the approved continuous-wrist project."""
from importlib import import_module
from pathlib import Path
import json

rig=import_module('rig-clasp-to-chin')
folder=rig.folder
baseline=rig.project
project=folder/'governess-clasp-hand-inbetweens.psd2live'
output=rig.g2.lab/'.cache/clasp-inbetween-candidate'

def build(client,draft):
    client.edit('project_open',path=str(baseline),discard_unsaved=True)
    before=client.call('atlas_get')[0]
    parts=json.loads((folder/'inbetween-parts.json').read_text())
    orders={'ClaspLiftHalf':884,'ClaspCupHalf':871}
    ids={name:rig.import_part(client,name,parts[name],order) for name,order in orders.items()}
    client.edit('project_save_as',path=str(draft))
    (folder/'inbetween-ids.json').write_text(json.dumps(ids,indent=2)+'\n')
    return {'before':before,'after':client.call('atlas_get')[0]}

if __name__=='__main__':
    output.mkdir(exist_ok=True,parents=True)
    rig.g2.run_editor(build,project,output,baseline,Path(__file__).resolve())
