"""Build Sophia Live2D v3-r1 Full-Body Rig with decomposed Head/Hair/Neck/Earrings,
illustration-grade tapered sleeves, and anatomically verified 16-hand set on WSL2.

Key upgrades over rig-v2-anatomy.py:
  - Preserves all 20 approved v11 face ArtMeshes & 23 deformers (replaces ONLY SharedSkinContinuous
    with spotless SharedSkinV2.png, rebuild_mesh=False).
  - Imports HairBack(12), Neck(18), EarringR/L(face_ord+8), HairSideL/R(863..864), HairFront(866)
    from solid bounding-box envelopes first -> layer_set_canvas_rect -> layer_replace_image(rebuild_mesh=False).
  - Reuses existing v11 ParamHairFront & ParamHairBack; creates ParamHairSideL, ParamHairSideR, ParamEarringSwing.
  - Expands RIGHT_HANDS to 10 (incl. Hand16) and LEFT_HANDS to 6 (incl. Hand17L).
  - Caps TURN (roll<=12°, pitch<=10°, yaw<=5°) and FLEX (mcp<=14°, pip<=12°), removes Hand15 edge-pinching stretch.
  - Uses isolated v3-imported-base.* cache so v2 artifacts are never reused or clobbered.

Run from prototypes/live2d_character_lab:
  wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v3-anatomy.py
"""
import hashlib
import json
import math
import shutil
import time
from importlib import import_module
from itertools import product
from pathlib import Path

g2 = import_module("rig-gesture-g2a")
LAB = g2.lab
V2_DIR = LAB / "authoring/v2-anatomy"
PARTS_DIR = V2_DIR / "parts"
ENV_DIR = LAB / ".cache/v2-anatomy-envelopes"
BASE_CACHE = V2_DIR / "v3-imported-base.psd2live"
BASE_META = V2_DIR / "v3-imported-base.json"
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

RIGHT_HANDS = ["Hand01", "Hand03", "Hand05", "Hand08", "Hand09", "Hand11", "Hand13", "Hand14", "Hand15", "Hand16"]
LEFT_HANDS = ["Hand02", "Hand04", "Hand07", "Hand10", "Hand12", "Hand17L"]

ENVELOPE_PARTS = {
    "UpperArmR", "UpperArmL", "ForearmSideR", "ForearmSideL",
    "ForearmOpenFrontR", "ForearmOpenBackR",
    "HairBack", "Neck", "HairSideR", "HairSideL", "HairFront", "EarringR", "EarringL",
}

CAST = {
    "ForearmSideL": (26, -4), "ForearmSideR": (-18, -10),
    "ForearmOpenFrontR": (-19, -11), "Hand01": (-12, 17),
    "Hand02": (17, 9), "Hand05": (-20, -14), "Hand07": (10, -18),
    "Hand08": (-18, -25), "Hand09": (-12, -8), "Hand10": (22, -3),
    "Hand11": (-16, -24), "Hand12": (25, -5), "Hand13": (-15, -15),
    "Hand14": (-14, -12), "Hand15": (-14, -12), "Hand16": (-14, -12),
    "Hand17L": (14, -10),
}
for source, (dx, dy) in CAST.items():
    origin = PARTS[source]
    name = "Cast" + source
    PARTS[name] = dict(origin, file=name + ".png", x=origin["x"] + dx, y=origin["y"] + dy, order=1)
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PARTS_DIR / origin["file"], ENV_DIR / PARTS[name]["file"])


def texture(name):
    return (ENV_DIR if name.startswith("Cast") else PARTS_DIR) / PARTS[name]["file"]


