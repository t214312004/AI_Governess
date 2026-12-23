"""Author seven poses and independent bilateral controls in one native Cubism rig."""
import json
import math
from itertools import product
from importlib import import_module
from pathlib import Path

g2 = import_module('rig-gesture-g2a')
lab = g2.lab
folder = lab/'authoring/seven-poses'
project = folder/'governess-seven-poses.psd2live'
output = lab/'models/seven-poses'
poses = json.loads((lab/'design/transition-endpoints.json').read_text(encoding='utf8'))
slots = json.loads((lab/'authoring/standard-hands/frame-hands.json').read_text())
library = {a['id'][3:]:a for a in json.loads((lab/'authoring/standard-hands/elbow-length/registration.json').read_text())}
parts = json.loads((folder/'parts.json').read_text())
fist_poses = ('sending_1','speaking_1','speaking_3')
corners = json.loads((lab/'reports/transition-study/calibration/fist-cuff-landmarks.json').read_text())


def rotate(point, origin, angle):
    vector=(point-origin)*complex(math.cos(angle),math.sin(angle))
    return origin+vector


def mapping(name, frame, bend, shoulder=0, wrist_angle=0, finger=0):
    part=parts[name]
    side=part['side']
    arm=poses[frame][side]
    source=library[slots[frame][side]]
    code=source['id'][:2]
    active=name=='Hand'+('10' if code=='06' else code)
    dressed=side=='left' and frame in (*fist_poses,'speaking_7')
    anchors=source.get('indexPreview',{})
    mounted=anchors if anchors.get('frame')==frame else source
    wrist=complex(*arm['wrist'])
    elbow=complex(*arm['elbow'])
    rest=parts['Hand'+('10' if code=='06' else code)]
    base_wrist=complex(*rest['wrist'])
    if code=='06':
        wrist=complex(*mounted['sourceWrist'])
        angle=math.radians(source['rotationDegrees'])
        elbow=wrist+rotate(complex(*poses['speaking_3']['left']['elbow'])-base_wrist,0,angle)
    elif name=='Hand05' and frame=='hot_listen_1':
        # Use the same front hand, at the angle of the joined palms.
        angle=math.atan2((wrist-elbow).imag,(wrist-elbow).real)-math.atan2(
            (base_wrist-complex(*rest['elbow'])).imag,(base_wrist-complex(*rest['elbow'])).real)
    else:
        angle=0
    # Authored keyforms use rotations, in original pixels. The stock loops
    # hold both elbows still when the hands are supporting one another.
    sign=1 if side=='left' else -1
    turn=math.radians(sign*4*bend)
    root=complex(*arm['shoulder'])
    swing=math.radians(sign*3*shoulder)
    drift=0j
    def with_shoulder(transform):
        return lambda p:rotate(transform(p),root,swing)
    def hand(p):
        if name=='Hand08' and finger:
            # Isolate the raised index above its neighbour. The tip and the
            # distal knuckle rotate together beyond the narrow PIP fold.
            pip=complex(852,714)
            weight=1-g2.smoothstep(707,740,p.imag)
            p=rotate(p,pip,math.radians(15*finger*weight))
        if wrist_angle:
            axis=base_wrist-complex(*rest['elbow'])
            along=((p-base_wrist)*axis.conjugate()).real/abs(axis)
            p=rotate(p,base_wrist,math.radians(sign*wrist_angle*8*g2.smoothstep(-28,12,along)))
        placed=wrist+rotate(p-base_wrist,0,angle)
        return rotate(placed,elbow,turn)+drift
    if name.startswith('Hand'):
        return active,with_shoulder(hand)
    if name.startswith('IdleSleeve'):
        def idle(p):
            return p+(rotate(p,elbow,turn)-p)*g2.smoothstep(1120,1305,p.imag)
        return frame=='idle_listen_1',with_shoulder(idle)
    if name=='LongSleeve':
        return frame=='collecting_1',with_shoulder(lambda p:p+(rotate(p,elbow,turn)-p)*g2.smoothstep(1020,1460,p.imag))
    if name=='EarSleeve':
        return frame=='collecting_1',with_shoulder(lambda p:rotate(p,elbow,turn))
    if name in ('RaisedR','RaisedL','TallR'):
        left=side=='left'
        tall=name=='TallR'
        visible=(frame in ('speaking_1','speaking_7') if tall else
                 frame=='hot_listen_1' if left else frame in ('hot_listen_1','sending_1','speaking_3'))
        cuff=complex(870,1060) if tall else complex(1234 if left else 990,1027)
        cloth_elbow=complex(856,1290) if tall else complex(1367 if left else 857,1285)
        targets={'sending_1':(complex(954,1011),complex(841,1279)),
                 'speaking_3':(complex(937,1090),complex(811,1308)),
                 'speaking_7':(complex(850,1055),complex(853,1288))}
        dest,hinge=targets.get(frame,(cuff,cloth_elbow))
        def raised(p):
            # Cloth between cuff and painted fold can follow the forearm's
            # projected angle. The shoulder end stays registered to the torso.
            ratio=(dest-hinge)/(cuff-cloth_elbow)
            distal=hinge+(p-cloth_elbow)*ratio
            distal=rotate(distal,elbow,turn)+drift
            weight=1 if tall else g2.smoothstep(818,975,p.imag)
            return p+(distal-p)*weight
        return visible,with_shoulder(raised)
    if name=='FistSleeve':
        def cloth(p):
            base=complex(*corners['speaking_3']['top'])
            cuff=complex(*corners[frame]['top']) if frame in corners else base
            distal=rotate(p+cuff-base,elbow,turn)+drift
            return p+(distal-p)*g2.smoothstep(812,1220,p.imag)
        return dressed,with_shoulder(cloth)
    rest_elbow=complex(853,1230) if side=='right' else complex(1408,1240)
    def upper(p):
        # Pin the neckline, carry the joint displacement through the blue fabric.
        return p+(elbow+drift-rest_elbow)*g2.smoothstep(810,rest_elbow.imag,p.imag)
    # The upright/ear view exposes a narrow strip behind the folded forearm.
    # The other native sleeves already include the whole shoulder-to-cuff fold.
    return side=='right' and frame in ('collecting_1','speaking_1','speaking_7'),with_shoulder(upper)


