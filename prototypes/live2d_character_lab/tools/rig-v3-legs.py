"""Append registered skirt, thighs, calves, shoes, ListeningEar, and ElbowShadeL to Sophia v3-r1 upper build.

Key differences from rig-v2-legs.py:
  - Imports rig-v3-anatomy (10 right hands incl. Hand16, 6 left hands incl. Hand17L, hair/neck/earring layers).
  - Does NOT overwrite SharedSkinContinuous with HeadNeck.png (v3 Neck.png + SharedSkinV2.png already separated).
  - Preserves final v3 draw orders for HairBack(12), Neck(18), EarringR/L, HairSideL/R(863..864), HairFront(866).
"""
from importlib import import_module
from itertools import product
from pathlib import Path
import hashlib
import json
import math
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

rig = import_module("rig-v3-anatomy")
g2 = rig.g2
root = rig.V2_DIR
spec = json.loads((root / "legs-spec.json").read_bytes())
upper = root / "v3-upper.psd2live"
lookup = root / "ids.json"
base_ids = root / "v3-upper-ids.json"


def follow_thought_pitch(client):
    client.edit("canvas_rotation", id="ThoughtPitch", name="ThoughtPitch",
                meshes=[], add_to="parent_of_deformer", deformer_id="MouthThinkXY",
                origin=[0, 0], angle=0, preservePose=True)
    keys = []
    cx, cy = 511.6 - 9.06, 571 + 5.74
    for proportion in (-10, -2.2, -1.1, 0, 10):
        f = -proportion / 2.2
        angle = -2.4 * f
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        geometry = {"originX": .23 * f + cx * (1 - c) + cy * s,
                    "originY": 15.46 * f + cy * (1 - c) - cx * s,
                    "angle": angle, "scale": 1}
        target = {"target": "rotation:ThoughtPitch", "key": {"ParamProportion": proportion}}
        keys.extend([dict(target, op="seed"), dict(target, op="set", geometry=geometry)])
    rig.apply_batched(client, "keyform_apply", keys)


def bind_listening_ear(client, mesh):
    target = "mesh:" + mesh
    topology = client.call("mesh_get_topology", {"target": target, "limit": 4096})[0]
    left = min(x for _, x, y in topology["items"])
    top = min(y for _, x, y in topology["items"])
    keys, defs = [], []
    for turn, alpha in ((0, 0), (.38, 0), (.68, .55), (1, 1)):
        key = {"ParamTorsoTurn": turn}
        keys.extend([{"op": "seed", "target": target, "key": key},
                     {"op": "set", "target": target, "key": key, "channels": {"opacity": alpha}}])

        def register(x, y):
            return .31 * (left + 55 - x), .14 * (top + 115 - y)
        defs.extend(g2.offset_surface(target, key, topology, register))
    rig.apply_batched(client, "keyform_apply", keys)
    rig.apply_batched(client, "rig_deform", defs, 48)
    client.edit("object_edit_appearance", edits=[
        {"action": "bind", "kind": "mesh", "id": mesh, "parent_id": "DeformFaceContour", "space": "canvas"}])


def sleeve_ease(x, y, angle, slide=0):
    smooth = g2.smoothstep
    relax = max(0, 1 - angle / (94 if angle >= 0 else -195))
    ease = relax * (1 - smooth(24, 174, y))
    inset = -(5.5 + .21 * x) * ease
    bend = max(0, min(angle / 94, (151 - angle) / 57))
    drop = bend * max(0, -slide / 45) * smooth(-14, 60, x)
    inner = bend * max(0, -slide / 45) * (1 - smooth(-52, 7, x))
    return inset + (4.0 * drop + 4.0 * inner) * smooth(2, 95, y) * (1 - smooth(234, 351, y))