def compute_parts_digest():
    h = hashlib.sha256()
    h.update(b"v3-r7")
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
    digest = compute_parts_digest()
    if BASE_CACHE.exists() and BASE_META.exists():
        meta = json.loads(BASE_META.read_text(encoding="utf-8"))
        if meta.get("digest") == digest:
            t0 = time.perf_counter()
            client.edit("project_open", path=str(BASE_CACHE), discard_unsaved=True)
            print(f"Loaded cached v3 imported base in {time.perf_counter()-t0:.1f}s!", flush=True)
            return meta["before_atlas"], meta["meshes"], meta["mouth_parent"], meta["mouth_close_order"], meta["face_ord"], meta["max_v11_ord"]

    client.edit("project_open", path=str(g2.base), discard_unsaved=True)
    before = client.call("atlas_get")[0]

    # Query v11 draw orders dynamically BEFORE importing any new v3 parts
    v11_objs = client.call("workspace_inspect", {"scope": "objects", "limit": 64})[0]["items"]
    v11_orders = []
    for o in v11_objs:
        if o["target"].startswith("mesh:"):
            od = client.call("workspace_inspect", {"scope": "objects", "target": o["target"]})[0]
            ord_v = int((od.get("static") or {}).get("draw_order", od.get("drawOrder", 0)))
            v11_orders.append((o["target"], ord_v))
    skin_hits = client.call("workspace_inspect", {"scope": "objects", "query": "SharedSkin", "limit": 64})[0]["items"]
    skin_mesh = next((o["target"] for o in skin_hits if o["target"].startswith("mesh:") and "SharedSkin" in o["name"]), None)
    if skin_mesh:
        face_detail = client.call("workspace_inspect", {"scope": "objects", "target": skin_mesh})[0]
        face_ord = int((face_detail.get("static") or {}).get("draw_order", face_detail.get("drawOrder", 420)))
    else:
        face_ord = 420
    max_v11_ord = max((ov for _, ov in v11_orders), default=850)
    print(f"v11 dynamic drawOrders: skin_mesh={skin_mesh} face_ord={face_ord} max_v11_ord={max_v11_ord} (count={len(v11_orders)})", flush=True)

    # Replace SharedSkinContinuous pixels cleanly (keep v11 mesh topology 100% untouched!)
    client.edit(
        "layer_replace_image",
        layer_id=find_layer_id(client, "SharedSkinContinuous"),
        path=str(PARTS_DIR / "SharedSkinV2.png"),
        rebuild_mesh=False,
    )

    face_objs = client.call("workspace_inspect", {"scope": "objects", "query": "Mouth", "limit": 32})[0]["items"]
    mouth_close_obj = next(x for x in face_objs if x["target"] == "mesh:ArtMeshMouthClose")
    mouth_parent = mouth_close_obj.get("parentId") or "DeformFaceNinePose"
    mouth_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshMouthClose"})[0]
    open_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshMouthOpen"})[0]
    lip_detail = client.call("workspace_inspect", {"scope": "objects", "target": "mesh:ArtMeshFaceDetail"})[0]
    mc_ord = int((mouth_detail.get("static") or {}).get("draw_order", mouth_detail.get("drawOrder", 850)))
    mo_ord = int((open_detail.get("static") or {}).get("draw_order", open_detail.get("drawOrder", 850)))
    lip_ord = int((lip_detail.get("static") or {}).get("draw_order", lip_detail.get("drawOrder", 850)))
    mouth_close_order = max(mc_ord, mo_ord, lip_ord)
    print(f"v11 Mouth orders: close={mc_ord} open={mo_ord} lowerLip={lip_ord} -> base={mouth_close_order}", flush=True)

    # Batch-import all v3 parts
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
            hits = client.call("workspace_inspect", {"scope": "objects", "query": name, "limit": 64})[0]["items"]
            mesh_by_name[name] = next(x["target"] for x in hits if x["name"] == name and x["target"].startswith("mesh:"))
        if name not in layer_by_name:
            layer_by_name[name] = find_layer_id(client, name)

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
        elif name in ("EarringR", "EarringL"):
            ord_val = min(862, face_ord + 8)
        elif name == "HairSideL":
            ord_val = min(863, max_v11_ord + 7)
        elif name == "HairSideR":
            ord_val = min(864, max_v11_ord + 8)
        elif name == "HairFront":
            ord_val = min(866, max_v11_ord + 10)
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
        "face_ord": face_ord,
        "max_v11_ord": max_v11_ord,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Cached v3 imported base to {BASE_CACHE.name}!", flush=True)
    return before, meshes, mouth_parent, mouth_close_order, face_ord, max_v11_ord


# v3-r1 gentle, anatomically safe flexion (mcp <= 14°, pip <= 12°).
# Zero claw crushing or finger telescoping!
FLEX = {
    "Hand01": (80, 275, 0, 52, 10, 8, 1, 52),
    "Hand02": (126, 302, -13, 61, 12, 10, 0, 0),
    "Hand03": (145, 277, -18, 65, 13, 11, -1, 42),
    "Hand04": (78, 315, 0, 75, 12, 9, -1, 35),
    "Hand05": (87, 308, 0, 40, 10, 8, -1, 38),
    "Hand07": (68, 272, 10, 72, 10, 8, 0, 0),
    "Hand08": (85, 349, -17, 57, 14, 12, -1, 23),
    "Hand09": (86, 300, 28, 63, 12, 10, 1, 60),
    "Hand10": (112, 246, -5, 27, 10, 8, 1, 38),
    "Hand11": (143, 213, -44, 76, 12, 10, -1, 49),
    "Hand12": (53, 220, -25, 46, 11, 9, 1, 34),
    "Hand13": (95, 290, -12, 60, 12, 10, -1, 38),
    "Hand14": (95, 285, 8, 56, 12, 10, 1, 36),
    "Hand15": (85, 270, 0, 58, 11, 9, 0, 0),
    "Hand16": (85, 260, 0, 55, 10, 8, 0, 0),
    "Hand17L": (92, 265, -8, 55, 10, 8, 1, 36),
}


def finger_delta(name, x, y, amount):
    mx, my, angle, length, mcp, pip, thumb, margin = FLEX[name]
    wx, wy = PARTS[name]["wrist_local"]
    across, along = g2.turned((x + wx - mx, y + wy - my), -angle)
    if along <= 0:
        return 0, 0
    weight = 1 - g2.smoothstep(margin, margin + 24, thumb * across) if thumb else 1
    a = math.radians(amount * mcp)
    b = math.radians(amount * (mcp + pip))
    shorten = min(along, length) * (1 - math.cos(a)) + max(0, along - length) * (1 - math.cos(b))
    return g2.turned((-0.03 * across * amount * weight * g2.smoothstep(0, 95, along),
                      -shorten * weight), angle)


# v3-r1 subtle, undistorted turn limits (roll <= 12°, pitch <= 10°, yaw <= 5°).
# Our generated transition hands replace extreme 2D foreshortening!
TURN = {
    "Hand01": (10, 8, 2), "Hand02": (10, 8, 0), "Hand03": (12, 8, 3),
    "Hand04": (10, 8, -2), "Hand05": (10, 7, 0), "Hand07": (10, 8, -2),
    "Hand08": (12, 8, 2), "Hand09": (12, 8, -4), "Hand10": (8, 0, 0),
    "Hand11": (12, 7, 4), "Hand12": (8, 0, 1),
    "Hand13": (10, 8, 3), "Hand14": (10, 8, -2), "Hand15": (8, 7, 0),
    "Hand16": (8, 6, 0), "Hand17L": (8, 7, -2),
}

