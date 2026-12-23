"""Refit the carpal contour of the clasp hand on the reviewed r24 rig."""
from importlib import import_module
from itertools import product
from pathlib import Path
import hashlib
import json

rig = import_module('rig-v2-anatomy')
base = rig.LAB / '.cache/v2-r24-snapshot'
checkpoint = base / 'authoring/v2-anatomy' / rig.PROJECT.name
ids = json.loads((base / 'authoring/v2-anatomy/ids.json').read_bytes())
parts = ('Hand01', 'CastHand01')


def settle(x, y):
    # This cutout has a small ulnar bump 45 px beyond the wrist, amplified
    # by the old longitudinal fit. Ease it across the heel of the hand.
    # Keep the registration strip (-20..0), knuckles and fingers fixed.
    smooth = rig.g2.smoothstep
    arc = smooth(0, 43, y) * (1 - smooth(50, 132, y))
    return (12.5 - 3.5 * smooth(-32, 35, x)) * arc, 0


def build(client, draft):
    client.edit('project_open', path=str(checkpoint), discard_unsaved=True)
    for part in parts:
        target = 'mesh:' + ids[part]
        topo = client.call('mesh_get_topology', {'target': target, 'limit':4096})[0]
        dx,dy = rig.CAST['Hand01'] if part=='CastHand01' else (0,0)
        xx,yy = zip(*[(x-dx,y-dy) for _,x,y in topo['items']])
        print(part, len(xx), min(xx), max(xx), min(yy), max(yy), flush=True)
        assert -70<min(xx)<-30 and 220<max(yy)<300 and min(yy)<-120
        # Both visible shape stops and every rotation use the same contour.
        # The shadow has only the end keys of the grip axis.
        grips = (0,1) if part=='CastHand01' else (0,.5,1)
        changes = []
        for shape,grip,wrist in product((0,.49),grips,rig.WRIST_KEYS):
            key = dict(ParamArmRightHandShape=shape,ParamArmRightFlex=grip,
                       ParamArmRightWristAngle=wrist)
            changes.extend(rig.g2.offset_surface(target,key,topo,
                          lambda x,y: settle(x-dx,y-dy)))
        assert changes
        rig.apply_batched(client,'rig_deform',changes,48)
    client.edit('project_save_as',path=str(draft))


if __name__=='__main__':
    expected=json.loads((base/'reports/v2-r24/package-check.json').read_bytes())
    with checkpoint.open('rb') as stream:
        assert hashlib.file_digest(stream,'sha256').hexdigest()==expected['project_sha256']
    rig.g2.run_editor(build,rig.PROJECT,rig.OUTPUT,checkpoint,Path(__file__).resolve(),
                      edited_meshes=tuple(ids[name] for name in parts))