def fit_left_sleeve(client, ids, base):
    arm = "mesh:" + ids["ForearmSideL"]
    shade = "mesh:" + ids["ElbowShadeL"]
    shadow = "mesh:" + ids["CastForearmSideL"]
    cast = client.call("mesh_get_topology", {"target": shadow, "limit": 4096})[0]
    cx, cy = rig.CAST["ForearmSideL"]
    top = min(y for _, x, y in base["items"])
    moves = []
    for depth, slide, angle in product((0, 1), (-45, 0, 70), (0, 94)):
        if angle and slide != -45:
            continue
        key = {"ParamArmLeftForearmDepth": depth, "ParamArmLeftCuffSlide": slide,
               "ParamArmLeftElbowAngle": angle}
        for target, topo, ox, oy in ((arm, base, 0, 0), (shade, base, 0, 0),
                                     (shadow, cast, cx, cy)):
            vertices, offsets = [], {}
            for i, u, v in topo["items"]:
                x, y = u - ox, v - oy
                dx, dy = rig.left_sleeve(x, y, depth, slide, angle, top)
                pt = x + round(dx, 2), y + round(dy, 2)
                vertices.append((i, *pt))
                offsets[pt] = (sleeve_ease(x, y, angle, slide), 0)
            moves.extend(g2.offset_surface(target, key, {"items": vertices}, lambda x, y: offsets[x, y]))
    rig.apply_batched(client, "rig_deform", moves, 48)


def bind_elbow_light(client, ids):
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
    keys, moves = [], []
    for source in ("ForearmSideL", "Hand10", "Hand12"):
        mesh = ids["Cast" + source]
        client.edit("rig_edit_structure", edits=[
            {"action": "static", "kind": "mesh", "id": mesh,
             "multiply_color": [.19, .28, .48], "masked_by": [ids["Torso"]]}])
        target = "mesh:" + mesh
        topo = client.call("mesh_get_topology", {"target": target, "limit": 4096})[0]

        def shift(key, alpha, distance):
            keys.append({"op": "set", "target": target, "key": key, "channels": {"opacity": alpha}})
            moves.extend(g2.offset_surface(target, key, topo, lambda x, y: (distance, 0)))

        if source == "ForearmSideL":
            for depth, angle in product((0, 1), rig.elbow_keys("L")):
                shift({"ParamArmLeftForearmDepth": depth, "ParamArmLeftCuffSlide": -45,
                       "ParamArmLeftElbowAngle": angle}, .235, 10)
        else:
            i = rig.LEFT_HANDS.index(source)
            stops = [s for s in (i - .49, i, i + .49) if s <= len(rig.LEFT_HANDS) - 1]
            for shape, grip, wrist in product(stops, (0, 1), rig.WRIST_KEYS):
                shift({"ParamArmLeftHandShape": shape, "ParamArmLeftFlex": grip,
                       "ParamArmLeftWristAngle": wrist}, .235 - .09 * grip, 13)
    rig.apply_batched(client, "keyform_apply", keys)
    rig.apply_batched(client, "rig_deform", moves, 48)


EYE_BLINK_MESHES = (
    "ArtMeshEyelashL", "ArtMeshEyelashR",
    "ArtMeshEyeCloseL", "ArtMeshEyeCloseR",
    "ArtMeshFaceDetail4", "ArtMeshFaceDetail5",
    "ArtMeshFaceDetail6", "ArtMeshFaceDetail7",
    "ArtMeshFaceDetail8", "ArtMeshFaceDetail9",
)


