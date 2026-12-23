"""Append the registered skirt, thighs, calves and shoes to the approved upper-body build."""
from importlib import import_module
from itertools import product
from pathlib import Path
import json
import math
import shutil
import sys

rig = import_module("rig-v2-anatomy")
g2 = rig.g2
root = rig.V2_DIR
spec = json.loads((root / "legs-spec.json").read_bytes())
upper = root / "v2-upper.psd2live"
lookup = root / "ids.json"
base_ids = root / "upper-ids.json"


def follow_thought_pitch(client):
    # The approved face includes body pitch and proportion. Follow its measured
    # mouth center through the combined nod without touching any v11 keyforms.
    client.edit("canvas_rotation", id="ThoughtPitch", name="ThoughtPitch",
                meshes=[], add_to="parent_of_deformer", deformer_id="MouthThinkXY",
                origin=[0, 0], angle=0, preservePose=True)
    keys = []
    # Include the closed lip artwork offset from the v11 mouth mesh centroid.
    cx, cy = 511.6 - 9.06, 571 + 5.74
    for proportion in (-10, -2.2, -1.1, 0, 10):
        f = -proportion / 2.2
        angle = -2.4 * f
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        geometry = {"originX": .23*f + cx*(1-c) + cy*s,
                    "originY": 15.46*f + cy*(1-c) - cx*s,
                    "angle": angle, "scale": 1}
        target = {"target": "rotation:ThoughtPitch", "key": {"ParamProportion": proportion}}
        keys.extend([dict(target, op="seed"), dict(target, op="set", geometry=geometry)])
    rig.apply_batched(client, "keyform_apply", keys)


def bind_listening_ear(client, mesh):
    # Original stud center (953,545) registered to (966,534) in the
    # resting skin. Bind through the same contour as the face so that
    # pitch, tilt, neck motion and the earring remain in one coordinate frame.
    target = "mesh:" + mesh
    topology = client.call("mesh_get_topology", {"target":target,"limit":4096})[0]
    left = min(x for _,x,y in topology["items"])
    top = min(y for _,x,y in topology["items"])
    keys, defs = [], []
    for turn,alpha in ((0,0),(.38,0),(.68,.55),(1,1)):
        key = {"ParamTorsoTurn": turn}
        keys.extend([{"op":"seed","target":target,"key":key},
                     {"op":"set","target":target,"key":key,"channels":{"opacity":alpha}}])
        # Fit the listening illustration to the resting ear once. Keep the
        # stud pinned and reveal the inner contours without growing the ear.
        def register(x,y):
            return .31*(left+55-x), .14*(top+115-y)
        defs.extend(g2.offset_surface(target,key,topology,register))
    rig.apply_batched(client,"keyform_apply",keys)
    rig.apply_batched(client,"rig_deform",defs,48)
    client.edit("object_edit_appearance",edits=[
        {"action":"bind","kind":"mesh","id":mesh,"parent_id":"DeformFaceContour","space":"canvas"}])


def sleeve_ease(x, y, angle, slide=0):
    """Local cloth motion in source pixels. Leave both joint anchors free."""
    smooth = g2.smoothstep
    # Relax the extra elbow volume into a straight seam at full extension.
    # Match the linear interpolation of the forearm angle keys on the ink.
    relax = max(0, 1 - angle / (94 if angle >= 0 else -195))
    ease = relax * (1 - smooth(24, 174, y))
    inset = -(5.5 + .21*x) * ease
    # Below the waist, hang the outer edge without pulling the inner wrist.
    # Only the pushed-back cuff carries this fold. It releases on chin lift.
    bend = max(0, min(angle / 94, (151-angle) / 57))
    drop = bend * max(0, -slide / 45) * smooth(-14, 60, x)
    # Bring the inner seam down across the abdomen. Retain the overlap at
    # the wrist and the silhouette of the elbow cap.
    inner = bend * max(0, -slide / 45) * (1-smooth(-52, 7, x))
    return inset + (13*drop + 13*inner) * smooth(2, 95, y) * (1 - smooth(234, 351, y))


