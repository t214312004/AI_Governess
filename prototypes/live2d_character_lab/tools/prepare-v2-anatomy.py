"""Prepare illustration-grade, modular, anatomical RGBA parts for Sophia Live2D v2 Rig (v2-r2 Polish).

Upgrades over v2-r1:
  - Torso built directly from exact-registered armless Sophia torso (raw-torso-v2.jpg aligned 0.0px
    to idle_listen_1.png / v11) with full sloping shoulders, authentic white shoulder rim highlight,
    signature cream dress specular highlight, rich cool-blue cel shading, waistband & hem cast shadow.
  - SharedSkinV2 cleanly trimmed at the collar/placket boundary (zero double vertical placket lines,
    full intact brown hair curls resting in front of shoulders).
  - Exact Sophia proportions: X_MID=1114, SHOULDER_Y=828, SHOULDER_HALF_SPAN=258, L_UPPER=412,
    L_FOREARM=376, SLEEVE_W=138, CAP_R=69 (tangent to real shoulder curve with zero puff-shoulder!).
  - Illustration-grade sleeves (raw-upper-arm-v2.jpg, raw-forearm-side-v2.jpg, raw-forearm-open-v2.jpg)
    matching Sophia's luminous sky-blue #C0DBE9, crisp outer white rim highlight, periwinkle cel-shading,
    delicate navy shoulder seam & organic fabric folds, seamless straight-arm elbow fusion, and natural
    organic inner-elbow fold crease (replacing the robotic 180-deg semicircle).
  - Refined Hand04 (raw-hand-04-v2.jpg) matching exact Sophia rosy-peach skin, wrist width & cuff cast
    shadow, plus subtle rosy cuff cast shadows on bare wrists.
  - Pixel-exact MouthThinkMask sampled directly from mouthless v11 SharedSkinContinuous (zero pale halo)
    + authentic rosy Cupid's-bow MouthThink extracted cleanly from sending_1.png.

Outputs (isolated under authoring/v2-anatomy/, leaving legacy seven-poses untouched):
  - authoring/v2-anatomy/parts/*.png          Clean RGBA parts ready for PSD2Live
  - authoring/v2-anatomy/parts-spec.json      Canonical pivots, rects, drawOrders, and skeleton geometry
  - authoring/v2-anatomy/review-parts.jpg     Multi-background (white/dark/checker) inspection sheet
  - authoring/v2-anatomy/review-elbow-sweep.jpg  0..155 deg rigid elbow bend verification
  - authoring/v2-anatomy/review-7poses.jpg    7 poses assembled purely via rigid+axial-depth kinematics vs source
  - authoring/v2-anatomy/review-closeups.jpg  High-magnification inspection of shoulders, elbows, cuffs, hands, mouth
"""
import json
import math
import subprocess
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter, label

LAB = Path(__file__).resolve().parents[1]
SRC_DIR = LAB.parents[1] / "ai_voice_assistant/assets/states/layers"
V2_DIR = LAB / "authoring/v2-anatomy"
RAW_DIR = V2_DIR / "raw"
PARTS_DIR = V2_DIR / "parts"
PARTS_DIR.mkdir(parents=True, exist_ok=True)

# Unified canonical anatomy in 2236x2024 source space (v11 canvas offset: x_c = x_s - 600)
# Least-squares fit to idle_listen_1.png real shoulder & waist proportions:
X_MID = 1114.0           # Exact collar/placket symmetry center of idle_listen_1 & v11
SHOULDER_Y = 824.0       # R=69 cap top reaches y=755, 0.0px tangent to real sloping shoulder!
SHOULDER_HALF_SPAN = 258.0  # Right=(856, 824), Left=(1372, 824); outer arm edge at x=787 / 1441
L_UPPER = 416.0          # Rest elbow center y=1240 (matches original waist-level elbows!)
L_FOREARM = 376.0        # Natural proportional forearm matching original 7 poses
SLEEVE_W = 138           # Matches Sophia's sleek tailored sleeve width (134..140px)
CAP_R = SLEEVE_W // 2    # 69 px circular joint cap radius
FOREARM_BLUE_LEN = 224   # Elbow center to cuff seam
CUFF_H = 78              # Warm ivory 3D-shaded cuff height (total forearm sleeve from elbow center = 302px)
V11_DX, V11_DY = 753, 123  # Verified 0.02 RMSE offset of SharedSkinContinuous-hair-v11.png in source space