def refine_eye_blink(client):
    """Preserve lush eyelash thickness & zero-gap sclera-locked lid handoff across EyeOpen 0.00..1.00.

    In polish-v11, SharedLidL/R scales both ArtMeshEyelash and ArtMeshEyewhite vertically by 0.025 at EyeOpen=0,
    compressing the open upper lash stroke to ~2px at EyeOpen=0.15..0.25 while ArtMeshEyeClose was squashed to 0.08
    and white sclera (Detail8/9) snapped to opacity=1.0 at EyeOpen=0.02.
    Using ArtMeshEyewhite's exact upper rim y_sclera_top(x) guarantees ONLY upper-rim lash vertices lift while
    lower-rim vertices stay locked slightly onto the sclera (ZERO white gap, ZERO double-lash hollow oval!).
    """
    for side, closed_lid, upper_fold, sclera in (
        ("L", "ArtMeshFaceDetail4", "ArtMeshFaceDetail6", "ArtMeshFaceDetail8"),
        ("R", "ArtMeshFaceDetail5", "ArtMeshFaceDetail7", "ArtMeshFaceDetail9"),
    ):
        axis = f"ParamEye{side}Open"
        # 1. Compute exact sclera top-rim curve y_sclera_top(x) from ArtMeshEyewhite{side}
        ew_items = client.call("mesh_get_topology", {"target": f"mesh:ArtMeshEyewhite{side}", "limit": 4096})[0]["items"]
        ew_mid_y = 0.5 * (min(y for _, _, y in ew_items) + max(y for _, _, y in ew_items))
        top_pts = sorted((x, y) for _, x, y in ew_items if y <= ew_mid_y)

        def y_sclera_top(qx, pts=top_pts):
            if qx <= pts[0][0]:
                return pts[0][1]
            if qx >= pts[-1][0]:
                return pts[-1][1]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if x0 <= qx <= x1:
                    return y0 + (y1 - y0) * (qx - x0) / max(1e-6, x1 - x0)
            return pts[-1][1]

        # 2. Open upper eyelash: lock lower rim cleanly onto sclera (normalized 0..1 lash_h coords!),
        # lift ONLY upper-rim vertices with 4-decimal precision (avoiding offset_surface's round(..., 2)!)
        lash = f"mesh:ArtMeshEyelash{side}"
        topo = client.call("mesh_get_topology", {"target": lash, "limit": 4096})[0]
        items = topo["items"]
        ys_el = [y for _, _, y in items]
        lash_h = max(ys_el) - min(ys_el)
        above_by_idx = {}
        for idx, x, y in items:
            above_by_idx[idx] = min(0.28 * lash_h, max(0.0, y_sclera_top(x) - y))
        n_upper = sum(1 for a in above_by_idx.values() if a > 0.02 * lash_h)
        assert 0.25 <= n_upper / len(items) <= 0.75, f"Unexpected upper-rim split on {lash}: {n_upper}/{len(items)} (lash_h={lash_h})"
        print(f"  {lash}: lash_h={lash_h:.4f}, upper_rim={n_upper}/{len(items)}", flush=True)

        seed_stops = (0.12, 0.15, 0.18, 0.25, 0.40)
        client.edit("keyform_apply", changes=[{"op": "seed", "target": lash, "key": {axis: v}} for v in seed_stops])
        client.edit("keyform_apply", changes=[
            {"op": "copy", "target": lash, "key": {axis: v}, "from": {axis: 1.0}}
            for v in seed_stops
        ])
        moves = []
        for v, lift_mult, bot_frac in (
            (0.12, 2.00, 0.08),
            (0.15, 1.85, 0.07),
            (0.18, 1.55, 0.06),
            (0.25, 1.10, 0.05),
            (0.40, 0.50, 0.03),
        ):
            pos = {idx: [x, y] for idx, x, y in items}
            # Group vertices by 4-decimal quantized dy in normalized lash coords
            groups = {}
            for idx, (x, y) in pos.items():
                a = above_by_idx[idx]
                dy = (-lift_mult * a) if a > 0.02 * lash_h else (bot_frac * lash_h)
                dy_q = round(dy, 4)
                if dy_q != 0.0:
                    groups.setdefault(dy_q, []).append(idx)
            entries = list(groups.items())
            for start in range(0, len(entries), 16):
                cur_ys = [p[1] for p in pos.values()]
                cur_h = max(cur_ys) - min(cur_ys)
                ops = []
                for dy_q, idxs in entries[start:start + 16]:
                    ops.append({"type": "translate", "delta": [0.0, dy_q / cur_h], "selection": {"indices": idxs}})
                    for idx in idxs:
                        pos[idx][1] += dy_q
                moves.append({"target": lash, "key": {axis: v}, "operations": ops})
        rig.apply_batched(client, "rig_deform", moves, 48)
        client.edit("keyform_apply", changes=[
            {"op": "set", "target": lash, "key": {axis: v}, "channels": {"opacity": op}}
            for v, op in ((0.0, 0.0), (0.12, 0.0), (0.15, 1.0), (0.16, 1.0), (0.18, 1.0), (0.25, 1.0), (0.40, 1.0), (1.0, 1.0))
        ])

        # 3. Closed curved eyelash: cleanly transition out by 0.15 so it NEVER creates a double-lash oval!
        closed = f"mesh:ArtMeshEyeClose{side}"
        client.edit("keyform_apply", changes=[
            {"op": "seed", "target": closed, "key": {axis: v}} for v in (0.12, 0.14, 0.15, 0.16)
        ])
        for v, sy_f, dy_f in ((0.12, 0.48, -0.06), (0.14, 0.34, -0.09), (0.15, 0.24, -0.10), (0.16, 0.24, -0.10), (1.0, 0.24, -0.10)):
            client.edit("keyform_apply", changes=[
                {"op": "copy", "target": closed, "key": {axis: v}, "from": {axis: 0.0}}
            ])
            client.edit("rig_deform", changes=[{
                "target": closed,
                "key": {axis: v},
                "operations": [
                    {"type": "scale", "factors": [1.0, sy_f], "pivot": [0.5, 0.5]},
                    {"type": "translate", "delta": [0.0, dy_f]},
                ],
            }])
        client.edit("keyform_apply", changes=[
            {"op": "set", "target": closed, "key": {axis: v}, "channels": {"opacity": op}}
            for v, op in ((0.0, 1.0), (0.12, 1.0), (0.14, 0.55), (0.15, 0.0), (0.16, 0.0), (1.0, 0.0))
        ])

        # 4. Sclera (Detail8/9), closed-lid skin (Detail4/5), and upper crease (Detail6/7) smooth handoff!
        for mesh_id, stops in (
            (sclera, ((0.0, 0.0), (0.02, 0.0), (0.13, 0.0), (0.17, 0.55), (0.22, 1.0), (1.0, 1.0))),
            (closed_lid, ((0.0, 1.0), (0.13, 1.0), (0.17, 0.40), (0.20, 0.0), (0.22, 0.0), (1.0, 0.0))),
            (upper_fold, ((0.0, 0.0), (0.12, 0.0), (0.15, 0.12), (0.22, 0.32), (0.50, 0.72), (1.0, 1.0))),
        ):
            tgt = f"mesh:{mesh_id}"
            client.edit("keyform_apply", changes=[{"op": "seed", "target": tgt, "key": {axis: v}} for v, _ in stops])
            client.edit("keyform_apply", changes=[
                {"op": "set", "target": tgt, "key": {axis: v}, "channels": {"opacity": op}}
                for v, op in stops
            ])
    print("Refined eye blink sclera-locked lash thickness & zero-overlap handoff across EyeOpen 0.00..1.00!", flush=True)


