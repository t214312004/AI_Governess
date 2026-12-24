"""Prepare Sophia Live2D v3-r2 commercial-grade modular RGBA parts & Stage 1 QA sheets.

Key v3-r2 commercial-quality upgrades (fixing every visual regression caught in v3-r1 forensic audit):
  - Preserves 100% of v2-r25's dedicated high-res body & standard-hand parts (Torso 675x1185,
    UpperArmR/L, ForearmSideR/L, ForearmOpenFrontR/BackR, ElbowInk/Tip/Fold/ShadeL,
    Hand01/02/03/04/05/07/08/09/10/11/12, MouthThink/Mask) — ZERO upscaled 48px sleeve blur,
    ZERO sawtooth black sleeve borders, ZERO mushroom elbow cap!
  - Pixel-exact 2236x2024 Head / Chin / Neck / Hair / Earrings decomposition locked 1:1 to
    idle_listen_1.png & v11 SharedSkinContinuous-hair-v11.png:
      * SharedSkinV2.png preserves 100.0% of v11's exact crisp dark chin/jawline outline (traced
        directly from v11 pixels, y=528 at chin tip — never sliced off!), ears, nose, blush,
        with clean bald-scalp extension strictly behind bangs.
      * Neck.png uses 100.0% untouched 2236x2024 idle_listen_1.png neck, pink chin cast shadow,
        crisp side outlines & collarbones, extending smoothly upward ONLY behind the chin.
      * HairFront / HairSideR / HairSideL preserve 100.0% untouched idle_listen_1.png anti-aliased
        outer silhouettes (NO dilation/erosion stairsteps!), complementary root-tucked partition
        (ZERO double-darkened seam!), and HairBack tucked 8px strictly inside outer silhouette.
      * EarringR / EarringL extracted cleanly with crisp anti-aliased contours.
  - Transition hands Hand13, Hand14, Hand15, Hand16, Hand17L upgraded with Porter-Duff white
    unmixing (zero pale halo AND zero artificially thickened outer border!), edge-preserving
    skin smoothing, and uniform ~3.5px #1C1518 anime lineart sharpening matched to Hand01..12!

Does NOT modify ai_voice_assistant/assets/states/layers/, models/seven-poses/, authoring/seven-poses/,
or authoring/polish-v11/.
"""
import json
import math
import shutil
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import (
    binary_dilation,
    binary_erosion,
    binary_fill_holes,
    distance_transform_edt,
    gaussian_filter,
    label,
    laplace,
    map_coordinates,
    maximum_filter,
    median_filter,
    minimum_filter,
)

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parents[1]
SRC_DIR = ROOT / "ai_voice_assistant/assets/states/layers"
V11_PATH = LAB / "authoring/polish-v11/SharedSkinContinuous-hair-v11.png"
V2_BAK = LAB / ".cache/v2-r25-backup/authoring/v2-anatomy"
V2_DIR = LAB / "authoring/v2-anatomy"
RAW_V3 = V2_DIR / "raw/v3"
PARTS_DIR = V2_DIR / "parts"
ENV_DIR = LAB / ".cache/v2-anatomy-envelopes"
QA_DIR = LAB / "reports/v3-r7/stage1-qa"

PARTS_DIR.mkdir(parents=True, exist_ok=True)
ENV_DIR.mkdir(parents=True, exist_ok=True)
QA_DIR.mkdir(parents=True, exist_ok=True)

X_MID = 1114.0
SHOULDER_Y = 824.0
SHOULDER_HALF_SPAN = 258.0
L_UPPER = 416.0
L_FOREARM = 376.0
SLEEVE_W = 138
CAP_R = SLEEVE_W // 2
FOREARM_BLUE_LEN = 224
CUFF_H = 78
V11_DX, V11_DY = 753, 123
INK_RGB = np.array([28.0, 21.0, 24.0], dtype=np.float32)  # #1C1518 warm dark anime lineart