# Exact calibrated PALM_BIND & SKIN_CENTER matching restored v2-r25 Hand01..12,
# plus neutral (1.0, 1.0, 0) for our clean v3-r2 transition hands Hand13..17L!
PALM_BIND = {
    "Hand01": (1.0, 1.0, 0), "Hand02": (1.0, 1.01, 0),
    "Hand04": (1.0, 1.0, 0), "Hand05": (1.0, 0.985, -12),
    "Hand07": (1.0, 1.0, 0), "Hand08": (0.94, 0.955, -9),
    "Hand09": (0.97, 0.99, 0), "Hand10": (1.035, 1.06, 11),
    "Hand11": (1.035, 1.0, 0), "Hand12": (1.11, 1.09, 14),
    "Hand13": (1.0, 1.0, 0), "Hand14": (1.0, 1.0, 0),
    "Hand15": (1.0, 1.0, 0), "Hand16": (1.0, 1.0, 0),
    "Hand17L": (1.0, 1.0, 0),
}

WRIST_KEYS = (-45, -18, 0, 18, 45)
SKIN_CENTER = {
    "Hand04": 0, "Hand05": -4, "Hand07": 0, "Hand10": 5,
    "Hand12": 2, "Hand13": 0, "Hand14": 0, "Hand15": 0, "Hand16": 0, "Hand17L": 0,
}


def grip_delta(name, x, y, amount, wrist=0):
    dx, dy = finger_delta(name, x, y, amount)
    roll, pitch, yaw = TURN[name]
    turn = g2.smoothstep(.5, 1, amount)
    u = turn * g2.smoothstep(0, 92, y)
    px, py = g2.turned((x + dx, y + dy), yaw * u)
    px *= math.cos(math.radians(roll * u))
    py = py * math.cos(math.radians(pitch * turn)) if y > 0 else y + dy
    if name == "Hand03":
        thumb = (1 - g2.smoothstep(17, 44, x)) * g2.smoothstep(78, 124, y)
        px, py = g2.turned((px, py - 91), 9 * thumb)
        py += 91
        px, py = g2.turned((px, py), -11.5 * g2.smoothstep(-30, 49, y))
        tuck = 1 - g2.smoothstep(-175, -45, y)
        px += .13 * x * tuck
        py -= 33 * tuck
    if y < -20:
        seated = g2.smoothstep(20, 83 + .85 * abs(wrist), -y)
        px -= SKIN_CENTER.get(name, 0) * g2.smoothstep(28, 119, -y)
        px, py = g2.turned((px, py), -wrist * seated)
    if name in PALM_BIND and y > 0:
        width, length, shift = PALM_BIND[name]
        px *= 1 + (width - 1) * g2.smoothstep(0, 70, y)
        py = py * length + shift * g2.smoothstep(0, 128, y)
    return px - x, py - y


def listen_turn(x, h):
    turn = g2.smoothstep(0, 272, h) * (1 - g2.smoothstep(798, 1030, h))
    side = g2.smoothstep(106, 257, abs(x))
    flank = 26 if x < 0 else 24 - 18 * g2.smoothstep(420, 795, h)
    dx = -(61 + 3 * x / 160) * (1 - side) - flank * side
    dy = 4 + 7 * g2.smoothstep(450, 799, h) + 4 * x / 260
    return dx * turn, dy * turn


def bind_torso(client, mesh):
    client.edit("parameter_create", parameter_id="ParamTorsoTurn", name="Listening turn",
                min=0, max=1, default=0)
    topo = client.call("mesh_get_topology", {"target": mesh, "limit": 4096})[0]
    left = min(x for _, x, _ in topo["items"])
    top = min(y for _, _, y in topo["items"])

    def expand(x, y):
        h = y - top
        rib = g2.smoothstep(30, 210, h) * (1 - g2.smoothstep(310, 570, h))
        return (x - left - 330) * .014 * rib, -4.6 * rib

    keys, defs = [], []
    for breath, turn in product((0, 1), repeat=2):
        key = {"ParamBreath": breath, "ParamTorsoTurn": turn}
        keys.append({"op": "seed", "target": mesh, "key": key})

        def project(x, y):
            bx, by = expand(x, y)
            tx, ty = listen_turn(x - left - 330, y - top)
            return breath * bx + turn * tx, breath * by + turn * ty

        if breath or turn:
            defs.extend(g2.offset_surface(mesh, key, topo, project))
    apply_batched(client, "keyform_apply", keys)
    assert defs
    apply_batched(client, "rig_deform", defs, batch_size=48)