def build(client,draft):
    client.edit('project_open',path=str(g2.base),discard_unsaved=True)
    before=client.call('atlas_get')[0]
    def layer(name):
        items=client.call('workspace_inspect',dict(scope='layers',query=name,limit=64))[0]['items']
        return next(x for x in items if x['name']==name)['id']
    client.edit('layer_replace_image',layer_id=layer('SharedSkinContinuous'),
                path=str(lab/'authoring/gesture-g2a/SharedSkinGesture.png'),rebuild_mesh=False)
    for side in ('Left','Right'):
        for stem,minimum,limit in [('Arm',0,6),('Shoulder',-1,1),('Elbow',-1,1),('Wrist',-1,1)]:
            pid='ParamG2'+stem+side
            client.edit('parameter_create',parameter_id=pid,name=stem+' '+side,min=minimum,max=limit,default=0)
    client.edit('parameter_create',parameter_id='ParamG2IndexCurl',name='Raised index curl',min=0,max=1,default=0)
    ids={}
    for name,part in parts.items():
        envelope=lab/'.cache/seven-topology'/(name+'.png')
        client.edit('layer_import_images',paths=[str(envelope)])
        items=client.call('workspace_inspect',dict(scope='objects',query=name,limit=64))[0]['items']
        mesh,=[x['target'] for x in items if x['target'].startswith('mesh:')]
        ids[name]=mesh[5:]
        rect=dict(left=part['x']-600,top=part['y'],width=part['w'],height=part['h'])
        client.edit('layer_set_canvas_rect',layer_id=layer(name),rect=rect)
        client.edit('layer_replace_image',layer_id=layer(name),path=str(folder/(name+'.png')),rebuild_mesh=False)
        client.edit('layer_draw_order',target=mesh,order=part['order'])
        if part['side']:
            topo=client.call('mesh_get_topology',dict(target=mesh,limit=4096))[0]
            keys=[]; offsets=[]
            suffix=part['side'].title()
            for index,frame in enumerate(poses):
                for sh,s,w,c in product((-1,0,1),(-1,0,1),(-1,0,1) if name.startswith('Hand') else (0,),
                                        (0,1) if name=='Hand08' else (0,)):
                    key={'ParamG2Arm'+suffix:index,'ParamG2Shoulder'+suffix:sh,'ParamG2Elbow'+suffix:s}
                    if name.startswith('Hand'): key['ParamG2Wrist'+suffix]=w
                    if name=='Hand08': key['ParamG2IndexCurl']=c
                    visible,transform=mapping(name,frame,s,sh,w,c)
                    keys.extend([dict(op='seed',target=mesh,key=key),
                                 dict(op='set',target=mesh,key=key,channels={'opacity':int(visible)})])
                    if visible:
                        def move(x,y):
                            p=complex(x+600,y); delta=transform(p)-p
                            return delta.real,delta.imag
                        offsets.extend(g2.offset_surface(mesh,key,topo,move))
            for start in range(0,len(keys),96):
                client.edit('keyform_apply',changes=keys[start:start+96])
            for start in range(0,len(offsets),64):
                client.edit('rig_deform',changes=offsets[start:start+64])
        print('Bound',name,flush=True)
    client.edit('project_save_as',path=str(draft))
    (folder/'ids.json').write_text(json.dumps(ids,indent=2)+'\n')
    return {'before':before,'after':client.call('atlas_get')[0]}


if __name__=='__main__':
    output.mkdir(exist_ok=True)
    g2.run_editor(build,project,output,g2.base,Path(__file__).resolve())
