"""Compose official Cubism Web SDK visual inspection sheets for Sophia v2 Anatomy Rig.

Reads raw transparent WebGL PNGs from .cache/v2-native-captures/ and writes:
  - reports/v2-anatomy/seven-poses-sdk.jpg        All 7 poses (Cubism SDK | Source | 50% Overlay)
  - reports/v2-anatomy/closeups-sdk.jpg           High-magnification wrist, cuff, elbow, and sending_5 mouth check
  - reports/v2-anatomy/transitions-sdk.jpg        6 live in-motion transition filmstrips (0% -> 100%)
  - reports/v2-anatomy/backgrounds-sdk.jpg        White / Dark / Checkerboard halo audit
"""
from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageOps
import numpy as np

LAB = Path(__file__).resolve().parents[1]
SRC_DIR = LAB.parents[1] / "ai_voice_assistant/assets/states/layers"
CAP_DIR = LAB / ".cache/v2-native-captures"
OUT_DIR = LAB / "reports/v2-anatomy"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Shared source crop for WebGL and reference artwork.
VX, VY, VW, VH = 342, 38, 1540, 1980

POSES = [
    ("idle_listen_1", "待機交握"),
    ("collecting_1", "靠耳收音"),
    ("sending_1", "托腮等待"),
    ("hot_listen_1", "雙手靠下巴"),
    ("speaking_1", "舉食指"),
    ("speaking_3", "靠胸"),
    ("speaking_7", "攤掌"),
]


def on_bg(rgba: Image.Image, color=(234, 230, 223)):
    bg = Image.new("RGBA", rgba.size, (*color, 255))
    bg.alpha_composite(rgba)
    return bg.convert("RGB")


def source_in_view(frame: str) -> Image.Image:
    im = Image.open(SRC_DIR / f"{frame}.png").convert("RGBA")
    return im.crop((VX, VY, VX + VW, VY + VH))