def bind_hair_neck_earrings(client, meshes):
    """Bind decomposed HairBack, Neck, EarringR/L, HairSideR/L, HairFront to v11 deformers & physics params."""
    # Reuse existing v11 ParamHairFront and ParamHairBack; create only missing ones
    existing_params = {p["id"] for p in client.call("workspace_inspect", {"scope": "parameters", "query": "Hair", "limit": 64})[0]["items"]}
    for pid, label in [
        ("ParamHairFront", "Front hair sway"),
        ("ParamHairBack", "Back hair sway"),
        ("ParamHairSideL", "Left side hair sway"),
        ("ParamHairSideR", "Right side hair sway"),
        ("ParamEarringSwing", "Earring pendulum swing"),
    ]:
        if pid not in existing_params:
            client.edit("parameter_create", parameter_id=pid, name=label, min=-1, max=1, default=0)
            print(f"Created parameter {pid}", flush=True)
        else:
            print(f"Reusing existing v11 parameter {pid}", flush=True)

    # Check available v11 deformer IDs from target ("warp:Deform..." / "rotation:...")
    all_objs = client.call("workspace_inspect", {"scope": "objects", "query": "Deform", "limit": 64})[0]["items"]
    deformers = {o["target"].split(":", 1)[1] for o in all_objs if not o["target"].startswith("mesh:") and ":" in o["target"]}
    print(f"v11 deformer IDs ({len(deformers)}): {sorted(deformers)[:25]}", flush=True)
    parent_head = "DeformHeadContainer" if "DeformHeadContainer" in deformers else "DeformFaceContour"
    parent_face = "DeformFaceContour" if "DeformFaceContour" in deformers else parent_head
    parent_neck = "DeformBodyZBreath" if "DeformBodyZBreath" in deformers else parent_head

    bindings = [
        ("HairBack", parent_head),
        ("Neck", parent_neck),
        ("EarringR", parent_face),
        ("EarringL", parent_face),
        ("HairSideR", parent_face),
        ("HairSideL", parent_face),
        ("HairFront", parent_face),
    ]

    # CRITICAL: Compute get_bounds / keyform_apply / rig_deform at ROOT FIRST (true canvas pixels!),
    # and call object_edit_appearance (bind, space="canvas") ONLY AT THE END — otherwise PSD2Live
    # returns normalized Warp-Deformer local coords [0..1] and launches hair vertices 40x off-screen!
    def get_bounds(mesh):
        topo = client.call("mesh_get_topology", {"target": mesh, "limit": 4096})[0]
        ys = [y for _, _, y in topo["items"]]
        span_y = max(ys) - min(ys)
        assert span_y > 15.0, f"Expected canvas-pixel bounds for {mesh}, got span_y={span_y:.3f}"
        return topo, min(ys), max(ys)

    # 1. HairBack: ParamHairBack (±10 px bottom sway) x ParamAngleX (∓5 px parallax)
    hb_mesh = meshes["HairBack"]
    hb_topo, hb_top, hb_bot = get_bounds(hb_mesh)
    hb_keys, hb_defs = [], []
    for sway, ax in product((-1, 0, 1), (-6, 0, 6)):
        key = {"ParamHairBack": sway, "ParamAngleX": ax}
        hb_keys.append({"op": "seed", "target": hb_mesh, "key": key})
        if sway or ax:
            def hb_fn(x, y):
                ty = (y - hb_top) / max(1.0, hb_bot - hb_top)
                w = g2.smoothstep(0.18, 1.0, ty)
                return (10.0 * sway - 5.0 * (ax / 6.0)) * w, -1.8 * (sway ** 2) * w
            hb_defs.extend(g2.offset_surface(hb_mesh, key, hb_topo, hb_fn))
    apply_batched(client, "keyform_apply", hb_keys)
    apply_batched(client, "rig_deform", hb_defs, 48)

    # 2. Neck: ParamHeadTilt (±4.5 px top shift, collar bottom pinned!)
    nk_mesh = meshes["Neck"]
    nk_topo, nk_top, nk_bot = get_bounds(nk_mesh)
    nk_keys, nk_defs = [], []
    for tilt in (-6, 0, 6):
        key = {"ParamHeadTilt": tilt}
        nk_keys.append({"op": "seed", "target": nk_mesh, "key": key})
        if tilt:
            def nk_fn(x, y):
                ty = (y - nk_top) / max(1.0, nk_bot - nk_top)
                w = 1.0 - g2.smoothstep(0.0, 0.85, ty)
                return 4.5 * (tilt / 6.0) * w, 0.0
            nk_defs.extend(g2.offset_surface(nk_mesh, key, nk_topo, nk_fn))
    apply_batched(client, "keyform_apply", nk_keys)
    apply_batched(client, "rig_deform", nk_defs, 48)

    # 3. EarringR/L: ParamEarringSwing (±4.5 px pendulum at bottom tip, stud top pinned!)
    for ename in ("EarringR", "EarringL"):
        em = meshes[ename]
        et, e_top, e_bot = get_bounds(em)
        ek, ed = [], []
        for sw in (-1, 0, 1):
            key = {"ParamEarringSwing": sw}
            ek.append({"op": "seed", "target": em, "key": key})
            if sw:
                def e_fn(x, y):
                    ty = (y - e_top) / max(1.0, e_bot - e_top)
                    w = g2.smoothstep(0.05, 1.0, ty)
                    return 4.5 * sw * w, -0.9 * (sw ** 2) * w
                ed.extend(g2.offset_surface(em, key, et, e_fn))
        apply_batched(client, "keyform_apply", ek)
        apply_batched(client, "rig_deform", ed, 48)

    # 4. HairSideR (±10 px silky sway + 2 px arc) cross-keyed with ParamTorsoTurn (-8 px ear-reveal tuck)
    hsr_mesh = meshes["HairSideR"]
    hsr_topo, hsr_top, hsr_bot = get_bounds(hsr_mesh)
    hsr_keys, hsr_defs = [], []
    for sw, turn in product((-1, 0, 1), (0, 1)):
        key = {"ParamHairSideR": sw, "ParamTorsoTurn": turn}
        hsr_keys.append({"op": "seed", "target": hsr_mesh, "key": key})
        if sw or turn:
            def hsr_fn(x, y):
                ty = (y - hsr_top) / max(1.0, hsr_bot - hsr_top)
                w = g2.smoothstep(0.14, 1.0, ty)
                tuck = -8.0 * turn * g2.smoothstep(0.18, 0.72, ty) * (1.0 - 0.5 * g2.smoothstep(0.75, 1.0, ty))
                return 10.0 * sw * w + tuck, -2.0 * (sw ** 2) * w
            hsr_defs.extend(g2.offset_surface(hsr_mesh, key, hsr_topo, hsr_fn))
    apply_batched(client, "keyform_apply", hsr_keys)
    apply_batched(client, "rig_deform", hsr_defs, 48)

    # 5. HairSideL (±10 px silky sway + 2 px arc)
    hsl_mesh = meshes["HairSideL"]
    hsl_topo, hsl_top, hsl_bot = get_bounds(hsl_mesh)
    hsl_keys, hsl_defs = [], []
    for sw in (-1, 0, 1):
        key = {"ParamHairSideL": sw}
        hsl_keys.append({"op": "seed", "target": hsl_mesh, "key": key})
        if sw:
            def hsl_fn(x, y):
                ty = (y - hsl_top) / max(1.0, hsl_bot - hsl_top)
                w = g2.smoothstep(0.14, 1.0, ty)
                return 10.0 * sw * w, -2.0 * (sw ** 2) * w
            hsl_defs.extend(g2.offset_surface(hsl_mesh, key, hsl_topo, hsl_fn))
    apply_batched(client, "keyform_apply", hsl_keys)
    apply_batched(client, "rig_deform", hsl_defs, 48)

    # 6. HairFront: ParamHairFront (±5 px tips) x ParamAngleX (+3.5 px forward parallax)
    hf_mesh = meshes["HairFront"]
    hf_topo, hf_top, hf_bot = get_bounds(hf_mesh)
    hf_keys, hf_defs = [], []
    for sw, ax in product((-1, 0, 1), (-6, 0, 6)):
        key = {"ParamHairFront": sw, "ParamAngleX": ax}
        hf_keys.append({"op": "seed", "target": hf_mesh, "key": key})
        if sw or ax:
            def hf_fn(x, y):
                ty = (y - hf_top) / max(1.0, hf_bot - hf_top)
                w = g2.smoothstep(0.24, 1.0, ty)
                return (5.0 * sw + 3.5 * (ax / 6.0)) * w, -1.0 * (sw ** 2) * w
            hf_defs.extend(g2.offset_surface(hf_mesh, key, hf_topo, hf_fn))
    apply_batched(client, "keyform_apply", hf_keys)
    apply_batched(client, "rig_deform", hf_defs, 48)

    # NOW bind all 7 meshes to their v11 parent deformers in canvas space (preserves pixel-accurate deformations!)
    client.edit("object_edit_appearance", edits=[
        {"action": "bind", "kind": "mesh", "id": meshes[name].removeprefix("mesh:"),
         "parent_id": parent_id, "space": "canvas"}
        for name, parent_id in bindings
    ])
    print("Bound HairBack, Neck, EarringR/L, HairSideR/L, HairFront secondary physics!", flush=True)