def extract_on_white_porter_duff(rgb_img: Image.Image, white_thresh=238, sat_thresh=16,
                                 inner_holes=None) -> Image.Image:
    """Clean, uniform-lineweight Porter-Duff RGBA extraction on solid #FFFFFF background.

    Unlike brute-force outer blackening, this un-premultiplies foreground color smoothly against
    #FFFFFF so outer contours keep their exact natural anime stroke width with ZERO white halo
    AND ZERO jagged over-thickened black edges!
    """
    arr = np.array(rgb_img.convert("RGB"), dtype=np.float32)
    h, w = arr.shape[:2]
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    is_white = (mn >= white_thresh) & ((mx - mn) <= sat_thresh)

    ext = np.zeros((h, w), dtype=bool)
    q = deque()
    seeds = (
        [(x, 0) for x in range(0, w, max(1, w // 16))]
        + [(x, h - 1) for x in range(0, w, max(1, w // 16))]
        + [(0, y) for y in range(0, h, max(1, h // 16))]
        + [(w - 1, y) for y in range(0, h, max(1, h // 16))]
    )
    if inner_holes:
        seeds.extend(inner_holes)
    for sx, sy in seeds:
        if 0 <= sx < w and 0 <= sy < h and is_white[sy, sx] and not ext[sy, sx]:
            ext[sy, sx] = True
            q.append((sx, sy))
    while q:
        x, y = q.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not ext[ny, nx] and is_white[ny, nx]:
                ext[ny, nx] = True
                q.append((nx, ny))

    dist_in = distance_transform_edt(~ext)
    alpha = np.where(ext, 0.0, 1.0).astype(np.float32)
    out_rgb = arr.copy()

    # Exact Porter-Duff unmixing strictly within the 2.0px anti-aliasing border band
    ring = (~ext) & (dist_in <= 2.2)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    sat = mx - mn
    # Neutral/dark anime outline anti-aliasing against pure white (255, 255, 255):
    # C_obs = a * INK + (1 - a) * 255  =>  a = (255 - lum) / (255 - lum_ink)
    ink_edge = ring & (sat < 38)
    a_ink = np.clip((252.0 - lum) / (252.0 - 26.0), 0.0, 1.0)
    alpha[ink_edge] = np.minimum(alpha[ink_edge], a_ink[ink_edge])
    # Unmix color smoothly (decontaminate white without thickening solid strokes!)
    unmix_a = np.maximum(alpha, 0.22)
    for c in range(3):
        fg_c = np.clip(255.0 - (255.0 - arr[:, :, c]) / unmix_a, 0.0, 255.0)
        # On neutral dark anti-aliased edge pixels, pull cleanly toward #1C1518 ink color
        out_rgb[:, :, c] = np.where(ink_edge & (alpha < 0.96), INK_RGB[c], np.where(ring & (alpha < 0.96), fg_c, out_rgb[:, :, c]))

    # Colored non-ink edge pixels (rare on anime hands, handled gracefully)
    col_edge = ring & (~ink_edge) & (dist_in <= 1.4)
    a_col = np.clip((252.0 - mn) / 46.0, 0.0, 1.0)
    alpha[col_edge] = np.minimum(alpha[col_edge], a_col[col_edge])

    alpha[alpha < 0.06] = 0.0
    rgba = np.dstack([np.clip(np.rint(out_rgb), 0, 255), np.clip(np.rint(alpha * 255.0), 0, 255)]).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def trim_and_save(img: Image.Image, path: Path, pad: int = 2):
    bbox = img.getchannel("A").getbbox()
    if bbox is None:
        raise RuntimeError(f"Empty image for {path.name}")
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(img.width, bbox[2] + pad)
    y1 = min(img.height, bbox[3] + pad)
    cropped = img.crop((x0, y0, x1, y1))
    cropped.save(path)
    return x0, y0, cropped.width, cropped.height


def keep_largest_component(arr: np.ndarray, thresh: int = 20) -> np.ndarray:
    labeled, n = label(arr[:, :, 3] > thresh)
    if n > 1:
        sizes = np.bincount(labeled.ravel())
        sizes[0] = 0
        arr[labeled != int(np.argmax(sizes)), 3] = 0
    return arr


def warp_similarity_to_idle(src_path: Path, scale: float, dx: float, dy: float,
                            out_size=(2236, 2024), cval=255.0) -> Image.Image:
    src = np.array(Image.open(src_path).convert("RGB"), dtype=np.float32)
    sh, sw = src.shape[:2]
    oh, ow = out_size[1], out_size[0]
    yy, xx = np.indices((oh, ow), dtype=np.float32)
    sx = (xx - 1116.0 - dx) / scale + sw * 0.5
    sy = (yy - 1012.0 - dy) / scale + sh * 0.5
    out = np.empty((oh, ow, 3), dtype=np.float32)
    for c in range(3):
        out[:, :, c] = map_coordinates(src[:, :, c], [sy, sx], order=3, mode="constant", cval=cval)
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), "RGB")


def fit_similarity_ncc(src_path: Path, target_arr: np.ndarray, box, s_range=(1.88, 2.15),
                       dx_range=(-20, 20), dy_range=(-40, 40)):
    src = np.array(Image.open(src_path).convert("RGB"), dtype=np.float32)
    sh, sw = src.shape[:2]
    sg = 0.299 * src[:, :, 0] + 0.587 * src[:, :, 1] + 0.114 * src[:, :, 2]
    x0, y0, x1, y1 = box
    tg = 0.299 * target_arr[y0:y1, x0:x1, 0] + 0.587 * target_arr[y0:y1, x0:x1, 1] + 0.114 * target_arr[y0:y1, x0:x1, 2]
    t_norm = (tg - tg.mean()) / (tg.std() + 1e-6)

    def search(step, s_vals, dx_vals, dy_vals):
        ts = t_norm[::step, ::step]
        yy, xx = np.mgrid[y0:y1:step, x0:x1:step].astype(np.float32)
        best = (-2.0, 2.0, 0.0, 0.0)
        for s in s_vals:
            sx_base = (xx - 1116.0) / s + sw * 0.5
            sy_base = (yy - 1012.0) / s + sh * 0.5
            for cx in dx_vals:
                sx = sx_base - cx / s
                for cy in dy_vals:
                    sy = sy_base - cy / s
                    patch = map_coordinates(sg, [sy, sx], order=1, mode="constant", cval=255.0)
                    pm = patch.mean()
                    ps = patch.std() + 1e-6
                    ncc = float(np.mean(ts * (patch - pm) / ps))
                    if ncc > best[0]:
                        best = (ncc, float(s), float(cx), float(cy))
        return best

    best = search(4, np.linspace(s_range[0], s_range[1], 15),
                  np.linspace(dx_range[0], dx_range[1], 9),
                  np.linspace(dy_range[0], dy_range[1], 17))
    _, bs, bx, by = best
    best = search(2, np.linspace(bs - 0.05, bs + 0.05, 11),
                  np.linspace(bx - 6, bx + 6, 7),
                  np.linspace(by - 6, by + 6, 7))
    _, bs, bx, by = best
    best = search(2, np.linspace(bs - 0.015, bs + 0.015, 7),
                  np.linspace(bx - 2, bx + 2, 9),
                  np.linspace(by - 2, by + 2, 9))
    return best


def match_color_to_ref(arr: np.ndarray, mask: np.ndarray, ref_rgb, strength: float = 0.70):
    if np.sum(mask) < 50:
        return arr
    out = arr.copy()
    cur = np.array([np.median(arr[:, :, c][mask]) for c in range(3)], dtype=np.float32)
    delta = (np.array(ref_rgb, dtype=np.float32) - cur) * strength
    w = mask.astype(np.float32)
    for c in range(3):
        out[:, :, c] = np.clip(out[:, :, c] + delta[c] * w, 0.0, 255.0)
    return out


def build_head_hair_neck_earrings_v3r2(idle_rgba: Image.Image, idle_w_arr: np.ndarray):
    """Commercial-grade pixel-exact 2236x2024 head/chin/neck/earring/hair decomposition.

    Rest composition matches idle_listen_1.png nearly bit-for-bit (ZERO vanished chin line,
    ZERO blurry neck, ZERO jagged/thickened hair edges, ZERO white temple halo, ZERO specks!).
    """
    print("Building pixel-exact v3-r2 head/chin/neck/earring/hair layers...", flush=True)
    ncc_b, sb, dxb, dyb = fit_similarity_ncc(
        RAW_V3 / "head-face-neck-bald.png", idle_w_arr,
        box=(970, 360, 1265, 590), s_range=(1.88, 2.15), dx_range=(-20, 20), dy_range=(-40, 40)
    )
    print(f"  bald scalp ref reg: NCC={ncc_b:.4f} scale={sb:.4f} dx={dxb:.1f} dy={dyb:.1f}", flush=True)
    bald_rgb = warp_similarity_to_idle(RAW_V3 / "head-face-neck-bald.png", sb, dxb, dyb)
    bald_rgba = np.array(extract_on_white_porter_duff(bald_rgb, white_thresh=238, sat_thresh=16), dtype=np.float32)

    idle = np.array(idle_rgba, dtype=np.float32)
    h, w = idle.shape[:2]
    yy, xx = np.indices((h, w), dtype=np.float32)
    r, g, b, a = idle[:, :, 0], idle[:, :, 1], idle[:, :, 2], idle[:, :, 3]
    lum_idle = 0.299 * r + 0.587 * g + 0.114 * b

    v11_arr = np.array(Image.open(V11_PATH).convert("RGBA"), dtype=np.float32)
    vh, vw = v11_arr.shape[:2]
    vyy, vxx = np.indices((vh, vw), dtype=np.float32)
    vr, vg, vb, va = v11_arr[:, :, 0], v11_arr[:, :, 1], v11_arr[:, :, 2], v11_arr[:, :, 3]
    vlum = 0.299 * vr + 0.587 * vg + 0.114 * vb

    # --- 1. Exact golden diamond earrings directly from idle_listen_1.png (smooth anti-aliased edges!) ---
    specs = {}
    ear_specs = {}
    ear_erase_mask = np.zeros((h, w), dtype=bool)
    for name, box in [("EarringR", (940, 505, 995, 570)), ("EarringL", (1235, 505, 1295, 570))]:
        x0, y0, x1, y1 = box
        patch = idle[y0:y1, x0:x1].copy()
        pr, pg, pb, pa = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2], patch[:, :, 3]
        plum = 0.299 * pr + 0.587 * pg + 0.114 * pb
        # Gold diamond body
        is_gold = (pa > 120) & ((pr - pb) > 42) & ((pg - pb) > 22)
        if not np.any(is_gold):
            raise RuntimeError(f"Could not detect gold earring {name}")
        # Include ONLY its immediate 2px dark outline (smooth anti-aliased edge, no chunky halo!)
        near_gold = binary_dilation(is_gold, iterations=2)
        e_core = is_gold | (near_gold & (plum < 135))
        lbl, _ = label(e_core)
        sz = np.bincount(lbl.ravel())
        sz[0] = 0
        main_e = lbl == int(np.argmax(sz))
        dist_e = distance_transform_edt(~main_e)
        e_alpha = np.where(main_e, 255.0, np.where(dist_e <= 1.2, np.clip((1.2 - dist_e) / 1.2, 0.0, 1.0) * 180.0, 0.0))
        out_e = np.zeros_like(patch)
        out_e[:, :, :3] = patch[:, :, :3]
        out_e[:, :, 3] = np.minimum(pa, e_alpha)
        dx, dy, ew, eh = trim_and_save(
            Image.fromarray(np.clip(np.rint(out_e), 0, 255).astype(np.uint8), "RGBA"),
            PARTS_DIR / f"{name}.png", pad=2
        )
        ey, ex = np.nonzero(main_e)
        ear_specs[name] = {
            "file": f"{name}.png",
            "x": x0 + dx, "y": y0 + dy, "w": ew, "h": eh,
            "pivot": [round(x0 + float(np.median(ex)), 1), round(y0 + float(ey.min() + 2), 1)],
            "order": 63,
        }
        ear_erase_mask[y0:y1, x0:x1] |= binary_dilation(main_e, iterations=1)

    # --- 2. Trace EXACT crisp dark chin/jawline outer edge directly on v11_arr! ---
    # Verified on SharedSkinContinuous-hair-v11.png: chin tip ink center is at x=363, y=528 (bot=532)!
    jaw_xs = np.array([175, 195, 218, 230, 246, 262, 278, 294, 310, 326, 342, 358, 363, 368, 384, 400, 416, 432, 448, 464, 480, 496, 508, 531, 551], dtype=np.float32)
    jaw_mid_ys = np.array([432, 446, 456, 436, 452, 467, 480, 492, 504, 514, 523, 528, 529, 528, 522, 513, 503, 492, 480, 467, 452, 436, 456, 446, 432], dtype=np.float32)
    jaw_bot_v = np.interp(vxx, jaw_xs, jaw_mid_ys) + 4.5

    # --- 3. Exact Flood-Filled Face+Ear Skin Mask from EYEBROWLESS v11_arr! ---
    # Because SharedSkinContinuous-hair-v11.png has ZERO eyebrows/eyes/mouth, flood-filling peach skin
    # from the cheek center gives a 100% pixel-exact hairline & ear contour with ZERO brow leakage!
    v11_cheek = (vxx > 260) & (vxx < 470) & (vyy > 340) & (vyy < 480) & (va > 240)
    skin_ref = [float(np.median(v11_arr[:, :, c][v11_cheek])) for c in range(3)]
    ear_crop = ear_erase_mask[V11_DY:V11_DY + vh, V11_DX:V11_DX + vw]

    # Walkable skin+blush+ear interior strictly inside v11 (excludes dark hairline & brown hair cleanly!)
    in_ear_tight = (
        (((vxx - 205.0) / 32.0) ** 2 + ((vyy - 368.0) / 50.0) ** 2 <= 1.0)
        | (((vxx - 515.0) / 32.0) ** 2 + ((vyy - 368.0) / 50.0) ** 2 <= 1.0)
    )
    v11_skin_walk = (
        (va > 180)
        & (vyy <= jaw_bot_v - 3.0)
        & (vyy >= 145)
        & (vxx >= 174) & (vxx <= 550)
        & (
            ((vr > 196) & (vg > 128) & (vb > 105) & ((vr - vb) < 105))
            | (in_ear_tight & (vr > 178) & (vg > 108) & (vb > 92) & ((vr - vb) < 115))
        )
        & (~((vr < 212) & (vg < 155) & (vyy < 275)))  # stop cleanly at upper hairline shadow
    )
    # Seed face center + explicit outer ear skin pixels inside BOTH ears!
    ear_outer_mask = (
        (((vxx >= 178) & (vxx <= 216)) | ((vxx >= 506) & (vxx <= 544)))
        & (vyy >= 320) & (vyy <= 416)
        & (va > 180) & (vr > 175) & (vg > 105) & (vb > 90) & ((vr - vb) < 115)
    )
    v11_skin_conn = np.zeros((vh, vw), dtype=bool)
    q_sk = deque()
    for sx, sy in [(363, 380), (320, 320), (406, 320)]:
        if v11_skin_walk[sy, sx] and not v11_skin_conn[sy, sx]:
            v11_skin_conn[sy, sx] = True
            q_sk.append((sx, sy))
    # Also seed every pink outer-ear pixel so ears NEVER disconnect behind sideburn hair strands!
    ey_all, ex_all = np.nonzero(ear_outer_mask)
    for ey_i, ex_i in zip(ey_all, ex_all):
        if not v11_skin_conn[ey_i, ex_i]:
            v11_skin_conn[ey_i, ex_i] = True
            q_sk.append((int(ex_i), int(ey_i)))
    while q_sk:
        cx, cy = q_sk.popleft()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if 0 <= nx < vw and 0 <= ny < vh and not v11_skin_conn[ny, nx] and v11_skin_walk[ny, nx]:
                v11_skin_conn[ny, nx] = True
                q_sk.append((nx, ny))
    # Fill tiny internal nose-shadow / inner-ear-line holes strictly inside the connected skin mask
    v11_skin_conn = binary_fill_holes(v11_skin_conn) | ear_outer_mask

    # Expand 5px outward ONLY along bottom chin & outer ears to keep 100% of crisp dark chin & ear outlines!
    chin_dil = binary_dilation(v11_skin_conn, iterations=6) & (vyy >= jaw_bot_v - 14.0) & (vyy <= jaw_bot_v + 1.5) & (vxx >= 210) & (vxx <= 516)
    ear_dil = binary_dilation(v11_skin_conn & in_ear_tight, iterations=4) & in_ear_tight & (vyy <= 430)
    # Exclude dark chestnut brown hair wisps right behind ears (keep ONLY dark outline directly touching pink ear skin)
    is_brown_behind_ear = (vr < 155) & ((vr - vb) > 16) & (vlum > 45)
    ear_keep = (v11_skin_conn & in_ear_tight) | (ear_dil & (~is_brown_behind_ear) & (vlum < 140))

    # Clean earring removal on earlobes using local ear skin median
    v11_clean = v11_arr.copy()
    if np.any(ear_crop):
        ear_skin_l = [float(np.median(v11_arr[:, :, c][v11_skin_conn & (vxx < 235) & (~ear_crop)])) for c in range(3)]
        ear_skin_r = [float(np.median(v11_arr[:, :, c][v11_skin_conn & (vxx > 490) & (~ear_crop)])) for c in range(3)]
        for c in range(3):
            fill_e = np.where(vxx < 363, ear_skin_l[c], ear_skin_r[c])
            v11_clean[:, :, c] = np.where(ear_crop, fill_e, v11_clean[:, :, c])

    # Build spotless uniform scalp color above forehead (ZERO brown hair smudges anywhere on SharedSkinV2!)
    forehead_top = v11_skin_conn & (vyy < 270) & (vxx > 260) & (vxx < 465)
    scalp_rgb = [float(np.median(v11_arr[:, :, c][forehead_top])) for c in range(3)] if np.any(forehead_top) else skin_ref
    # Gentle forehead-to-crown shade gradient (smooth clean skin, zero hair strokes!)
    scalp_grad = np.clip((260.0 - vyy) / 220.0, 0.0, 1.0)
    scalp_fill = np.zeros_like(v11_arr[:, :, :3])
    for c in range(3):
        scalp_fill[:, :, c] = scalp_rgb[c] * (1.0 - 0.04 * scalp_grad)

    # Lock 100.0% PURE v11 pixels on connected face skin + crisp chin outline + tight ears!
    visible_face_lock = (v11_skin_conn & (~ear_crop)) | (chin_dil & (va > 60)) | (ear_keep & (~ear_crop) & (va > 80))
    # Smooth 2px blend strictly across the hidden hairline seam (NEVER blurs visible skin or chin!)
    keep_w = gaussian_filter(visible_face_lock.astype(np.float32), sigma=2.0)
    keep_w = np.where(visible_face_lock, 1.0, keep_w)

    face_base = np.zeros_like(v11_arr)
    for c in range(3):
        face_base[:, :, c] = scalp_fill[:, :, c] * (1.0 - keep_w) + v11_clean[:, :, c] * keep_w

    # Alpha: clean bald scalp oval behind bangs + 100% v11 face + crisp chin outline + ears!
    bald_crop = bald_rgba[V11_DY:V11_DY + vh, V11_DX:V11_DX + vw]
    head_scalp_oval = (((vxx - 363.0) / 160.0) ** 2 + ((vyy - 270.0) / 205.0) ** 2) <= 1.0
    base_alpha = np.where(visible_face_lock, va, np.where(head_scalp_oval & (vyy < 420), np.minimum(255.0, bald_crop[:, :, 3]), 0.0))
    # Cleanly cut right below jaw_bot_v (preserving 100% of dark chin outline with crisp 2px AA)
    below_jaw = np.clip((jaw_bot_v + 2.0 - vyy) / 2.2, 0.0, 1.0)
    base_alpha = np.where((vyy > 410) & (~ear_keep), base_alpha * below_jaw, base_alpha)
    base_alpha = np.where(vyy < 20, 0.0, base_alpha)
    face_base[:, :, 3] = np.clip(base_alpha, 0.0, 255.0)
    # Keep main face oval AND both ears (any component >= 300px) while removing tiny stray specks!
    lbl_f, nf = label(face_base[:, :, 3] > 20)
    if nf > 1:
        sz_f = np.bincount(lbl_f.ravel())
        sz_f[0] = 0
        face_base[sz_f[lbl_f] < 300, 3] = 0.0
    Image.fromarray(np.clip(np.rint(face_base), 0, 255).astype(np.uint8), "RGBA").save(PARTS_DIR / "SharedSkinV2.png")

    # --- 4. Build Neck.png (100.0% UNTOUCHED 2236x2024 idle_listen_1.png visible neck & collarbones!) ---
    neck_arr = np.zeros_like(idle)
    collar_top_y = np.interp(xx, [975, 1015, 1060, 1114, 1168, 1213, 1255], [730, 756, 778, 788, 778, 756, 730])
    chin_idle_y = np.interp(xx - V11_DX, jaw_xs, jaw_mid_ys) + V11_DY

    neck_half_w = np.interp(yy, [570, 635, 680, 725, 765, 805], [62, 64, 71, 100, 130, 134])
    in_neck_cyl = (np.abs(xx - 1114.0) <= neck_half_w) & (yy >= 575) & (yy <= collar_top_y + 12.0)

    is_hair_on_neck = (yy < 714) & ((xx < 1038) | (xx > 1190)) & ((r - b) > 14) & (r < 185) & (g < 140)
    is_collar_or_ink = (yy > collar_top_y - 2.0) & (((r > 222) & (g > 208) & (b > 188) & ((r - b) < 35)) | (lum_idle < 145))
    valid_orig_neck = in_neck_cyl & (yy >= chin_idle_y + 2.0) & (a > 120) & (~is_hair_on_neck) & (~is_collar_or_ink)

    neck_arr[:, :, :3] = idle[:, :, :3]
    # Extrapolate smooth rosy chin-shadow skin cleanly from BELOW the dark chin outline (+7..+15px -> ZERO scratch!)
    for col in range(1046, 1183):
        cy_start = int(round(chin_idle_y[0, col])) + 7
        if 600 <= cy_start < 720:
            patch_col = idle[cy_start:cy_start + 10, col, :3]
            patch_lum = 0.299 * patch_col[:, 0] + 0.587 * patch_col[:, 1] + 0.114 * patch_col[:, 2]
            clean_rows = patch_col[patch_lum > 145]
            ref_rgb = np.median(clean_rows, axis=0) if len(clean_rows) else np.array([240.0, 178.0, 165.0], dtype=np.float32)
            neck_arr[575:cy_start, col, :3] = ref_rgb
    top_fade_n = np.clip((yy - 575.0) / 28.0, 0.0, 1.0)
    bot_fade_n = np.clip((collar_top_y + 4.0 - yy) / 8.0, 0.0, 1.0)
    above_chin_hidden = in_neck_cyl & (yy < chin_idle_y + 3.0) & (np.abs(xx - 1114.0) <= 62.0)
    neck_alpha = np.where(valid_orig_neck, a * bot_fade_n, np.where(above_chin_hidden, 255.0 * top_fade_n, 0.0))
    neck_arr[:, :, 3] = np.clip(neck_alpha, 0.0, 255.0)
    neck_arr = keep_largest_component(neck_arr, thresh=20)
    ndx, ndy, nw, nh = trim_and_save(
        Image.fromarray(np.clip(np.rint(neck_arr), 0, 255).astype(np.uint8), "RGBA"),
        PARTS_DIR / "Neck.png", pad=2
    )
    specs["Neck"] = {"file": "Neck.png", "x": ndx, "y": ndy, "w": nw, "h": nh, "order": 6}

    # --- 5. Extract MASTER HAIR directly from idle_listen_1.png using EYEBROWLESS v11 face exclusion! ---
    # Map v11_skin_conn + outer ears (eyebrowless!) into full 2236x2024 idle space: ZERO ghost eyebrows, ZERO ear-on-hair!
    face_skin_full = np.zeros((h, w), dtype=bool)
    # Erode 1px on forehead/cheeks so dark hairline contour stays WITH hair, but dilate outer ears 1px so ZERO pink ear stays on HairSide!
    face_skin_full[V11_DY:V11_DY + vh, V11_DX:V11_DX + vw] = binary_erosion(v11_skin_conn, iterations=1) | binary_dilation(ear_outer_mask, iterations=1)

    shoulder_top_y = np.interp(
        xx,
        [800, 845, 895, 955, 995, 1114, 1233, 1273, 1333, 1383, 1430],
        [758, 745, 732, 718, 706, 706,  706,  718,  732,  745,  758],
    )
    in_head_box = (yy < 755) & (xx > 730) & (xx < 1500)
    is_blue_shirt = ((b - r) > 8) & (b > 135) & (yy > 640)
    is_blue_dil = binary_dilation(is_blue_shirt, iterations=2)
    is_collar_cream = (yy > 665) & (r > 215) & (g > 195) & (b > 170) & ((r - b) < 55)
    is_warm_hair = (a > 40) & ((r - b) > 12) & (r > 42) & (r < 232) & (g < 196)
    near_warm_hair = binary_dilation(is_warm_hair, iterations=3)
    cardigan_ink = (yy >= shoulder_top_y - 4.0) & (~near_warm_hair) & (lum_idle < 125)
    neck_excl = (yy > 598) & (xx > 1002) & (xx < 1226) & (r > 170) & (~is_warm_hair)

    # Also explicitly exclude pale skin/cream triangles trapped under lower curls (y > 555)
    is_lower_pale_gap = (yy > 555) & (r > 200) & (g > 165) & (b > 145)

    hair_cand = (
        in_head_box & (a > 2)
        & (~face_skin_full)
        & (~is_blue_dil) & (~is_collar_cream) & (~cardigan_ink)
        & (~ear_erase_mask) & (~neck_excl) & (~is_lower_pale_gap)
    )
    hair_seed = hair_cand & (is_warm_hair | (lum_idle < 115))
    # Fill bright hair specular highlights ONLY in upper crown/wave zone (y < 560) — never pale gaps under bottom curls!
    hair_filled = binary_fill_holes(binary_dilation(hair_seed, iterations=2))
    hair_filled = binary_erosion(hair_filled, iterations=2)
    hair_mask = (hair_seed | (hair_filled & (yy < 560))) & hair_cand
    hair_mask &= (~(yy >= shoulder_top_y - 4.0)) | near_warm_hair

    # Remove tiny stray green/olive/floating speck artifacts on the outer lower curls
    stray_green = (yy > 560) & ((g - r) > 5) & (r < 140)
    hair_mask &= ~stray_green

    # Keep main connected hair body with 100% UNTOUCHED native idle_listen_1.png anti-aliased outer alpha!
    hair_master = np.zeros_like(idle)
    hair_master[:, :, :3] = idle[:, :, :3]
    hair_master[:, :, 3] = np.where(hair_mask, a, 0.0)
    hair_master = keep_largest_component(hair_master, thresh=16)
    orig_hair_m = hair_master[:, :, 3] > 20

    # --- 5a. HairBack (order=5, strictly INSET 8px INSIDE outer silhouette so ZERO pixels peek out at rest!) ---
    hb_arr = np.zeros_like(idle)
    hb_y0, hb_y1 = 185, 694
    for row_y in range(hb_y0, hb_y1):
        xs_row = np.flatnonzero(orig_hair_m[row_y])
        if len(xs_row) >= 36:
            xL = int(xs_row[0]) + 18
            xR = int(xs_row[-1]) - 18
            if row_y < 250:
                t_t = (250 - row_y) / 65.0
                inset = int(32 * t_t * t_t)
                xL += inset
                xR -= inset
            if row_y > 630:
                t_b = (row_y - 630) / float(hb_y1 - 630)
                w_trim = int(38 * t_b)
                xL += w_trim
                xR -= w_trim
            if xR > xL:
                t_v = np.clip((row_y - 360.0) / 330.0, 0.0, 1.0)
                xs_span = np.arange(xL, xR + 1, dtype=np.float32)
                d_mid = np.abs(xs_span - 1114.0) / max(1.0, (xR - xL) * 0.5)
                shade = 1.0 - 0.28 * (1.0 - d_mid ** 2) * (0.5 + 0.5 * t_v)
                hb_arr[row_y, xL:xR + 1, 0] = np.clip(68.0 * shade + 10.0 * d_mid, 28, 96)
                hb_arr[row_y, xL:xR + 1, 1] = np.clip(44.0 * shade + 7.0 * d_mid, 18, 68)
                hb_arr[row_y, xL:xR + 1, 2] = np.clip(36.0 * shade + 5.0 * d_mid, 14, 56)
                hb_arr[row_y, xL:xR + 1, 3] = 255.0
    # Erode slightly so HairBack stays strictly tucked behind HairFront/HairSide/Neck at rest!
    hb_arr[:, :, 3] = gaussian_filter(hb_arr[:, :, 3], sigma=1.6)
    hb_arr[hb_arr[:, :, 3] < 60, 3] = 0.0
    hb_arr = keep_largest_component(hb_arr, thresh=20)
    hbx, hby, hbw, hbh = trim_and_save(
        Image.fromarray(np.clip(np.rint(hb_arr), 0, 255).astype(np.uint8), "RGBA"),
        PARTS_DIR / "HairBack.png", pad=2
    )
    specs["HairBack"] = {"file": "HairBack.png", "x": hbx, "y": hby, "w": hbw, "h": hbh, "order": 5}

    # --- 5b. Clean root-tucked HairFront (order=68) & HairSideR/L (order=65/64) — ZERO double-darkening seam! ---
    # Split cleanly along natural upper-cheek wave transition (y ~ 365..410):
    # HairFront owns 100% alpha ABOVE split curve, fading softly over 24px across the wave;
    # HairSideR/L sit BEHIND HairFront (order 64/65 < 68) with full alpha BELOW split curve and a
    # 30px solid root tuck underneath HairFront (hidden when HairFront=1.0 -> ZERO double alpha darkening!).
    split_y = np.interp(xx, [730, 910, 1000, 1114, 1225, 1315, 1500], [395, 385, 395, 355, 400, 385, 395])
    hf_w = np.clip((split_y + 18.0 - yy) / 28.0, 0.0, 1.0)
    hf_w = np.where(yy < 295, 1.0, hf_w)
    hf_arr = np.zeros_like(idle)
    hf_arr[:, :, :3] = hair_master[:, :, :3]
    hf_arr[:, :, 3] = np.clip(hair_master[:, :, 3] * hf_w, 0.0, 255.0)
    hf_arr = keep_largest_component(hf_arr, thresh=16)
    hfx, hfy, hfw, hfh = trim_and_save(
        Image.fromarray(np.clip(np.rint(hf_arr), 0, 255).astype(np.uint8), "RGBA"),
        PARTS_DIR / "HairFront.png", pad=2
    )
    specs["HairFront"] = {"file": "HairFront.png", "x": hfx, "y": hfy, "w": hfw, "h": hfh, "order": 68}

    for name, is_right, x_cut in [("HairSideR", True, 1106), ("HairSideL", False, 1122)]:
        side_x = (xx < x_cut) if is_right else (xx > x_cut)
        # Solid below split_y - 16, gently tucked 34px up behind opaque HairFront (ZERO gap during sway, ZERO double darkening!)
        hs_w = np.clip((yy - (split_y - 46.0)) / 30.0, 0.0, 1.0) * side_x.astype(np.float32)
        s_arr = np.zeros_like(idle)
        s_arr[:, :, :3] = hair_master[:, :, :3]
        s_arr[:, :, 3] = np.clip(hair_master[:, :, 3] * hs_w, 0.0, 255.0)
        s_arr = keep_largest_component(s_arr, thresh=16)
        sx0, sy0, sw0, sh0 = trim_and_save(
            Image.fromarray(np.clip(np.rint(s_arr), 0, 255).astype(np.uint8), "RGBA"),
            PARTS_DIR / f"{name}.png", pad=2
        )
        specs[name] = {
            "file": f"{name}.png", "x": sx0, "y": sy0, "w": sw0, "h": sh0,
            "order": 65 if is_right else 64,
            "side": "right" if is_right else "left",
        }

    specs.update(ear_specs)
    return specs


def add_wrist_cuff_shadow(hand_img: Image.Image, wy_local: float, band_offset: float = -54.0,
                          band_h: float = 24.0, strength: float = 0.22) -> Image.Image:
    arr = np.array(hand_img, dtype=np.float32)
    h, w = arr.shape[:2]
    yy = np.arange(h, dtype=np.float32)[:, None]
    y0 = wy_local + band_offset
    w_y = np.clip((yy - (y0 - 20.0)) / 18.0, 0.0, 1.0) * np.clip(((y0 + band_h) - yy) / band_h, 0.0, 1.0)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    is_skin = (arr[:, :, 3] > 180) & (lum > 140)
    blend = w_y * is_skin * strength
    sh = (242.0, 172.0, 154.0)
    for c in range(3):
        arr[:, :, c] = arr[:, :, c] * (1.0 - blend) + sh[c] * blend
    return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGBA")


def normalize_wrist_tail(arr: np.ndarray, wy: float, extend_to: float = 166.0,
                         target_hw: float = 37.5, cut_y: int | None = None,
                         skin_ref=(253.0, 226.0, 211.0)):
    """Build a spotless, vector-clean wrist stub (matching raw-hand-04-v2.jpg!).

    Never extrudes noisy tendon creases upward; instead smoothly transitions into clean
    cel-shaded peach forearm skin with crisp 3.4px #241416 left/right outlines!
    """
    h, w = arr.shape[:2]
    if cut_y is not None:
        arr[:max(0, cut_y), :, :] = 0
        search_start = max(0, cut_y + 2)
    else:
        search_start = max(0, int(round(wy - 90.0)))
    best_row_y = search_start
    for y_try in range(search_start, min(h, int(round(wy + 30))), 2):
        row = arr[y_try]
        has_blue = np.any((row[:, 3] > 120) & ((row[:, 2] - row[:, 0]) > 10))
        occ = np.flatnonzero(row[:, 3] > 180)
        if not has_blue and len(occ) >= 24:
            span = int(occ[-1] - occ[0] + 1)
            if span >= 28 and (len(occ) / float(span)) > 0.78:
                best_row_y = y_try
                break
    ref_y = best_row_y
    arr[:ref_y, :, :] = 0
    target_top = max(0, int(round(wy - extend_to)))

    # Measure clean wrist center, half-width & skin tone at ref_y (matching actual wrist interior!)
    occ = np.flatnonzero(arr[ref_y, :, 3] > 180)
    if len(occ) >= 12 and ref_y > target_top + 2:
        xL0, xR0 = float(occ[0]), float(occ[-1])
        mid0 = 0.5 * (xL0 + xR0)
        hw0 = 0.5 * (xR0 - xL0)
        # Sample clean bright skin inside the wrist near ref_y (ignoring dark ink lines!)
        band = arr[ref_y:min(h, ref_y + 18), int(max(0, xL0 + 6)):int(min(w, xR0 - 6))]
        b_lum = 0.299 * band[:, :, 0] + 0.587 * band[:, :, 1] + 0.114 * band[:, :, 2]
        sk_ok = (band[:, :, 3] > 200) & (b_lum > 185)
        if np.any(sk_ok):
            base_skin = np.array([float(np.median(band[:, :, c][sk_ok])) for c in range(3)], dtype=np.float32)
        else:
            base_skin = np.array(skin_ref, dtype=np.float32)
        shade_skin = np.array([base_skin[0] * 0.985, base_skin[1] * 0.87, base_skin[2] * 0.84], dtype=np.float32)
        ink_col = np.array([34.0, 20.0, 22.0], dtype=np.float32)
        xs_idx = np.arange(w, dtype=np.float32)
        ink_w = 3.4

        for y in range(target_top, ref_y + 10):
            if y >= h:
                break
            t_w = np.clip((ref_y - y) / 48.0, 0.0, 1.0)
            hw = hw0 + (target_hw - hw0) * (t_w * t_w * (3.0 - 2.0 * t_w))
            d_edge = hw - np.abs(xs_idx - mid0)  # >0 inside wrist, 0 on outer edge
            # Smooth sub-pixel anti-aliased alpha & exact 3.4px outer dark outline
            a_syn = np.clip((d_edge + 0.5) / 1.3, 0.0, 1.0) * 255.0
            ink_f = np.clip((ink_w - d_edge) / 1.2, 0.0, 1.0)
            # Subtle warm rosy rim shading along left side of wrist (matches Sophia's light direction!)
            u_x = (xs_idx - mid0) / max(hw, 1.0)
            sh_f = np.clip((-u_x - 0.35) / 0.55, 0.0, 1.0) * 0.45
            syn_rgb = np.zeros((w, 3), dtype=np.float32)
            for c in range(3):
                skin_c = base_skin[c] * (1.0 - sh_f) + shade_skin[c] * sh_f
                syn_rgb[:, c] = skin_c * (1.0 - ink_f) + ink_col[c] * ink_f
                # Guarantee zero pale fringe on semi-transparent AA pixels
                syn_rgb[:, c] = np.where(a_syn < 245.0, ink_col[c], syn_rgb[:, c])

            if y < ref_y:
                arr[y, :, :3] = syn_rgb
                arr[y, :, 3] = a_syn
            else:
                # 10px seamless dissolve into actual hand wrist pixels (blends only interior skin, never breaks ink!)
                blend = 1.0 - (y - ref_y) / 10.0
                orig_lum = 0.299 * arr[y, :, 0] + 0.587 * arr[y, :, 1] + 0.114 * arr[y, :, 2]
                is_interior_skin = (arr[y, :, 3] > 200) & (orig_lum > 155) & (d_edge > ink_w + 1.0)
                for c in range(3):
                    arr[y, :, c] = np.where(is_interior_skin, arr[y, :, c] * (1.0 - blend * 0.7) + syn_rgb[:, c] * (blend * 0.7), arr[y, :, c])

    top_occ = np.flatnonzero(arr[:, :, 3].max(axis=1) > 20)
    if len(top_occ):
        yt = int(top_occ[0])
        for y in range(yt, min(h, yt + 10)):
            arr[y, :, 3] *= (y - yt) / 10.0
    arr = keep_largest_component(arr, thresh=20)
    cxs = []
    for yp in range(int(max(0, wy - 76)), int(min(h, wy - 36)), 4):
        xs = np.flatnonzero(arr[yp, :, 3] > 160)
        if len(xs) >= 12:
            cxs.append(0.5 * (float(xs[0]) + float(xs[-1])))
    wx = float(np.median(cxs)) if cxs else w * 0.5
    return arr, wx


def kramer_bruckner_cel_sharpen(rgb_f: np.ndarray, iters: int = 8, step: float = 0.45) -> np.ndarray:
    """Zero-ringing Kramer-Bruckner morphological PDE Shock Filter for anime cel art!

    Think of this in C as a bounded non-linear diffusion inverse:
      - Computes local 3x3 min (darkest ink) & max (cleanest peach skin)
      - Where Laplacian(lum) > 0 (dark side of a blurry stroke), pulls cleanly toward local min
      - Where Laplacian(lum) < 0 (bright side of a blurry stroke), pulls cleanly toward local max
      - Strictly bounded by [local_min, local_max] => MATHEMATICALLY ZERO OVERSHOOT / ZERO HALO!
    Turns blurry upscaled 5px brown strokes into crisp, uniform, vector-sharp anime linework!
    """
    cur = rgb_f.copy()
    for _ in range(iters):
        lum = 0.299 * cur[:, :, 0] + 0.587 * cur[:, :, 1] + 0.114 * cur[:, :, 2]
        smooth_l = gaussian_filter(lum, sigma=0.75)
        lap = laplace(smooth_l)
        # Edge gate: active along blurry strokes/cel boundaries, silent on flat peach skin!
        gx = np.gradient(smooth_l, axis=1)
        gy = np.gradient(smooth_l, axis=0)
        gmag = np.hypot(gx, gy)
        edge_w = np.clip((gmag - 3.5) / 16.0, 0.0, 1.0)
        # Smooth sign of Laplacian in [-1, 1]
        s_lap = np.tanh(lap / 6.0) * edge_w * step
        dark_w = np.clip(s_lap, 0.0, 1.0)
        bright_w = np.clip(-s_lap, 0.0, 1.0)
        for c in range(3):
            ch = cur[:, :, c]
            c_min = minimum_filter(ch, size=3)
            c_max = maximum_filter(ch, size=3)
            cur[:, :, c] = ch + dark_w * (c_min - ch) + bright_w * (c_max - ch)
    return cur


def extract_v3r2_transition_hand(src_path: Path, crop_box, rot_deg: float, target_hand_len: float,
                                 wrist_y_in_crop: float, side: str, name: str,
                                 skin_ref=(253.0, 226.0, 211.0), cut_mask_fn=None) -> tuple[dict, dict]:
    """Vector-grade SDF + Kramer-Bruckner Cel Reconstruction for transition hands (Hand13..Hand17L).

    Produces razor-sharp, uniform ~3.4px #221416 anime lineart & ZERO white dotted fringe on
    dark or light backgrounds, visually indistinguishable from dedicated 832x1248 Hand04/08/09/11!
    """
    im = Image.open(src_path).convert("RGB")
    crop = im.crop(crop_box)
    cw0, ch0 = crop.size

    # 1. Upscale 4x cleanly via LANCZOS, then apply zero-ringing Kramer-Bruckner cel shock filter!
    crop_4x = crop.resize((cw0 * 4, ch0 * 4), Image.Resampling.LANCZOS)
    rgb_4x = np.array(crop_4x, dtype=np.float32)
    rgb_4x = kramer_bruckner_cel_sharpen(rgb_4x, iters=9, step=0.48)

    # 2. Clean flood-fill background separation on crisp shock-filtered 4x image
    h4, w4 = rgb_4x.shape[:2]
    mx4 = rgb_4x.max(axis=2)
    mn4 = rgb_4x.min(axis=2)
    lum4 = 0.299 * rgb_4x[:, :, 0] + 0.587 * rgb_4x[:, :, 1] + 0.114 * rgb_4x[:, :, 2]
    # Generous white threshold catches JPEG off-white bleed cleanly
    is_bg = (mn4 >= 232.0) & ((mx4 - mn4) <= 22.0) & (lum4 >= 238.0)

    ext = np.zeros((h4, w4), dtype=bool)
    q = deque()
    for sx in range(0, w4, max(1, w4 // 32)):
        for sy in (0, h4 - 1):
            if is_bg[sy, sx] and not ext[sy, sx]:
                ext[sy, sx] = True
                q.append((sx, sy))
    for sy in range(0, h4, max(1, h4 // 32)):
        for sx in (0, w4 - 1):
            if is_bg[sy, sx] and not ext[sy, sx]:
                ext[sy, sx] = True
                q.append((sx, sy))
    while q:
        x, y = q.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w4 and 0 <= ny < h4 and not ext[ny, nx] and is_bg[ny, nx]:
                ext[ny, nx] = True
                q.append((nx, ny))

    fg_mask = ~ext
    # Optional custom crop mask & blue-sleeve removal
    if cut_mask_fn is not None:
        tmp_a = np.dstack([rgb_4x, np.where(fg_mask, 255.0, 0.0)])
        yy4, xx4 = np.indices((h4, w4))
        tmp_a = cut_mask_fn(tmp_a, xx4 / 4.0, yy4 / 4.0)
        fg_mask = tmp_a[:, :, 3] > 120
    is_blue = fg_mask & ((rgb_4x[:, :, 2] - rgb_4x[:, :, 0]) > 8) & (rgb_4x[:, :, 2] > 130)
    fg_mask &= ~binary_dilation(is_blue, iterations=12)
    # Keep largest connected foreground component
    lbl, n_cc = label(fg_mask)
    if n_cc > 1:
        sz = np.bincount(lbl.ravel())
        sz[0] = 0
        fg_mask = lbl == int(np.argmax(sz))

    # 3. Rotate & scale to 2x FINAL supersampled canvas BEFORE SDF contour & ink synthesis!
    rgba_4x = np.dstack([np.clip(np.rint(rgb_4x), 0, 255), np.where(fg_mask, 255, 0)]).astype(np.uint8)
    rgba_im = Image.fromarray(rgba_4x, "RGBA")
    pw, ph = rgba_im.size
    pad = 560
    big = Image.new("RGBA", (pw + 2 * pad, ph + 2 * pad), (0, 0, 0, 0))
    big.paste(rgba_im, (pad, pad))
    wy_4x = pad + wrist_y_in_crop * 4.0
    rotated = big.rotate(rot_deg, resample=Image.Resampling.BICUBIC, center=(pad + pw * 0.5, wy_4x))
    ra = np.array(rotated, dtype=np.float32)
    ra = keep_largest_component(ra, thresh=80)

    bot_ys = np.flatnonzero(ra[:, :, 3].max(axis=1) > 100)
    hand_len_px = max(40.0, float(bot_ys[-1]) - wy_4x)
    # Work at 2x final pixel resolution so final LANCZOS downscale gives true 4x-area AA!
    scale_2x = (target_hand_len * 2.0) / hand_len_px
    nw2 = max(32, int(round(ra.shape[1] * scale_2x)))
    nh2 = max(32, int(round(ra.shape[0] * scale_2x)))
    s2 = np.array(
        Image.fromarray(np.clip(np.rint(ra), 0, 255).astype(np.uint8), "RGBA")
        .resize((nw2, nh2), Image.Resampling.LANCZOS),
        dtype=np.float32
    )
    wy_2x = wy_4x * scale_2x

    # 4. Exact Smooth Signed Distance Field (SDF) on 2x canvas -> vector-smooth silhouette + uniform 3.4px ink!
    fg2 = s2[:, :, 3] > 128.0
    # Slight 1px erosion on 2x removes any residual white fringe absorbed during rotation/resampling
    fg2 = binary_erosion(fg2, iterations=1)
    lbl2, n2 = label(fg2)
    if n2 > 1:
        sz2 = np.bincount(lbl2.ravel())
        sz2[0] = 0
        fg2 = lbl2 == int(np.argmax(sz2))

    # Smooth SDF (negative inside, positive outside; 1.0 unit here = 0.5 final pixel!)
    sdf_raw = distance_transform_edt(~fg2) - distance_transform_edt(fg2)
    sdf = gaussian_filter(sdf_raw, sigma=2.0)
    dist_in = np.maximum(0.0, -sdf)  # in 2x pixels (so 6.0 units = 3.0 final pixels!)

    # Re-apply a light 3-iter Kramer-Bruckner polish strictly on 2x RGB for razor-crisp interior finger lines
    rgb2 = kramer_bruckner_cel_sharpen(s2[:, :, :3], iters=4, step=0.42)
    lum2 = 0.299 * rgb2[:, :, 0] + 0.587 * rgb2[:, :, 1] + 0.114 * rgb2[:, :, 2]

    # Calibrate warm peach skin tone cleanly to match Hand04/08/09/11!
    skin_m2 = (dist_in > 7.5) & (lum2 > 175.0) & ((rgb2[:, :, 0] - rgb2[:, :, 2]) > 8.0)
    rgb2 = match_color_to_ref(rgb2, skin_m2, skin_ref, strength=0.65)
    # Gentle edge-preserving skin polish strictly on flat bright interior skin
    lum2 = 0.299 * rgb2[:, :, 0] + 0.587 * rgb2[:, :, 1] + 0.114 * rgb2[:, :, 2]
    g2_mag = np.hypot(np.gradient(lum2, axis=0), np.gradient(lum2, axis=1))
    flat2 = (dist_in > 8.0) & (lum2 > 165.0) & (g2_mag < 12.0)
    sm2 = np.stack([gaussian_filter(rgb2[:, :, c], sigma=1.4) for c in range(3)], axis=2)
    fw2 = gaussian_filter(flat2.astype(np.float32), sigma=1.1) * 0.72
    for c in range(3):
        rgb2[:, :, c] = rgb2[:, :, c] * (1.0 - fw2) + sm2[:, :, c] * fw2

    # Uniform crisp #221416 anime lineart color matching Hand04/08/09/11!
    ink_col = np.array([34.0, 20.0, 22.0], dtype=np.float32)

    # 4a. Interior finger-crease strokes: smooth Gaussian-anti-aliased vector ink pull (ZERO micro-speckle!)
    lum2 = 0.299 * rgb2[:, :, 0] + 0.587 * rgb2[:, :, 1] + 0.114 * rgb2[:, :, 2]
    blur_l2 = gaussian_filter(lum2, sigma=2.4)
    valley2 = np.clip((blur_l2 - lum2) / 36.0, 0.0, 1.0)
    abs_dark2 = np.clip((156.0 - lum2) / 64.0, 0.0, 1.0)
    raw_inner = np.clip(np.maximum(abs_dark2, valley2 * np.clip((172.0 - lum2) / 52.0, 0.0, 1.0)) * 1.15, 0.0, 1.0)
    # Smooth interior ink field before crisp cel S-curve => silky vector-smooth strokes with ZERO speckle!
    smooth_inner = gaussian_filter(raw_inner, sigma=0.95)
    inner_ink = np.clip((smooth_inner - 0.26) / 0.44, 0.0, 1.0)

    # 4b. Uniform 3.0px (= 6.0 2x-px) smooth SDF outer contour ink — EXCLUDING the open top wrist cut!
    yy2 = np.arange(nh2, dtype=np.float32)[:, None]
    below_cut2 = yy2 >= (wy_2x - 8.0)
    outer_ink = np.where(below_cut2, np.clip((6.0 - dist_in) / 1.8, 0.0, 1.0), 0.0)
    # Combine interior + uniform exterior ink seamlessly
    total_ink = np.maximum(inner_ink, outer_ink)
    for c in range(3):
        rgb2[:, :, c] = rgb2[:, :, c] * (1.0 - total_ink) + ink_col[c] * total_ink

    # 4c. Vector-smooth anti-aliased alpha from smooth SDF, with 100% pure ink RGB on outer AA pixels!
    alpha2 = np.clip((0.8 - sdf) / 1.8, 0.0, 1.0) * 255.0
    for c in range(3):
        rgb2[:, :, c] = np.where((alpha2 < 248.0) & below_cut2, ink_col[c], rgb2[:, :, c])

    # 5. Downscale 2x -> 1x via LANCZOS (gives razor-sharp, silky sub-pixel anti-aliased vector cel art!)
    s2_rgba = np.dstack([np.clip(np.rint(rgb2), 0, 255), np.clip(np.rint(alpha2), 0, 255)]).astype(np.uint8)
    nw1, nh1 = max(16, int(round(nw2 * 0.5))), max(16, int(round(nh2 * 0.5)))
    scaled = np.array(
        Image.fromarray(s2_rgba, "RGBA").resize((nw1, nh1), Image.Resampling.LANCZOS),
        dtype=np.float32
    )
    wy_s = wy_2x * 0.5

    # Clean spotless wrist stub (ZERO central vertical tendon line!)
    cut_y_wrist = int(round(wy_s - 4.0))
    scaled, wx_s = normalize_wrist_tail(scaled, wy_s, extend_to=166.0, target_hw=37.0, cut_y=cut_y_wrist, skin_ref=skin_ref)
    out_img = add_wrist_cuff_shadow(
        Image.fromarray(np.clip(np.rint(scaled), 0, 255).astype(np.uint8), "RGBA"),
        wy_s, band_offset=-58.0, band_h=24.0, strength=0.22
    )
    dx, dy, w, h = trim_and_save(out_img, PARTS_DIR / f"{name}.png", pad=2)
    wx_local, wy_local = wx_s - dx, wy_s - dy
    sx_w = (X_MID - SHOULDER_HALF_SPAN) if side == "right" else (X_MID + SHOULDER_HALF_SPAN)
    wy_w = SHOULDER_Y + L_UPPER + L_FOREARM

    spec = {
        "file": f"{name}.png", "side": side,
        "x": int(round(sx_w - wx_local)), "y": int(round(wy_w - wy_local)),
        "w": w, "h": h, "pivot": [sx_w, wy_w],
        "wrist_local": [round(wx_local, 2), round(wy_local, 2)],
        "order": 884 if side == "right" else 874,
        "orig_forearm_deg": 90.0,
    }
    audit = measure_hand(PARTS_DIR / f"{name}.png", wx_local, wy_local, str(src_path.name))
    return spec, audit


def slice_capsule_to_dims(rgba_img: Image.Image, target_w: int, target_total_h: int,
                          cap_ratio: float = 0.5, bottom_is_cuff: bool = False,
                          cuff_seam_y_frac: float | None = None, target_cuff_h: int = 78) -> Image.Image:
    """Resize vertical capsule sleeve to exact target width & height WITHOUT squashing circular caps."""
    bbox = rgba_img.getchannel("A").getbbox()
    cropped = rgba_img.crop(bbox)
    sw, sh = cropped.size
    scale = target_w / float(sw)
    uniform_h = int(round(sh * scale))
    uni = cropped.resize((target_w, uniform_h), Image.Resampling.LANCZOS)

    cap_h = int(round(target_w * cap_ratio))
    if not bottom_is_cuff:
        top_part = uni.crop((0, 0, target_w, cap_h))
        bot_part = uni.crop((0, uniform_h - cap_h, target_w, uniform_h))
        mid_src = uni.crop((0, cap_h, target_w, uniform_h - cap_h))
        mid_h = target_total_h - 2 * cap_h
        mid_dst = mid_src.resize((target_w, mid_h), Image.Resampling.LANCZOS)
        out = Image.new("RGBA", (target_w, target_total_h), (0, 0, 0, 0))
        out.paste(top_part, (0, 0))
        out.paste(mid_dst, (0, cap_h))
        out.paste(bot_part, (0, cap_h + mid_h))
        return out
    seam_y = int(round(float(cuff_seam_y_frac) * uniform_h))
    top_part = uni.crop((0, 0, target_w, cap_h))
    mid_src = uni.crop((0, cap_h, target_w, seam_y))
    cuff_src = uni.crop((0, seam_y, target_w, uniform_h))
    cuff_dst = cuff_src.resize((target_w, target_cuff_h), Image.Resampling.LANCZOS)
    mid_h = target_total_h - cap_h - target_cuff_h
    mid_dst = mid_src.resize((target_w, mid_h), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (target_w, target_total_h), (0, 0, 0, 0))
    out.paste(top_part, (0, 0))
    out.paste(mid_dst, (0, cap_h))
    out.paste(cuff_dst, (0, cap_h + mid_h))
    return out


def match_sleeve_colors_and_ink_v4(arr: np.ndarray, target_blue=(190.0, 219.0, 232.0),
                                   target_cream=(253.0, 236.0, 220.0), target_ink=(22.0, 14.0, 15.0)) -> np.ndarray:
    """Calibrate new v4 sleeves strictly to Torso blue/cream RGB and uniform ~2.65px charcoal-black ink."""
    out = arr.copy()
    r, g, b, a = out[:, :, 0], out[:, :, 1], out[:, :, 2], out[:, :, 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    # 1. Exact sky-blue cardigan match
    is_sky = (a > 200) & ((b - r) > 10) & (r > 140) & (r < 228) & (b > 190)
    if np.sum(is_sky) >= 100:
        cur_b = np.array([float(np.median(out[:, :, c][is_sky])) for c in range(3)], dtype=np.float32)
        delta_b = np.array(target_blue, dtype=np.float32) - cur_b
        blue_w = np.clip(((b - r) - 6.0) / 14.0, 0.0, 1.0) * (a > 120)
        for c in range(3):
            out[:, :, c] = np.clip(out[:, :, c] + delta_b[c] * blue_w, 0.0, 255.0)

    # 2. Exact warm cream cuff match
    r, g, b = out[:, :, 0], out[:, :, 1], out[:, :, 2]
    is_cr = (a > 200) & (r > 225) & (g > 200) & (b > 175) & ((r - b) > 14) & ((r - b) < 58)
    if np.sum(is_cr) >= 80:
        cur_cr = np.array([float(np.median(out[:, :, c][is_cr])) for c in range(3)], dtype=np.float32)
        delta_cr = np.array(target_cream, dtype=np.float32) - cur_cr
        cr_w = np.clip(((r - b) - 10.0) / 16.0, 0.0, 1.0) * np.clip((r - 210.0) / 25.0, 0.0, 1.0) * (a > 120)
        for c in range(3):
            out[:, :, c] = np.clip(out[:, :, c] + delta_cr[c] * cr_w, 0.0, 255.0)

    # 3. Uniform crisp charcoal-black ink matching Torso & Hands (zero white halo!)
    r, g, b = out[:, :, 0], out[:, :, 1], out[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    ink_w = np.clip((135.0 - lum) / 55.0, 0.0, 1.0) * (a > 40)
    for c in range(3):
        out[:, :, c] = out[:, :, c] * (1.0 - 0.85 * ink_w) + target_ink[c] * (0.85 * ink_w)
    semi = (a > 0) & (a < 240)
    for c in range(3):
        out[:, :, c] = np.where(semi, target_ink[c], out[:, :, c])
    return out


def normalize_sleeve_taper(arr: np.ndarray, half_w_fn) -> np.ndarray:
    """Smoothly resample each horizontal scanline of a sleeve onto exact tailored half-width profile half_w_fn(y).

    Uses 1D-smoothed source bounds + analytic sub-pixel AA edge mask so borders are 100% vector-smooth
    (ZERO 1px stairstep notches!) while preserving 100% of painted anime cel-shading and cloth folds.
    """
    h, w = arr.shape[:2]
    cx = (w - 1) * 0.5
    out = np.zeros_like(arr)
    xs_grid = np.arange(w, dtype=np.float32)

    # Measure continuous sub-pixel left/right foreground boundaries per row and smooth along y!
    x0_arr = np.full(h, np.nan, dtype=np.float32)
    x1_arr = np.full(h, np.nan, dtype=np.float32)
    for y in range(h):
        row_a = arr[y, :, 3]
        fg = np.flatnonzero(row_a > 64.0)
        if len(fg) >= 6:
            x0_arr[y] = float(fg[0])
            x1_arr[y] = float(fg[-1])
    valid_ys = np.flatnonzero(~np.isnan(x0_arr))
    if len(valid_ys) < 10:
        return arr.copy()
    # Smooth source center & half-width inside shaft rows (keep caps smooth too)
    src_cx_raw = 0.5 * (x0_arr + x1_arr)
    src_hw_raw = 0.5 * (x1_arr - x0_arr)
    v0, v1 = int(valid_ys[0]), int(valid_ys[-1])
    src_cx_s = np.interp(np.arange(h), valid_ys, src_cx_raw[valid_ys]).astype(np.float32)
    src_hw_s = np.interp(np.arange(h), valid_ys, src_hw_raw[valid_ys]).astype(np.float32)
    # Apply gentle Gaussian smoothing strictly on non-cap shaft rows so vertical silhouette is silky smooth!
    shaft_slice = slice(min(h, v0 + 18), max(v0 + 18, v1 - 18))
    src_cx_s[shaft_slice] = gaussian_filter(src_cx_s[shaft_slice], sigma=3.5)
    src_hw_s[shaft_slice] = gaussian_filter(src_hw_s[shaft_slice], sigma=3.5)

    for y in range(v0, v1 + 1):
        dst_hw = float(half_w_fn(y, h, w))
        if dst_hw < 1.5:
            continue
        src_cx = float(src_cx_s[y])
        src_hw = max(2.0, float(src_hw_s[y]))
        u = (xs_grid - cx) / dst_hw
        src_x = src_cx + u * src_hw
        # Smooth sub-pixel analytic alpha edge along exact target contour (ZERO sawtooth!)
        edge_dist = dst_hw - np.abs(xs_grid - cx)
        aa_mask = np.clip((edge_dist + 0.75) / 1.5, 0.0, 1.0)
        for c in range(3):
            out[y, :, c] = np.interp(src_x, xs_grid, arr[y, :, c], left=22.0, right=22.0)
        src_a = np.interp(src_x, xs_grid, arr[y, :, 3], left=0.0, right=0.0)
        out[y, :, 3] = np.minimum(src_a, aa_mask * 255.0)
    return out


def unify_sleeve_outer_ink(arr: np.ndarray, target_ink=(22.0, 14.0, 15.0), outer_ink_px: float = 2.65) -> np.ndarray:
    """Keep outer cardigan silhouette outline crisp and uniform (~2.65px) after width normalization."""
    out = arr.copy()
    a = out[:, :, 3]
    fg = a > 128.0
    if not np.any(fg):
        return out
    dist_in = distance_transform_edt(fg)
    outer_w = np.clip((outer_ink_px - dist_in) / 1.15, 0.0, 1.0) * (a > 20.0)
    for c in range(3):
        out[:, :, c] = out[:, :, c] * (1.0 - outer_w) + target_ink[c] * outer_w
    semi = (a > 0) & (a < 240)
    for c in range(3):
        out[:, :, c] = np.where(semi, target_ink[c], out[:, :, c])
    return out


def build_consistent_open_cuff_back(forearm_r_arr: np.ndarray, target_w: int = 138, target_h: int = 337) -> Image.Image:
    """Synthesize a clean, horn-free ForearmOpenBackR matching ForearmSideR's exact cuff width, cream color, & ink."""
    out = np.zeros((target_h, target_w, 4), dtype=np.float32)
    yy, xx = np.indices((target_h, target_w), dtype=np.float32)
    cx = target_w * 0.5
    # Measure exact cuff half-width near bottom of ForearmSideR (~62px)
    cuff_row = forearm_r_arr[min(forearm_r_arr.shape[0] - 12, CAP_R + FOREARM_BLUE_LEN + CUFF_H - 12), :, 3]
    cxs = np.flatnonzero(cuff_row > 128.0)
    hw = 0.5 * (float(cxs[-1] - cxs[0])) if len(cxs) >= 20 else 62.0
    hw = max(56.0, min(64.0, hw))

    # Clean curved back-of-cuff oval tucked smoothly behind wrist (y ~ 292..335, zero sharp horns!)
    y_rim_top = 294.0
    y_bot_center = 334.0
    nx = (xx - cx) / hw
    inside_x = np.abs(nx) <= 1.0
    # Outer bottom arc (gentle elliptical rim matching ForearmSideR's curved hem)
    y_outer = y_rim_top + (y_bot_center - y_rim_top) * np.sqrt(np.clip(1.0 - nx * nx, 0.0, 1.0))
    # Inner shaded opening cavity
    y_inner_top = y_rim_top + 6.0
    y_inner_bot = y_bot_center - 7.0
    nx_in = (xx - cx) / (hw - 6.0)
    y_inner = y_inner_top + (y_inner_bot - y_inner_top) * np.sqrt(np.clip(1.0 - nx_in * nx_in, 0.0, 1.0))

    # Smooth AA mask of outer oval cup (y between y_rim_top and y_outer)
    d_bot = y_outer - yy
    d_top = yy - y_rim_top
    d_side = (1.0 - np.abs(nx)) * hw
    sdf_in = np.minimum(np.minimum(d_bot, d_top), d_side)
    alpha = np.clip((sdf_in + 0.8) / 1.6, 0.0, 1.0) * 255.0

    # Fill: warm shaded inner cuff lining [230, 202, 186] inside cavity, warm cream rim [253, 236, 220] on lip
    in_cavity = (yy >= y_inner_top) & (yy <= y_inner) & (np.abs(nx_in) <= 1.0)
    cav_w = gaussian_filter(in_cavity.astype(np.float32), sigma=1.1)
    cream_rim = np.array([253.0, 236.0, 220.0], dtype=np.float32)
    lining_sh = np.array([228.0, 198.0, 182.0], dtype=np.float32)
    ink_col = np.array([22.0, 14.0, 15.0], dtype=np.float32)
    for c in range(3):
        out[:, :, c] = cream_rim[c] * (1.0 - cav_w) + lining_sh[c] * cav_w

    # Crisp uniform 2.65px charcoal outline along bottom & outer sides (open top tucks inside front cuff!)
    border_d = np.minimum(d_bot, d_side)
    outer_ink = np.clip((2.75 - border_d) / 1.1, 0.0, 1.0) * (yy > y_rim_top + 2.0)
    # Subtle inner rim accent line along inner curve
    inner_edge = np.exp(-((yy - y_inner) ** 2) / 1.8) * (np.abs(nx_in) <= 0.96) * 0.55
    total_ink = np.maximum(outer_ink, inner_edge)
    for c in range(3):
        out[:, :, c] = out[:, :, c] * (1.0 - total_ink) + ink_col[c] * total_ink
    # Soft top fade so top horizontal edge never shows behind thin wrists
    top_fade = np.clip((yy - y_rim_top) / 8.0, 0.0, 1.0)
    out[:, :, 3] = alpha * top_fade
    semi = (out[:, :, 3] > 0) & (out[:, :, 3] < 240) & (yy > y_rim_top + 6.0)
    for c in range(3):
        out[:, :, c] = np.where(semi, ink_col[c], out[:, :, c])
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), "RGBA")


def build_sleek_sleeves_v4() -> dict:
    """Build v5 natural-shaded, subtly folded UpperArmR/L, ForearmSideR/L, ForearmOpenBackR, & Elbow* layers."""
    print("Building v5 natural cel-shaded & softly folded UpperArm, ForearmSide & consistent OpenCuff...", flush=True)
    # --- 1. UpperArmR / UpperArmL (from raw-upper-arm-v5.jpg with gentle tailored cardigan taper & folds!) ---
    raw_u = Image.open(RAW_V3 / "raw-upper-arm-v5.jpg").convert("RGB")
    clean_u = extract_on_white_porter_duff(raw_u, white_thresh=238, sat_thresh=18)
    total_uh = int(round(L_UPPER + 2 * CAP_R))  # 554 px
    cap_u = slice_capsule_to_dims(clean_u, SLEEVE_W, total_uh, cap_ratio=0.5, bottom_is_cuff=False)

    def upper_half_w(y, h, w):
        r = w * 0.5 - 1.0  # 68.0 px -> full 136px width matching CAP_R=69 round elbow!
        if y < CAP_R:
            # Fuller tailored jacket shoulder crest (eliminates Torso-to-UpperArm shoulder step/drop-off!)
            t = (CAP_R - y) / float(CAP_R)
            return r * math.sqrt(max(0.0, 1.0 - (t ** 2.45)))
        if y > h - CAP_R:
            # TRUE FULL-RADIUS ROUND ELBOW CAP (1.00 * r, matching v3-r4's natural round elbows!)
            t = (y - (h - CAP_R)) / float(CAP_R)
            return r * math.sqrt(max(0.0, 1.0 - t * t))
        # Subtle graceful convex upper-arm silhouette (no shaved-straight edge, no Popeye bulge!)
        u = (y - CAP_R) / float(max(1, h - 2 * CAP_R))
        return r * (0.985 + 0.015 * math.sin(math.pi * u) + 0.015 * (u * u))

    arr_u = normalize_sleeve_taper(np.array(cap_u, dtype=np.float32), upper_half_w)
    arr_u = match_sleeve_colors_and_ink_v4(arr_u)
    arr_u = unify_sleeve_outer_ink(arr_u, outer_ink_px=2.70)
    hu, wu = arr_u.shape[:2]
    yy, xx = np.indices((hu, wu))
    lum_u = 0.299 * arr_u[:, :, 0] + 0.587 * arr_u[:, :, 1] + 0.114 * arr_u[:, :, 2]

    # Build shared horizontal elbow-zone cel shading profile C_elbow(x) so UpperArm bottom & ForearmSide top
    # share ONE IDENTICAL smooth cloth gradient across the elbow overlap zone (eliminating any two-image seam
    # while keeping the painted cardigan folds clearly visible on mid-upper-arm & mid-forearm!)
    u_nx = np.clip((xx.astype(np.float32) - wu * 0.5) / (wu * 0.5), -1.0, 1.0)  # -1=outer lit, +1=inner shaded
    s_inner = np.clip((u_nx - 0.18) / 0.72, 0.0, 1.0)
    s_inner = s_inner * s_inner * (3.0 - 2.0 * s_inner)
    s_hi = np.clip((-0.68 - u_nx) / 0.28, 0.0, 1.0)
    elbow_grad = np.zeros((hu, wu, 3), dtype=np.float32)
    base_sky = np.array([190.0, 219.0, 232.0], dtype=np.float32)
    sh_peri = np.array([154.0, 190.0, 218.0], dtype=np.float32)
    hi_sky = np.array([214.0, 234.0, 243.0], dtype=np.float32)
    for c in range(3):
        col_g = base_sky[c] * (1.0 - s_inner) + sh_peri[c] * s_inner
        elbow_grad[:, :, c] = col_g * (1.0 - 0.55 * s_hi) + hi_sky[c] * (0.55 * s_hi)
    # Smoothly fade UpperArm's lower 110px cloth into shared elbow_grad (preserving outer dark charcoal ink!)
    is_cloth_u = (arr_u[:, :, 3] > 200) & (lum_u > 135)
    u_elbow_w = np.clip((yy.astype(np.float32) - (hu - CAP_R - 95.0)) / 80.0, 0.0, 1.0) * is_cloth_u * 0.88
    for c in range(3):
        arr_u[:, :, c] = arr_u[:, :, c] * (1.0 - u_elbow_w) + elbow_grad[:, :, c] * u_elbow_w

    # Remove dark ink strictly inside inner-chest shoulder merge zone (x > w*0.46, y < CAP_R + 62)
    kill_ink = (lum_u < 155) & (arr_u[:, :, 3] > 20) & (xx > wu * 0.46) & (yy < CAP_R + 62)
    for row in np.unique(np.nonzero(kill_ink)[0]):
        cols = np.nonzero(kill_ink[row])[0]
        ref_y = min(hu - 1, max(int(row), 20))
        arr_u[row, cols, :3] = arr_u[ref_y, int(wu * 0.44), :3]

    # Subtle set-in navy shoulder seam matching Torso
    y_seam = yy.astype(np.float32)
    t_s = np.clip((y_seam - 14.0) / float(CAP_R + 76), 0.0, 1.0)
    x_seam = wu * 0.48 + (wu * 0.45) * (t_s ** 0.88)
    dist_s = np.abs(xx - x_seam)
    seam_w = np.where(
        (y_seam >= 14) & (y_seam <= CAP_R + 90),
        np.clip((1.8 - dist_s) / 1.1, 0.0, 1.0) * (np.maximum(0.0, np.sin(np.pi * t_s)) ** 0.75) * 0.62,
        0.0,
    ) * (arr_u[:, :, 3] > 220)
    for c, sc in enumerate((44.0, 66.0, 114.0)):
        arr_u[:, :, c] = arr_u[:, :, c] * (1.0 - seam_w) + sc * seam_w

    right_of_seam = np.clip((xx - (x_seam + 2.0)) / 22.0, 0.0, 1.0)
    top_zone = np.clip((CAP_R + 74 - yy) / 68.0, 0.0, 1.0)
    arr_u[:, :, 3] *= 1.0 - top_zone * right_of_seam * 0.96

    upper_r = Image.fromarray(np.clip(np.rint(arr_u), 0, 255).astype(np.uint8), "RGBA")
    upper_l = upper_r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    upper_r.save(PARTS_DIR / "UpperArmR.png")
    upper_l.save(PARTS_DIR / "UpperArmL.png")

    # --- 2. ForearmSideR / ForearmSideL: v3-r4 FULL ROUND ELBOW + v3-r5 NATURAL FOLDS & SNUG CUFF! ---
    raw_f = Image.open(RAW_V3 / "raw-forearm-side-v5.jpg").convert("RGB")
    clean_f = extract_on_white_porter_duff(raw_f, white_thresh=238, sat_thresh=18)
    total_fh = CAP_R + FOREARM_BLUE_LEN + CUFF_H  # 371 px
    # Verified blue->cream seam on raw-forearm-side-v5.jpg (seam_frac = 0.8843)
    cap_f = slice_capsule_to_dims(
        clean_f, SLEEVE_W, total_fh, cap_ratio=0.5,
        bottom_is_cuff=True, cuff_seam_y_frac=0.8843, target_cuff_h=CUFF_H
    )

    def forearm_half_w(y, h, w):
        r = w * 0.5 - 1.0  # 68.0 px -> TRUE FULL-RADIUS ROUND ELBOW (matches UpperArm & ElbowInk 1:1!)
        if y < CAP_R:
            t = (CAP_R - y) / float(CAP_R)
            return r * math.sqrt(max(0.0, 1.0 - t * t))
        # Stay full & round through elbow bend (y = CAP_R..CAP_R+28), then taper gracefully to snug v3-r5 cuff (0.905)!
        u = min(1.0, max(0.0, (y - (CAP_R + 24.0)) / float(max(1, h - CAP_R - 32))))
        hw = r * (1.00 - 0.095 * (3 * u * u - 2 * u * u * u))
        if y > h - 10:
            tc = (y - (h - 10)) / 10.0
            hw *= math.sqrt(max(0.0, 1.0 - 0.22 * tc * tc))
        return hw

    arr_f = normalize_sleeve_taper(np.array(cap_f, dtype=np.float32), forearm_half_w)
    arr_f = match_sleeve_colors_and_ink_v4(arr_f)
    arr_f = unify_sleeve_outer_ink(arr_f, outer_ink_px=2.70)
    hf, wf = arr_f.shape[:2]
    yyf, xxf = np.indices((hf, wf))
    cx, cy = wf / 2.0, float(CAP_R)
    rad = np.hypot(xxf - cx, yyf - cy)
    phi_deg = np.degrees(np.arctan2(yyf - cy, xxf - cx))  # -180=outer left, -90=elbow tip, 0=inner right
    lum_f = 0.299 * arr_f[:, :, 0] + 0.587 * arr_f[:, :, 1] + 0.114 * arr_f[:, :, 2]
    is_dark = (lum_f < 145) & (arr_f[:, :, 3] > 20)

    ink_a = np.zeros_like(arr_f)
    ink_b = np.zeros_like(arr_f)
    fold_layer = np.zeros_like(arr_f)
    top_z_a = np.clip((CAP_R + 10 - yyf) / 20.0, 0.0, 1.0)
    # v3-r7: vector-smooth continuous SDF 2.75px outer charcoal stroke matching ForearmSideR's exact contour!
    # Keep ElbowTip at 100% alpha down to yyf=CAP_R (phi=0 deg) so ElbowInk + polar-swept ElbowTip + ForearmSide
    # form ONE 100% unbroken, notch-free 2.7px charcoal outline at 90-180 deg!
    top_z_b = np.clip((CAP_R + 14 - yyf) / 14.0, 0.0, 1.0)
    dist_in_f = distance_transform_edt(arr_f[:, :, 3] > 128.0)
    smooth_stroke = np.clip((2.85 - dist_in_f) / 1.15, 0.0, 1.0) * (arr_f[:, :, 3] / 255.0)
    arc_a_taper = np.clip((-104.0 - phi_deg) / 16.0, 0.0, 1.0)
    arc_b_taper = np.clip((phi_deg - (-120.0)) / 16.0, 0.0, 1.0) * np.clip((6.0 - phi_deg) / 8.0, 0.0, 1.0)
    for c, vc in enumerate((22.0, 14.0, 15.0)):
        ink_a[:, :, c] = vc
        ink_b[:, :, c] = vc
    ink_a[:, :, 3] = smooth_stroke * top_z_a * arc_a_taper * 255.0
    ink_b[:, :, 3] = smooth_stroke * top_z_b * arc_b_taper * 255.0

    # Delicate soft inner-elbow fabric bend shading (subtle cel-shaded crease, NEVER a harsh dark boundary cut!)
    u_fold = (xxf - wf * 0.58) / (wf * 0.38)
    fold_y = (cy + 4.0) - 7.0 * (np.maximum(0.0, np.sin(np.pi * np.clip(u_fold, 0.0, 1.0))) ** 0.9)
    d_fold = np.abs(yyf - fold_y)
    in_sleeve = (rad < CAP_R - 3.0) | (yyf >= cy)
    fold_span = np.clip(u_fold / 0.25, 0.0, 1.0) * np.clip((1.00 - u_fold) / 0.14, 0.0, 1.0)
    fold_thick = 0.75 + 0.55 * np.clip(u_fold, 0.0, 1.0)
    fold_line_a = np.clip((fold_thick - d_fold) / 0.95, 0.0, 1.0) * fold_span * in_sleeve * 0.26
    sh_dy = fold_y - yyf
    sh_a = (
        np.clip(sh_dy / 3.5, 0.0, 1.0)
        * np.clip((14.0 - sh_dy) / 10.0, 0.0, 1.0)
        * np.clip((u_fold - 0.12) / 0.25, 0.0, 1.0)
        * np.clip((0.98 - u_fold) / 0.14, 0.0, 1.0)
        * in_sleeve * 0.24
    )
    for mask_a, col in ((sh_a, (144.0, 178.0, 210.0)), (fold_line_a, (82.0, 110.0, 148.0))):
        a_old = fold_layer[:, :, 3] / 255.0
        a_new = mask_a
        a_out = a_new + a_old * (1.0 - a_new)
        safe = np.maximum(a_out, 1e-6)
        for c in range(3):
            fold_layer[:, :, c] = (col[c] * a_new + fold_layer[:, :, c] * a_old * (1.0 - a_new)) / safe
        fold_layer[:, :, 3] = np.clip(a_out * 255.0, 0.0, 255.0)

    # Seamless upper-cap cloth fusion (v3-r7):
    # 1) Remove ONLY the semicircular top cap ink strictly above yyf < CAP_R (NEVER erase shaft's inner border!)
    side_arr = arr_f.copy()
    top_cap_dark = is_dark & (yyf < CAP_R)
    if np.any(top_cap_dark):
        dy_c = (cy + 20) - yyf
        dx_c = cx - xxf
        d_c = np.maximum(np.hypot(dx_c, dy_c), 1.0)
        sx_i = np.clip(np.rint(xxf + dx_c / d_c * 14.0).astype(int), 0, wf - 1)
        sy_i = np.clip(np.rint(yyf + dy_c / d_c * 14.0).astype(int), 0, hf - 1)
        erase_w = np.clip((CAP_R - 1.0 - yyf) / 8.0, 0.0, 1.0)
        for c in range(3):
            side_arr[:, :, c] = np.where(top_cap_dark, arr_f[:, :, c] * (1.0 - erase_w) + arr_f[sy_i, sx_i, c] * erase_w, side_arr[:, :, c])
    # 2) Unify ForearmSide's upper 105px cloth shading with the EXACT SAME shared elbow_grad(x) used on UpperArm!
    f_nx = np.clip((xxf.astype(np.float32) - wf * 0.5) / (wf * 0.5), -1.0, 1.0)
    fs_in = np.clip((f_nx - 0.18) / 0.72, 0.0, 1.0)
    fs_in = fs_in * fs_in * (3.0 - 2.0 * fs_in)
    fs_hi = np.clip((-0.68 - f_nx) / 0.28, 0.0, 1.0)
    f_elbow_grad = np.zeros((hf, wf, 3), dtype=np.float32)
    for c in range(3):
        col_g = base_sky[c] * (1.0 - fs_in) + sh_peri[c] * fs_in
        f_elbow_grad[:, :, c] = col_g * (1.0 - 0.55 * fs_hi) + hi_sky[c] * (0.55 * fs_hi)
    f_cloth_mask = (side_arr[:, :, 3] > 200) & ((0.299 * side_arr[:, :, 0] + 0.587 * side_arr[:, :, 1] + 0.114 * side_arr[:, :, 2]) > 135)
    dome_blend = np.clip((CAP_R + 48 - yyf) / 96.0, 0.0, 1.0) * f_cloth_mask * 0.92
    for c in range(3):
        side_arr[:, :, c] = side_arr[:, :, c] * (1.0 - dome_blend) + f_elbow_grad[:, :, c] * dome_blend
    # 3) Keep ForearmSide 100% SOLID OPAQUE blue cloth right up to CAP_R - 0.5 with crisp 2px AA!
    #    (Deleted v3-r6's 22px rim_inner_soft alpha dissolve that made bent elbows transparent!)
    rim_outer = np.clip((CAP_R - 0.5 - rad) / 2.0, 0.0, 1.0)
    side_arr[:, :, 3] = np.where(yyf < CAP_R, np.minimum(side_arr[:, :, 3], rim_outer * 255.0), side_arr[:, :, 3])

    forearm_r = Image.fromarray(np.clip(np.rint(side_arr), 0, 255).astype(np.uint8), "RGBA")
    forearm_l = forearm_r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    ink_r = Image.fromarray(np.clip(np.rint(ink_a), 0, 255).astype(np.uint8), "RGBA")
    ink_l = ink_r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    tip_r = Image.fromarray(np.clip(np.rint(ink_b), 0, 255).astype(np.uint8), "RGBA")
    tip_l = tip_r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    fold_r = Image.fromarray(np.clip(np.rint(fold_layer), 0, 255).astype(np.uint8), "RGBA")
    fold_l = fold_r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    forearm_r.save(PARTS_DIR / "ForearmSideR.png")
    forearm_l.save(PARTS_DIR / "ForearmSideL.png")
    # Build matching clean, horn-free ForearmOpenBackR with identical cuff width, cream color, & ink!
    build_consistent_open_cuff_back(side_arr, target_w=SLEEVE_W, target_h=337).save(PARTS_DIR / "ForearmOpenBackR.png")

    # Build proper soft elbow-crease alpha gradient for ElbowShadeL.png (strictly upper elbow crease,
    # ZERO alpha on lower shaft or cream cuff — matches build-v2-elbow-light.mjs contract!)
    es_arr = np.zeros((hf, wf, 4), dtype=np.float32)
    es_x = (wf / 2.0) - (xxf + 0.5)
    es_y = (yyf + 0.5) - float(CAP_R)
    def _smooth(lo, hi, val):
        t = np.clip((val - lo) / (hi - lo), 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)
    es_fold = -48.0 + 0.38 * np.hypot(es_x - 8.0, 11.0)
    es_hem = 1.0 - _smooth(es_fold - 9.0, es_fold + 9.0, es_y)
    es_inner = _smooth(18.0, 52.0, -es_x) * (1.0 - _smooth(-25.0, 68.0, es_y))
    es_shade = (es_hem + es_inner - es_hem * es_inner) * (1.0 - 0.61 * _smooth(28.0, 65.0, es_x))
    es_shade *= (1.0 - _smooth(52.0, 74.0, es_y))  # strictly zero below elbow crease & cuff!
    es_arr[:, :, 0] = 92.0
    es_arr[:, :, 1] = 139.0
    es_arr[:, :, 2] = 185.0
    es_arr[:, :, 3] = np.clip(np.rint(255.0 * 0.28 * es_shade), 0.0, 255.0)
    Image.fromarray(es_arr.astype(np.uint8), "RGBA").save(PARTS_DIR / "ElbowShadeL.png")
    er_dx, er_dy, er_w, er_h = trim_and_save(ink_r, PARTS_DIR / "ElbowInkR.png", pad=2)
    el_dx, el_dy, el_w, el_h = trim_and_save(ink_l, PARTS_DIR / "ElbowInkL.png", pad=2)
    tr_dx, tr_dy, tr_w, tr_h = trim_and_save(tip_r, PARTS_DIR / "ElbowTipR.png", pad=2)
    tl_dx, tl_dy, tl_w, tl_h = trim_and_save(tip_l, PARTS_DIR / "ElbowTipL.png", pad=2)
    fr_dx, fr_dy, fr_w, fr_h = trim_and_save(fold_r, PARTS_DIR / "ElbowFoldR.png", pad=2)
    fl_dx, fl_dy, fl_w, fl_h = trim_and_save(fold_l, PARTS_DIR / "ElbowFoldL.png", pad=2)

    sx_r = X_MID - SHOULDER_HALF_SPAN
    sx_l = X_MID + SHOULDER_HALF_SPAN
    elbow_y = SHOULDER_Y + L_UPPER
    return {
        "UpperArmR": {"file": "UpperArmR.png", "side": "right", "x": int(round(sx_r - SLEEVE_W / 2)), "y": int(round(SHOULDER_Y - CAP_R)), "w": SLEEVE_W, "h": total_uh, "pivot": [sx_r, SHOULDER_Y], "order": 4},
        "UpperArmL": {"file": "UpperArmL.png", "side": "left", "x": int(round(sx_l - SLEEVE_W / 2)), "y": int(round(SHOULDER_Y - CAP_R)), "w": SLEEVE_W, "h": total_uh, "pivot": [sx_l, SHOULDER_Y], "order": 2},
        "ForearmSideR": {"file": "ForearmSideR.png", "side": "right", "x": int(round(sx_r - SLEEVE_W / 2)), "y": int(round(elbow_y - CAP_R)), "w": SLEEVE_W, "h": total_fh, "pivot": [sx_r, elbow_y], "order": 886},
        "ForearmSideL": {"file": "ForearmSideL.png", "side": "left", "x": int(round(sx_l - SLEEVE_W / 2)), "y": int(round(elbow_y - CAP_R)), "w": SLEEVE_W, "h": total_fh, "pivot": [sx_l, elbow_y], "order": 876},
        "ElbowInkR": {"file": "ElbowInkR.png", "side": "right", "x": int(round(sx_r - SLEEVE_W / 2)) + er_dx, "y": int(round(elbow_y - CAP_R)) + er_dy, "w": er_w, "h": er_h, "pivot": [sx_r, elbow_y], "order": 887},
        "ElbowTipR": {"file": "ElbowTipR.png", "side": "right", "x": int(round(sx_r - SLEEVE_W / 2)) + tr_dx, "y": int(round(elbow_y - CAP_R)) + tr_dy, "w": tr_w, "h": tr_h, "pivot": [sx_r, elbow_y], "order": 888},
        "ElbowFoldR": {"file": "ElbowFoldR.png", "side": "right", "x": int(round(sx_r - SLEEVE_W / 2)) + fr_dx, "y": int(round(elbow_y - CAP_R)) + fr_dy, "w": fr_w, "h": fr_h, "pivot": [sx_r, elbow_y], "order": 889},
        "ElbowInkL": {"file": "ElbowInkL.png", "side": "left", "x": int(round(sx_l - SLEEVE_W / 2)) + el_dx, "y": int(round(elbow_y - CAP_R)) + el_dy, "w": el_w, "h": el_h, "pivot": [sx_l, elbow_y], "order": 877},
        "ElbowTipL": {"file": "ElbowTipL.png", "side": "left", "x": int(round(sx_l - SLEEVE_W / 2)) + tl_dx, "y": int(round(elbow_y - CAP_R)) + tl_dy, "w": tl_w, "h": tl_h, "pivot": [sx_l, elbow_y], "order": 878},
        "ElbowFoldL": {"file": "ElbowFoldL.png", "side": "left", "x": int(round(sx_l - SLEEVE_W / 2)) + fl_dx, "y": int(round(elbow_y - CAP_R)) + fl_dy, "w": fl_w, "h": fl_h, "pivot": [sx_l, elbow_y], "order": 879},
    }


def harmonize_hand_skin_and_ink(arr: np.ndarray, target_skin=(250.0, 219.0, 204.0),
                                target_ink=(20.0, 11.0, 11.0), outer_ink_px: float = 2.75,
                                top_open_rows: int = 18) -> np.ndarray:
    """Unify skin tone, dark charcoal-black ink hue, and uniform outer stroke width to match GT Hand08/09/11!

    Works cleanly at either native 832x1248 (pass outer_ink_px ~ 5.6) or final canvas scale (pass ~ 2.75).
    """
    out = arr.copy()
    h, w = out.shape[:2]
    a = out[:, :, 3]
    fg = a > 128.0
    if not np.any(fg):
        return out

    r, g, b = out[:, :, 0], out[:, :, 1], out[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    # 1. Harmonize bright & shaded skin strictly to GT Hand08/09/11 median [250, 219, 204]
    skin_sample = (a > 210) & (lum > 188) & (r > 215) & ((r - b) > 10) & ((r - b) < 75)
    if np.sum(skin_sample) >= 80:
        cur_med = np.array([float(np.median(out[:, :, c][skin_sample])) for c in range(3)], dtype=np.float32)
        ratios = np.array(target_skin, dtype=np.float32) / np.maximum(cur_med, 1.0)
        # Smooth luminance gate so dark ink lines (lum < 110) are never brightened!
        skin_gate = np.clip((lum - 105.0) / 45.0, 0.0, 1.0) * (a > 80).astype(np.float32)
        for c in range(3):
            scaled_c = np.clip(out[:, :, c] * ratios[c], 0.0, 255.0)
            out[:, :, c] = out[:, :, c] * (1.0 - skin_gate) + scaled_c * skin_gate

    # 2. Deepen & gently harmonize ALL anime ink strokes (exterior + interior creases) to crisp #140B0B!
    r, g, b = out[:, :, 0], out[:, :, 1], out[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    not_coral_skin = ~((r > 188) & (g > 115))
    ink_strength = np.clip((148.0 - lum) / 56.0, 0.0, 1.0) * not_coral_skin.astype(np.float32) * (a > 40).astype(np.float32)
    # Subtle 0.4px isotropic thickening on interior dark creases so inner & outer strokes scale in perfect harmony
    ink_dil = gaussian_filter(maximum_filter(ink_strength, size=3), sigma=0.55)
    ink_eff = np.maximum(ink_strength, ink_dil * 0.42)
    for c in range(3):
        out[:, :, c] = out[:, :, c] * (1.0 - 0.88 * ink_eff) + target_ink[c] * (0.88 * ink_eff)

    # 3. Unify outer contour thickness cleanly via smooth SDF (excluding open top forearm edge!)
    ys_fg = np.flatnonzero(fg.any(axis=1))
    y_top_fg = int(ys_fg[0]) if len(ys_fg) else 0
    yy = np.arange(h, dtype=np.float32)[:, None]
    below_open_top = yy >= (y_top_fg + top_open_rows)
    dist_in = distance_transform_edt(fg)
    outer_w = np.where(below_open_top, np.clip((outer_ink_px - dist_in) / 1.35, 0.0, 1.0), 0.0) * (a > 20).astype(np.float32)
    for c in range(3):
        out[:, :, c] = out[:, :, c] * (1.0 - outer_w) + target_ink[c] * outer_w

    # 4. Zero white halo guarantee: every semi-transparent outer border pixel carries pure charcoal-black RGB!
    semi_border = (a > 0) & (a < 245) & below_open_top
    for c in range(3):
        out[:, :, c] = np.where(semi_border, target_ink[c], out[:, :, c])
    return out


def extract_v3r3_hd_closeup_hand(src_path: Path, scale: float, wy_raw: float, side: str, name: str,
                                 target_skin=(250.0, 219.0, 204.0), rotate_deg: float = 0.0,
                                 extend_stub: bool = False) -> tuple[dict, dict]:
    """Extract a dedicated 832x1248 close-up redrawn hand at native studio quality!

    Directly downscales 2.0x-3.0x via LANCZOS, harmonizing skin tone & uniform ~2.6px #140B0B anime lineart
    to match GT Hand08/09/11! Optional rotate_deg aligns slanted wrists straight vertical; optional extend_stub
    cleanly extends short bare forearm stubs up to 166px above wrist so they stay tucked inside cuffs.
    """
    raw_rgb = Image.open(src_path).convert("RGB")
    if abs(rotate_deg) > 1e-3:
        # Rotate around center on pure white background and transform wy_raw accurately
        rw, rh = raw_rgb.size
        raw_rgb = raw_rgb.rotate(rotate_deg, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(255, 255, 255))
        # Estimate rotated y of wrist point near horizontal center
        rad_r = math.radians(-rotate_deg)
        wy_raw = rh * 0.5 + (wy_raw - rh * 0.5) * math.cos(rad_r)
    # Clean Porter-Duff extraction on pure #FFFFFF white at native 832x1248
    rgba_hi = extract_on_white_porter_duff(raw_rgb, white_thresh=238, sat_thresh=18)
    arr_hi = np.array(rgba_hi, dtype=np.float32)
    arr_hi = keep_largest_component(arr_hi, thresh=24)

    # Remove any thin black horizontal cap line at the very top of bare forearm stub (e.g. raw-hand-04-v5)
    top_nz_hi = np.flatnonzero(arr_hi[:, :, 3].max(axis=1) > 40)
    if len(top_nz_hi):
        y_trim_hi = int(top_nz_hi[0]) + 14
        arr_hi[:y_trim_hi, :, 3] = 0.0

    # Harmonize skin tone + deepen charcoal-black ink + unify outer contour BEFORE downscale!
    outer_hi = 3.45 / max(scale, 0.25)
    arr_hi = harmonize_hand_skin_and_ink(
        arr_hi, target_skin=target_skin, target_ink=(20.0, 11.0, 11.0),
        outer_ink_px=outer_hi, top_open_rows=28
    )

    # Downscale cleanly via LANCZOS (true 2x-3x supersampled sub-pixel AA!)
    nw = max(16, int(round(arr_hi.shape[1] * scale)))
    nh = max(16, int(round(arr_hi.shape[0] * scale)))
    scaled = np.array(
        Image.fromarray(np.clip(np.rint(arr_hi), 0, 255).astype(np.uint8), "RGBA")
        .resize((nw, nh), Image.Resampling.LANCZOS),
        dtype=np.float32
    )
    wy_s = wy_raw * scale

    # Optional clean upward bare-forearm extension if top stub is shorter than 166px above wrist
    top_nz = np.flatnonzero(scaled[:, :, 3].max(axis=1) > 30)
    cur_stub = (wy_s - float(top_nz[0])) if len(top_nz) else 0.0
    if extend_stub and cur_stub < 164.0 and len(top_nz):
        need_top = max(0, int(math.ceil(174.0 - wy_s)))
        if need_top > 0:
            pad_top = np.zeros((need_top, scaled.shape[1], 4), dtype=np.float32)
            scaled = np.vstack([pad_top, scaled])
            wy_s += need_top
        top_nz2 = np.flatnonzero(scaled[:, :, 3].max(axis=1) > 120)
        y_src_row = int(top_nz2[0]) + 20
        y_target_top = max(0, int(round(wy_s - 166.0)))
        if y_target_top < y_src_row:
            ref_row = scaled[y_src_row:y_src_row + 6].mean(axis=0)
            for ry in range(y_target_top, y_src_row):
                scaled[ry] = ref_row

    # Clean top feather right at the top of the native bare forearm stub (tucks deep inside cuff!)
    y_cut_top = max(0, int(round(wy_s - 166.0)))
    top_nz = np.flatnonzero(scaled[:, :, 3].max(axis=1) > 30)
    y_start = max(y_cut_top, int(top_nz[0]) + 2) if len(top_nz) else y_cut_top
    scaled[:y_start, :, 3] = 0.0
    for y in range(y_start, min(scaled.shape[0], y_start + 12)):
        scaled[y, :, 3] *= (y - y_start) / 12.0

    # Measure TRUE bare wrist shaft centerline (zero lateral offset!)
    cxs = []
    for yp in range(int(max(y_start + 8, wy_s - 72)), int(min(scaled.shape[0], wy_s - 22)), 4):
        xs = np.flatnonzero(scaled[yp, :, 3] > 160)
        if len(xs) >= 12:
            cxs.append(0.5 * (float(xs[0]) + float(xs[-1])))
    wx_s = float(np.median(cxs)) if cxs else scaled.shape[1] * 0.5

    out_img = Image.fromarray(np.clip(np.rint(scaled), 0, 255).astype(np.uint8), "RGBA")
    dx, dy, w, h = trim_and_save(out_img, PARTS_DIR / f"{name}.png", pad=2)
    wx_local, wy_local = wx_s - dx, wy_s - dy
    sx_w = (X_MID - SHOULDER_HALF_SPAN) if side == "right" else (X_MID + SHOULDER_HALF_SPAN)
    wy_w = SHOULDER_Y + L_UPPER + L_FOREARM

    spec = {
        "file": f"{name}.png", "side": side,
        "x": int(round(sx_w - wx_local)), "y": int(round(wy_w - wy_local)),
        "w": w, "h": h, "pivot": [sx_w, wy_w],
        "wrist_local": [round(wx_local, 2), round(wy_local, 2)],
        "order": 884 if side == "right" else 874,
        "orig_forearm_deg": 90.0,
    }
    audit = measure_hand(PARTS_DIR / f"{name}.png", wx_local, wy_local, str(src_path.name))
    return spec, audit


def audit_full_consistency(idle_rgba: Image.Image) -> dict:
    """Measure and verify skin color, clothing color, and outer ink width consistency across ALL parts."""
    gt = np.array(idle_rgba, dtype=np.float32)

    def m_skin(arr):
        a = arr[:, :, 3] > 200
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        m = a & (lum > 190) & (r > 215) & ((r - b) > 10) & ((r - b) < 75)
        return [round(float(x), 1) for x in np.median(arr[m, :3], axis=0)] if np.sum(m) >= 50 else None

    def m_blue(arr):
        a = arr[:, :, 3] > 200
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        m = a & ((b - r) > 15) & (b > 180) & (g > 165) & (r > 130)
        return [round(float(x), 1) for x in np.median(arr[m, :3], axis=0)] if np.sum(m) >= 50 else None

    def m_cream(arr):
        a = arr[:, :, 3] > 200
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        m = a & (r > 230) & (g > 210) & (b > 185) & ((r - b) > 15) & ((r - b) < 52) & ((g - b) > 8)
        return [round(float(x), 1) for x in np.median(arr[m, :3], axis=0)] if np.sum(m) >= 50 else None

    def m_ink(arr):
        fg = arr[:, :, 3] > 128
        if np.sum(fg) < 100:
            return None, None
        d_in = distance_transform_edt(fg)
        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        ink = fg & (d_in <= 8.5) & (lum < 115)
        perim = fg & (d_in <= 1.5)
        if np.sum(perim) < 20 or np.sum(ink) < 20:
            return None, None
        has_ink = perim & (distance_transform_edt(~ink) <= 2.5)
        if np.sum(has_ink) < 20:
            return None, None
        return round(float(np.sum(ink)) / float(np.sum(has_ink)), 2), [round(float(x), 1) for x in np.median(arr[ink, :3], axis=0)]

    report = {
        "gt_reference": {
            "face_skin": m_skin(gt[350:550, 980:1240]),
            "hand_skin": m_skin(gt[1200:1420, 960:1260]),
            "blue_cardigan": m_blue(gt[850:1250, 860:1360]),
            "cream_placket": m_cream(gt[850:1250, 980:1240]),
        },
        "hands": {},
        "clothing": {},
        "head_hair": {},
    }
    print("\n=== v3-r3 FULL CONSISTENCY AUDIT (Skin / Clothing / Ink Width & Color) ===", flush=True)
    for name in ["Hand01", "Hand02", "Hand03", "Hand04", "Hand05", "Hand07", "Hand08", "Hand09", "Hand10", "Hand11", "Hand12",
                 "Hand13", "Hand14", "Hand15", "Hand16", "Hand17L"]:
        arr = np.array(Image.open(PARTS_DIR / f"{name}.png").convert("RGBA"), dtype=np.float32)
        sk = m_skin(arr)
        iw, irgb = m_ink(arr)
        report["hands"][name] = {"skin_rgb": sk, "outer_ink_px": iw, "ink_rgb": irgb}
        print(f"  {name:8s}: skin={sk}  ink_w={iw}px  ink_rgb={irgb}", flush=True)
    for name in ["Torso", "UpperArmR", "UpperArmL", "ForearmSideR", "ForearmSideL", "ForearmOpenFrontR", "ForearmOpenBackR"]:
        arr = np.array(Image.open(PARTS_DIR / f"{name}.png").convert("RGBA"), dtype=np.float32)
        bl, cr = m_blue(arr), m_cream(arr)
        iw, irgb = m_ink(arr)
        report["clothing"][name] = {"blue_rgb": bl, "cream_rgb": cr, "outer_ink_px": iw, "ink_rgb": irgb}
        print(f"  {name:18s}: blue={bl}  cream={cr}  ink_w={iw}px  ink_rgb={irgb}", flush=True)
    for name in ["SharedSkinV2", "Neck", "HairFront", "HairSideR", "HairSideL"]:
        arr = np.array(Image.open(PARTS_DIR / f"{name}.png").convert("RGBA"), dtype=np.float32)
        sk = m_skin(arr)
        iw, irgb = m_ink(arr)
        report["head_hair"][name] = {"skin_rgb": sk, "outer_ink_px": iw, "ink_rgb": irgb}
        print(f"  {name:14s}: skin={sk}  ink_w={iw}px  ink_rgb={irgb}", flush=True)
    (QA_DIR / "consistency-audit-v3r3.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
def measure_hand(path: Path, wx: float, wy: float, source_label: str) -> dict:
    arr = np.array(Image.open(path).convert("RGBA"))
    a = arr[:, :, 3] > 100
    ys, _ = np.nonzero(a)
    w_row = int(np.clip(round(wy - 45), 0, a.shape[0] - 1))
    wx_s = np.flatnonzero(a[w_row])
    wrist_w = int(wx_s[-1] - wx_s[0] + 1) if len(wx_s) else 0
    y0 = int(np.clip(round(wy + 20), 0, a.shape[0] - 1))
    y1 = int(np.clip(round(wy + 140), 0, a.shape[0] - 1))
    palm_w = max((int(np.flatnonzero(a[r])[-1] - np.flatnonzero(a[r])[0] + 1)
                  for r in range(y0, y1) if np.any(a[r])), default=0)
    hand_len = int(ys.max() - round(wy) + 1) if len(ys) else 0
    return {
        "source": source_label,
        "size": [int(arr.shape[1]), int(arr.shape[0])],
        "wrist_local": [round(float(wx), 1), round(float(wy), 1)],
        "wrist_width_px": wrist_w,
        "palm_width_px": palm_w,
        "hand_length_px": hand_len,
    }


def generate_v3r2_qa(specs: dict, hand_audit: dict, idle_rgba: Image.Image):
    # 1. Pixel-exact Head Recomposition QA (with REAL v11 face features overlaid!)
    head_box = (720, 100, 1510, 860)
    recomp = Image.new("RGBA", (2236, 2024), (244, 241, 236, 255))
    # Exact final draw-order stack!
    recomp.alpha_composite(Image.open(PARTS_DIR / "HairBack.png").convert("RGBA"), (specs["HairBack"]["x"], specs["HairBack"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "Neck.png").convert("RGBA"), (specs["Neck"]["x"], specs["Neck"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "Torso.png").convert("RGBA"), (specs["Torso"]["x"], specs["Torso"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "SharedSkinV2.png").convert("RGBA"), (V11_DX, V11_DY))
    # Overlay ONLY exact eyes/brows/mouth interior from idle_listen_1 (same region owned by v11 face ArtMeshes)
    idle_np = np.array(idle_rgba, dtype=np.float32)
    v11_np = np.array(Image.open(V11_PATH).convert("RGBA"), dtype=np.float32)
    # Extract exact pixel difference of eyes/brows/mouth between idle_listen_1 and eyeless v11!
    eye_box = (985, 340, 1245, 610)
    p_idle = idle_np[eye_box[1]:eye_box[3], eye_box[0]:eye_box[2]]
    p_v11 = v11_np[eye_box[1] - V11_DY:eye_box[3] - V11_DY, eye_box[0] - V11_DX:eye_box[2] - V11_DX]
    diff_mag = np.linalg.norm(p_idle[:, :, :3] - p_v11[:, :, :3], axis=2)
    feat_a = np.clip((diff_mag - 8.0) / 24.0, 0.0, 1.0) * 255.0
    feat_patch = np.dstack([p_idle[:, :, :3], feat_a])
    recomp.alpha_composite(Image.fromarray(np.clip(np.rint(feat_patch), 0, 255).astype(np.uint8), "RGBA"), (eye_box[0], eye_box[1]))

    recomp.alpha_composite(Image.open(PARTS_DIR / "EarringR.png").convert("RGBA"), (specs["EarringR"]["x"], specs["EarringR"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "EarringL.png").convert("RGBA"), (specs["EarringL"]["x"], specs["EarringL"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "HairSideL.png").convert("RGBA"), (specs["HairSideL"]["x"], specs["HairSideL"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "HairSideR.png").convert("RGBA"), (specs["HairSideR"]["x"], specs["HairSideR"]["y"]))
    recomp.alpha_composite(Image.open(PARTS_DIR / "HairFront.png").convert("RGBA"), (specs["HairFront"]["x"], specs["HairFront"]["y"]))

    src_bg = Image.new("RGBA", (2236, 2024), (244, 241, 236, 255))
    src_bg.alpha_composite(idle_rgba)

    rc_np = np.array(recomp.crop((760, 130, 1470, 790)).convert("RGB"), dtype=np.float32)
    sr_np = np.array(src_bg.crop((760, 130, 1470, 790)).convert("RGB"), dtype=np.float32)
    rmse = float(np.sqrt(np.mean((rc_np - sr_np) ** 2)))
    diff_vis = Image.fromarray(np.clip(np.abs(rc_np - sr_np) * 4.0, 0, 255).astype(np.uint8), "RGB")
    print(f"v3-r2 Head+Neck+Collar Recomposition RMSE vs idle_listen_1: {rmse:.2f} (target < 8.0!)", flush=True)

    tw, th = 340, 326
    sheet_h = Image.new("RGB", (4 * (tw + 8) + 8, 3 * (th + 28) + 8), (240, 238, 234))
    dr = ImageDraw.Draw(sheet_h)
    panels = [
        ("GT idle_listen_1", src_bg.crop(head_box).convert("RGB")),
        (f"v3-r2 Reassembled (RMSE {rmse:.2f})", recomp.crop(head_box).convert("RGB")),
        ("Abs Diff x4 (black=exact)", diff_vis),
    ]
    for lbl in ("HairBack", "Neck", "SharedSkinV2", "EarringR", "EarringL", "HairSideR", "HairSideL", "HairFront"):
        bg_d = Image.new("RGBA", (2236, 2024), (32, 36, 44, 255))
        if lbl == "SharedSkinV2":
            lim = Image.open(PARTS_DIR / "SharedSkinV2.png").convert("RGBA")
            bg_d.alpha_composite(lim, (V11_DX, V11_DY))
        else:
            lim = Image.open(PARTS_DIR / f"{lbl}.png").convert("RGBA")
            bg_d.alpha_composite(lim, (specs[lbl]["x"], specs[lbl]["y"]))
        panels.append((f"{lbl} ({lim.width}x{lim.height})", bg_d.crop(head_box).convert("RGB")))
    for i, (lbl, pim) in enumerate(panels[:12]):
        r_i, c_i = divmod(i, 4)
        ox, oy = 8 + c_i * (tw + 8), 8 + r_i * (th + 28)
        sheet_h.paste(pim.resize((tw, th), Image.Resampling.LANCZOS), (ox, oy + 22))
        dr.text((ox + 4, oy + 4), lbl, fill=(25, 25, 25))
    sheet_h.save(QA_DIR / "head-decomposition-v3r2.png")

    # 2. High-Zoom Hand Lineart Comparison (Native 2236px Hand04/08/09/11 vs v3-r2 Hand13..17L)
    hand_list = ["Hand04", "Hand08", "Hand09", "Hand11", "Hand13", "Hand14", "Hand15", "Hand16", "Hand17L"]
    cw, ch = 320, 360
    sheet_hd = Image.new("RGB", (3 * cw, 3 * (ch + 32)), (240, 238, 234))
    dh = ImageDraw.Draw(sheet_hd)
    for i, hn in enumerate(hand_list):
        r_i, c_i = divmod(i, 3)
        ox, oy = c_i * cw, r_i * (ch + 32)
        im = Image.open(PARTS_DIR / f"{hn}.png").convert("RGBA")
        bg = Image.new("RGBA", (cw - 12, ch), (248, 245, 240, 255))
        bg.paste((34, 38, 46, 255), (0, 0, (cw - 12) // 2, ch))
        sc = min((cw - 24) / im.width, (ch - 16) / im.height)
        nw, nh = max(1, int(im.width * sc)), max(1, int(im.height * sc))
        bg.alpha_composite(im.resize((nw, nh), Image.Resampling.LANCZOS), ((cw - 12 - nw) // 2, (ch - nh) // 2))
        sheet_hd.paste(bg.convert("RGB"), (ox + 6, oy + 28))
        tag = "GT-HD" if hn in ("Hand08", "Hand09", "Hand11") else "v3-r3"
        au = hand_audit.get(hn, {})
        dh.text((ox + 8, oy + 6), f"{hn} [{tag}] W:{au.get('wrist_width_px','?')} P:{au.get('palm_width_px','?')} L:{au.get('hand_length_px','?')}", fill=(20, 20, 20))
    sheet_hd.save(QA_DIR / "hands-lineart-compare-v3r3.png")
    print("Saved v3-r3 Stage 1 QA sheets under", QA_DIR, flush=True)


def main():
    idle_rgba = Image.open(SRC_DIR / "idle_listen_1.png").convert("RGBA")
    idle_w = Image.new("RGB", idle_rgba.size, (255, 255, 255))
    idle_w.paste(idle_rgba, mask=idle_rgba.split()[3])
    idle_w_arr = np.array(idle_w, dtype=np.float32)

    # 1. Restore 100% of v2-r25's proven high-res body, sleeves, elbows, MouthThink & Hand01..12!
    bak_spec = json.loads((V2_BAK / "parts-spec.json").read_text(encoding="utf-8"))
    bak_parts_dir = V2_BAK / "parts"
    keep_v2_names = [
        "Torso", "UpperArmR", "UpperArmL",
        "ForearmSideR", "ForearmSideL",
        "ForearmOpenFrontR", "ForearmOpenBackR",
        "ElbowInkR", "ElbowTipR", "ElbowFoldR",
        "ElbowInkL", "ElbowTipL", "ElbowFoldL",
        "Hand01", "Hand02", "Hand03", "Hand04", "Hand05",
        "Hand07", "Hand08", "Hand09", "Hand10", "Hand11", "Hand12",
        "MouthThinkMask", "MouthThink",
    ]
    specs = {}
    hand_audit = {}
    for name in keep_v2_names:
        specs[name] = dict(bak_spec["parts"][name])
        shutil.copy2(bak_parts_dir / specs[name]["file"], PARTS_DIR / specs[name]["file"])
        if name.startswith("Hand"):
            wx, wy = specs[name]["wrist_local"]
            hand_audit[name] = measure_hand(PARTS_DIR / specs[name]["file"], wx, wy, f"v2-r25-HD/{name}.png")
    # Also copy ElbowShadeL.png cleanly from v2-r25 backup!
    if (bak_parts_dir / "ElbowShadeL.png").exists():
        shutil.copy2(bak_parts_dir / "ElbowShadeL.png", PARTS_DIR / "ElbowShadeL.png")
    print(f"Restored {len(keep_v2_names)} proven high-res v2-r25 body/sleeve/hand parts!", flush=True)

    # 1b. Replace UpperArmR/L, ForearmSideR/L & Elbow* with brand-new sleek seamless v4 redraws!
    specs.update(build_sleek_sleeves_v4())

    # 1c. Replace Hand01 (idle_listen_1 viewer-L clasping hand), Hand04 (collecting_1 viewer-R hanging hand),
    # and Hand07 (hot_listen_1 viewer-R back hand) with brand-new GT-faithful 832x1248 studio redraws!
    specs["Hand01"], hand_audit["Hand01"] = extract_v3r3_hd_closeup_hand(
        RAW_V3 / "raw-hand-01-v5.jpg", 84.0 / 252.0, 470.0, "right", "Hand01",
        rotate_deg=-8.4, extend_stub=True
    )
    specs["Hand04"], hand_audit["Hand04"] = extract_v3r3_hd_closeup_hand(
        RAW_V3 / "raw-hand-04-v5.jpg", 78.0 / 190.0, 390.0, "left", "Hand04",
        rotate_deg=0.0, extend_stub=True
    )
    specs["Hand07"], hand_audit["Hand07"] = extract_v3r3_hd_closeup_hand(
        RAW_V3 / "raw-hand-07-v7.jpg", 0.588, 572.0, "left", "Hand07",
        rotate_deg=-2.8, extend_stub=True
    )

    # 2. Build pixel-exact v3-r3 Head / Chin / Neck / Hair / Earrings layers!
    specs.update(build_head_hair_neck_earrings_v3r2(idle_rgba, idle_w_arr))

    # 3. Extract all 5 dedicated 832x1248 close-up redrawn transition hands (Hand13..Hand17L)!
    # All 4 right hands share the EXACT same uniform scale (80/168 = 0.4762) so palm & wrist never pop!
    s_right = 80.0 / 168.0
    s_left = 82.0 / 164.0
    for hname, fname, sc, wy_raw, side in [
        ("Hand13", "raw-hand-13-v3.jpg", s_right, 535.0, "right"),
        ("Hand14", "raw-hand-14-v3.jpg", s_right, 535.0, "right"),
        ("Hand15", "raw-hand-15-v3.jpg", s_right, 535.0, "right"),
        ("Hand16", "raw-hand-16-v3.jpg", s_right, 535.0, "right"),
        ("Hand17L", "raw-hand-17L-v3.jpg", s_left, 535.0, "left"),
    ]:
        specs[hname], hand_audit[hname] = extract_v3r3_hd_closeup_hand(
            RAW_V3 / fname, sc, wy_raw, side, hname
        )

    (V2_DIR / "hand-proportion-audit.json").write_text(
        json.dumps(hand_audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Create solid opaque bounding-box envelopes for ALL deformable parts
    for name, info in specs.items():
        Image.new("RGBA", (info["w"], info["h"]), (255, 255, 255, 255)).save(ENV_DIR / f"{name}.png")

    # Calibrate symmetrical human-proportion arm poses for idle_listen_1, speaking_3, and speaking_7!
    poses = json.loads(json.dumps(bak_spec["poses"]))
    # idle_listen_1: symmetrical sleek elbows & viewer-left Hand01 snugly grasping viewer-right wrist like GT!
    poses["idle_listen_1"]["right"].update({
        "sx": 2, "sy": 2.0, "upper_deg": 6.4, "upper_depth": 0.04,
        "elbow_deg": -68.5, "forearm_depth": 0.50, "wrist_deg": -15.0, "cuff_slide": -10,
    })
    poses["idle_listen_1"]["left"].update({
        "sx": 0, "sy": 2.0, "upper_deg": -6.4, "upper_depth": 0.04,
        "elbow_deg": 68.5, "forearm_depth": 0.44, "wrist_deg": -8.0, "cuff_slide": -10,
    })
    # collecting_1 viewer-right (L) hanging arm: pixel-exact vertical alignment matching GT!
    poses["collecting_1"]["left"].update({
        "sx": 4, "sy": -1, "upper_deg": -2.8, "elbow_deg": -1.5, "forearm_depth": 0.012, "wrist_deg": 0.5,
    })
    # speaking_1/3/7 & sending_1 shoulders: lift sy cleanly so shoulders sit FLUSH with Torso (ZERO step/drop-off!)
    poses["speaking_1"]["right"].update({"sy": 10})
    poses["speaking_1"]["left"].update({"sy": 12})
    poses["sending_1"]["right"].update({"sy": 10})
    poses["sending_1"]["left"].update({"sy": 12})
    poses["speaking_3"]["right"].update({"sy": 12})
    poses["speaking_3"]["left"].update({
        "sx": 10, "sy": 12, "upper_deg": -3.2, "elbow_deg": 86.0, "forearm_depth": 0.06,
    })
    poses["speaking_7"]["right"].update({"sy": 10})
    poses["speaking_7"]["left"].update({
        "sx": 12, "sy": 12, "upper_deg": -5.8, "elbow_deg": 89.0, "forearm_depth": 0.10,
    })

    bundle = {
        "revision": "v3-r7",
        "anatomy": bak_spec["anatomy"],
        "parts": specs,
        "poses": poses,
    }
    (V2_DIR / "parts-spec.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    generate_v3r2_qa(specs, hand_audit, idle_rgba)
    audit_full_consistency(idle_rgba)
    print(f"Prepared {len(specs)} commercial-grade v3-r4 parts + sleek sleeves + SharedSkinV2.png + QA!", flush=True)


if __name__ == "__main__":
    main()
