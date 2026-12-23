"""Build Sophia Live2D v2 Anatomy Rig with true 3-level hierarchical Rotation Deformers on WSL2.

Architecture:
  - Preserves all 20 approved v11 face ArtMeshes & head deformers (bit-exact via preserve_face).
  - Replaces SharedSkinContinuous pixels with spotless SharedSkinV2.png (rebuild_mesh=False).
  - Adds MouthThink + MouthThinkMask via MouthThinkGroup rotation deformer parented to v11 head/mouth deformer.
  - Adds Torso (drawOrder 0) and symmetric Left/Right 3-level Rotation Deformer arm chains:
        ShoulderShift_{Side} -> ShoulderRot_{Side} -> UpperArm{Side}
                                                   -> ElbowRot_{Side} -> ForearmSide{Side}, ElbowInk{Side},
                                                                         ForearmOpenFront/Back (Right),
                                                                         WristRot_{Side} -> Hand*
  - Caches imported layer base in authoring/v2-anatomy/v2-imported-base.psd2live (hash-validated)
    so subsequent rig/keyform iterations skip the ~3 min image import phase and complete in ~45s!

Run from prototypes/live2d_character_lab:
  wsl.exe -d Ubuntu-24.04 --user nobody --exec env PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-anatomy.py
"""
import math
import hashlib
import shutil
import json
import sys
import time
from importlib import import_module
from itertools import product
from pathlib import Path

g2 = import_module("rig-gesture-g2a")
LAB = g2.lab
V2_DIR = LAB / "authoring/v2-anatomy"
PARTS_DIR = V2_DIR / "parts"
ENV_DIR = LAB / ".cache/v2-anatomy-envelopes"
BASE_CACHE = V2_DIR / "v2-imported-base.psd2live"
BASE_META = V2_DIR / "v2-imported-base.json"
PROJECT = V2_DIR / "governess-v2-anatomy.psd2live"
OUTPUT = LAB / "models/v2-anatomy"

BUNDLE = json.loads((V2_DIR / "parts-spec.json").read_text(encoding="utf-8"))
ANAT = BUNDLE["anatomy"]
PARTS = BUNDLE["parts"]

CANVAS_OX = 600.0
L_UPPER = float(ANAT["l_upper"])
L_FOREARM = float(ANAT["l_forearm"])
CAP_R = float(ANAT["cap_r"])
FOREARM_BLUE_LEN = float(ANAT["forearm_blue_len"])

RIGHT_HANDS = ["Hand01", "Hand03", "Hand05", "Hand08", "Hand09", "Hand11", "Hand13", "Hand14", "Hand15"]
LEFT_HANDS = ["Hand02", "Hand04", "Hand07", "Hand10", "Hand12"]
ENVELOPE_PARTS = {"UpperArmR", "UpperArmL", "ForearmSideR", "ForearmSideL", "ForearmOpenFrontR", "ForearmOpenBackR"}

# Project the actual animated silhouettes onto the jacket and dress.
# Offsets are in the parent's local frame, measured at the contact pose.
CAST = {"ForearmSideL": (26,-4), "ForearmSideR": (-18,-10),
        "ForearmOpenFrontR": (-19,-11), "Hand01": (-12,17),
        "Hand02": (17,9), "Hand05": (-20,-14), "Hand07": (10,-18),
        "Hand08": (-18,-25), "Hand09": (-12,-8), "Hand10": (22,-3),
        "Hand11": (-16,-24), "Hand12": (25,-5), "Hand13": (-15,-15),
        "Hand14": (-14,-12), "Hand15": (-14,-12)}
for source, (dx,dy) in CAST.items():
    origin = PARTS[source]
    name = "Cast" + source
    PARTS[name] = dict(origin, file=name + ".png", x=origin["x"] + dx, y=origin["y"] + dy, order=1)
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PARTS_DIR / origin["file"], ENV_DIR / PARTS[name]["file"])


def texture(name):
    return (ENV_DIR if name.startswith("Cast") else PARTS_DIR) / PARTS[name]["file"]


def compute_parts_digest():
    h = hashlib.sha256()
    # Pose tuning is independent of atlas placement and mesh topology.
    h.update(json.dumps(PARTS, sort_keys=True).encode())
    h.update(hashlib.sha256(g2.base.read_bytes()).digest())
    h.update((PARTS_DIR / "SharedSkinV2.png").read_bytes())
    for name in sorted(PARTS):
        h.update(name.encode())
        h.update(texture(name).read_bytes())
    return h.hexdigest()


def find_layer_id(client, name):
    items = client.call("workspace_inspect", {"scope": "layers", "query": name, "limit": 64})[0]["items"]
    return next(x["id"] for x in items if x["name"] == name)


def axial_shaft_offset(y_canvas, top_y, shaft_start, shaft_end, scale):
    """Exact 1D axial foreshortening along local Y: preserves circular caps & cuff, shortens ONLY shaft!"""
    delta_total = (shaft_end - shaft_start) * (scale - 1.0)
    y_local = y_canvas - top_y
    if y_local <= shaft_start:
        return 0.0
    if y_local >= shaft_end:
        return delta_total
    t = (y_local - shaft_start) / max(1.0, shaft_end - shaft_start)
    return delta_total * t


def apply_batched(client, op, changes, batch_size=80):
    for i in range(0, len(changes), batch_size):
        client.edit(op, changes=changes[i:i + batch_size])