def elbow_keys(suf):
    return (-195, -178, -151, -94, 0, 195) if suf == "R" else (-195, 0, 94, 151, 178, 195)


def elbow_drape(x, y, suf, angle, turn):
    sign = 1 if suf == "R" else -1
    bend = -sign * angle
    if bend <= 94 or y >= 24:
        return 0, 0
    lift = min(1, (bend - 94) / 57)
    oblique = max(0, min(1, (178 - bend) / 27))
    q = (-y if y < -24 else (24 - y) ** 2 / 96) / CAP_R
    offset = oblique * (7 if suf == "R" else 11)
    point = lift * (1 - turn) * (1 - g2.smoothstep(-68, -8, y)) if suf == "R" else 0
    return (-lift * q * (.375 * x + sign * offset) - .18 * x * point,
            -lift * q * (13 + 21 * oblique + 4 * turn) - 6 * point)


def sleeve_profile(x, y, suf, slide=0, angle=0, turn=0):
    bulge = 1 - g2.smoothstep(12, 246, y)
    flare = .035 * g2.smoothstep(115, 246, y) if suf == "L" else 0
    drape = max(0, -slide / 45) * g2.smoothstep(30, 211, y) if suf == "L" else 0
    tx, ty = elbow_drape(x, y, suf, angle, turn)
    # v3-r6: combines v3-r4 natural round elbow fullness with v3-r5 snug cuffs (zero pointy tip, zero bloated lump!)
    return (tx + x * (.020 + .055 * bulge + flare) + drape * (5 + .07 * x),
            ty - 3.5 * (1 - g2.smoothstep(-12, 95, y)) - drape * .045 * x)


def left_sleeve(x, y, depth, slide, angle, top):
    dx, dy = sleeve_profile(x, y, "L", slide, angle)
    scale = max(.45, 1 - .35 * depth + slide / FOREARM_BLUE_LEN)
    return dx, dy + axial_shaft_offset(y, top, CAP_R, CAP_R + FOREARM_BLUE_LEN, scale)


def cast_shift(source, slide):
    if source == "ForearmSideL":
        return -14 * max(0, -slide / 45), 0
    return {"Hand10": (-12, 2), "Hand12": (-14, 3)}.get(source, (0, 0))


def listening_sleeve(x, y, turn):
    tip = 1 - g2.smoothstep(-69, 16, y)
    fold = 1 - g2.smoothstep(0, 148, y)
    return (turn * (-18 * fold + 4 * tip + .09 * x * fold),
            turn * (-29 * tip - 5 * fold - .10 * x * fold))


def right_sleeve(x, y, depth, slide, opening, turn, angle):
    dx, dy = sleeve_profile(x, y, "R", angle=angle, turn=turn)
    tx, ty = listening_sleeve(x, y, turn)
    shaft = 168 if opening else FOREARM_BLUE_LEN
    travel = max(-.55 * shaft, slide - .35 * depth * shaft)
    dy += min(1, max(0, y / FOREARM_BLUE_LEN)) * (shaft - FOREARM_BLUE_LEN + travel)
    if opening:
        # v3-r5 consistent snug cardigan cuff across ALL poses (eliminates giant +26.5% trumpet flare
        # and +30px horn scoop on speaking_3/speaking_7 while keeping subtle 3D wrist perspective!)
        flare = g2.smoothstep(20, 236, y)
        dx += .045 * x * flare
        dy += 9.0 * (x / 58) ** 2 * g2.smoothstep(106, 282, y)
        dy -= 7.0 * max(0, y - FOREARM_BLUE_LEN) / 77
    return dx + tx, dy + ty