def build(client, draft):
    shutil.copyfile(rig.PROJECT, upper)
    shutil.copyfile(lookup, base_ids)
    ids = json.loads(base_ids.read_bytes())
    client.edit("project_open", path=str(upper), discard_unsaved=True)
    rig.finish_contours(client, ids, sleeve_ease)
    follow_thought_pitch(client)
    refine_eye_blink(client)
    meta = json.loads(rig.BASE_META.read_bytes())
    before = meta["before_atlas"]
    face_ord = meta.get("face_ord", 420)

    layers = {
        **spec,
        "ListeningEar": dict(file="ListeningEar.png", x=911, y=419, w=94, h=132, order=66, pivot=[966, 534]),
    }
    layers["ElbowShadeL"] = dict(rig.PARTS["ForearmSideL"], file="ElbowShadeL.png", order=876)
    shutil.copyfile(rig.ENV_DIR / "ForearmSideL.png", rig.ENV_DIR / "ElbowShadeL.png")
    client.edit("layer_import_images", paths=[str(rig.ENV_DIR / p["file"]) for p in layers.values()])

    # Replace Torso with Jacket (armhole-clipped), do NOT overwrite SharedSkinContinuous with HeadNeck.png!
    client.edit("layer_replace_image", layer_id=rig.find_layer_id(client, "Torso"),
                path=str(rig.ENV_DIR / "Jacket.png"), rebuild_mesh=False)

    orders = {
        "UpperArmL": 3,
        "UpperArmR": 4,
        "HairBack": 5,
        "Neck": 6,
        "Torso": 8,
        "EarringL": 63,
        "EarringR": 63,
        "HairSideL": 64,
        "HairSideR": 65,
        "ListeningEar": 66,
        "HairFront": 68,
    }
    for name, part in layers.items():
        hits = client.call("workspace_inspect", {"scope": "objects", "query": name, "limit": 64})[0]["items"]
        mesh = next(h["target"] for h in hits if h["name"] == name and h["target"].startswith("mesh:"))
        ids[name] = mesh.removeprefix("mesh:")
        layer = rig.find_layer_id(client, name)
        client.edit("layer_set_canvas_rect", layer_id=layer,
                    rect={"left": part["x"] - 600, "top": part["y"], "width": part["w"], "height": part["h"]})
        client.edit("layer_replace_image", layer_id=layer, path=str(root / "parts" / part["file"]), rebuild_mesh=False)
        orders[name] = part["order"]
        print("Registered", name, mesh, part["pivot"], flush=True)

    bind_listening_ear(client, ids["ListeningEar"])
    orders["ForearmSideL"] = 875
    orders["SkirtHem"] = 9
    bind_elbow_light(client, ids)
    support_cast(client, ids)
    orders.update({k: 10 for k in ids if k.startswith("Cast")})
    # Re-pin exact front-to-back v3 head/hair/neck/torso layering
    # (ArtMeshFace draw_order 0.0 -> 20.0 is patched cleanly post-preserve_face so its 671-vertex v11 mesh stays 100% intact!)
    orders["HairBack"] = 5
    orders["Neck"] = 6
    orders["Torso"] = 8
    orders["EarringL"] = 63
    orders["EarringR"] = 63
    orders["HairSideL"] = 64
    orders["HairSideR"] = 65
    orders["ListeningEar"] = 66
    orders["HairFront"] = 68
    client.edit("rig_edit_structure", edits=[
        {"action": "static", "kind": "mesh", "id": ids[name], "draw_order": order}
        for name, order in orders.items() if name in ids])

    weight = "ParamWeightShift"
    client.edit("parameter_create", parameter_id=weight, name="Stance balance", min=-1, max=1, default=0)
    hem = "mesh:" + ids["SkirtHem"]
    topo = client.call("mesh_get_topology", {"target": hem, "limit": 4096})[0]
    low = min(y for _, x, y in topo["items"])
    keys, defs = [], []
    for value in (-1, 0, 1):
        key = {weight: value}
        keys.append({"op": "seed", "target": hem, "key": key})
        if value:
            defs.extend(g2.offset_surface(hem, key, topo,
                lambda x, y: (19 * value * g2.smoothstep(200, 645, y - low), 0)))
    rig.apply_batched(client, "keyform_apply", keys)
    rig.apply_batched(client, "rig_deform", defs, 48)

    for side, sign in (("Right", 1), ("Left", -1)):
        bones = ["Hip", "Knee", "Ankle"]
        parts = [n + side[0] for n in ("Thigh", "Calf", "Shoe")]
        names = [b + "Rot_" + side for b in bones]
        params = ["ParamLeg" + side + b for b in bones]
        pivots = [spec[n]["pivot"] for n in parts]
        for n, b, pid, part, (x, y), limit in zip(names, bones, params, parts, pivots, [5, 8, 10]):
            client.edit("parameter_create", parameter_id=pid, name=side + " " + b, min=0, max=limit, default=0)
            client.edit("canvas_rotation", id=n, name=n, meshes=[ids[part]], add_to="parent_of_selected",
                        origin=[x - 600, y], angle=0, preservePose=True)
        client.edit("rig_edit_structure", edits=[
            {"action": "move", "kind": "rotation", "id": names[i], "parent_id": names[i - 1], "space": "local"}
            for i in (1, 2)])
        keys = []
        for i, limit in enumerate([5, 8, 10]):
            for value, w in product([0, limit], [-1, -.5, 0, .5, 1]):
                key = {params[i]: value, weight: w}
                target = "rotation:" + names[i]
                dx = pivots[2][0] - pivots[1][0]
                dy = pivots[2][1] - pivots[1][1]
                lean = math.atan2(dx, dy) - math.atan2(dx - 22 * w, dy)
                angle = sign * value + [0, math.degrees(lean), -math.degrees(lean)][i]
                geo = {"angle": angle, "scale": 1}
                if i == 0:
                    geo.update(originX=pivots[0][0] - 600 + 22 * w, originY=pivots[0][1])
                if i == 1:
                    geo.update(originX=pivots[1][0] - pivots[0][0], originY=pivots[1][1] - pivots[0][1])
                if i == 2:
                    geo.update(originX=(dx - 22 * w) * math.cos(lean) + dy * math.sin(lean),
                               originY=dy * math.cos(lean) - (dx - 22 * w) * math.sin(lean))
                keys.extend([{"op": "seed", "target": target, "key": key},
                             {"op": "set", "target": target, "key": key, "geometry": geo}])
        rig.apply_batched(client, "keyform_apply", keys)
        print("Bound", names, flush=True)

    client.edit("project_save_as", path=str(draft))
    (root / "candidate-ids.json").write_text(json.dumps(ids, indent=2) + "\n")
    return {"before": before, "after": client.call("atlas_get")[0]}