def load_or_build_imported_base(client):
    """Load hash-validated cached imported base (.psd2live) or build & cache it from v11."""
    digest = compute_parts_digest()
    if BASE_CACHE.exists() and BASE_META.exists():
        meta = json.loads(BASE_META.read_text(encoding="utf-8"))
        if meta.get("digest") == digest:
            t0 = time.perf_counter()
            client.edit("project_open", path=str(BASE_CACHE), discard_unsaved=True)
            print(f"Loaded cached v2 imported base in {time.perf_counter()-t0:.1f}s!", flush=True)
            return meta["before_atlas"], meta["meshes"], meta["mouth_parent"], meta["mouth_close_order"]

    client.edit("project_open", path=str(g2.base), discard_unsaved=True)
    before = client.call("atlas_get")[0]

    # Replace SharedSkinContinuous pixels cleanly (keep v11 mesh topology 100% untouched!)
    client.edit(
        "layer_replace_image",
        layer_id=find_layer_id(client, "SharedSkinContinuous"),
        path=str(PARTS_DIR / "SharedSkinV2.png"),
        rebuild_mesh=False,
    )

    # Read exact v11 ArtMeshMouthClose & ArtMeshMouthOpen parent & static drawOrder!
    face_objs = client.call("workspace_inspect", {"scope": "objects", "query": "Mouth", "limit": 32})[0]["items"]
    mouth_close_obj = next(x for x in face_objs if x["target"] == "mesh:ArtMeshMouthClose")
    mouth_parent = mouth_close_obj.get("parentId") or "DeformFaceNinePose"
    mouth_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshMouthClose"})[0]
    open_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshMouthOpen"})[0]
    mc_ord = int((mouth_detail.get("static") or {}).get("draw_order", mouth_detail.get("drawOrder", 850)))
    mo_ord = int((open_detail.get("static") or {}).get("draw_order", open_detail.get("drawOrder", 850)))
    # Also check ArtMeshFaceDetail (LowerLip) drawOrder so MouthThinkMask cleanly covers both closed mouth & lower lip shadow!
    lip_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshFaceDetail"})[0]
    lip_ord = int((lip_detail.get("static") or {}).get("draw_order", lip_detail.get("drawOrder", 850)))
    mouth_close_order = max(mc_ord, mo_ord, lip_ord)
    print(f"v11 Mouth orders: close={mc_ord} open={mo_ord} lowerLip={lip_ord} -> base={mouth_close_order} parent={mouth_parent}", flush=True)

    # Batch-import all 22 parts in ONE call
    part_names = list(PARTS.keys())
    t0 = time.perf_counter()
    import_paths = [
        str(ENV_DIR / PARTS[name]["file"] if name in ENVELOPE_PARTS else texture(name))
        for name in part_names
    ]
    print(f"Batch importing {len(part_names)} parts ({len(ENVELOPE_PARTS)} envelopes + {len(part_names)-len(ENVELOPE_PARTS)} direct PNGs)...", flush=True)
    client.edit("layer_import_images", paths=import_paths)
    print(f"Batch import finished in {time.perf_counter()-t0:.1f}s!", flush=True)

    all_layers = client.call("workspace_inspect", {"scope": "layers", "limit": 64})[0]["items"]
    layer_by_name = {x["name"]: x["id"] for x in all_layers}
    all_objs = client.call("workspace_inspect", {"scope": "objects", "limit": 64})[0]["items"]
    mesh_by_name = {x["name"]: x["target"] for x in all_objs if x["target"].startswith("mesh:")}
    for name in part_names:
        if name not in mesh_by_name:
            hits = client.call("workspace_inspect", {"scope":"objects","query":name,"limit":64})[0]["items"]
            mesh_by_name[name] = next(x["target"] for x in hits if x["name"]==name and x["target"].startswith("mesh:"))
        if name not in layer_by_name:
            layer_by_name[name] = find_layer_id(client,name)

    meshes = {}
    order_edits = []
    for name in part_names:
        part = PARTS[name]
        mesh = mesh_by_name[name]
        lid = layer_by_name[name]
        meshes[name] = mesh
        rect = {
            "left": part["x"] - CANVAS_OX,
            "top": float(part["y"]),
            "width": float(part["w"]),
            "height": float(part["h"]),
        }
        ts = time.perf_counter()
        client.edit("layer_set_canvas_rect", layer_id=lid, rect=rect)
        if name in ENVELOPE_PARTS:
            client.edit(
                "layer_replace_image",
                layer_id=lid,
                path=str(PARTS_DIR / part["file"]),
                rebuild_mesh=False,
            )
        ord_val = part["order"]
        if name == "MouthThinkMask":
            ord_val = min(990, mouth_close_order + 1)
        elif name == "MouthThink":
            ord_val = min(991, mouth_close_order + 2)
        order_edits.append({
            "action": "static", "kind": "mesh",
            "id": mesh.removeprefix("mesh:"), "draw_order": ord_val,
        })
        print(f"Configured {name:18s} -> {mesh} order={ord_val} ({time.perf_counter()-ts:.1f}s)", flush=True)

    client.edit("rig_edit_structure", edits=order_edits)
    client.edit("project_save_as", path=str(BASE_CACHE))
    BASE_META.write_text(json.dumps({
        "digest": digest,
        "before_atlas": before,
        "meshes": meshes,
        "mouth_parent": mouth_parent,
        "mouth_close_order": mouth_close_order,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Cached imported base to {BASE_CACHE.name}!", flush=True)
    return before, meshes, mouth_parent, mouth_close_order


# MCP origin in the trimmed hand, direction of the fingers, proximal length,
# flexion at MCP and PIP (degrees), thumb side and separation from the axis.
# The last two fields keep the opposing thumb outside the curled finger fan.
FLEX = {
    "Hand01": (90, 349, 0, 39, 16, 18, 1, 52),
    "Hand02": (126, 302, -13, 61, 33, 29, 0, 0),
    "Hand03": (145, 277, -18, 65, 31, 29, -1, 42),
    "Hand04": (89, 309, 9, 75, 34, 30, -1, 35),
    "Hand05": (87, 308, 0, 40, 15, 16, -1, 38),
    "Hand07": (102, 245, 0, 51, 15, 16, 1, 42),
    "Hand08": (85, 349, -17, 57, 39, 33, -1, 23),
    "Hand09": (86, 300, 28, 63, 25, 22, 1, 60),
    "Hand10": (112, 246, -5, 27, 17, 16, 1, 38),
    "Hand11": (143, 213, -44, 76, 19, 17, -1, 49),
    "Hand12": (53, 220, -25, 46, 23, 20, 1, 34),
    "Hand13": (110, 329, -18, 61, 28, 28, -1, 43),
    "Hand14": (105, 307, 15, 54, 18, 15, 1, 38),
    "Hand15": (47, 318, 0, 71, 15, 11, 0, 0),
}


def finger_delta(name, x, y, amount):
    # Orthographic projection of two rigid segments rotating into depth.
    # Preserve the transverse spacing, palm, wrist and cuff insertion.
    mx, my, angle, length, mcp, pip, thumb, margin = FLEX[name]
    wx, wy = PARTS[name]["wrist_local"]
    across, along = g2.turned((x + wx - mx, y + wy - my), -angle)
    if along <= 0:
        return 0, 0
    weight = 1 - g2.smoothstep(margin, margin + 24, thumb * across) if thumb else 1
    a = math.radians(amount * mcp)
    b = math.radians(amount * (mcp + pip))
    shorten = min(along, length) * (1 - math.cos(a)) + max(0, along - length) * (1 - math.cos(b))
    # Small adduction as the fingers close. The thumb keeps its own silhouette.
    return g2.turned((-0.075 * across * amount * weight * g2.smoothstep(0, 95, along),
                      -shorten * weight), angle)


# Roll, pitch and yaw in degrees when the hand turns edge-on to change grip.
TURN = {
    "Hand01": (32, 27, 6), "Hand02": (32, 37, 0), "Hand03": (43, 20, 9),
    "Hand04": (32, 40, -3), "Hand05": (29, 23, 0), "Hand07": (35, 20, -4),
    "Hand08": (35, 21, 3), "Hand09": (67, 21, -13), "Hand10": (12, 0, 0),
    "Hand11": (40, 13, 14), "Hand12": (10, 0, 1),
    # The fingers emerge towards the camera before spreading sideways.
    # Share the foreshortening between finger pitch and palm roll.
    "Hand13": (43, 31, 9), "Hand14": (43, 20, -5), "Hand15": (6, 30, 0),
}

# Register each drawing ONCE in its own wrist frame. The open hand target
# is ~274 px, with a ~128 px metacarpal span (376 px forearm). Offsets
# account for wrist skin included in the cutouts, not finger extension.
# The partly hidden fingers of the two supporting hands stay foreshortened.
# Values: transverse calibration, axial calibration, carpal offset in px.
PALM_BIND = {
    "Hand01": (.96, .97, -34), "Hand02": (1, 1.01, 0),
    "Hand04": (1, .94, -39), "Hand05": (1, .985, -12),
    "Hand07": (.94, .97, 0), "Hand08": (.94, .955, -9),
    "Hand09": (.97, .99, 0), "Hand10": (1.035, 1.06, 11),
    "Hand11": (1.035, 1, 0), "Hand12": (1.11, 1.09, 14),
    "Hand14": (.96, .98, 0), "Hand15": (1.15, .965, 0),
}


# All hand textures also contain a length of bare forearm. Its proximal
# edge must stay seated under the cuff as the palm rotates around the wrist.
WRIST_KEYS = (-45, -18, 0, 18, 45)
# Lateral offset of the skin centerline at the proximal end of each crop.
SKIN_CENTER = {"Hand04":-8, "Hand05":-4, "Hand07":6, "Hand10":5,
               "Hand12":2, "Hand13":-5, "Hand14":9}


def grip_delta(name, x, y, amount, wrist=0):
    # Bound the full key by the safe projection measured on the exported
    # finger triangles, including Hand09's narrow web between fingers.
    if name == "Hand09":
        amount *= .88
    dx, dy = finger_delta(name, x, y, amount)
    roll, pitch, yaw = TURN[name]
    # First half of the control isolates finger flexion for speech accents.
    # Fade out wrist roll at the carpus. Keep the bare forearm in its sleeve.
    turn = g2.smoothstep(.5, 1, amount)
    u = turn * g2.smoothstep(0, 92, y)
    px, py = g2.turned((x + dx, y + dy), yaw * u)
    px *= math.cos(math.radians(roll * u))
    # Edge-on Hand15 is only used between two inclined views. Keep that
    # inclination through the roll, otherwise the fingertips telescope
    # towards the viewer at both ends of the short edge pose.
    inclination = pitch if name == "Hand15" else pitch * turn
    py = py * math.cos(math.radians(inclination)) if y > 0 else y + dy
    if name == "Hand03":
        # Open the thumb towards the earring around its basal joint.
        thumb = (1 - g2.smoothstep(17, 44, x)) * g2.smoothstep(78, 124, y)
        px, py = g2.turned((px, py-91), 9 * thumb)
        py += 91
        # The listening palm inclines outwards while the skin inside the
        # cuff stays on the forearm axis. Blend only across the carpus.
        px, py = g2.turned((px, py), -11.5 * g2.smoothstep(-30, 49, y))
        # Keep the trimmed end of the forearm underneath the front lip
        # even when the open cuff slides towards the elbow. No change to
        # the carpus, palm or joints. Apply at hidden keys for registration.
        tuck = 1 - g2.smoothstep(-175, -45, y)
        px += .13 * x * tuck
        py -= 33 * tuck
    if y < -20:
        # Leave a rigid band on the carpal side. Ease the bend over a
        # longer distance at extreme angles to avoid folding the web.
        seated = g2.smoothstep(20, 83 + .85 * abs(wrist), -y)
        px -= SKIN_CENTER.get(name, 0) * g2.smoothstep(28, 119, -y)
        px, py = g2.turned((px, py), -wrist * seated)
    if name in PALM_BIND and y > 0:
        width, length, shift = PALM_BIND[name]
        # Preserve the wrist band and the finger fan. Place the offset
        # in the transition from the wrist crease to the knuckle line.
        px *= 1 + (width - 1) * g2.smoothstep(0, 70, y)
        py = py * length + shift * g2.smoothstep(0, 128, y)
    if name == "Hand15" and y > 0:
        # The thin edge of the palm turns through the camera plane.
        # Project its elliptical section from an oblique view to edge-on.
        # Do not widen the wrist insertion or lengthen the fingers.
        theta = math.radians(40 * (1 - turn))
        span = math.hypot(math.cos(theta), 1.95 * math.sin(theta))
        px *= 1 + (span - 1) * g2.smoothstep(0, 72, y)
    return px - x, py - y


def listen_turn(x, h):
    """Source pixels relative to center front and the top of the neck."""
    # At the ear pose the front plackets move about 60 px, the side seams
    # only 20-30 px. Project the fabric around the ribs and hold the nape
    # and the join with the stationary skirt at their original coordinates.
    turn = g2.smoothstep(0, 272, h) * (1 - g2.smoothstep(798, 1030, h))
    side = g2.smoothstep(106, 257, abs(x))
    flank = 26 if x < 0 else 24 - 18*g2.smoothstep(420, 795, h)
    dx = -(61 + 3*x/160) * (1-side) - flank*side
    # The waistline tilts slightly and the near hem hangs lower.
    dy = 4 + 7*g2.smoothstep(450, 799, h) + 4*x/260
    return dx*turn, dy*turn


def bind_torso(client, mesh):
    client.edit("parameter_create",parameter_id="ParamTorsoTurn",name="Listening turn",
                min=0,max=1,default=0)
    topo = client.call("mesh_get_topology", {"target": mesh, "limit": 4096})[0]
    left = min(x for _, x, _ in topo["items"])
    top = min(y for _, _, y in topo["items"])
    def expand(x, y):
        h = y - top
        rib = g2.smoothstep(30, 210, h) * (1 - g2.smoothstep(310, 570, h))
        return (x - left - 330) * .014 * rib, -4.6 * rib
    keys, defs = [], []
    for breath,turn in product((0,1),repeat=2):
        key = {"ParamBreath":breath, "ParamTorsoTurn":turn}
        keys.append({"op":"seed","target":mesh,"key":key})
        def project(x,y):
            bx,by = expand(x,y)
            tx,ty = listen_turn(x-left-330, y-top)
            return breath*bx+turn*tx, breath*by+turn*ty
        if breath or turn:
            defs.extend(g2.offset_surface(mesh,key,topo,project))
    apply_batched(client, "keyform_apply", keys)
    assert defs
    apply_batched(client, "rig_deform", defs, batch_size=48)


def elbow_keys(suf):
    # Arm angles have opposite signs on the two sides. No change to
    # hanging sleeves, the clasp, or the arm supporting the other elbow.
    return (-195,-178,-151,-94,0,195) if suf=="R" else (-195,0,94,151,178,195)


def elbow_drape(x, y, suf, angle, turn):
    # Work in the local frame of the forearm. Shape the cloth over the
    # olecranon, keeping the two shaft edges tangent through the joint.
    sign = 1 if suf=="R" else -1
    bend = -sign*angle
    if bend <= 94 or y >= 24:
        return 0,0
    lift = min(1,(bend-94)/57)
    oblique = max(0,min(1,(178-bend)/27))
    # Linear pull at the tip, quadratic release at the forearm.
    q = (-y if y < -24 else (24-y)**2/96) / CAP_R
    offset = oblique * (7 if suf=="R" else 11)
    # Pinch just the bottom of the raised elbow. Carry the same deformation
    # through the cloth, outline and cast shadow, clear of the pivot.
    point = lift * (1-turn) * (1-g2.smoothstep(-68, -8, y)) if suf=="R" else 0
    return (-lift*q*(.375*x+sign*offset) - .18*x*point,
            -lift*q*(13+21*oblique+4*turn) - 6*point)


def sleeve_profile(x, y, suf, slide=0, angle=0, turn=0):
    bulge = 1-g2.smoothstep(12,246,y)
    outer = -1 if suf=="R" else 1
    # Let the hem flare away from the wrist on the supporting sleeve.
    flare = .13*g2.smoothstep(115, 246, y) if suf=="L" else 0
    # A pushed-up left cuff hangs below the forearm when it supports
    # the elbow. Keep the elbow cap, inner crease and wrist anchor fixed.
    drape = max(0, -slide/45)*g2.smoothstep(30, 211, y) if suf=="L" else 0
    tx,ty = elbow_drape(x,y,suf,angle,turn)
    return (tx + x*(.066+.18*bulge+flare)+outer*5*bulge + drape*(16+.26*x),
            ty - 7*(1-g2.smoothstep(-12,95,y)) - drape*.075*x)


def left_sleeve(x, y, depth, slide, angle, top):
    dx, dy = sleeve_profile(x, y, "L", slide, angle)
    scale = max(.45, 1-.35*depth+slide/FOREARM_BLUE_LEN)
    return dx, dy+axial_shaft_offset(y, top, CAP_R, CAP_R+FOREARM_BLUE_LEN, scale)


def cast_shift(source, slide):
    # The garment receives a shorter shadow where the forearm rests
    # against the waist. Coordinates are relative to the forearm.
    if source == "ForearmSideL":
        return -14 * max(0, -slide/45), 0
    return {"Hand10": (-12, 2), "Hand12": (-14, 3)}.get(source, (0, 0))


def listening_sleeve(x, y, turn):
    # At the raised elbow the cloth falls below the olecranon, with a
    # tucked inner edge. The cuff and the skeletal pivot stay in place.
    tip = 1 - g2.smoothstep(-69, 16, y)
    fold = 1 - g2.smoothstep(0, 148, y)
    return (turn * (-18 * fold + 4 * tip + .09 * x * fold),
            turn * (-29 * tip - 5 * fold - .10 * x * fold))


def right_sleeve(x, y, depth, slide, opening, turn, angle):
    # The same fabric runs all the way from the olecranon to the lip.
    # Project the band separately from the blue cloth. Its centre moves
    # from 301 to 223, while the sides wrap around the back of the wrist.
    dx, dy = sleeve_profile(x, y, "R", angle=angle, turn=turn)
    tx, ty = listening_sleeve(x, y, turn)
    shaft = 168 if opening else FOREARM_BLUE_LEN
    travel = max(-.55 * shaft, slide - .35 * depth * shaft)
    dy += min(1, max(0, y / FOREARM_BLUE_LEN)) * (shaft - FOREARM_BLUE_LEN + travel)
    if opening:
        flare = g2.smoothstep(20, 236, y)
        dx += .265 * x * flare
        dy += 30 * (x/52)**2 * g2.smoothstep(106, 282, y)
        dy -= 22 * max(0, y-FOREARM_BLUE_LEN)/77
    return dx+tx, dy+ty


def lining(x, y, depth, slide, opening):
    # Fold the lining inside the band. Its draw order stays behind the
    # skin throughout the turn. Only the exposed crescent can be seen.
    if not opening:
        travel = slide - .35 * depth * FOREARM_BLUE_LEN
        return -.20*x, travel + 272 + .54*(y-246) - y
    travel = max(-.55 * 168, slide - .35 * depth * 168)
    return .035*x, travel - 4 + 5*(x/69)**2


def finish_contours(client, ids, left_ease=None):
    """Register the ink from the earlier arm checkpoint on the new sleeve edge."""
    for side in ("Right","Left"):
        for piece, angles in (("ElbowInk",(-195,-42,-15,0,15,42,195)),
                              ("ElbowTip",(-195,-140,-92,0,92,140,195)),
                              ("ElbowFold",(-195,-135,-105,-50,-20,0,20,50,105,135,195))):
            if piece != "ElbowFold":
                angles = sorted(set(angles).union(elbow_keys(side[0])))
            mesh="mesh:"+ids[piece+side[0]]
            topo=client.call("mesh_get_topology",{"target":mesh,"limit":4096})[0]
            defs=[]
            for angle, turn in product(angles, (0,1) if side=="Right" else (0,)):
                key={"ParamArm"+side+"ElbowAngle":angle}
                if side=="Right":
                    key["ParamTorsoTurn"]=turn
                def contour(x,y):
                    if piece != "ElbowFold":
                        # Continue the existing outer ink over the exposed
                        # arc on a bent left elbow. A polar stretch keeps its
                        # thickness, and gives way to ElbowTipL on chin lift.
                        u,v = x,y
                        if side=="Left" and piece=="ElbowInk" and angle>0:
                            wrap = min(1, angle/42, max(0,(151-angle)/57))
                            theta = math.atan2(-y,x)
                            if theta>0:
                                radius = math.hypot(x,y)
                                theta *= 1 + .58*wrap
                                u,v = radius*math.cos(theta), -radius*math.sin(theta)
                        dx,dy = sleeve_profile(u,v,side[0],angle=angle,turn=turn)
                        if side=="Left" and left_ease:
                            dx += left_ease(u, v, angle)
                        tx,ty = listening_sleeve(u,v,turn)
                        return dx+tx+u-x,dy+ty+v-y
                    # The fold connects across the cubital fossa. Its axis
                    # follows the bisector as the forearm crosses the torso.
                    sign=1 if side=="Left" else -1
                    xx,yy=g2.turned(((x+sign*37)*1.42,(y+7)*1.25),-angle*.72)
                    return xx-sign*53-x, yy+13-y
                defs.extend(g2.offset_surface(mesh,key,topo,contour))
            apply_batched(client,"rig_deform",defs,48)


def bind_cast(client, meshes, side, hands):
    prefix = "ParamArm"+side
    keys, offsets = [], []
    for source,(dx,dy) in CAST.items():
        if PARTS[source]["side"] != side.lower():
            continue
        target = meshes["Cast"+source]
        topo = client.call("mesh_get_topology", {"target":target, "limit":4096})[0]
        def seed(key, opacity):
            keys.extend([{"op":"seed","target":target,"key":key},
                         {"op":"set","target":target,"key":key,"channels":{"opacity":opacity}}])
        if source.startswith("Hand"):
            idx = hands.index(source)
            last = len(hands)-1
            stops = sorted({0,last,idx,*[idx+d for d in (-.51,-.49,.49,.51) if 0<=idx+d<=last]})
            curl = prefix+("IndexCurl" if source=="Hand08" else "Flex")
            for shape, grip, wrist in product(stops,(0,1),WRIST_KEYS):
                key={prefix+"HandShape":shape,curl:grip,prefix+"WristAngle":wrist}
                visible=abs(shape-idx)<.5
                seed(key,(.17-.075*grip) if visible else 0)
                if visible:
                    sx,sy = cast_shift(source, 0)
                    def palm_shadow(x,y):
                        tx,ty = grip_delta(source,x-dx,y-dy,grip,wrist)
                        return tx+sx,ty+sy
                    offsets.extend(g2.offset_surface(target,key,topo,palm_shadow))
        else:
            right = side=="Right"
            angles = (0,) if source=="ForearmOpenFrontR" else elbow_keys(side[0])
            for depth,slide,oc,turn,angle in product((0,1),(-45,0,70),(0,1) if right else (0,),
                                                    (0,1) if right else (0,),angles):
                key = {prefix+"ForearmDepth":depth, prefix+"CuffSlide":slide}
                if source!="ForearmOpenFrontR":
                    key[prefix+"ElbowAngle"]=angle
                if right:
                    key.update(ParamTorsoTurn=turn, ParamArmRightOpenCuff=oc)
                if source=="ForearmOpenFrontR":
                    seed(key,0)
                    continue
                seed(key,.16)
                def project(x,y):
                    x,y = x-dx,y-dy
                    if right:
                        return right_sleeve(x,y,depth,slide,oc,turn,angle)
                    tx,ty = sleeve_profile(x,y,"L",slide,angle)
                    sx,sy = cast_shift(source,slide)
                    length = FOREARM_BLUE_LEN
                    return tx+sx,ty+sy+axial_shaft_offset(y,-CAP_R,CAP_R,CAP_R+length,
                                                         max(.45,1-.35*depth+slide/length))
                offsets.extend(g2.offset_surface(target,key,topo,project))
    apply_batched(client,"keyform_apply",keys)
    apply_batched(client,"rig_deform",offsets,48)


def build(client, draft):
    before, meshes, mouth_parent, mouth_close_order = load_or_build_imported_base(client)
    client.edit("rig_edit_structure", edits=[
        {"action":"static", "kind":"mesh", "id":meshes["Cast"+n].removeprefix("mesh:"),
         "masked_by":[meshes["Torso"].removeprefix("mesh:")],
         "multiply_color":[.16,.16,.25]} for n in CAST])

    # 1. Create clean, orthogonal v2 anatomical parameters
    param_defs = [
        ("ParamArmRightFlex", "Right finger flexion", 0, 1, 0),
        ("ParamArmLeftFlex", "Left finger flexion", 0, 1, 0),
        ("ParamMouthThink", "Thinking closed mouth", 0, 1, 0),
        ("ParamArmRightOpenCuff", "Right open cuff", 0, 1, 0),
        ("ParamArmRightIndexCurl", "Right index curl", 0, 1, 0),
    ]
    for side in ("Right", "Left"):
        max_hand = len(RIGHT_HANDS) - 1 if side == "Right" else len(LEFT_HANDS) - 1
        param_defs.extend([
            (f"ParamArm{side}ShoulderX", f"{side} shoulder X", -25, 25, 0),
            (f"ParamArm{side}ShoulderY", f"{side} shoulder Y", -25, 25, 0),
            (f"ParamArm{side}UpperAngle", f"{side} upper arm angle", -45, 60, 0),
            (f"ParamArm{side}UpperDepth", f"{side} upper arm depth", 0, 1, 0),
            (f"ParamArm{side}ElbowAngle", f"{side} elbow angle", -195, 195, 0),
            (f"ParamArm{side}ForearmDepth", f"{side} forearm depth", 0, 1, 0),
            (f"ParamArm{side}CuffSlide", f"{side} cuff slide", -45, 70, 0),
            (f"ParamArm{side}WristAngle", f"{side} wrist angle", -45, 45, 0),
            (f"ParamArm{side}HandShape", f"{side} hand shape", 0, max_hand, 0),
        ])
    for pid, label, mn, mx, df in param_defs:
        client.edit("parameter_create", parameter_id=pid, name=label, min=mn, max=mx, default=df)

    bind_torso(client, meshes["Torso"])

    # 2. Wrap MouthThinkMask + MouthThink in a 2-level Root Rotation Deformer pair (MouthThinkXY -> MouthThinkTilt)
    # tracking exact measured v11 ArtMeshMouthClose displacement across AngleX (±6), AngleY (±4), HeadTilt (±6)!
    # (Avoids Warp-Deformer local-space distortion while keeping 100% sub-pixel head tracking!)
    mt_origin = [1111.6 - CANVAS_OX, 571.0]
    client.edit(
        "canvas_rotation",
        id="MouthThinkTilt", name="MouthThinkTilt",
        meshes=[meshes["MouthThinkMask"].removeprefix("mesh:"), meshes["MouthThink"].removeprefix("mesh:")],
        add_to="parent_of_selected", origin=mt_origin, angle=0, preservePose=True,
    )
    client.edit(
        "canvas_rotation",
        id="MouthThinkXY", name="MouthThinkXY",
        meshes=[],
        add_to="parent_of_deformer", deformer_id="MouthThinkTilt", origin=mt_origin, angle=0, preservePose=True,
    )
    # Key MouthThinkXY to ParamAngleX (-6, 0, +6) x ParamAngleY (-4, 0, +4)
    mt_rot_keys = []
    ax_map = {-6: (-9.70, 0.35), 0: (0.0, 0.0), 6: (9.74, 0.22)}
    ay_map = {-4: (0.04, 5.29), 0: (0.0, 0.0), 4: (-0.04, -5.30)}
    for ax, (dx_a, dy_a) in ax_map.items():
        for ay, (dx_b, dy_b) in ay_map.items():
            key = {"ParamAngleX": ax, "ParamAngleY": ay}
            mt_rot_keys.append({"op": "seed", "target": "rotation:MouthThinkXY", "key": key})
            mt_rot_keys.append({
                "op": "set", "target": "rotation:MouthThinkXY", "key": key,
                "geometry": {"originX": mt_origin[0] + dx_a + dx_b, "originY": mt_origin[1] + dy_a + dy_b, "angle": 0, "scale": 1},
            })
    # Key MouthThinkTilt (local origin (0,0) under MouthThinkXY) to ParamHeadTilt (-6, 0, +6)
    for tilt, (dx_t, dy_t, ang_t) in {
        -6: (-19.02, 1.26, -6.0),
        0: (0.0, 0.0, 0.0),
        6: (19.05, 0.73, 3.57),
    }.items():
        key = {"ParamHeadTilt": tilt}
        mt_rot_keys.append({"op": "seed", "target": "rotation:MouthThinkTilt", "key": key})
        mt_rot_keys.append({
            "op": "set", "target": "rotation:MouthThinkTilt", "key": key,
            "geometry": {"originX": dx_t, "originY": dy_t, "angle": ang_t, "scale": 1},
        })
    apply_batched(client, "keyform_apply", mt_rot_keys)

    mouth_keys = []
    for m_name in ("MouthThinkMask", "MouthThink"):
        target = meshes[m_name]
        for think_v in (0, 1):
            for open_v, op_scale in ((0.0, 1.0), (0.08, 0.5), (0.16, 0.0), (1.0, 0.0)):
                key = {"ParamMouthThink": think_v, "ParamMouthOpenY": open_v}
                mouth_keys.append({"op": "seed", "target": target, "key": key})
                mouth_keys.append({"op": "set", "target": target, "key": key,
                                   "channels": {"opacity": float(think_v) * op_scale}})
    apply_batched(client, "keyform_apply", mouth_keys)
    print(f"Bound MouthThinkXY -> MouthThinkTilt cleanly at root (order={mouth_close_order+1},{mouth_close_order+2})", flush=True)

    # 3. Build symmetric 3-level Hierarchical Rotation Deformer Arm Chains!
    for side in ("Right", "Left"):
        suf = "R" if side == "Right" else "L"
        hand_names = RIGHT_HANDS if side == "Right" else LEFT_HANDS

        p_sx = f"ParamArm{side}ShoulderX"
        p_sy = f"ParamArm{side}ShoulderY"
        p_ua = f"ParamArm{side}UpperAngle"
        p_ud = f"ParamArm{side}UpperDepth"
        p_ea = f"ParamArm{side}ElbowAngle"
        p_fd = f"ParamArm{side}ForearmDepth"
        p_cs = f"ParamArm{side}CuffSlide"
        p_wa = f"ParamArm{side}WristAngle"
        p_hs = f"ParamArm{side}HandShape"

        sx_s, sy_s = PARTS[f"UpperArm{suf}"]["pivot"]
        ex_s, ey_s = PARTS[f"ForearmSide{suf}"]["pivot"]
        wx_s, wy_s = PARTS[hand_names[0]]["pivot"]
        s_origin = [sx_s - CANVAS_OX, sy_s]
        e_origin = [ex_s - CANVAS_OX, ey_s]
        w_origin = [wx_s - CANVAS_OX, wy_s]

        upper_mid = meshes[f"UpperArm{suf}"].removeprefix("mesh:")
        forearm_mids = [
            meshes[f"ForearmSide{suf}"].removeprefix("mesh:"),
            meshes[f"ElbowInk{suf}"].removeprefix("mesh:"),
            meshes[f"ElbowTip{suf}"].removeprefix("mesh:"),
            meshes[f"ElbowFold{suf}"].removeprefix("mesh:"),
        ]
        if side == "Right":
            forearm_mids.extend([
                meshes["ForearmOpenFrontR"].removeprefix("mesh:"),
                meshes["ForearmOpenBackR"].removeprefix("mesh:"),
            ])
        hand_mids = [meshes[hn].removeprefix("mesh:") for hn in hand_names]
        for source in CAST:
            if PARTS[source]["side"] == side.lower():
                group = hand_mids if source.startswith("Hand") else forearm_mids
                group.append(meshes["Cast"+source].removeprefix("mesh:"))

        id_shift = f"ShoulderShift_{side}"
        id_srot = f"ShoulderRot_{side}"
        id_erot = f"ElbowRot_{side}"
        id_wrot = f"WristRot_{side}"

        client.edit("canvas_rotation", id=id_srot, name=id_srot, meshes=[upper_mid],
                    add_to="parent_of_selected", origin=s_origin, angle=0, preservePose=True)
        client.edit("canvas_rotation", id=id_shift, name=id_shift, meshes=[],
                    add_to="parent_of_deformer", deformer_id=id_srot, origin=s_origin, angle=0, preservePose=True)
        client.edit("canvas_rotation", id=id_erot, name=id_erot, meshes=forearm_mids,
                    add_to="parent_of_selected", origin=e_origin, angle=0, preservePose=True)
        client.edit("canvas_rotation", id=id_wrot, name=id_wrot, meshes=hand_mids,
                    add_to="parent_of_selected", origin=w_origin, angle=0, preservePose=True)

        # Nest exact chain: ShoulderShift -> ShoulderRot (already parented!) -> ElbowRot -> WristRot!
        client.edit("rig_edit_structure", edits=[
            {"action": "move", "kind": "rotation", "id": id_erot, "parent_id": id_srot, "space": "local"},
            {"action": "move", "kind": "rotation", "id": id_wrot, "parent_id": id_erot, "space": "local"},
        ])

        # Inspect actual rest geometry of ShoulderShift, ElbowRot, WristRot so we know exact local vs canvas origin!
        def read_rest_origin(rot_id, fallback):
            d = client.call("workspace_inspect", {"scope": "objects", "target": f"rotation:{rot_id}"})[0]
            print(f"  INSPECT {rot_id}: {json.dumps(d)[:350]}", flush=True)
            g = d.get("geometry") or d.get("rest") or d
            if isinstance(g, dict) and "originX" in g and "originY" in g:
                return float(g["originX"]), float(g["originY"])
            if "origin" in d and isinstance(d["origin"], list) and len(d["origin"]) == 2:
                return float(d["origin"][0]), float(d["origin"][1])
            return float(fallback[0]), float(fallback[1])

        s_ox, s_oy = read_rest_origin(id_shift, s_origin)
        # Note: after space='local' reparenting under a parent at s_origin / e_origin, Cubism stores child origin
        # relative to parent: ElbowRot local = (0, L_UPPER), WristRot local = (0, L_FOREARM) unless workspace_inspect says otherwise!
        e_ox, e_oy = read_rest_origin(id_erot, [0.0, L_UPPER])
        w_ox, w_oy = read_rest_origin(id_wrot, [0.0, L_FOREARM])
        print(f"  Rest origins for {side}: shift=({s_ox},{s_oy}) elbow=({e_ox},{e_oy}) wrist=({w_ox},{w_oy})", flush=True)

        # 3a. ShoulderShift_{Side}
        rot_keys = []
        for dx, dy in product((-25, 0, 25), (-25, 0, 25)):
            key = {p_sx: dx, p_sy: dy}
            rot_keys.append({"op": "seed", "target": f"rotation:{id_shift}", "key": key})
            rot_keys.append({"op": "set", "target": f"rotation:{id_shift}", "key": key,
                             "geometry": {"originX": s_ox + dx, "originY": s_oy + dy, "angle": 0, "scale": 1}})

        # 3b. ShoulderRot_{Side}
        for ang in (-45, 0, 60):
            key = {p_ua: ang}
            rot_keys.append({"op": "seed", "target": f"rotation:{id_srot}", "key": key})
            rot_keys.append({"op": "set", "target": f"rotation:{id_srot}", "key": key,
                             "geometry": {"angle": ang, "scale": 1}})

        # 3c. ElbowRot_{Side}: UpperDepth x ElbowAngle
        u_shift_max = L_UPPER * 0.38
        for ud in (0, 1):
            for ang in (-195, -90, 0, 90, 195):
                key = {p_ud: ud, p_ea: ang}
                rot_keys.append({"op": "seed", "target": f"rotation:{id_erot}", "key": key})
                rot_keys.append({"op": "set", "target": f"rotation:{id_erot}", "key": key,
                                 "geometry": {"originX": e_ox, "originY": e_oy - ud * u_shift_max, "angle": ang, "scale": 1}})

        # 3d. WristRot_{Side}: ForearmDepth x WristAngle
        f_shift_max = L_FOREARM * 0.35
        for fd in (0, 1):
            for ang in (-45, 0, 45):
                key = {p_fd: fd, p_wa: ang}
                rot_keys.append({"op": "seed", "target": f"rotation:{id_wrot}", "key": key})
                rot_keys.append({"op": "set", "target": f"rotation:{id_wrot}", "key": key,
                                 "geometry": {"originX": w_ox, "originY": w_oy - fd * f_shift_max, "angle": ang, "scale": 1}})
        apply_batched(client, "keyform_apply", rot_keys)

        # 3e. Axial 1D foreshortening on UpperArm{suf}
        # CRITICAL: derive top_y directly from mesh_get_topology items (works identically in canvas OR local space!)
        upper_mesh = meshes[f"UpperArm{suf}"]
        upper_topo = client.call("mesh_get_topology", {"target": upper_mesh, "limit": 4096})[0]
        u_ys = [y for _, _, y in upper_topo["items"]]
        upper_top_y = min(u_ys)
        upper_keys, upper_defs = [], []
        bends = (-195, 0, 56, 80, 94, 151, 195) if side == "Left" else (0,)
        for ud, turn, bend in product((0, 1), (0, 1) if side == "Right" else (0,), bends):
            key = {p_ud: ud}
            if side == "Right":
                key["ParamTorsoTurn"] = turn
            else:
                key[p_ea] = bend
            upper_keys.append({"op": "seed", "target": upper_mesh, "key": key})
            def shoulder(x, y):
                # Ease at deltoid and biceps, narrowing into the inner seam.
                u = max(0, min(1, (y + 25) / 445))
                outside = -1 if suf == "R" else 1
                arc = math.sin(math.pi*u)
                flare = g2.smoothstep(230,390,y) * (1-g2.smoothstep(410,478,y))
                dx = (x * .115 + outside * 4) * arc + (x * .085 + outside*2) * flare
                # During the listening turn the upper sleeve folds in
                # behind the forearm. Keep the deltoid anchor unchanged.
                dx += 24 * turn * g2.smoothstep(18, 255, y)
                if side == "Left":
                    dx -= (2.8 + .085*x)*g2.smoothstep(64, 340, y)
                    # The supporting arm is partly behind the jacket. Round
                    # out the visible sleeve without moving either joint.
                    if 80 <= bend <= 94:
                        outer = g2.smoothstep(-25, 62, x)
                        span = g2.smoothstep(38, 255, y)*(1-g2.smoothstep(296, 430, y))
                        dx += 35*outer*span
                dy = axial_shaft_offset(y,upper_top_y,CAP_R,CAP_R+L_UPPER,1-.38*ud)
                return dx,dy
            upper_defs.extend(g2.offset_surface(upper_mesh, key, upper_topo, shoulder))
        print(f"  UpperArm{suf} topo y=[{upper_top_y:.1f}..{max(u_ys):.1f}] -> {len(upper_defs)} deform batches", flush=True)
        assert len(upper_defs) > 0, f"Empty upper_defs for UpperArm{suf}!"
        apply_batched(client, "keyform_apply", upper_keys)
        apply_batched(client, "rig_deform", upper_defs, batch_size=48)

        # 3f. Continuous front cloth, cuff roll, axial shortening and slide.
        fs_mesh = meshes[f"ForearmSide{suf}"]
        fs_topo = client.call("mesh_get_topology", {"target": fs_mesh, "limit": 4096})[0]
        fs_ys = [y for _, _, y in fs_topo["items"]]
        fs_top_y = min(fs_ys)
        fs_keys, fs_defs = [], []
        open_vals = (0, 1) if side == "Right" else (None,)
        for fd, cs, oc, turn, angle in product((0,1), (-45,0,70), open_vals, open_vals, elbow_keys(suf)):
            key = {p_fd:fd, p_cs:cs, p_ea:angle}
            if side=="Right":
                key.update(ParamArmRightOpenCuff=oc, ParamTorsoTurn=turn)
            fs_keys.append({"op": "seed", "target": fs_mesh, "key": key})
            fs_keys.append({"op": "set", "target": fs_mesh, "key": key, "channels": {"opacity": 1}})
            def sleeve(x,y):
                if side=="Right":
                    return right_sleeve(x,y,fd,cs,oc,turn,angle)
                return left_sleeve(x,y,fd,cs,angle,fs_top_y)
            fs_defs.extend(g2.offset_surface(fs_mesh,key,fs_topo,sleeve))
        print(f"  ForearmSide{suf} topo y=[{fs_top_y:.1f}..{max(fs_ys):.1f}] -> {len(fs_defs)} deform batches", flush=True)
        assert len(fs_defs) > 0, f"Empty fs_defs for ForearmSide{suf}!"
        apply_batched(client, "keyform_apply", fs_keys)
        apply_batched(client, "rig_deform", fs_defs, batch_size=48)

        # 3g. Ink and cloth share angle keys through the bend.
        ei_mesh = meshes[f"ElbowInk{suf}"]
        ei_keys = []
        for ang in sorted(set(elbow_keys(suf)).union((-195,-42,-15,0,15,42,195))):
            op_a = float(abs(ang)>=42)
            for turn in open_vals:
                key = {p_ea: ang}
                if turn is not None:
                    key["ParamTorsoTurn"] = turn
                ei_keys.append({"op": "seed", "target": ei_mesh, "key": key})
                ei_keys.append({"op": "set", "target": ei_mesh, "key": key,
                                "channels": {"opacity": op_a}})
        apply_batched(client, "keyform_apply", ei_keys)

        et_mesh = meshes[f"ElbowTip{suf}"]
        et_keys = []
        for ang in sorted(set(elbow_keys(suf)).union((-195,-140,-92,0,92,140,195))):
            op_b = max(0,min(1,(abs(ang)-92)/48))
            for turn in open_vals:
                key = {p_ea: ang}
                if turn is not None:
                    key["ParamTorsoTurn"] = turn
                et_keys.append({"op": "seed", "target": et_mesh, "key": key})
                et_keys.append({"op": "set", "target": et_mesh, "key": key,
                                "channels": {"opacity": op_b}})
        apply_batched(client, "keyform_apply", et_keys)

        # ElbowFold{suf}: delicate inner-elbow fabric crease ONLY for moderate bends (50..105 deg),
        # fading smoothly back to 0 at >=135 deg so tight bends (collecting/hot_listen/sending/speaking_3)
        # NEVER show a stray crease tick on the outer edge of the folded elbow!
        ef_mesh = meshes[f"ElbowFold{suf}"]
        ef_keys = []
        for ang, op_f in (
            (-195, 0.0), (-135, 0.0), (-105, 1.0), (-50, 1.0), (-20, 0.0),
            (0, 0.0),
            (20, 0.0), (50, 1.0), (105, 1.0), (135, 0.0), (195, 0.0),
        ):
            for turn in open_vals:
                key = {p_ea: ang}
                if turn is not None:
                    key["ParamTorsoTurn"] = turn
                ef_keys.append({"op": "seed", "target": ef_mesh, "key": key})
                ef_keys.append({"op": "set", "target": ef_mesh, "key": key,
                                "channels": {"opacity": op_f}})
        apply_batched(client, "keyform_apply", ef_keys)

        # 3h. Keep the previous front as an invisible registration mesh.
        # Its old zero key independently locates the elbow for SDK checks.
        if side == "Right":
            for name in ("ForearmOpenFrontR","ForearmOpenBackR"):
                target=meshes[name]
                topo=client.call("mesh_get_topology",{"target":target,"limit":4096})[0]
                keys,defs=[],[]
                back=name=="ForearmOpenBackR"
                for fd,oc,cs in product((0,1),(0,1),(-45,0,70)):
                    key={p_fd:fd, "ParamArmRightOpenCuff":oc, p_cs:cs}
                    keys.extend([{"op":"seed","target":target,"key":key},
                                 {"op":"set","target":target,"key":key,"channels":{"opacity":int(back)}}])
                    if back:
                        defs.extend(g2.offset_surface(target,key,topo,
                                    lambda x,y:lining(x,y,fd,cs,oc)))
                apply_batched(client,"keyform_apply",keys)
                apply_batched(client,"rig_deform",defs,48)

        # 3i. Crisp discrete Hand variant swaps (ZERO cross-fade ghosting!)
        for idx, hname in enumerate(hand_names):
            hmesh = meshes[hname]
            hkeys, hdefs = [], []
            curl = "ParamArmRightIndexCurl" if hname == "Hand08" else f"ParamArm{side}Flex"
            htopo = client.call("mesh_get_topology", {"target": hmesh, "limit": 4096})[0]
            # Each adjacent pair shares a narrow boundary. Fractional scrubbing
            # never drops both hands. Playback uses only integer shape IDs.
            last = len(hand_names) - 1
            stops = sorted({0, last, idx, *[idx + d for d in (-.51, -.49, .49, .51)
                                           if 0 <= idx + d <= last]})
            for sv, cv, wrist in product(stops, (0, .5, 1), WRIST_KEYS):
                vis = int(abs(sv - idx) < .5)
                key = {p_hs: sv, curl: cv, p_wa: wrist}
                hkeys.append({"op": "seed", "target": hmesh, "key": key})
                hkeys.append({"op": "set", "target": hmesh, "key": key, "channels": {"opacity": vis}})
                if vis:
                    hdefs.extend(g2.offset_surface(hmesh, key, htopo,
                                                  lambda x, y: grip_delta(hname, x, y, cv, wrist)))
            assert hdefs, f"No finger vertices for {hname}"
            apply_batched(client, "keyform_apply", hkeys)
            if hdefs:
                apply_batched(client, "rig_deform", hdefs, batch_size=48)
            print("Bound", hname, "finger and wrist keys:", len(hkeys)//2, flush=True)

        bind_cast(client, meshes, side, hand_names)
        print(f"Finished binding {side} arm chain ({len(hand_names)} hands)!", flush=True)

    client.edit("project_save_as", path=str(draft))
    (V2_DIR / "ids.json").write_text(json.dumps({k: v.removeprefix("mesh:") for k, v in meshes.items()}, indent=2) + "\n")
    return {"before": before, "after": client.call("atlas_get")[0]}


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    g2.run_editor(build, PROJECT, OUTPUT, g2.base, Path(__file__).resolve())