def lining(x, y, depth, slide, opening):
    if not opening:
        travel = slide - .35 * depth * FOREARM_BLUE_LEN
        return -.20 * x, travel + 272 + .54 * (y - 246) - y
    travel = max(-.55 * 168, slide - .35 * depth * 168)
    # Tuck clean horn-free ForearmOpenBackR snugly behind wrist matching GT cuff rim!
    return -.02 * x, travel + 2 + 4 * (x / 64) ** 2


def finish_contours(client, ids, left_ease=None):
    for side in ("Right", "Left"):
        for piece, angles in (("ElbowInk", (-195, -42, -15, 0, 15, 42, 195)),
                              ("ElbowTip", (-195, -178, -151, -122, -94, -72, 0, 72, 94, 122, 151, 178, 195)),
                              ("ElbowFold", (-195, -135, -105, -50, -20, 0, 20, 50, 105, 135, 195))):
            if piece != "ElbowFold":
                angles = sorted(set(angles).union(elbow_keys(side[0])))
            mesh = "mesh:" + ids[piece + side[0]]
            topo = client.call("mesh_get_topology", {"target": mesh, "limit": 4096})[0]
            defs = []
            for angle, turn in product(angles, (0, 1) if side == "Right" else (0,)):
                key = {"ParamArm" + side + "ElbowAngle": angle}
                if side == "Right":
                    key["ParamTorsoTurn"] = turn

                def contour(x, y):
                    if piece != "ElbowFold":
                        u, v = x, y
                        if piece == "ElbowTip":
                            # v3-r7 exact polar-arc sweep: unrolls ElbowTip along r=CAP_R strictly up to
                            # exposed silhouette phi_end = bend - 180 + 5 deg (100% solid outline at 90-180 deg,
                            # ZERO gap at 178 deg, ZERO line cutting across UpperArm at 90 deg!)
                            bend = (-angle) if side == "Right" else angle
                            if bend > 0:
                                sign_x = 1.0 if side == "Right" else -1.0
                                phi = math.degrees(math.atan2(y, sign_x * x))
                                if phi > 90.0:
                                    phi -= 360.0
                                phi_start, phi_rest_end = -120.0, 4.0
                                s = max(0.0, min(1.0, (phi - phi_start) / (phi_rest_end - phi_start)))
                                phi_end = max(-104.0, min(phi_rest_end, bend - 180.0 + 5.0))
                                phi_new = phi_start + s * (phi_end - phi_start)
                                radius = math.hypot(x, y)
                                u = sign_x * radius * math.cos(math.radians(phi_new))
                                v = radius * math.sin(math.radians(phi_new))
                        elif side == "Left" and piece == "ElbowInk" and angle > 0:
                            wrap = min(1, angle / 42, max(0, (151 - angle) / 57))
                            theta = math.atan2(-y, x)
                            if theta > 0:
                                radius = math.hypot(x, y)
                                theta *= 1 + .58 * wrap
                                u, v = radius * math.cos(theta), -radius * math.sin(theta)
                        dx, dy = sleeve_profile(u, v, side[0], angle=angle, turn=turn)
                        if side == "Left" and left_ease:
                            dx += left_ease(u, v, angle)
                        tx, ty = listening_sleeve(u, v, turn)
                        return dx + tx + u - x, dy + ty + v - y
                    sign = 1 if side == "Left" else -1
                    xx, yy = g2.turned(((x + sign * 37) * 1.42, (y + 7) * 1.25), -angle * .72)
                    return xx - sign * 53 - x, yy + 13 - y

                defs.extend(g2.offset_surface(mesh, key, topo, contour))
            apply_batched(client, "rig_deform", defs, 48)


def bind_cast(client, meshes, side, hands):
    prefix = "ParamArm" + side
    keys, offsets = [], []
    for source, (dx, dy) in CAST.items():
        if PARTS[source]["side"] != side.lower():
            continue
        target = meshes["Cast" + source]
        topo = client.call("mesh_get_topology", {"target": target, "limit": 4096})[0]

        def seed(key, opacity):
            keys.extend([{"op": "seed", "target": target, "key": key},
                         {"op": "set", "target": target, "key": key, "channels": {"opacity": opacity}}])

        if source.startswith("Hand"):
            idx = hands.index(source)
            last = len(hands) - 1
            stops = sorted({0, last, idx, *[idx + d for d in (-.51, -.49, .49, .51) if 0 <= idx + d <= last]})
            curl = prefix + ("IndexCurl" if source == "Hand08" else "Flex")
            for shape, grip, wrist in product(stops, (0, 1), WRIST_KEYS):
                key = {prefix + "HandShape": shape, curl: grip, prefix + "WristAngle": wrist}
                visible = abs(shape - idx) < .5
                seed(key, (.17 - .075 * grip) if visible else 0)
                if visible:
                    sx, sy = cast_shift(source, 0)

                    def palm_shadow(x, y):
                        tx, ty = grip_delta(source, x - dx, y - dy, grip, wrist)
                        return tx + sx, ty + sy
                    offsets.extend(g2.offset_surface(target, key, topo, palm_shadow))
        else:
            right = side == "Right"
            angles = (0,) if source == "ForearmOpenFrontR" else elbow_keys(side[0])
            for depth, slide, oc, turn, angle in product((0, 1), (-45, 0, 70), (0, 1) if right else (0,),
                                                         (0, 1) if right else (0,), angles):
                key = {prefix + "ForearmDepth": depth, prefix + "CuffSlide": slide}
                if source != "ForearmOpenFrontR":
                    key[prefix + "ElbowAngle"] = angle
                if right:
                    key.update(ParamTorsoTurn=turn, ParamArmRightOpenCuff=oc)
                if source == "ForearmOpenFrontR":
                    seed(key, 0)
                    continue
                seed(key, .16)

                def project(x, y):
                    x, y = x - dx, y - dy
                    if right:
                        return right_sleeve(x, y, depth, slide, oc, turn, angle)
                    tx, ty = sleeve_profile(x, y, "L", slide, angle)
                    sx, sy = cast_shift(source, slide)
                    length = FOREARM_BLUE_LEN
                    return tx + sx, ty + sy + axial_shaft_offset(y, -CAP_R, CAP_R, CAP_R + length,
                                                                 max(.45, 1 - .35 * depth + slide / length))
                offsets.extend(g2.offset_surface(target, key, topo, project))
    apply_batched(client, "keyform_apply", keys)
    apply_batched(client, "rig_deform", offsets, 48)