def fit_left_sleeve(client, ids, base):
    """Apply the same adjustment to the saved arm, new shade and projection."""
    arm = "mesh:" + ids["ForearmSideL"]
    shade = "mesh:" + ids["ElbowShadeL"]
    shadow = "mesh:" + ids["CastForearmSideL"]
    cast = client.call("mesh_get_topology", {"target":shadow, "limit":4096})[0]
    cx, cy = rig.CAST["ForearmSideL"]
    top = min(y for _, x, y in base["items"])
    moves = []
    for depth, slide, angle in product((0, 1), (-45, 0, 70), (0, 94)):
        if angle and slide != -45:
            continue
        key = {"ParamArmLeftForearmDepth":depth, "ParamArmLeftCuffSlide":slide,
               "ParamArmLeftElbowAngle":angle}
        for target, topo, ox, oy in ((arm, base, 0, 0), (shade, base, 0, 0),
                                     (shadow, cast, cx, cy)):
            # PSD2Live normalizes translations to the already deformed key.
            # Recover its dimensions before displacing the individual vertices.
            vertices, offsets = [], {}
            for i, u, v in topo["items"]:
                x, y = u-ox, v-oy
                dx, dy = rig.left_sleeve(x, y, depth, slide, angle, top)
                pt = x + round(dx, 2), y + round(dy, 2)
                vertices.append((i, *pt))
                offsets[pt] = (sleeve_ease(x, y, angle, slide), 0)
            moves.extend(g2.offset_surface(target, key, {"items":vertices}, lambda x,y: offsets[x,y]))
    rig.apply_batched(client, "rig_deform", moves, 48)



def bind_elbow_light(client, ids):
    """Progressive shade from a relaxed sleeve through support to a chin lift."""
    name = "ElbowShadeL"
    target = "mesh:" + ids[name]
    client.edit("object_edit_appearance", edits=[
        {"action": "bind", "kind": "mesh", "id": ids[name],
         "parent_id": "ElbowRot_Left", "space": "canvas"}])
    client.edit("rig_edit_structure", edits=[
        {"action": "static", "kind": "mesh", "id": ids[name],
         "masked_by": [ids["ForearmSideL"]]}])
    topo = client.call("mesh_get_topology", {"target": target, "limit": 4096})[0]
    top = min(y for _, x, y in topo["items"])
    assert abs(top + rig.CAP_R) < 2, top
    keys, moves = [], []
    # Use the sleeve's exact key grid so both ArtMeshes stay registered.
    for depth, slide, angle in product((0, 1), (-45, 0, 70), rig.elbow_keys("L")):
        key = {"ParamArmLeftForearmDepth": depth, "ParamArmLeftCuffSlide": slide,
               "ParamArmLeftElbowAngle": angle}
        opacity = 1.0 if angle >= 151 else .68 if angle == 94 else 0.0
        keys.extend([{"op": "seed", "target": target, "key": key},
                     {"op": "set", "target": target, "key": key, "channels": {"opacity": opacity}}])
        def project(x, y):
            return rig.left_sleeve(x, y, depth, slide, angle, top)
        moves.extend(g2.offset_surface(target, key, topo, project))
    rig.apply_batched(client, "keyform_apply", keys)
    rig.apply_batched(client, "rig_deform", moves, 48)
    fit_left_sleeve(client, ids, topo)