def extract_on_white(rgb_img: Image.Image, flood_seeds=None, white_thresh=238, sat_thresh=16,
                     inner_holes=None) -> Image.Image:
    """Extract clean, halo-free RGBA from crisp anime art on solid #FFFFFF white background."""
    arr = np.array(rgb_img.convert("RGB"), dtype=np.float32)
    h, w = arr.shape[:2]
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    is_white = (mn >= white_thresh) & ((mx - mn) <= sat_thresh)

    ext = np.zeros((h, w), dtype=bool)
    q = deque()
    seeds = list(flood_seeds) if flood_seeds else [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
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
    alpha = np.where(ext, 0.0, 255.0).astype(np.float32)
    out_rgb = arr.copy()

    # Smooth halo-free anti-aliased edge matting against pure white
    ring = (~ext) & (dist_in <= 2.4)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    sat = mx - mn
    ink_edge = ring & (sat < 35)
    a_ink = np.clip((255.0 - lum) / (255.0 - 18.0), 0.0, 1.0)
    a_ink = np.clip((a_ink - 0.03) / 0.94, 0.0, 1.0)
    alpha[ink_edge] = a_ink[ink_edge] * 255.0
    out_rgb[ink_edge, 0] = 22.0
    out_rgb[ink_edge, 1] = 15.0
    out_rgb[ink_edge, 2] = 16.0

    col_edge = ring & (~ink_edge) & (dist_in <= 1.5)
    a_col = np.clip((255.0 - mn) / 42.0, 0.0, 1.0)
    alpha[col_edge] = np.minimum(alpha[col_edge], a_col[col_edge] * 255.0)

    rgba = np.dstack([np.clip(np.rint(out_rgb), 0, 255), np.clip(np.rint(alpha), 0, 255)]).astype(np.uint8)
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


def build_shared_skin_v2():
    """Create spotless SharedSkinV2.png replacing SharedSkinContinuous without changing v11 mesh topology.

    Keeps ONLY head, hair (full intact curls overlapping shoulders!), ears, earrings, neck skin, and
    the round ivory collar band above the placket junction (y_v11 <= 725 -> y_src <= 848).
    Completely removes both blue cardigan shoulders AND all vertical placket lines below the neckline,
    eliminating double-outline ghosting while Torso owns 100% of sloping shoulders, plackets & dress!
    """
    v11 = Image.open(LAB / "authoring/polish-v11/SharedSkinContinuous-hair-v11.png").convert("RGBA")
    arr = np.array(v11, dtype=np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.indices((h, w))
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]

    # Blue cardigan & outer shoulder white rim below hair curls
    is_blue = (a > 15) & (yy > 565) & ((b - r) > 8) & (b > 110)
    is_white_rim = (a > 15) & (yy > 590) & (r > 232) & (g > 232) & (b > 232) & ((xx < 230) | (xx > 495))

    # Shoulder slope line in v11 coords (y_v11 = y_src - 123):
    # Everything strictly below the hair curls outside the ivory collar is cardigan shoulder -> remove!
    slope_l = np.interp(xx, [0, 60, 120, 180, 214, 245], [670, 636, 616, 603, 595, 620])
    slope_r = np.interp(xx, [480, 512, 545, 605, 665, 727], [620, 595, 603, 616, 636, 670])

    below_shoulder_l = (xx < 220) & (yy >= slope_l - 3)
    below_shoulder_r = (xx > 505) & (yy >= slope_r - 3)
    not_shoulder = (~is_blue) & (~is_white_rim) & (~below_shoulder_l) & (~below_shoulder_r)

    # Follow the exact round ivory collar outer edge (stops cleanly BEFORE vertical plackets at y_v11=724!)
    collar_l = np.interp(yy, [585, 620, 660, 700, 728], [218, 210, 216, 232, 245])
    collar_r = np.interp(yy, [585, 620, 660, 700, 728], [508, 515, 509, 493, 480])
    in_collar = (xx >= collar_l) & (xx <= collar_r)

    # Stop cleanly right at the bottom of the round neckline (y_v11=724 -> y_src=847),
    # with a tight 16px feather strictly inside the ivory collar rim (ZERO vertical placket lines!)
    chest_fade = np.clip((730.0 - yy) / 14.0, 0.0, 1.0)

    walk = (a > 10) & not_shoulder & ((yy < 630) | in_collar) & (yy < 732)
    keep = np.zeros((h, w), dtype=bool)
    q = deque([(360, 120)])
    keep[120, 360] = True
    while q:
        x, y = q.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not keep[ny, nx] and walk[ny, nx]:
                keep[ny, nx] = True
                q.append((nx, ny))

    mask = np.where(keep, 1.0, 0.0) * np.where(yy > 714, chest_fade, 1.0)
    arr[:, :, 3] = np.clip(arr[:, :, 3] * mask, 0, 255)

    # Remove isolated specks < 120 px
    labeled, n = label(arr[:, :, 3] > 20)
    if n > 1:
        sizes = np.bincount(labeled.ravel())
        sizes[0] = 0
        arr[sizes[labeled] < 120, 3] = 0

    out_path = PARTS_DIR / "SharedSkinV2.png"
    Image.fromarray(arr.astype(np.uint8), "RGBA").save(out_path)
    return out_path


def build_torso():
    """Build original-illustration-grade Torso.png aligned 0.0px to idle_listen_1.png & v11!

    Source: raw-torso-v2.jpg (direct armless edit of idle_listen_1.png[560:1680, 560:2024]).
    Preserves:
      - Full continuous sloping shoulders from collar out to the R=69 shoulder-cap tangent (no flat cutoff!).
      - Signature crisp white rim highlight along top shoulder slopes matching idle_listen_1.png.
      - Exact original collar, plackets, cream dress diagonal specular highlight, under-bust cel shading,
        waistband, cardigan hem cast shadow, and smooth skirt down to y_src=1910.
      - Softly blended inner armhole margin underneath UpperArm (zero gap & zero double outline on swing!).
    """
    raw = Image.open(RAW_DIR / "raw-torso-v2.jpg").convert("RGB")
    # Exact verified registration to idle_listen_1.png crop (560, 560, 1680, 2024) -> (1120, 1464)
    reg_rgb = raw.resize((1120, 1464), Image.Resampling.LANCZOS)
    clean = extract_on_white(reg_rgb, white_thresh=240, sat_thresh=14)
    src_x0, src_y0 = 560, 560

    arr = np.array(clean, dtype=np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.indices((h, w))
    ys_grid = src_y0 + yy
    xs_grid = src_x0 + xx

    # 1. Remove chin & brown hair curls above the collar/shoulders cleanly!
    # In source coords, shoulder top runs smoothly from (960, 725) down to (840, 758) on left
    # and (1268, 725) down to (1390, 758) on right; neck skin sits inside x=[975..1253], y>=705.
    # Anything strictly ABOVE the shoulder-collar contour is hair/chin (owned by SharedSkinV2!).
    shoulder_top_y = np.interp(
        xs_grid,
        [800, 845, 895, 955, 995, 1114, 1233, 1273, 1333, 1383, 1430],
        [758, 745, 732, 718, 706, 706,  706,  718,  732,  745,  758],
    )
    arr[ys_grid < shoulder_top_y - 4, 3] = 0
    # Smooth 8px feather at top of neck stub (inside collar) so it tucks invisibly behind SharedSkinV2
    in_neck = (xs_grid >= 980) & (xs_grid <= 1248) & (ys_grid < 726)
    arr[:, :, 3] *= np.where(in_neck, np.clip((ys_grid - 712.0) / 14.0, 0.0, 1.0), 1.0)

    # Also erase any stray brown hair tip pixels hovering just above the sloping shoulder lines
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    is_brown_hair = (a > 10) & (ys_grid < 756) & ((xs_grid < 972) | (xs_grid > 1256)) & ((r - b) > 10) & (r < 185)
    arr[is_brown_hair, 3] = 0

    # Keep only the main connected Torso body (removes any tiny floating hair/chin fragments!)
    labeled, n = label(arr[:, :, 3] > 20)
    if n > 1:
        sizes = np.bincount(labeled.ravel())
        sizes[0] = 0
        main_id = int(np.argmax(sizes))
        arr[labeled != main_id, 3] = 0

    # 2. Paint Sophia's authentic subtle crisp white rim highlight (~5px) just INSIDE the top shoulder black ink
    # from collar (x=954 / 1274) out to the arm tangent (x=856 / 1372), seamlessly continuing UpperArm's rim light!
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    for x in range(w):
        xs = src_x0 + x
        if (850 <= xs <= 952) or (1276 <= xs <= 1378):
            occ_y = np.flatnonzero(arr[:320, x, 3] > 180)
            if len(occ_y) < 20:
                continue
            y_top = int(occ_y[0])
            # Skip the crisp 4px black outline, then softly brighten the next 6px into crisp rim light
            # fading smoothly to 0 near the collar & outer tangent
            edge_fade = 1.0
            if 850 <= xs <= 952:
                edge_fade = min(np.clip((xs - 850.0) / 12.0, 0.0, 1.0), np.clip((952.0 - xs) / 14.0, 0.0, 1.0))
            else:
                edge_fade = min(np.clip((xs - 1276.0) / 14.0, 0.0, 1.0), np.clip((1378.0 - xs) / 12.0, 0.0, 1.0))
            for dy in range(4, 11):
                cy = y_top + dy
                if cy < h and arr[cy, x, 3] > 200 and lum[cy, x] > 100:
                    w_rim = edge_fade * (1.0 - max(0.0, (dy - 7.5) / 3.5)) * 0.85
                    arr[cy, x, 0] = arr[cy, x, 0] * (1.0 - w_rim) + 253.0 * w_rim
                    arr[cy, x, 1] = arr[cy, x, 1] * (1.0 - w_rim) + 253.0 * w_rim
                    arr[cy, x, 2] = arr[cy, x, 2] * (1.0 - w_rim) + 254.0 * w_rim

    # 3. Seamless armhole attachment zone (ONLY on the outer vertical sleeve-overlap edges y_src in [760..998]):
    # Extended down to 998 so zero stray armpit vertical black stroke shows next to hanging left arm!
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    for y in range(h):
        ys = src_y0 + y
        if 760 <= ys <= 998:
            occ = np.flatnonzero(arr[y, :, 3] > 180)
            if len(occ) < 40:
                continue
            for edge_x, direction in ((occ[0], +1), (occ[-1], -1)):
                in_x = np.clip(edge_x + direction * 15, 0, w - 1)
                blue_ref = arr[y, in_x, :3]
                blend = np.clip((ys - 760.0) / 10.0, 0.0, 1.0) * np.clip((998.0 - ys) / 22.0, 0.0, 1.0)
                for k in range(0, 13):
                    cx = edge_x + direction * k
                    if 0 <= cx < w and lum[y, cx] < 175:
                        arr[y, cx, :3] = arr[y, cx, :3] * (1.0 - blend) + blue_ref * blend
                if ys < 795:
                    tip_fade = np.clip((ys - 760.0) / 22.0, 0.0, 1.0)
                    for k in range(0, 14):
                        cx = edge_x + direction * k
                        xs_c = src_x0 + cx
                        if 0 <= cx < w and (xs_c < 855 or xs_c > 1373):
                            arr[y, cx, 3] *= (tip_fade + (1.0 - tip_fade) * (k / 14.0))

    # 4. Crisp bottom skirt crop at y_src = 1912 (matches original framing cleanly)
    local_y_bot = int(round(1912 - src_y0))
    if local_y_bot < h:
        arr[local_y_bot:, :, 3] = 0

    torso_img = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGBA")
    out_path = PARTS_DIR / "Torso.png"
    dx, dy, tw, th = trim_and_save(torso_img, out_path, pad=2)
    return {
        "file": "Torso.png",
        "x": src_x0 + dx,
        "y": src_y0 + dy,
        "w": tw,
        "h": th,
        "order": 0,
    }


def slice_capsule_to_dims(rgba_img: Image.Image, target_w: int, target_total_h: int,
                          cap_ratio: float = 0.5, bottom_is_cuff: bool = False,
                          cuff_seam_y_frac: float = None, target_cuff_h: int = 78) -> Image.Image:
    """Resize vertical capsule sleeve to exact target width & height WITHOUT squashing circular caps!"""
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
    else:
        seam_y = int(round(cuff_seam_y_frac * uniform_h))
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


def match_sleeve_blue_to_torso(arr: np.ndarray, torso_base=(192.0, 219.0, 233.0)):
    """Subtly calibrate sky-blue sleeve pixels to match exact Sophia cardigan RGB(192, 219, 233)."""
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    is_sky = (a > 200) & ((b - r) > 10) & (r > 155) & (r < 225) & (b > 200)
    if np.sum(is_sky) < 100:
        return arr
    cur = np.array([np.median(r[is_sky]), np.median(g[is_sky]), np.median(b[is_sky])], dtype=np.float32)
    delta = np.array(torso_base, dtype=np.float32) - cur
    # Apply smoothly ONLY to blue cardigan pixels (keeps pure-white rim, black ink & ivory cuff untouched!)
    blue_w = np.clip(((b - r) - 6.0) / 14.0, 0.0, 1.0) * (a > 120)
    out = arr.copy()
    for c in range(3):
        out[:, :, c] = np.clip(arr[:, :, c] + delta[c] * blue_w, 0.0, 255.0)
    return out


def build_upper_arms():
    """Build illustration-grade UpperArmR.png and mirrored UpperArmL.png with R=69 caps,
    authentic crisp white outer rim highlight, rich periwinkle inner shading, and delicate navy set-in seam!
    """
    raw = Image.open(RAW_DIR / "raw-upper-arm-v2.jpg")
    clean = extract_on_white(raw, white_thresh=238, sat_thresh=16)
    total_h = int(round(L_UPPER + 2 * CAP_R))  # 550 px
    cap = slice_capsule_to_dims(clean, SLEEVE_W, total_h, cap_ratio=0.5, bottom_is_cuff=False)

    arr = match_sleeve_blue_to_torso(np.array(cap, dtype=np.float32))
    h, w = arr.shape[:2]
    yy, xx = np.indices((h, w))
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # 1. Softly remove dark outline ONLY on the inner-chest shoulder merge zone (x > w*0.48, y < CAP_R + 58)
    # so the shoulder flows seamlessly out of Torso's sloping shoulder with ZERO puff-shoulder bump!
    is_dark = (lum < 155) & (arr[:, :, 3] > 20)
    kill_ink = is_dark & (xx > w * 0.46) & (yy < CAP_R + 62)
    for row in np.unique(np.nonzero(kill_ink)[0]):
        cols = np.nonzero(kill_ink[row])[0]
        ref_y = min(h - 1, max(row, 20))
        ref_c = arr[ref_y, int(w * 0.44), :3]
        arr[row, cols, :3] = ref_c

    # 2. Paint Sophia's delicate tapered navy-blue set-in sleeve seam (#2b4475) curving gracefully from
    # shoulder top (x=w*0.48, y=14) down into the armpit (x=w*0.93, y=CAP_R+88), just like idle_rshoulder.png!
    y_seam = yy.astype(np.float32)
    t_s = np.clip((y_seam - 14.0) / float(CAP_R + 76), 0.0, 1.0)
    x_seam = w * 0.48 + (w * 0.45) * (t_s ** 0.88)
    dist_s = np.abs(xx - x_seam)
    seam_w = np.where((y_seam >= 14) & (y_seam <= CAP_R + 90),
                      np.clip((1.8 - dist_s) / 1.1, 0.0, 1.0) * (np.maximum(0.0, np.sin(np.pi * t_s)) ** 0.75) * 0.68, 0.0)
    seam_w *= (arr[:, :, 3] > 220)
    seam_rgb = (44.0, 66.0, 114.0)
    for c in range(3):
        arr[:, :, c] = arr[:, :, c] * (1.0 - seam_w) + seam_rgb[c] * seam_w

    # 3. Softly feather the inner-top alpha (strictly inside Torso overlap, right of the navy seam!)
    # so UpperArm merges invisibly into Torso's sky-blue chest panel at every rotation angle!
    right_of_seam = np.clip((xx - (x_seam + 2.0)) / 22.0, 0.0, 1.0)
    top_zone = np.clip((CAP_R + 74 - yy) / 68.0, 0.0, 1.0)
    arr[:, :, 3] *= 1.0 - top_zone * right_of_seam * 0.96

    right_img = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGBA")
    left_img = right_img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    right_img.save(PARTS_DIR / "UpperArmR.png")
    left_img.save(PARTS_DIR / "UpperArmL.png")

    sx_r = X_MID - SHOULDER_HALF_SPAN
    sx_l = X_MID + SHOULDER_HALF_SPAN
    return {
        "UpperArmR": {
            "file": "UpperArmR.png", "side": "right",
            "x": int(round(sx_r - SLEEVE_W / 2)), "y": int(round(SHOULDER_Y - CAP_R)),
            "w": SLEEVE_W, "h": total_h, "pivot": [sx_r, SHOULDER_Y], "order": 4,
        },
        "UpperArmL": {
            "file": "UpperArmL.png", "side": "left",
            "x": int(round(sx_l - SLEEVE_W / 2)), "y": int(round(SHOULDER_Y - CAP_R)),
            "w": SLEEVE_W, "h": total_h, "pivot": [sx_l, SHOULDER_Y], "order": 2,
        },
    }


def build_forearm_sleeves():
    """Build illustration-grade ForearmSideR/L, natural anime ElbowInkR/L, and 3D ForearmOpenFrontR/BackR."""
    raw = Image.open(RAW_DIR / "raw-forearm-side-v2.jpg")
    clean = extract_on_white(raw, white_thresh=238, sat_thresh=16)
    bbox = clean.getchannel("A").getbbox()
    # Exact verified blue->ivory seam on raw-forearm-side-v2.jpg (y=937 inside bbox[1]=117..bbox[3]=1130)
    seam_frac = (937.0 - bbox[1]) / float(bbox[3] - bbox[1])
    total_h = CAP_R + FOREARM_BLUE_LEN + CUFF_H  # 371 px
    base_right = slice_capsule_to_dims(
        clean, SLEEVE_W, total_h, cap_ratio=0.5,
        bottom_is_cuff=True, cuff_seam_y_frac=seam_frac, target_cuff_h=CUFF_H
    )

    arr = match_sleeve_blue_to_torso(np.array(base_right, dtype=np.float32))
    h, w = arr.shape[:2]
    yy, xx = np.indices((h, w))
    cx, cy = w / 2.0, float(CAP_R)
    rad = np.hypot(xx - cx, yy - cy)
    phi_deg = np.degrees(np.arctan2(yy - cy, xx - cx))  # -180=outer left, -90=elbow tip, 0=inner right
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    is_dark = (lum < 145) & (arr[:, :, 3] > 20)

    # 1. Three-Stage Clean Anime Elbow Details (ZERO arc cutting UpperArm at 60-90 deg, ZERO outer tick at 150-180 deg!):
    #    - ElbowInkR/L (Stage A, 15..42 deg): PURE outer elbow contour for phi in [-180 .. -106 deg]
    #    - ElbowTipR/L (Stage B, 92..140 deg): PURE outer elbow tip continuation for phi in [-124 .. -20 deg]
    #    - ElbowFoldR/L (Mid-bend crease ONLY, peaks at 50..105 deg, fades back to 0 at >= 135 deg!):
    #        Delicate inner-elbow navy fabric crease + soft periwinkle shadow pocket!
    ink_a = np.zeros_like(arr)
    ink_b = np.zeros_like(arr)
    fold_layer = np.zeros_like(arr)
    top_zone = np.clip((CAP_R + 10 - yy) / 20.0, 0.0, 1.0)
    rim_ring = np.clip((rad - (CAP_R - 13)) / 5.0, 0.0, 1.0)

    arc_a_taper = np.clip((-106.0 - phi_deg) / 18.0, 0.0, 1.0)
    arc_b_taper = np.clip((phi_deg - (-124.0)) / 18.0, 0.0, 1.0) * np.clip((-20.0 - phi_deg) / 24.0, 0.0, 1.0)
    ink_a[:, :, :3] = arr[:, :, :3]
    ink_a[:, :, 3] = np.where(is_dark, arr[:, :, :3].mean(axis=2) * 0 + arr[:, :, 3] * top_zone * rim_ring * arc_a_taper, 0.0)
    ink_b[:, :, :3] = arr[:, :, :3]
    ink_b[:, :, 3] = np.where(is_dark, arr[:, :, 3] * top_zone * rim_ring * arc_b_taper, 0.0)

    # Delicate anime inner-elbow fabric fold crease + soft blue shadow pocket (dedicated ElbowFoldR/L layer!)
    u_fold = (xx - w * 0.56) / (w * 0.40)
    fold_y = (cy + 3.0) - 8.0 * (np.maximum(0.0, np.sin(np.pi * np.clip(u_fold, 0.0, 1.0))) ** 0.9)
    d_fold = np.abs(yy - fold_y)
    in_sleeve = (rad < CAP_R - 2.5) | (yy >= cy)
    fold_span = np.clip(u_fold / 0.22, 0.0, 1.0) * np.clip((1.02 - u_fold) / 0.12, 0.0, 1.0)
    fold_thick = 0.95 + 0.85 * np.clip(u_fold, 0.0, 1.0)
    fold_line_a = np.clip((fold_thick - d_fold) / 0.9, 0.0, 1.0) * fold_span * in_sleeve * 0.68
    sh_dy = fold_y - yy
    sh_a = (
        np.clip(sh_dy / 3.0, 0.0, 1.0)
        * np.clip((14.0 - sh_dy) / 10.0, 0.0, 1.0)
        * np.clip((u_fold - 0.10) / 0.25, 0.0, 1.0)
        * np.clip((0.98 - u_fold) / 0.14, 0.0, 1.0)
        * in_sleeve * 0.44
    )
    for mask_a, col in ((sh_a, (134.0, 165.0, 200.0)), (fold_line_a, (40.0, 56.0, 90.0))):
        a_old = fold_layer[:, :, 3] / 255.0
        a_new = mask_a
        a_out = a_new + a_old * (1.0 - a_new)
        safe = np.maximum(a_out, 1e-6)
        for c in range(3):
            fold_layer[:, :, c] = (col[c] * a_new + fold_layer[:, :, c] * a_old * (1.0 - a_new)) / safe
        fold_layer[:, :, 3] = np.clip(a_out * 255.0, 0.0, 255.0)

    # 2. ForearmSide: 100% SOLID OPAQUE seamless blue top elbow cap!
    #    Also softens the white rim highlight ONLY inside the top circular cap (y < CAP_R) toward UpperArmR's
    #    exact lower-shaft horizontal RGB profile so straight hanging arm (0 deg) has ZERO pale oval seam!
    side_arr = arr.copy()
    top_cap_dark = is_dark & (yy < CAP_R + 2)
    if np.any(top_cap_dark):
        dy_c = (cy + 16) - yy
        dx_c = cx - xx
        d_c = np.maximum(np.hypot(dx_c, dy_c), 1.0)
        sx_i = np.clip(np.rint(xx + dx_c / d_c * 12.0).astype(int), 0, w - 1)
        sy_i = np.clip(np.rint(yy + dy_c / d_c * 12.0).astype(int), 0, h - 1)
        arch_w = np.clip((CAP_R - 2 - yy) / 18.0, 0.0, 1.0)
        for c in range(3):
            side_arr[:, :, c] = np.where(top_cap_dark, arr[:, :, c] * (1 - arch_w) + arr[sy_i, sx_i, c] * arch_w, side_arr[:, :, c])
    upper_ref = np.array(Image.open(PARTS_DIR / "UpperArmR.png").convert("RGBA"), dtype=np.float32)
    u_prof = upper_ref[int(L_UPPER + CAP_R - 28):int(L_UPPER + CAP_R - 14), :, :3].mean(axis=0)  # (w, 3)
    # Match full top cap (including fading white top-arch rim smoothly into u_prof) so straight arm is 100% seamless!
    dome_blend = np.clip((CAP_R + 4 - yy) / 56.0, 0.0, 1.0) * (side_arr[:, :, 3] > 200) * (lum > 140) * 0.92
    for c in range(3):
        side_arr[:, :, c] = side_arr[:, :, c] * (1.0 - dome_blend) + u_prof[None, :, c] * dome_blend
    rim_soft = np.clip((CAP_R - 0.5 - rad) / 2.5, 0.0, 1.0)
    side_arr[:, :, 3] = np.where(yy < CAP_R - 18, np.minimum(side_arr[:, :, 3], rim_soft * 255.0), side_arr[:, :, 3])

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
    er_dx, er_dy, er_w, er_h = trim_and_save(ink_r, PARTS_DIR / "ElbowInkR.png", pad=2)
    el_dx, el_dy, el_w, el_h = trim_and_save(ink_l, PARTS_DIR / "ElbowInkL.png", pad=2)
    tr_dx, tr_dy, tr_w, tr_h = trim_and_save(tip_r, PARTS_DIR / "ElbowTipR.png", pad=2)
    tl_dx, tl_dy, tl_w, tl_h = trim_and_save(tip_l, PARTS_DIR / "ElbowTipL.png", pad=2)
    fr_dx, fr_dy, fr_w, fr_h = trim_and_save(fold_r, PARTS_DIR / "ElbowFoldR.png", pad=2)
    fl_dx, fl_dy, fl_w, fl_h = trim_and_save(fold_l, PARTS_DIR / "ElbowFoldL.png", pad=2)

    # 3. Illustration-grade 3D Open-Cuff Forearm (speaking_1 & speaking_7) from raw-forearm-open-v2.jpg!
    raw_open = Image.open(RAW_DIR / "raw-forearm-open-v2.jpg")
    open_rgba = extract_on_white(raw_open, white_thresh=240, sat_thresh=14, inner_holes=[(431, 275)])
    ob = open_rgba.getchannel("A").getbbox()
    open_crop = open_rgba.crop(ob)
    oarr = match_sleeve_blue_to_torso(np.array(open_crop, dtype=np.float32))
    oh, ow = oarr.shape[:2]
    hollow = oarr[:, :, 3] < 20
    inner_rows = []
    for r_y in range(15, 160):
        op = np.flatnonzero(oarr[r_y, :, 3] > 180)
        if len(op) >= 2:
            span = hollow[r_y, op[0]:op[-1]]
            if np.any(span):
                inner_rows.append((r_y, int(np.sum(span))))
    split_y = max(inner_rows, key=lambda t: t[1])[0] if inner_rows else 80

    back_arr = np.zeros_like(oarr)
    front_arr = oarr.copy()
    max_bot_h = split_y + 10
    for col in range(ow):
        op_ys = np.flatnonzero(oarr[:260, col, 3] > 180)
        if len(op_ys) < 2:
            continue
        h_ys = np.flatnonzero(hollow[:190, col] & (np.arange(190) > op_ys[0]) & (np.arange(190) < op_ys[-1]))
        if len(h_ys):
            top_h, bot_h = int(h_ys[0]), int(h_ys[-1])
            max_bot_h = max(max_bot_h, bot_h + 12)
            back_arr[op_ys[0]:top_h + 2, col] = oarr[op_ys[0]:top_h + 2, col]
            for ry in range(top_h, min(oh, bot_h + 14)):
                t_in = np.clip((ry - top_h) / max(1.0, float(bot_h - top_h + 10)), 0.0, 1.0)
                back_arr[ry, col, 0] = 232.0 - 28.0 * t_in
                back_arr[ry, col, 1] = 200.0 - 30.0 * t_in
                back_arr[ry, col, 2] = 182.0 - 30.0 * t_in
                back_arr[ry, col, 3] = 255.0
            front_arr[:max(0, bot_h - 1), col, 3] = 0
        else:
            # Side corners of cuff: cap strictly at split_y + 2 so zero vertical spike leaks into back_arr!
            back_arr[:split_y + 2, col] = oarr[:split_y + 2, col]
            front_arr[:max(0, split_y - 1), col, 3] = 0
    # Clean any stray narrow vertical fringe/specks below split_y + 22 on back_arr
    back_arr[min(oh, split_y + 22):, :, 3] = 0
    blab, bn = label(back_arr[:, :, 3] > 20)
    if bn > 1:
        bsz = np.bincount(blab.ravel())
        bsz[0] = 0
        bmain = int(np.argmax(bsz))
        back_arr[blab != bmain, 3] = 0

    target_open_w = 138  # Exact match to SLEEVE_W=138 for seamless elbow & wrist proportion!
    open_scale = target_open_w / float(ow)
    target_open_h = int(round(oh * open_scale * 0.98))  # ~338 px sleek proportional forearm length -> >=65px wrist tuck!
    # Blue-to-ivory seam in raw-forearm-open-v2.jpg is at y=420 -> local (420 - ob[1]) / oh
    open_seam_down_y = int(round(target_open_h * (1.0 - (420.0 - ob[1]) / float(oh))))

    # Note: raw-forearm-open-v2 has outer white rim on LEFT when pointing UP;
    # rotating 180 deg moves LEFT to RIGHT, so flip horizontally first to keep outer rim on LEFT when pointing UP (at elbow_deg=-180)!
    # Wait: let's trace carefully! In canonical pointing-DOWN coords (elbow_deg=0), outer arm is LEFT.
    # When rotated by elbow_deg = -180 deg (pointing UP), LEFT becomes RIGHT!
    # So in pointing-DOWN canonical texture, to make the white rim land on the LEFT (outer) side when pointing UP (-180 deg),
    # the white rim MUST be on the RIGHT in canonical pointing-DOWN coords — which rotating 180 deg WITHOUT horizontal flip ALREADY DOES!
    # Verified: raw-forearm-open-v2 pointing UP has white rim on LEFT -> rotate(180) puts it on RIGHT -> Rig rotates -180 back to UP -> white rim lands on LEFT!
    open_front_down = Image.fromarray(np.clip(np.rint(front_arr), 0, 255).astype(np.uint8), "RGBA").resize((target_open_w, target_open_h), Image.Resampling.LANCZOS).rotate(180)
    open_back_down = Image.fromarray(np.clip(np.rint(back_arr), 0, 255).astype(np.uint8), "RGBA").resize((target_open_w, target_open_h), Image.Resampling.LANCZOS).rotate(180)
    open_front_down.save(PARTS_DIR / "ForearmOpenFrontR.png")
    open_back_down.save(PARTS_DIR / "ForearmOpenBackR.png")

    sx_r = X_MID - SHOULDER_HALF_SPAN
    sx_l = X_MID + SHOULDER_HALF_SPAN
    elbow_y = SHOULDER_Y + L_UPPER
    return {
        "ForearmSideR": {
            "file": "ForearmSideR.png", "side": "right",
            "x": int(round(sx_r - SLEEVE_W / 2)), "y": int(round(elbow_y - CAP_R)),
            "w": SLEEVE_W, "h": total_h, "pivot": [sx_r, elbow_y], "order": 886,
        },
        "ElbowInkR": {
            "file": "ElbowInkR.png", "side": "right",
            "x": int(round(sx_r - SLEEVE_W / 2)) + er_dx, "y": int(round(elbow_y - CAP_R)) + er_dy,
            "w": er_w, "h": er_h, "pivot": [sx_r, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - er_dx, CAP_R - er_dy], "order": 887,
        },
        "ElbowTipR": {
            "file": "ElbowTipR.png", "side": "right",
            "x": int(round(sx_r - SLEEVE_W / 2)) + tr_dx, "y": int(round(elbow_y - CAP_R)) + tr_dy,
            "w": tr_w, "h": tr_h, "pivot": [sx_r, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - tr_dx, CAP_R - tr_dy], "order": 888,
        },
        "ElbowFoldR": {
            "file": "ElbowFoldR.png", "side": "right",
            "x": int(round(sx_r - SLEEVE_W / 2)) + fr_dx, "y": int(round(elbow_y - CAP_R)) + fr_dy,
            "w": fr_w, "h": fr_h, "pivot": [sx_r, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - fr_dx, CAP_R - fr_dy], "order": 889,
        },
        "ForearmSideL": {
            "file": "ForearmSideL.png", "side": "left",
            "x": int(round(sx_l - SLEEVE_W / 2)), "y": int(round(elbow_y - CAP_R)),
            "w": SLEEVE_W, "h": total_h, "pivot": [sx_l, elbow_y], "order": 876,
        },
        "ElbowInkL": {
            "file": "ElbowInkL.png", "side": "left",
            "x": int(round(sx_l - SLEEVE_W / 2)) + el_dx, "y": int(round(elbow_y - CAP_R)) + el_dy,
            "w": el_w, "h": el_h, "pivot": [sx_l, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - el_dx, CAP_R - el_dy], "order": 877,
        },
        "ElbowTipL": {
            "file": "ElbowTipL.png", "side": "left",
            "x": int(round(sx_l - SLEEVE_W / 2)) + tl_dx, "y": int(round(elbow_y - CAP_R)) + tl_dy,
            "w": tl_w, "h": tl_h, "pivot": [sx_l, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - tl_dx, CAP_R - tl_dy], "order": 878,
        },
        "ElbowFoldL": {
            "file": "ElbowFoldL.png", "side": "left",
            "x": int(round(sx_l - SLEEVE_W / 2)) + fl_dx, "y": int(round(elbow_y - CAP_R)) + fl_dy,
            "w": fl_w, "h": fl_h, "pivot": [sx_l, elbow_y],
            "pivot_local": [SLEEVE_W / 2 - fl_dx, CAP_R - fl_dy], "order": 879,
        },
        "ForearmOpenFrontR": {
            "file": "ForearmOpenFrontR.png", "side": "right",
            "x": int(round(sx_r - target_open_w / 2)), "y": int(round(elbow_y - CAP_R)),
            "w": target_open_w, "h": target_open_h, "pivot": [sx_r, elbow_y],
            "seam_y": open_seam_down_y, "order": 886,
        },
        "ForearmOpenBackR": {
            "file": "ForearmOpenBackR.png", "side": "right",
            "x": int(round(sx_r - target_open_w / 2)), "y": int(round(elbow_y - CAP_R)),
            "w": target_open_w, "h": target_open_h, "pivot": [sx_r, elbow_y],
            "seam_y": open_seam_down_y, "order": 882,
        },
    }


def add_wrist_cuff_shadow(hand_img: Image.Image, wy_local: float, band_offset: float = -42.0,
                          band_h: float = 28.0, strength: float = 0.28) -> Image.Image:
    """Add Sophia's authentic soft coral-peach cast shadow on bare wrist skin right below the cuff rim."""
    arr = np.array(hand_img, dtype=np.float32)
    h, w = arr.shape[:2]
    yy = np.arange(h, dtype=np.float32)[:, None]
    y0 = wy_local + band_offset
    # Soft gradient strongest near cuff edge (y0), fading gently down toward palm (y0 + band_h)
    w_y = np.clip((yy - (y0 - 20.0)) / 18.0, 0.0, 1.0) * np.clip(((y0 + band_h) - yy) / band_h, 0.0, 1.0)
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    is_skin = (arr[:, :, 3] > 180) & (lum > 140)
    blend = w_y * is_skin * strength
    sh = (242.0, 166.0, 148.0)
    for c in range(3):
        arr[:, :, c] = arr[:, :, c] * (1.0 - blend) + sh[c] * blend
    return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGBA")


def extract_bare_hand_canonical(reg_item: dict, reg_dir: Path, cut_dist: float,
                                extend_tail_to: float = 172.0,
                                target_wrist_hw: float = 40.0) -> tuple[Image.Image, tuple[float, float]]:
    """Extract clean bare hand + centered, slender tapered wrist (ZERO cuff remnants, ZERO off-axis breaks!).

    Guarantees:
      1. Wrist tail extends solidly to extend_tail_to (172 px above wy) so NO pose or open cuff ever detaches!
      2. Tucked wrist tapers gently to <= 80 px width (strictly narrower than the 116 px sleeve interior!).
      3. Returns exact wrist centerline wx measured on the bare wrist shaft (dx == 0.0 px!).
    """
    im = Image.open(reg_dir / reg_item["texture"]).convert("RGBA")
    dx = reg_item["sourceElbow"][0] - reg_item["sourceWrist"][0]
    dy = reg_item["sourceElbow"][1] - reg_item["sourceWrist"][1]
    theta_deg = math.degrees(math.atan2(dy, dx))
    rot_deg = theta_deg + 90.0
    rotated = im.rotate(rot_deg, resample=Image.Resampling.BICUBIC, center=(768, 768))
    cropped = rotated.crop((384, 384, 1152, 1152))
    arr = np.array(cropped, dtype=np.float32)

    cut_y = int(round(384.0 - cut_dist))
    arr[:max(0, cut_y), :, :] = 0

    target_top_y = int(round(384.0 - extend_tail_to))
    if cut_y > target_top_y + 4:
        ref_y = cut_y + 4
        while ref_y < 430:
            row = arr[ref_y]
            has_blue = np.any((row[:, 3] > 120) & ((row[:, 2] - row[:, 0]) > 8))
            if not has_blue and np.sum(row[:, 3] > 180) > 20:
                break
            ref_y += 2
        arr[:ref_y, :, :] = 0
        ref_row = arr[ref_y].copy()
        occ = np.flatnonzero(ref_row[:, 3] > 180)
        if len(occ) >= 10:
            xL0, xR0 = float(occ[0]), float(occ[-1])
            mid0 = 0.5 * (xL0 + xR0)
            hw0 = 0.5 * (xR0 - xL0)
            # Taper smoothly from ref_row width to slender feminine wrist target_wrist_hw (~38-41px half-width)
            xs_idx = np.arange(arr.shape[1], dtype=np.float32)
            for y in range(target_top_y, ref_y):
                t = (ref_y - y) / float(max(1, ref_y - target_top_y))
                # Quick natural wrist taper over first 45px, then slender uniform forearm tucked inside cuff
                t_w = min(1.0, (ref_y - y) / 48.0)
                hw = hw0 + (target_wrist_hw - hw0) * (t_w * t_w * (3.0 - 2.0 * t_w))
                src_x = mid0 + (xs_idx - mid0) * (hw0 / max(hw, 1.0))
                valid = (src_x >= 0) & (src_x < arr.shape[1] - 1)
                idx0 = np.clip(np.floor(src_x).astype(int), 0, arr.shape[1] - 2)
                frac = (src_x - idx0)[:, None]
                interp = ref_row[idx0] * (1.0 - frac) + ref_row[idx0 + 1] * frac
                interp[~valid] = 0
                arr[y] = interp

    top_occ = np.flatnonzero(arr[:, :, 3].max(axis=1) > 20)
    if len(top_occ):
        y_top = int(top_occ[0])
        for y in range(y_top, min(arr.shape[0], y_top + 10)):
            arr[y, :, 3] *= (y - y_top) / 10.0

    labeled, n = label(arr[:, :, 3] > 20)
    if n > 1:
        sizes = np.bincount(labeled.ravel())
        sizes[0] = 0
        keep_id = int(np.argmax(sizes))
        arr[labeled != keep_id, 3] = 0

    # Measure TRUE wrist shaft centerline (average center across y in [384-80 .. 384-45]) -> 0.0px axis error!
    cxs = []
    for y_probe in range(304, 344, 4):
        xs = np.flatnonzero(arr[y_probe, :, 3] > 160)
        if len(xs) >= 10:
            cxs.append(0.5 * (float(xs[0]) + float(xs[-1])))
    wx_exact = float(np.median(cxs)) if cxs else 384.0

    out = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGBA")
    return out, (wx_exact, 384.0)


def build_hands():
    """Build all 11 clean original-fidelity bare Hands with 0.0px wrist centering & >=170px cuff tuck!"""
    reg_dir = LAB / "authoring/standard-hands/elbow-length"
    reg = {r["id"][:2]: r for r in json.loads((reg_dir / "registration.json").read_text())}

    cut_dists = {
        "01": -42.0,  # clasp-over right
        "02": 18.0,   # clasp-under left
        "03": 152.0,  # ear-cup right
        "05": 152.0,  # chin-curl right
        "07": 152.0,  # clasp-mate left
        "08": 96.0,   # index-up right
        "09": 100.0,  # chest-open right
        "10": 145.0,  # waist-loose-fist left (also used for 06 elbow-cradle)
        "11": 140.0,  # palm-up right
        "12": 142.0,  # waist-soft-curl left
    }

    sx_r = X_MID - SHOULDER_HALF_SPAN
    sx_l = X_MID + SHOULDER_HALF_SPAN
    wrist_y = SHOULDER_Y + L_UPPER + L_FOREARM  # 824 + 416 + 376 = 1616.0

    hand_specs = {}
    for code, cut_d in cut_dists.items():
        item = reg[code]
        side = item["side"]
        hw_t = 38.0 if code in ("01", "02") else 40.5
        hand_img, (wx, wy) = extract_bare_hand_canonical(item, reg_dir, cut_d, extend_tail_to=172.0, target_wrist_hw=hw_t)
        if code == "03":
            nw = int(round(hand_img.width * 0.93))
            hand_img = hand_img.resize((nw, hand_img.height), Image.Resampling.LANCZOS)
            wx *= 0.93
        # Warm-clean the slightly yellowish cutout artifact on Hand08's raised index finger tip
        if code == "08":
            a8 = np.array(hand_img, dtype=np.float32)
            yy8 = np.arange(a8.shape[0])[:, None]
            # Index finger points DOWN in canonical texture (y > wy + 55); detect pale yellow (R>240, G>228, B<205)
            is_yel = (yy8 > wy + 55) & (a8[:, :, 3] > 180) & (a8[:, :, 0] > 235) & (a8[:, :, 1] > 224) & (a8[:, :, 2] < 212)
            a8[is_yel, 0] = a8[is_yel, 0] * 0.45 + 253.0 * 0.55
            a8[is_yel, 1] = a8[is_yel, 1] * 0.45 + 228.0 * 0.55
            a8[is_yel, 2] = a8[is_yel, 2] * 0.45 + 213.0 * 0.55
            hand_img = Image.fromarray(np.clip(np.rint(a8), 0, 255).astype(np.uint8), "RGBA")
        # Add subtle rosy cuff-edge cast shadow on bare wrists where cuffs sit cleanly over them
        if code in ("01", "02", "08", "09", "10", "11", "12"):
            off_y = -48.0 if code in ("01", "02") else -68.0
            hand_img = add_wrist_cuff_shadow(hand_img, wy, band_offset=off_y, band_h=24.0, strength=0.22)

        name = f"Hand{code}"
        dx, dy, w, h = trim_and_save(hand_img, PARTS_DIR / f"{name}.png", pad=2)
        wx_local = wx - dx
        wy_local = wy - dy
        wx_src = sx_r if side == "right" else sx_l
        edx = item["sourceWrist"][0] - item["sourceElbow"][0]
        edy = item["sourceWrist"][1] - item["sourceElbow"][1]
        hand_specs[name] = {
            "file": f"{name}.png", "side": side,
            "x": int(round(wx_src - wx_local)), "y": int(round(wrist_y - wy_local)),
            "w": w, "h": h, "pivot": [wx_src, wrist_y],
            "wrist_local": [round(wx_local, 2), round(wy_local, 2)],
            "order": 884 if side == "right" else 874,
            "orig_forearm_deg": round(math.degrees(math.atan2(edy, edx)), 2),
        }

    # Brand-new Sophia-matched Hand04 (hanging left hand) from raw-hand-04-v2.jpg
    raw04 = Image.open(RAW_DIR / "raw-hand-04-v2.jpg")
    h4 = extract_on_white(raw04, white_thresh=238, sat_thresh=16)
    s04 = 84.0 / 164.0
    h4_s = h4.resize((int(round(h4.width * s04)), int(round(h4.height * s04))), Image.Resampling.LANCZOS)
    wy4 = 485.0 * s04
    a4 = np.array(h4_s, dtype=np.float32)
    y_cut_top = max(0, int(round(wy4 - 165.0)))
    top_nz = np.flatnonzero(a4[:, :, 3].max(axis=1) > 30)
    y_start = max(y_cut_top, int(top_nz[0]) + 4) if len(top_nz) else y_cut_top
    a4[:y_start, :, 3] = 0
    for y in range(y_start, min(a4.shape[0], y_start + 12)):
        a4[y, :, 3] *= (y - y_start) / 12.0
    # Auto-center wx4 on the true bare wrist shaft!
    cxs4 = []
    for yp in range(int(wy4 - 65), int(wy4 - 20), 4):
        xs = np.flatnonzero(a4[yp, :, 3] > 160)
        if len(xs) >= 10:
            cxs4.append(0.5 * (float(xs[0]) + float(xs[-1])))
    wx4 = float(np.median(cxs4)) if cxs4 else 424.0 * s04
    h4_clean = Image.fromarray(np.clip(np.rint(a4), 0, 255).astype(np.uint8), "RGBA")
    dx, dy, w, h = trim_and_save(h4_clean, PARTS_DIR / "Hand04.png", pad=2)
    wx_local = wx4 - dx
    wy_local = wy4 - dy
    hand_specs["Hand04"] = {
        "file": "Hand04.png", "side": "left",
        "x": int(round(sx_l - wx_local)), "y": int(round(wrist_y - wy_local)),
        "w": w, "h": h, "pivot": [sx_l, wrist_y],
        "wrist_local": [round(wx_local, 2), round(wy_local, 2)],
        "order": 874, "orig_forearm_deg": 90.0,
    }
    hand_specs["Hand13"] = side_hand()
    hand_specs["Hand14"] = release_hand()
    hand_specs["Hand15"] = edge_hand()
    return hand_specs


def side_hand():
    """Register the intermediate palm cut from the full character drawing."""
    subprocess.run(["node", "tools/pack-v2-edge.mjs"], cwd=LAB, check=True)
    sx, wy = X_MID - SHOULDER_HALF_SPAN, SHOULDER_Y + L_UPPER + L_FOREARM
    return {
        "file": "Hand13.png", "side": "right", "order": 884,
        "x": int(sx - 56), "y": int(wy - 186), "w": 186, "h": 480,
        "pivot": [sx, wy], "wrist_local": [56, 186], "orig_forearm_deg": 90.0,
    }


def edge_hand():
    """Wrist registered to the narrow profile in the full r7 drawing."""
    sx, wy = X_MID - SHOULDER_HALF_SPAN, SHOULDER_Y + L_UPPER + L_FOREARM
    return {
        "file": "Hand15.png", "side":"right", "order":884,
        "x":int(sx-47), "y":int(wy-183), "w":94, "h":492,
        "pivot":[sx,wy], "wrist_local":[47,183], "orig_forearm_deg":90.0,
    }


def release_hand():
    """The dorsal in-between is packed with the palm by pack-v2-edge.mjs."""
    sx, wy = X_MID - SHOULDER_HALF_SPAN, SHOULDER_Y + L_UPPER + L_FOREARM
    return {
        "file": "Hand14.png", "side": "right", "order": 884,
        "x": int(sx - 133), "y": int(wy - 187), "w": 206, "h": 472,
        "pivot": [sx, wy], "wrist_local": [133, 187], "orig_forearm_deg": 90.0,
    }


def build_mouth_think():
    """Extract Sophia's authentic rosy thinking mouth from sending_1.png + bit-exact v11 skin MouthThinkMask!

    1. MouthThinkMask.png: sampled DIRECTLY from mouthless SharedSkinContinuous-hair-v11.png -> 0.0 color error,
       ZERO pale oval halo on Sophia's chin!
    2. MouthThink.png: extracted cleanly from sending_1.png via analytical background-skin un-premultiplication,
       preserving Sophia's real warm coral-pink Cupid's-bow upper lip, dark warm-maroon corner accents, and
       delicate peach-pink lower-lip shadow crescent!
    """
    # 1. Bit-exact MouthThinkMask directly from v11 SharedSkinContinuous-hair-v11.png
    # Centered at y=571 (covering upturned idle smile corners at y=562 AND lower lip at y=592!)
    v11 = Image.open(LAB / "authoring/polish-v11/SharedSkinContinuous-hair-v11.png").convert("RGBA")
    mw, mh = 132, 54
    mx_src, my_src = 1111.6, 571.0
    vx0 = int(round(mx_src - V11_DX - mw / 2))
    vy0 = int(round(my_src - V11_DY - mh / 2))
    v11_patch = np.array(v11.crop((vx0, vy0, vx0 + mw, vy0 + mh)), dtype=np.float32)
    myy, mxx = np.indices((mh, mw), dtype=np.float32)
    mell = ((mxx - mw * 0.5) / 60.0) ** 2 + ((myy - mh * 0.5) / 23.0) ** 2
    ma = np.clip((1.0 - mell) / 0.32, 0.0, 1.0)
    v11_patch[:, :, 3] = np.clip(np.rint(ma * 255.0), 0, 255)
    Image.fromarray(np.clip(np.rint(v11_patch), 0, 255).astype(np.uint8), "RGBA").save(PARTS_DIR / "MouthThinkMask.png")

    # 2. Extract Sophia's authentic rosy thinking mouth directly from sending_1.png!
    s1 = np.array(Image.open(SRC_DIR / "sending_1.png").convert("RGBA"), dtype=np.float32)
    crop = s1[560:606, 1076:1160]  # 84x46 centered on (1118, 583)
    bg = np.median(np.concatenate([crop[:4, :, :3].reshape(-1, 3), crop[-4:, :, :3].reshape(-1, 3)]), axis=0)
    diff = crop[:, :, :3] - bg[None, None, :]
    # Keep ONLY darker/rosier pixels than skin (lip & shadow are strictly darker in G and B than skin bg!)
    # This eliminates bright-skin fringe artifacts between upper & lower lip on dark backgrounds!
    g_drop = np.maximum(0.0, bg[1] - crop[:, :, 1])
    b_drop = np.maximum(0.0, bg[2] - crop[:, :, 2])
    r_drop = np.maximum(0.0, bg[0] - crop[:, :, 0])
    dist = np.sqrt(0.7 * r_drop ** 2 + 1.45 * g_drop ** 2 + 1.45 * b_drop ** 2)
    ch, cw = crop.shape[:2]
    cyy, cxx = np.indices((ch, cw), dtype=np.float32)
    roi = (((cxx - 42.5) / 36.5) ** 2 + ((cyy - 23.5) / 17.5) ** 2) <= 1.0
    alpha = np.clip((dist - 10.5) / 50.0, 0.0, 1.0) * roi
    alpha = np.where(alpha < 0.05, 0.0, alpha)
    # Clean un-premultiplication clamped toward warm rose-brown lip palette (zero dark-band halo!)
    safe_a = np.maximum(alpha, 0.25)
    fg = bg[None, None, :] + (crop[:, :, :3] - bg[None, None, :]) / safe_a[:, :, None]
    fg = np.clip(fg, 0.0, 255.0)
    mouth_rgba = np.dstack([np.rint(fg), np.rint(alpha * 255.0)]).astype(np.uint8)
    mouth_img = Image.fromarray(mouth_rgba, "RGBA")
    dx, dy, fw, fh = trim_and_save(mouth_img, PARTS_DIR / "MouthThink.png", pad=3)

    # Align extracted mouth center (42.5, 23.5 in crop) directly onto neutral mouth center (1111.6, 577.5)!
    mouth_x = int(round(mx_src - (42.5 - dx)))
    mouth_y = int(round(577.5 - (23.5 - dy)))
    return {
        "MouthThinkMask": {
            "file": "MouthThinkMask.png",
            "x": int(round(mx_src - mw / 2)),
            "y": int(round(my_src - mh / 2)),
            "w": mw,
            "h": mh,
            "order": 418,
        },
        "MouthThink": {
            "file": "MouthThink.png",
            "x": mouth_x,
            "y": mouth_y,
            "w": fw,
            "h": fh,
            "order": 420,
        },
    }


def make_checker(w, h, cell=12):
    yy, xx = np.indices((h, w))
    c = ((xx // cell) + (yy // cell)) % 2
    bg = np.where(c[:, :, None] == 0, 220, 185).astype(np.uint8)
    return Image.fromarray(np.concatenate([bg, bg, bg, np.full((h, w, 1), 255, np.uint8)], axis=2), "RGBA")


def render_parts_review(specs: dict):
    names = [
        "Torso", "UpperArmR", "ForearmSideR", "ElbowInkR", "ForearmOpenFrontR", "ForearmOpenBackR",
        "Hand01", "Hand02", "Hand03", "Hand04", "Hand05", "Hand07", "Hand08", "Hand09", "Hand10", "Hand11", "Hand12",
        "Hand13", "MouthThink",
    ]
    tile_w, tile_h = 360, 240
    cols = 4
    rows = math.ceil(len(names) / cols)
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (242, 240, 236))
    draw = ImageDraw.Draw(sheet)

    for idx, name in enumerate(names):
        r, c = divmod(idx, cols)
        ox, oy = c * tile_w, r * tile_h
        im = Image.open(PARTS_DIR / f"{name}.png").convert("RGBA")
        s = min(110.0 / im.width, 190.0 / im.height)
        nw, nh = max(1, int(round(im.width * s))), max(1, int(round(im.height * s)))
        thumb = im.resize((nw, nh), Image.Resampling.LANCZOS)
        sub_w, sub_h = 116, 200
        bgs = [
            Image.new("RGBA", (sub_w, sub_h), (255, 255, 255, 255)),
            Image.new("RGBA", (sub_w, sub_h), (30, 33, 40, 255)),
            make_checker(sub_w, sub_h, 12),
        ]
        for bi, bg in enumerate(bgs):
            bg.alpha_composite(thumb, ((sub_w - nw) // 2, (sub_h - nh) // 2))
            sheet.paste(bg.convert("RGB"), (ox + 4 + bi * (sub_w + 2), oy + 32))
        draw.text((ox + 8, oy + 8), f"{name} ({im.width}x{im.height})", fill=(30, 30, 35))

    sheet.save(V2_DIR / "review-parts.jpg", quality=92)


def deform_axial_sleeve(img: Image.Image, cap_r: float, shaft_start: float, shaft_end: float,
                        depth_scale: float) -> Image.Image:
    if abs(depth_scale - 1.0) < 1e-4:
        return img
    w, h = img.size
    y0, y1 = int(round(shaft_start)), int(round(shaft_end))
    top, mid, bot = img.crop((0, 0, w, y0)), img.crop((0, y0, w, y1)), img.crop((0, y1, w, h))
    new_len = max(10, int(round((y1 - y0) * depth_scale)))
    mid_s = mid.resize((w, new_len), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (w, y0 + new_len + (h - y1)), (0, 0, 0, 0))
    out.paste(top, (0, 0))
    out.paste(mid_s, (0, y0))
    out.paste(bot, (0, y0 + new_len))
    return out


def paste_rotated(canvas: Image.Image, part: Image.Image, pivot_local: tuple[float, float],
                  pivot_world: tuple[float, float], angle_deg: float, opacity: float = 1.0):
    if opacity <= 0.001:
        return
    if opacity < 0.999:
        p = part.copy()
        a = np.array(p.getchannel("A"), dtype=np.float32) * opacity
        p.putalpha(Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8)))
        part = p
    pw, ph = part.size
    rad = int(math.ceil(max(
        math.hypot(pivot_local[0], pivot_local[1]),
        math.hypot(pw - pivot_local[0], pivot_local[1]),
        math.hypot(pivot_local[0], ph - pivot_local[1]),
        math.hypot(pw - pivot_local[0], ph - pivot_local[1]),
    ))) + 4
    box = Image.new("RGBA", (2 * rad, 2 * rad), (0, 0, 0, 0))
    box.paste(part, (int(round(rad - pivot_local[0])), int(round(rad - pivot_local[1]))))
    rot = box.rotate(-angle_deg, resample=Image.Resampling.BICUBIC, center=(rad, rad))
    canvas.alpha_composite(rot, (int(round(pivot_world[0] - rad)), int(round(pivot_world[1] - rad))))


def render_arm_chain(parts_cache: dict, specs: dict, side: str, cfg: dict):
    S0 = (X_MID - SHOULDER_HALF_SPAN, SHOULDER_Y) if side == "right" else (X_MID + SHOULDER_HALF_SPAN, SHOULDER_Y)
    S = (S0[0] + cfg.get("sx", 0.0), S0[1] + cfg.get("sy", 0.0))
    u_ang = cfg["upper_deg"]
    u_dep = cfg.get("upper_depth", 0.0)
    e_rel = cfg["elbow_deg"]
    f_dep = cfg.get("forearm_depth", 0.0)
    w_rel = cfg.get("wrist_deg", 0.0)
    cuff_slide = cfg.get("cuff_slide", 0.0)
    hand_code = cfg["hand"]
    open_cuff = cfg.get("open_cuff", False) and side == "right"

    suf = "R" if side == "right" else "L"
    u_scale = 1.0 - 0.38 * u_dep
    lu_eff = L_UPPER * u_scale
    upper_img = deform_axial_sleeve(parts_cache[f"UpperArm{suf}"], CAP_R, CAP_R, CAP_R + L_UPPER, u_scale)

    u_rad = math.radians(u_ang)
    E = (S[0] - math.sin(u_rad) * lu_eff, S[1] + math.cos(u_rad) * lu_eff)

    f_ang = u_ang + e_rel
    f_rad = math.radians(f_ang)
    f_scale = 1.0 - 0.35 * f_dep
    lf_eff = L_FOREARM * f_scale
    W = (E[0] - math.sin(f_rad) * lf_eff, E[1] + math.cos(f_rad) * lf_eff)

    if open_cuff:
        fb, ff = parts_cache["ForearmOpenBackR"], parts_cache["ForearmOpenFrontR"]
        seam_y = specs["ForearmOpenFrontR"]["seam_y"]
        fb_d = deform_axial_sleeve(fb, CAP_R, CAP_R, seam_y, f_scale)
        ff_d = deform_axial_sleeve(ff, CAP_R, CAP_R, seam_y, f_scale)
        forearm_back = (fb_d, (fb_d.width / 2.0, float(CAP_R)), E, f_ang, 1.0)
        forearm_front = (ff_d, (ff_d.width / 2.0, float(CAP_R)), E, f_ang, 1.0)
        elbow_ink = None
        elbow_tip = None
        elbow_fold = None
    else:
        fs = parts_cache[f"ForearmSide{suf}"]
        shaft_scale = max(0.45, (FOREARM_BLUE_LEN * f_scale + cuff_slide) / float(FOREARM_BLUE_LEN))
        fs_d = deform_axial_sleeve(fs, CAP_R, CAP_R, CAP_R + FOREARM_BLUE_LEN, shaft_scale)
        forearm_back = None
        forearm_front = (fs_d, (fs_d.width / 2.0, float(CAP_R)), E, f_ang, 1.0)
        ae = abs(e_rel)
        ink_op = max(0.0, min(1.0, (ae - 15.0) / 27.0))
        tip_op = max(0.0, min(1.0, (ae - 92.0) / 48.0))
        fold_op = max(0.0, min(1.0, (ae - 20.0) / 30.0)) * max(0.0, min(1.0, (135.0 - ae) / 30.0))
        ei = parts_cache[f"ElbowInk{suf}"]
        ei_piv = tuple(specs[f"ElbowInk{suf}"]["pivot_local"])
        elbow_ink = (ei, ei_piv, E, f_ang, ink_op)
        et = parts_cache[f"ElbowTip{suf}"]
        et_piv = tuple(specs[f"ElbowTip{suf}"]["pivot_local"])
        elbow_tip = (et, et_piv, E, f_ang, tip_op)
        ef = parts_cache[f"ElbowFold{suf}"]
        ef_piv = tuple(specs[f"ElbowFold{suf}"]["pivot_local"])
        elbow_fold = (ef, ef_piv, E, f_ang, fold_op)

    h_spec = specs[f"Hand{hand_code}"]
    h_img = parts_cache[f"Hand{hand_code}"]
    hand_item = (h_img, tuple(h_spec["wrist_local"]), W, f_ang + w_rel, 1.0)

    return {
        "upper": (upper_img, (upper_img.width / 2.0, float(CAP_R)), S, u_ang, 1.0),
        "forearm_back": forearm_back,
        "hand": hand_item,
        "forearm_front": forearm_front,
        "elbow_ink": elbow_ink,
        "elbow_tip": elbow_tip,
        "elbow_fold": elbow_fold,
        "joints": (S, E, W),
    }


def define_seven_poses():
    """Precision-calibrated v2-r19 kinematic parameters for all 7 canonical poses:
    pose-specific clavicle offsets, true clasped hands in idle_listen_1,
    true chin-touch + elbow-on-fist in sending_1, solid 3D open-cuff insertion in speaking_1/7,
    and natural heart-angle Hand09 in speaking_3!
    """
    # Support hand positions use the same pushed-up cuff stop. Move the
    # elbow and counter-rotate the wrist instead of scaling Hand10/12.
    # Support hand positions use the same pushed-up cuff stop. Move the
    # elbow and counter-rotate the wrist instead of scaling Hand10/12.
    return {
        "idle_listen_1": {
            "label": "待機交握",
            # Right hand (Hand01) curls directly over the bare Left wrist (Hand02) just below the left cuff!
            "right": {"sx": -4, "sy": 2.7, "upper_deg": 3.25, "upper_depth": 0.0, "elbow_deg": -60.23, "forearm_depth": 1, "wrist_deg": -4.2, "cuff_slide": -38, "hand": "01", "open_cuff": False},
            "left":  {"sx": 4, "sy": 4, "upper_deg": -4.35, "upper_depth": 0.0, "elbow_deg": 56, "forearm_depth": 0.02, "wrist_deg": 2.0, "cuff_slide": -9, "hand": "02", "open_cuff": False},
        },
        "collecting_1": {
            "label": "靠耳收音",
            "torso_turn": 1,
            "right": {"sx": -2, "sy": -10, "upper_deg": 24.6, "upper_depth": 0.87, "elbow_deg": -177.65, "forearm_depth": 0, "wrist_deg": 2.15, "flex": 0.065, "cuff_slide": -6, "hand": "03", "open_cuff": True},
            "left":  {"sx": 8, "sy": -1, "upper_deg": -4.1, "upper_depth": 0.035, "elbow_deg": -1.8, "forearm_depth": 0.012, "wrist_deg": 1.3, "cuff_slide": -8, "hand": "04", "open_cuff": False},
        },
        "sending_1": {
            "label": "托腮等待",
            # Right fingertips gently touch under chin; left Hand10 sits cleanly beneath right elbow (zero shoulder drop!)
            "right": {"sx": 3, "sy": 18.5, "upper_deg": -3.61, "upper_depth": 0.242, "elbow_deg": -154.83, "forearm_depth": 0.025, "wrist_deg": 0.51, "cuff_slide": 5, "hand": "05", "open_cuff": True},
            "left":  {"sx": 6, "sy": 25, "upper_deg": 5.1, "upper_depth": 0, "elbow_deg": 78.95, "forearm_depth": 0, "wrist_deg": -2.5, "cuff_slide": -45, "hand": "10", "open_cuff": False},
        },
        "hot_listen_1": {
            "label": "雙手靠下巴",
            "right": {"sx": 10, "sy": -4, "upper_deg": -1.3, "upper_depth": 0.102, "elbow_deg": -151.4, "forearm_depth": 0.0, "wrist_deg": -5.2, "cuff_slide": -39, "hand": "05", "open_cuff": False},
            "left":  {"sx": -10, "sy": -4, "upper_deg": 1.3, "upper_depth": 0.06, "elbow_deg": 146.2, "forearm_depth": 0.065, "wrist_deg": 1.0, "cuff_slide": -42, "hand": "07", "open_cuff": False},
        },
        "speaking_1": {
            "label": "舉食指",
            "right": {"sx": 7, "sy": 16, "upper_deg": 0.48, "upper_depth": 0, "elbow_deg": -176.8, "forearm_depth": 0.336, "wrist_deg": 1.4, "cuff_slide": -11, "hand": "08", "open_cuff": True},
            "left":  {"sx": 8, "sy": 25, "upper_deg": 3.3, "upper_depth": 0, "elbow_deg": 80.6, "forearm_depth": 0, "wrist_deg": -0.75, "cuff_slide": -45, "hand": "10", "open_cuff": False},
        },
        "speaking_3": {
            "label": "靠胸",
            "right": {"sx": 3, "sy": 21, "upper_deg": 3.5, "upper_depth": 0.0, "elbow_deg": -153.6, "forearm_depth": 0.669, "wrist_deg": -2.86, "cuff_slide": -18, "hand": "09", "open_cuff": True},
            "left":  {"sx": 13, "sy": 24, "upper_deg": -4.25, "upper_depth": 0, "elbow_deg": 86.2, "forearm_depth": 0.023, "wrist_deg": 6.5, "cuff_slide": -45, "hand": "10", "open_cuff": False},
        },
        "speaking_7": {
            "label": "攤掌",
            "right": {"sx": -1, "sy": 16.2, "upper_deg": 1.08, "upper_depth": 0.0, "elbow_deg": -184.6, "forearm_depth": 0.011, "wrist_deg": 2.46, "cuff_slide": 8, "hand": "11", "open_cuff": True},
            "left":  {"sx": 18, "sy": 25, "upper_deg": -8, "upper_depth": 0, "elbow_deg": 89.55, "forearm_depth": 0.109, "wrist_deg": 9.65, "cuff_slide": -45, "hand": "12", "open_cuff": False},
        },
    }


def render_pose_preview(specs: dict, poses_cfg: dict):
    parts_cache = {k: Image.open(PARTS_DIR / v["file"]).convert("RGBA") for k, v in specs.items() if "file" in v}
    parts_cache["Torso"] = Image.open(LAB / ".cache/v2-anatomy-envelopes/Jacket.png").convert("RGBA")
    head_base = Image.open(LAB / ".cache/v2-anatomy-envelopes/HeadNeck.png").convert("RGBA")
    idle_face_src = Image.open(SRC_DIR / "idle_listen_1.png").convert("RGBA")
    head_preview = head_base.copy()
    face_crop = idle_face_src.crop((V11_DX + 220, V11_DY + 230, V11_DX + 500, V11_DY + 500))
    head_preview.alpha_composite(face_crop, (220, 230))

    def compose_one(cfg, with_think_mouth=False):
        canvas = Image.new("RGBA", (2236, 2024), (240, 236, 230, 255))
        t = specs["Torso"]
        arm_l = render_arm_chain(parts_cache, specs, "left", cfg["left"])
        arm_r = render_arm_chain(parts_cache, specs, "right", cfg["right"])
        paste_rotated(canvas, *arm_l["upper"])
        paste_rotated(canvas, *arm_r["upper"])
        canvas.alpha_composite(parts_cache["Torso"], (t["x"], t["y"]))
        canvas.alpha_composite(head_preview, (V11_DX, V11_DY))
        if with_think_mouth:
            for mn in ("MouthThinkMask", "MouthThink"):
                canvas.alpha_composite(parts_cache[mn], (specs[mn]["x"], specs[mn]["y"]))
        for arm in (arm_l, arm_r):
            if arm["forearm_back"]:
                paste_rotated(canvas, *arm["forearm_back"])
            paste_rotated(canvas, *arm["hand"])
            paste_rotated(canvas, *arm["forearm_front"])
            if arm["elbow_ink"]:
                paste_rotated(canvas, *arm["elbow_ink"])
            if arm["elbow_tip"]:
                paste_rotated(canvas, *arm["elbow_tip"])
            if arm["elbow_fold"]:
                paste_rotated(canvas, *arm["elbow_fold"])
        return canvas

    crop_box = (450, 140, 1790, 1920)
    tw, th = 300, 398
    sheet = Image.new("RGB", (2 * (tw * 3 + 20), 4 * (th + 36)), (242, 240, 236))
    draw = ImageDraw.Draw(sheet)
    composed = {}
    for idx, (frame, cfg) in enumerate(poses_cfg.items()):
        r, c = divmod(idx, 2)
        ox, oy = c * (tw * 3 + 20) + 6, r * (th + 36) + 28
        full_m = compose_one(cfg, with_think_mouth=(frame == "sending_1"))
        composed[frame] = full_m
        model_im = full_m.crop(crop_box).resize((tw, th), Image.Resampling.LANCZOS).convert("RGB")
        src_im = Image.new("RGBA", (2236, 2024), (240, 236, 230, 255))
        src_im.alpha_composite(Image.open(SRC_DIR / f"{frame}.png").convert("RGBA"))
        src_rgb = src_im.crop(crop_box).resize((tw, th), Image.Resampling.LANCZOS).convert("RGB")
        ov = Image.blend(model_im, src_rgb, 0.5)
        sheet.paste(model_im, (ox, oy))
        sheet.paste(src_rgb, (ox + tw + 3, oy))
        sheet.paste(ov, (ox + 2 * (tw + 3), oy))
        draw.text((ox, oy - 22), f"{frame} — v2-r2 Rig | Source | 50% Overlay", fill=(30, 30, 35))
    sheet.save(V2_DIR / "review-7poses.jpg", quality=92)

    # High-magnification closeups directly comparing v2-r2 vs Source!
    crops = [
        ("idle_listen_1 shoulders+elbows", composed["idle_listen_1"], "idle_listen_1", (680, 680, 1540, 1460)),
        ("collecting_1 arms+hanging wrist", composed["collecting_1"], "collecting_1", (600, 680, 1560, 1780)),
        ("speaking_3 wrist & cuff", composed["speaking_3"], "speaking_3", (730, 880, 1180, 1330)),
        ("speaking_1 3D open cuff", composed["speaking_1"], "speaking_1", (710, 740, 1080, 1360)),
        ("sending_1 elbow-on-fist", composed["sending_1"], "sending_1", (740, 1060, 1380, 1460)),
        ("sending_1 mouth & chin", composed["sending_1"], "sending_1", (930, 480, 1300, 740)),
    ]
    cw, ch = 360, 320
    csheet = Image.new("RGB", (2 * (cw * 2 + 18), 3 * (ch + 36)), (242, 240, 236))
    cdraw = ImageDraw.Draw(csheet)
    for idx, (label_txt, im, src_frame, box) in enumerate(crops):
        r, c = divmod(idx, 2)
        ox, oy = c * (cw * 2 + 18) + 6, r * (ch + 36) + 28
        src_im = Image.new("RGBA", (2236, 2024), (240, 236, 230, 255))
        src_im.alpha_composite(Image.open(SRC_DIR / f"{src_frame}.png").convert("RGBA"))
        t_m = im.crop(box).resize((cw, ch), Image.Resampling.LANCZOS).convert("RGB")
        t_s = src_im.crop(box).resize((cw, ch), Image.Resampling.LANCZOS).convert("RGB")
        csheet.paste(t_m, (ox, oy))
        csheet.paste(t_s, (ox + cw + 4, oy))
        cdraw.text((ox, oy - 22), f"{label_txt} (v2-r2 | Source)", fill=(30, 30, 35))
    csheet.save(V2_DIR / "review-closeups.jpg", quality=92)

    # Elbow bend sweep
    sweep_angles = [
        ("Straight 0°", {"upper_deg": 0, "elbow_deg": 0, "hand": "09"}, {"upper_deg": 0, "elbow_deg": 0, "hand": "04"}),
        ("Bend 30°", {"upper_deg": 5, "elbow_deg": -30, "hand": "09"}, {"upper_deg": -5, "elbow_deg": 30, "hand": "10"}),
        ("Bend 60°", {"upper_deg": 8, "elbow_deg": -60, "hand": "09"}, {"upper_deg": -8, "elbow_deg": 60, "hand": "10"}),
        ("Bend 90°", {"upper_deg": 10, "elbow_deg": -90, "hand": "09"}, {"upper_deg": -10, "elbow_deg": 90, "hand": "10"}),
        ("Bend 125°", {"upper_deg": 12, "elbow_deg": -125, "hand": "09"}, {"upper_deg": -12, "elbow_deg": 125, "hand": "07"}),
        ("Bend 155°", {"upper_deg": 4, "elbow_deg": -155, "hand": "05"}, {"upper_deg": -4, "elbow_deg": 150, "hand": "07"}),
    ]
    sw_im = Image.new("RGB", (len(sweep_angles) * 320, 440), (242, 240, 236))
    sdraw = ImageDraw.Draw(sw_im)
    for i, (title, rc, lc) in enumerate(sweep_angles):
        frame_im = compose_one({"right": rc, "left": lc}).crop((480, 640, 1760, 1920)).resize((310, 390), Image.Resampling.LANCZOS).convert("RGB")
        sw_im.paste(frame_im, (i * 320 + 5, 38))
        sdraw.text((i * 320 + 10, 10), title, fill=(30, 30, 35))
    sw_im.save(V2_DIR / "review-elbow-sweep.jpg", quality=92)


def main():
    build_shared_skin_v2()
    specs = {}
    specs["Torso"] = build_torso()
    specs.update(build_upper_arms())
    specs.update(build_forearm_sleeves())
    specs.update(build_hands())
    specs.update(build_mouth_think())
    poses_cfg = define_seven_poses()

    env_dir = LAB / ".cache/v2-anatomy-envelopes"
    env_dir.mkdir(parents=True, exist_ok=True)
    for name, info in specs.items():
        Image.new("RGBA", (info["w"], info["h"]), (255, 255, 255, 255)).save(env_dir / f"{name}.png")

    bundle = {
        "anatomy": {
            "x_mid": X_MID,
            "shoulder_y": SHOULDER_Y,
            "shoulder_half_span": SHOULDER_HALF_SPAN,
            "l_upper": L_UPPER,
            "l_forearm": L_FOREARM,
            "sleeve_w": SLEEVE_W,
            "cap_r": CAP_R,
            "forearm_blue_len": FOREARM_BLUE_LEN,
            "cuff_h": CUFF_H,
            "v11_dx": V11_DX,
            "v11_dy": V11_DY,
        },
        "parts": specs,
        "poses": poses_cfg,
    }
    (V2_DIR / "parts-spec.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    render_parts_review(specs)
    # Includes the jacket occlusion boundary used by the full rig.
    subprocess.run(["node", "tools/pack-v2-legs.mjs"], cwd=LAB, check=True)
    render_pose_preview(specs, poses_cfg)
    print(f"Prepared {len(specs)} illustration-grade v2-r2 parts + SharedSkinV2.png + visual review sheets!")


if __name__ == "__main__":
    main()