def build(client, draft):
    before, meshes, mouth_parent, mouth_close_order, face_ord, max_v11_ord = load_or_build_imported_base(client)
    client.edit("rig_edit_structure", edits=[
        {"action": "static", "kind": "mesh", "id": meshes["Cast" + n].removeprefix("mesh:"),
         "masked_by": [meshes["Torso"].removeprefix("mesh:")],
         "multiply_color": [.16, .16, .25]} for n in CAST])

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
    bind_hair_neck_earrings(client, meshes)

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
                group.append(meshes["Cast" + source].removeprefix("mesh:"))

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

        client.edit("rig_edit_structure", edits=[
            {"action": "move", "kind": "rotation", "id": id_erot, "parent_id": id_srot, "space": "local"},
            {"action": "move", "kind": "rotation", "id": id_wrot, "parent_id": id_erot, "space": "local"},
        ])

        def read_rest_origin(rot_id, fallback):
            d = client.call("workspace_inspect", {"scope": "objects", "target": f"rotation:{rot_id}"})[0]
            g = d.get("geometry") or d.get("rest") or d
            if isinstance(g, dict) and "originX" in g and "originY" in g:
                return float(g["originX"]), float(g["originY"])
            if "origin" in d and isinstance(d["origin"], list) and len(d["origin"]) == 2:
                return float(d["origin"][0]), float(d["origin"][1])
            return float(fallback[0]), float(fallback[1])

        s_ox, s_oy = read_rest_origin(id_shift, s_origin)
        e_ox, e_oy = read_rest_origin(id_erot, [0.0, L_UPPER])
        w_ox, w_oy = read_rest_origin(id_wrot, [0.0, L_FOREARM])

        rot_keys = []
        for dx, dy in product((-25, 0, 25), (-25, 0, 25)):
            key = {p_sx: dx, p_sy: dy}
            rot_keys.append({"op": "seed", "target": f"rotation:{id_shift}", "key": key})
            rot_keys.append({"op": "set", "target": f"rotation:{id_shift}", "key": key,
                             "geometry": {"originX": s_ox + dx, "originY": s_oy + dy, "angle": 0, "scale": 1}})
        for ang in (-45, 0, 60):
            key = {p_ua: ang}
            rot_keys.append({"op": "seed", "target": f"rotation:{id_srot}", "key": key})
            rot_keys.append({"op": "set", "target": f"rotation:{id_srot}", "key": key,
                             "geometry": {"angle": ang, "scale": 1}})
        u_shift_max = L_UPPER * 0.38
        for ud in (0, 1):
            for ang in (-195, -90, 0, 90, 195):
                key = {p_ud: ud, p_ea: ang}
                rot_keys.append({"op": "seed", "target": f"rotation:{id_erot}", "key": key})
                rot_keys.append({"op": "set", "target": f"rotation:{id_erot}", "key": key,
                                 "geometry": {"originX": e_ox, "originY": e_oy - ud * u_shift_max, "angle": ang, "scale": 1}})
        f_shift_max = L_FOREARM * 0.35
        for fd in (0, 1):
            for ang in (-45, 0, 45):
                key = {p_fd: fd, p_wa: ang}
                rot_keys.append({"op": "seed", "target": f"rotation:{id_wrot}", "key": key})
                rot_keys.append({"op": "set", "target": f"rotation:{id_wrot}", "key": key,
                                 "geometry": {"originX": w_ox, "originY": w_oy - fd * f_shift_max, "angle": ang, "scale": 1}})
        apply_batched(client, "keyform_apply", rot_keys)

        upper_mesh = meshes[f"UpperArm{suf}"]
        upper_topo = client.call("mesh_get_topology", {"target": upper_mesh, "limit": 4096})[0]
        upper_top_y = min(y for _, _, y in upper_topo["items"])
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
                out_sign = -1.0 if side == "Right" else 1.0
                outer_side = g2.smoothstep(-16.0, 68.0, out_sign * x)
                u = max(0.0, min(1.0, (y + 38.0) / 468.0))
                # v3-r7: rounded convex outer cardigan curve on BOTH arms matching GT silhouette (fixes shaved-straight border!)
                curve = math.sin(math.pi * u) ** 0.72
                dx = out_sign * 13.0 * outer_side * curve + (x * 0.032) * math.sin(math.pi * u)
                dx += 24 * turn * g2.smoothstep(18, 255, y)
                dy = axial_shaft_offset(y, upper_top_y, CAP_R, CAP_R + L_UPPER, 1 - .38 * ud)
                return dx, dy
            upper_defs.extend(g2.offset_surface(upper_mesh, key, upper_topo, shoulder))
        apply_batched(client, "keyform_apply", upper_keys)
        apply_batched(client, "rig_deform", upper_defs, batch_size=48)

        fs_mesh = meshes[f"ForearmSide{suf}"]
        fs_topo = client.call("mesh_get_topology", {"target": fs_mesh, "limit": 4096})[0]
        fs_top_y = min(y for _, _, y in fs_topo["items"])
        fs_keys, fs_defs = [], []
        open_vals = (0, 1) if side == "Right" else (None,)
        for fd, cs, oc, turn, angle in product((0, 1), (-45, 0, 70), open_vals, open_vals, elbow_keys(suf)):
            key = {p_fd: fd, p_cs: cs, p_ea: angle}
            if side == "Right":
                key.update(ParamArmRightOpenCuff=oc, ParamTorsoTurn=turn)
            fs_keys.append({"op": "seed", "target": fs_mesh, "key": key})
            # Seamless continuous morph: keep ForearmSideR at opacity 1.0 for BOTH oc=0 and oc=1
            # (right_sleeve() already morphs ForearmSideR smoothly into the flared 3D open cuff with zero ghost cross-fade!)
            fs_keys.append({"op": "set", "target": fs_mesh, "key": key, "channels": {"opacity": 1.0}})

            def sleeve(x, y):
                if side == "Right":
                    return right_sleeve(x, y, fd, cs, oc, turn, angle)
                return left_sleeve(x, y, fd, cs, angle, fs_top_y)
            fs_defs.extend(g2.offset_surface(fs_mesh, key, fs_topo, sleeve))
        apply_batched(client, "keyform_apply", fs_keys)
        apply_batched(client, "rig_deform", fs_defs, batch_size=48)

        ei_mesh = meshes[f"ElbowInk{suf}"]
        ei_keys = []
        for ang in sorted(set(elbow_keys(suf)).union((-195, -42, -15, 0, 15, 42, 195))):
            op_a = float(abs(ang) >= 42)
            for turn in open_vals:
                key = {p_ea: ang}
                if turn is not None:
                    key["ParamTorsoTurn"] = turn
                ei_keys.append({"op": "seed", "target": ei_mesh, "key": key})
                ei_keys.append({"op": "set", "target": ei_mesh, "key": key, "channels": {"opacity": op_a}})
        apply_batched(client, "keyform_apply", ei_keys)

        et_mesh = meshes[f"ElbowTip{suf}"]
        et_keys = []
        for ang in sorted(set(elbow_keys(suf)).union((-195, -178, -151, -122, -94, -72, 0, 72, 94, 122, 151, 178, 195))):
            op_b = max(0.0, min(1.0, (abs(ang) - 72.0) / 16.0))
            for turn in open_vals:
                key = {p_ea: ang}
                if turn is not None:
                    key["ParamTorsoTurn"] = turn
                et_keys.append({"op": "seed", "target": et_mesh, "key": key})
                et_keys.append({"op": "set", "target": et_mesh, "key": key, "channels": {"opacity": op_b}})
        apply_batched(client, "keyform_apply", et_keys)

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
                ef_keys.append({"op": "set", "target": ef_mesh, "key": key, "channels": {"opacity": op_f}})
        apply_batched(client, "keyform_apply", ef_keys)

        # Match v2 continuous cuff rigging: ForearmOpenFrontR is registration mesh (opacity 0.0);
        # ForearmOpenBackR stays at opacity 1.0 and folds behind wrist via lining() when oc=1.
        if side == "Right":
            for name in ("ForearmOpenFrontR", "ForearmOpenBackR"):
                target = meshes[name]
                topo = client.call("mesh_get_topology", {"target": target, "limit": 4096})[0]
                keys, defs = [], []
                back = name == "ForearmOpenBackR"
                for fd, oc, cs in product((0, 1), (0, 1), (-45, 0, 70)):
                    key = {p_fd: fd, "ParamArmRightOpenCuff": oc, p_cs: cs}
                    keys.extend([{"op": "seed", "target": target, "key": key},
                                 {"op": "set", "target": target, "key": key, "channels": {"opacity": int(back)}}])
                    if back:
                        defs.extend(g2.offset_surface(target, key, topo,
                                    lambda x, y: lining(x, y, fd, cs, oc)))
                apply_batched(client, "keyform_apply", keys)
                apply_batched(client, "rig_deform", defs, 48)

        for idx, hname in enumerate(hand_names):
            hmesh = meshes[hname]
            hkeys, hdefs = [], []
            curl = "ParamArmRightIndexCurl" if hname == "Hand08" else f"ParamArm{side}Flex"
            htopo = client.call("mesh_get_topology", {"target": hmesh, "limit": 4096})[0]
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
            apply_batched(client, "rig_deform", hdefs, batch_size=48)
            print("Bound", hname, "keys:", len(hkeys) // 2, flush=True)

        bind_cast(client, meshes, side, hand_names)
        print(f"Finished binding {side} arm chain ({len(hand_names)} hands)!", flush=True)

    client.edit("project_save_as", path=str(draft))
    (V2_DIR / "ids.json").write_text(json.dumps({k: v.removeprefix("mesh:") for k, v in meshes.items()}, indent=2) + "\n")
    return {"before": before, "after": client.call("atlas_get")[0]}


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    g2.run_editor(build, PROJECT, OUTPUT, g2.base, Path(__file__).resolve())