def support_cast(client, ids):
    """Continue the wrist and cuff shadows down the front of the jacket."""
    keys, moves = [], []
    for source in ("ForearmSideL", "Hand10", "Hand12"):
        mesh = ids["Cast"+source]
        client.edit("rig_edit_structure", edits=[
            {"action": "static", "kind": "mesh", "id": mesh,
             "multiply_color": [.19, .28, .48], "masked_by": [ids["Torso"]]}])
        target = "mesh:" + mesh
        topo = client.call("mesh_get_topology", {"target":target, "limit":4096})[0]
        # Translate all vertices together in deformer-local space. The
        # upper-body checkpoint already contains flex and sleeve deformation.
        def shift(key, alpha, distance):
            keys.append({"op":"set", "target":target, "key":key, "channels":{"opacity":alpha}})
            moves.extend(g2.offset_surface(target, key, topo, lambda x, y:(distance, 0)))
        if source == "ForearmSideL":
            for depth, angle in product((0, 1), rig.elbow_keys("L")):
                shift({"ParamArmLeftForearmDepth":depth, "ParamArmLeftCuffSlide":-45,
                       "ParamArmLeftElbowAngle":angle}, .235, 10)
        else:
            i = rig.LEFT_HANDS.index(source)
            stops = [s for s in (i-.49, i, i+.49) if s <= len(rig.LEFT_HANDS)-1]
            for shape, grip, wrist in product(stops, (0, 1), rig.WRIST_KEYS):
                shift({"ParamArmLeftHandShape":shape, "ParamArmLeftFlex":grip,
                       "ParamArmLeftWristAngle":wrist}, .235-.09*grip, 13)
    rig.apply_batched(client, "keyform_apply", keys)
    rig.apply_batched(client, "rig_deform", moves, 48)