def patch_mesh_draw_order(project_path: Path, mesh_id: str = "ArtMeshFace", new_order: float = 20.0):
    """Surgically patch ONLY the 4-byte float32 draw_order of a preserved v11 PRIO mesh in place."""
    with zipfile.ZipFile(project_path, "r") as zin:
        rev_name, = [n for n in zin.namelist() if n.startswith("rig/revisions/")]
        rig_json = json.loads(zin.read(rev_name))
        manifest = json.loads(zin.read("manifest.json"))
        old_hash = None
        patched_bytes = None
        for h in rig_json["meshes"]:
            obj_name = f"rig/objects/{h}.bin"
            d = zin.read(obj_name)
            sl = struct.unpack_from(">I", d, 12)[0]
            mid = d[16:16 + sl].decode("utf-8")
            if mid == mesh_id:
                idx = d.rfind(b"art-0/artwork:")
                assert idx >= 45, f"Missing artwork marker in {mesh_id}"
                old_ord = struct.unpack_from(">f", d, idx - 45)[0]
                assert old_ord == 0.0, f"Expected {mesh_id} draw_order == 0.0, got {old_ord}"
                buf = bytearray(d)
                struct.pack_into(">f", buf, idx - 45, float(new_order))
                old_hash = h
                patched_bytes = bytes(buf)
                break
        assert old_hash is not None and patched_bytes is not None, f"{mesh_id} not found in {project_path}"
        new_hash = hashlib.sha256(patched_bytes).hexdigest()
        rig_json["meshes"] = [new_hash if h == old_hash else h for h in rig_json["meshes"]]
        new_rev_bytes = json.dumps(rig_json, separators=(",", ":")).encode("utf-8")
        old_obj_path = f"rig/objects/{old_hash}.bin"
        new_obj_path = f"rig/objects/{new_hash}.bin"
        # Keep old_obj_path in archive because history/revisions/*.json & document payloads reference it!
        manifest["files"][new_obj_path] = new_hash
        manifest["files"][rev_name] = hashlib.sha256(new_rev_bytes).hexdigest()
        new_manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")

        staged = project_path.with_suffix(".psd2live.tmp")
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as zout:
            for name in zin.namelist():
                if name in (rev_name, "manifest.json"):
                    continue
                zout.writestr(name, zin.read(name))
            zout.writestr(new_obj_path, patched_bytes)
            zout.writestr(rev_name, new_rev_bytes)
            zout.writestr("manifest.json", new_manifest_bytes)
    staged.replace(project_path)
    print(f"Patched {mesh_id} draw_order 0.0 -> {new_order} ({old_hash[:10]} -> {new_hash[:10]})", flush=True)