def make_checker(w, h, cell=24):
    yy, xx = np.indices((h, w))
    c = ((xx // cell) + (yy // cell)) % 2
    b = np.where(c[:, :, None] == 0, 220, 184).astype(np.uint8)
    return Image.fromarray(np.concatenate([b, b, b, np.full((h, w, 1), 255, np.uint8)], axis=2), "RGBA")


def build_seven_poses_sheet():
    tw, th = 310, 399
    sheet = Image.new("RGB", (2 * (tw * 3 + 22), 4 * (th + 36)), (244, 241, 236))
    draw = ImageDraw.Draw(sheet)
    for idx, (key, _) in enumerate(POSES):
        r, c = divmod(idx, 2)
        ox, oy = c * (tw * 3 + 22) + 8, r * (th + 36) + 28
        m_rgba = Image.open(CAP_DIR / f"pose-{key}.png").convert("RGBA")
        s_rgba = source_in_view(key)
        m_rgb = on_bg(m_rgba).resize((tw, th), Image.Resampling.LANCZOS)
        s_rgb = on_bg(s_rgba).resize((tw, th), Image.Resampling.LANCZOS)
        ov = Image.blend(m_rgb, s_rgb, 0.5)
        sheet.paste(m_rgb, (ox, oy))
        sheet.paste(s_rgb, (ox + tw + 3, oy))
        sheet.paste(ov, (ox + 2 * (tw + 3), oy))
        draw.text((ox, oy - 22), f"{key} / Cubism v2 SDK | Source | 50% Overlay", fill=(30, 30, 35))
    sheet.save(OUT_DIR / "seven-poses-sdk.jpg", quality=92)


def build_closeups_sheet():
    def vcrop(rgba: Image.Image, sx0, sy0, sx1, sy1):
        return rgba.crop((sx0 - VX, sy0 - VY, sx1 - VX, sy1 - VY))

    items = [
        ("idle_listen_1 clasp", "pose-idle_listen_1.png", "idle_listen_1", (820, 1200, 1420, 1800)),
        ("collecting_1 ear", "pose-collecting_1.png", "collecting_1", (620, 340, 1170, 890)),
        ("speaking_3 wrist & cuff", "pose-speaking_3.png", "speaking_3", (730, 880, 1180, 1330)),
        ("collecting_1 hanging wrist", "pose-collecting_1.png", "collecting_1", (1260, 1380, 1620, 1840)),
        ("sending_1 elbow-on-fist", "pose-sending_1.png", "sending_1", (730, 1080, 1380, 1480)),
        ("speaking_1 3D open cuff", "pose-speaking_1.png", "speaking_1", (710, 740, 1080, 1360)),
        ("sending_5 closed-eye mouth", "ref-sending_5.png", "sending_5", (910, 370, 1310, 670)),
        ("sending_5 audio speech open", "ref-sending_5-speaking.png", "speaking_1", (910, 370, 1310, 670)),
    ]
    cw, ch = 260, 260
    sheet = Image.new("RGB", (2 * (cw * 2 + 24), 4 * (ch + 36)), (244, 241, 236))
    draw = ImageDraw.Draw(sheet)
    for idx, (label, cap_file, src_frame, box) in enumerate(items):
        r, c = divmod(idx, 2)
        ox, oy = c * (cw * 2 + 24) + 8, r * (ch + 36) + 28
        m_im = on_bg(vcrop(Image.open(CAP_DIR / cap_file).convert("RGBA"), *box))
        s_im = on_bg(vcrop(source_in_view(src_frame), *box))
        m_im, s_im = (ImageOps.pad(im, (cw, ch), method=Image.Resampling.LANCZOS, color=(234, 230, 223)) for im in (m_im, s_im))
        sheet.paste(m_im, (ox, oy))
        sheet.paste(s_im, (ox + cw + 4, oy))
        draw.text((ox, oy - 22), f"{label} / Cubism v2 | Source", fill=(30, 30, 35))
    sheet.save(OUT_DIR / "closeups-sdk.jpg", quality=92)


def build_transitions_sheet():
    transitions = [
        ("idle_listen_1", "sending_1"),
        ("sending_1", "speaking_1"),
        ("speaking_1", "speaking_3"),
        ("speaking_3", "speaking_7"),
        ("speaking_7", "collecting_1"),
        ("collecting_1", "hot_listen_1"),
    ]
    ts = [0, 20, 40, 50, 65, 80, 100]
    tw, th = 200, 257
    sheet = Image.new("RGB", (len(ts) * (tw + 4) + 12, len(transitions) * (th + 34) + 12), (244, 241, 236))
    draw = ImageDraw.Draw(sheet)
    for r, (a, b) in enumerate(transitions):
        oy = r * (th + 34) + 28
        draw.text((8, oy - 22), f"Live Cubism SDK Transition: {a} -> {b}", fill=(30, 30, 35))
        for c, pct in enumerate(ts):
            ox = 8 + c * (tw + 4)
            im = on_bg(Image.open(CAP_DIR / f"trans-{a}__{b}-{pct}.png").convert("RGBA")).resize((tw, th), Image.Resampling.LANCZOS)
            sheet.paste(im, (ox, oy))
            draw.text((ox + 4, oy + 4), f"{pct}%", fill=(45, 75, 105))
    sheet.save(OUT_DIR / "transitions-sdk.jpg", quality=92)


def build_backgrounds_sheet():
    im = Image.open(CAP_DIR / "pose-speaking_3.png").convert("RGBA")
    tw, th = 350, 450
    small = im.resize((tw, th), Image.Resampling.LANCZOS)
    bgs = [
        ("Warm", Image.new("RGBA", (tw, th), (234, 230, 223, 255))),
        ("White", Image.new("RGBA", (tw, th), (255, 255, 255, 255))),
        ("Dark #1e2128", Image.new("RGBA", (tw, th), (30, 33, 40, 255))),
        ("Checkerboard", make_checker(tw, th, 16)),
    ]
    sheet = Image.new("RGB", (4 * (tw + 8) + 8, th + 36), (244, 241, 236))
    draw = ImageDraw.Draw(sheet)
    for i, (name, bg) in enumerate(bgs):
        ox = 8 + i * (tw + 8)
        bg.alpha_composite(small)
        sheet.paste(bg.convert("RGB"), (ox, 28))
        draw.text((ox + 4, 6), f"speaking_3 on {name}", fill=(30, 30, 35))
    sheet.save(OUT_DIR / "backgrounds-sdk.jpg", quality=92)


def build_expression_sheet():
    refs = json.loads((OUT_DIR / "sdk-check.json").read_text(encoding="utf-8"))["references"]
    unique = {}
    for row in refs:
        unique.setdefault(row["file"], row["frame"])
    sheet = Image.new("RGB", (4 * 456, 4 * 270), (244, 241, 236))
    draw = ImageDraw.Draw(sheet)
    for i, frame in enumerate(unique.values()):
        x, y = i % 4 * 456, i // 4 * 270
        draw.text((x+4, y+5), frame+"   /   SDK   /   Source", (40, 41, 42))
        for col, im in enumerate([Image.open(CAP_DIR / f"ref-{frame}.png").convert("RGBA"), source_in_view(frame)]):
            region = im.crop((837-VX, 120-VY, 1387-VX, 720-VY))
            sheet.paste(on_bg(region).resize((220, 240), Image.Resampling.LANCZOS), (x+4+col*223, y+24))
    sheet.save(OUT_DIR / "expressions-sdk.jpg", quality=94)


def main():
    build_expression_sheet()
    build_seven_poses_sheet()
    build_closeups_sheet()
    build_transitions_sheet()
    build_backgrounds_sheet()
    print("Generated all v2 Cubism SDK visual review sheets under reports/v2-anatomy/!")


if __name__ == "__main__":
    main()