def build(client, draft):
    if "SkirtHem" not in json.loads(lookup.read_bytes()):
        shutil.copyfile(rig.PROJECT, upper)
        shutil.copyfile(lookup, base_ids)
    ids = json.loads(base_ids.read_bytes())
    client.edit("project_open", path=str(upper), discard_unsaved=True)
    rig.finish_contours(client,ids, sleeve_ease)
    follow_thought_pitch(client)
    before = json.loads(rig.BASE_META.read_bytes())["before_atlas"]
    # Keep the source registration at joints. PSD2Live otherwise trims
    # transparent margins and fits each limb to the entire canvas rectangle.
    layers = {**spec, "ListeningEar":dict(file="ListeningEar.png",x=911,y=419,w=94,h=132,
                                         order=65,pivot=[966,534])}
    layers["ElbowShadeL"] = dict(rig.PARTS["ForearmSideL"], file="ElbowShadeL.png", order=876)
    shutil.copyfile(rig.ENV_DIR / "ForearmSideL.png", rig.ENV_DIR / "ElbowShadeL.png")
    client.edit("layer_import_images", paths=[str(rig.ENV_DIR / p["file"]) for p in layers.values()])
    # Both upper sleeves stay behind the jacket. The elbow, forearm, cuff
    # and hand chains retain their original foreground draw orders.
    client.edit("layer_replace_image", layer_id=rig.find_layer_id(client,"Torso"),
                path=str(rig.ENV_DIR / "Jacket.png"), rebuild_mesh=False)
    client.edit("layer_replace_image", layer_id=rig.find_layer_id(client,"SharedSkinContinuous"),
                path=str(rig.ENV_DIR / "HeadNeck.png"), rebuild_mesh=False)
    orders = {"UpperArmL": 3, "UpperArmR": 4, "Torso": 5}
    for name,part in layers.items():
        hits = client.call("workspace_inspect", {"scope":"objects","query":name,"limit":64})[0]["items"]
        mesh = next(h["target"] for h in hits if h["name"]==name and h["target"].startswith("mesh:"))
        ids[name] = mesh.removeprefix("mesh:")
        layer=rig.find_layer_id(client,name)
        client.edit("layer_set_canvas_rect",layer_id=layer,
                    rect={"left":part["x"]-600,"top":part["y"],"width":part["w"],"height":part["h"]})
        client.edit("layer_replace_image",layer_id=layer,path=str(root/"parts"/part["file"]),rebuild_mesh=False)
        orders[name] = part["order"]
        print("Registered",name,mesh,part["pivot"],flush=True)
    bind_listening_ear(client,ids["ListeningEar"])
    orders["ForearmSideL"] = 875
    bind_elbow_light(client, ids)
    support_cast(client, ids)
    orders.update({k:7 for k in ids if k.startswith("Cast")})
    client.edit("rig_edit_structure",edits=[
        {"action":"static","kind":"mesh","id":ids[name],"draw_order":order}
        for name,order in orders.items()])
    weight = "ParamWeightShift"
    client.edit("parameter_create",parameter_id=weight,name="Stance balance",min=-1,max=1,default=0)
    hem = "mesh:"+ids["SkirtHem"]
    topo = client.call("mesh_get_topology",{"target":hem,"limit":4096})[0]
    low = min(y for _,x,y in topo["items"])
    keys,defs=[],[]
    for value in (-1,0,1):
        key={weight:value}
        keys.append({"op":"seed","target":hem,"key":key})
        if value:
            defs.extend(g2.offset_surface(hem,key,topo,
                lambda x,y:(19*value*g2.smoothstep(200,645,y-low),0)))
    rig.apply_batched(client,"keyform_apply",keys)
    rig.apply_batched(client,"rig_deform",defs,48)

    for side,sign in (("Right",1),("Left",-1)):
        # Bind anatomical right and left separately. Positive hip and knee
        # angles always open away from the other leg. Weight shift translates
        # the knee and counter-rotates the calf to keep the sole planted.
        bones=["Hip","Knee","Ankle"]
        parts=[n+side[0] for n in ("Thigh","Calf","Shoe")]
        names=[b+"Rot_"+side for b in bones]
        params=["ParamLeg"+side+b for b in bones]
        pivots=[spec[n]["pivot"] for n in parts]
        for n,b,pid,part,(x,y),limit in zip(names,bones,params,parts,pivots,[5,8,10]):
            client.edit("parameter_create",parameter_id=pid,name=side+" "+b,min=0,max=limit,default=0)
            client.edit("canvas_rotation",id=n,name=n,meshes=[ids[part]],add_to="parent_of_selected",
                        origin=[x-600,y],angle=0,preservePose=True)
        client.edit("rig_edit_structure",edits=[
            {"action":"move","kind":"rotation","id":names[i],"parent_id":names[i-1],"space":"local"}
            for i in (1,2)])
        keys=[]
        for i,limit in enumerate([5,8,10]):
            for value,w in product([0,limit],[-1,-.5,0,.5,1]):
                key={params[i]:value,weight:w}
                target="rotation:"+names[i]
                # Solve the horizontal projection of the lower leg. The
                # upper leg travels under the dress. Foot rotation cancels
                # the tibia's roll for the balanced stance.
                dx=pivots[2][0]-pivots[1][0]
                dy=pivots[2][1]-pivots[1][1]
                lean=math.atan2(dx,dy)-math.atan2(dx-22*w,dy)
                angle=sign*value + [0,math.degrees(lean),-math.degrees(lean)][i]
                geo={"angle":angle,"scale":1}
                if i==0:
                    geo.update(originX=pivots[0][0]-600+22*w,originY=pivots[0][1])
                if i==1:
                    # Explicit parent-local coordinates on every key. With
                    # angle-only keys the editor restores the canvas pivot.
                    geo.update(originX=pivots[1][0]-pivots[0][0],originY=pivots[1][1]-pivots[0][1])
                if i==2:
                    geo.update(originX=(dx-22*w)*math.cos(lean)+dy*math.sin(lean),
                               originY=dy*math.cos(lean)-(dx-22*w)*math.sin(lean))
                keys.extend([{"op":"seed","target":target,"key":key},
                             {"op":"set","target":target,"key":key,"geometry":geo}])
        rig.apply_batched(client,"keyform_apply",keys)
        print("Bound",names,flush=True)
    client.edit("project_save_as",path=str(draft))
    (root/"candidate-ids.json").write_text(json.dumps(ids,indent=2)+"\n")
    return {"before":before,"after":client.call("atlas_get")[0]}


if __name__=="__main__":
    g2.run_editor(build,rig.PROJECT,rig.OUTPUT,g2.base,Path(__file__).resolve())
    if sys.argv[1:]==[]:
        (root/"candidate-ids.json").replace(lookup)