def run_legs_build_and_export():
    with g2.package.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != g2.source_sha:
            raise RuntimeError("Unexpected Linux package SHA-256")
    # Build + preserve_face(edited_meshes=()) + atomic patch_mesh_draw_order + -Xmx6g export
    with tempfile.TemporaryDirectory(prefix="psd2live-v3legs-") as temp:
        work = Path(temp)
        subprocess.run(["tar", "-xf", str(g2.package), "-C", temp], check=True)
        config = work / "PSD2Live/lib/app/PSD2Live.cfg"
        config.write_text(config.read_text().replace("-XX:MaxRAMPercentage=50", "-Xmx6g"))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        token = secrets.token_hex(32)
        cmd = [str(work / "PSD2Live/bin/PSD2Live"), "mcp", "--port", str(port),
               "--token", token, "--store", str(work / "store")]
        log_path = work / "tool.log"
        with log_path.open("wb") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(80):
                    if proc.poll() is not None:
                        raise RuntimeError(log_path.read_text(errors="replace").replace(token, "[redacted]"))
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=1):
                            break
                    except OSError:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Linux rig service did not start")
                draft = work / "legs-draft.psd2live"
                with g2.Client(endpoint=f"http://127.0.0.1:{port}/mcp", token=token) as client:
                    if sys.argv[1:] == ["--export"]:
                        g2.export(client, rig.PROJECT, rig.OUTPUT)
                        return
                    atlas = build(client, draft)
                    with tempfile.TemporaryDirectory(dir=rig.PROJECT.parent) as staged:
                        ready = Path(staged) / rig.PROJECT.name
                        g2.preserve_face(g2.base, draft, ready, EYE_BLINK_MESHES, atlas)
                        ready.replace(rig.PROJECT)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    patch_mesh_draw_order(rig.PROJECT, "ArtMeshFace", 20.0)
    (root / "candidate-ids.json").replace(lookup)
    subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--export"], check=True)


if __name__ == "__main__":
    run_legs_build_and_export()
