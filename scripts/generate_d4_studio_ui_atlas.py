"""Studio-Grade Song-Dynasty Ink & Gilded Lacquer UI Atlas Baker (Phase D4.5 — 4x Supersampled).

Dual-mode pipeline:
- `--provider studio_procedural` (default, zero external keys required):
  4x supersampled rendering (2048x3072 cards -> 512x768, 2048x2048 astrolabe -> 512x512)
  with organic xuan-paper grain, beveled bronze metallic trims, Song-dynasty corner frets,
  1.35x sculpted jade cost orb, enlarged single element seal, hollow ring NodeGlow halo,
  scroll rollers, and antialiased PIL Image.Resampling.LANCZOS downsampling.
- `--provider recraft` (optional when `RECRAFT_API_KEY` is set in environment/.env):
  Generates vector Song-ink icons via Recraft V4 API with deterministic fallback to
  `studio_procedural` if unavailable. Never logs or embeds API keys.

Outputs 26 crisp RGBA PNGs to `ue5_rift_echoes/RawAssets/UI/StudioInk/`.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "StudioInk"

FONT_CANDIDATES = [
    Path("C:/Windows/Fonts/simkai.ttf"),
    Path("C:/Windows/Fonts/STXINGKA.TTF"),
    Path("C:/Windows/Fonts/STSONG.TTF"),
    Path("C:/Windows/Fonts/simsun.ttc"),
    Path("C:/Windows/Fonts/msyh.ttc"),
]


def _load_cjk_font(size: int, prefer_song: bool = False) -> ImageFont.FreeTypeFont:
    order = (
        [Path("C:/Windows/Fonts/STSONG.TTF"), Path("C:/Windows/Fonts/simsun.ttc")] + FONT_CANDIDATES
        if prefer_song
        else FONT_CANDIDATES
    )
    for fp in order:
        if fp.is_file():
            try:
                return ImageFont.truetype(str(fp), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _xuan_noise(h: int, w: int, seed: int, amp: float = 5.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grain = rng.normal(0.0, amp, size=(h, w)).astype(np.float32)
    fibers = rng.normal(0.0, amp * 0.48, size=(h, 1)).astype(np.float32)
    weave = rng.normal(0.0, amp * 0.28, size=(1, w)).astype(np.float32)
    return grain + fibers + weave


def _lanczos_down(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    return img.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _draw_song_corner_fret(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    arm: int,
    col_hi: tuple[int, int, int, int],
    col_lo: tuple[int, int, int, int],
    lw: int = 6,
) -> None:
    """Draw symmetrical Song-dynasty bronze corner scroll-frets (回纹云角)."""
    for cx, cy, sx, sy in (
        (x0, y0, 1, 1),
        (x1, y0, -1, 1),
        (x0, y1, 1, -1),
        (x1, y1, -1, -1),
    ):
        draw.line([(cx, cy + sy * arm), (cx, cy), (cx + sx * arm, cy)], fill=col_hi, width=lw)
        in1 = lw + max(6, lw)
        arm2 = int(arm * 0.62)
        draw.line(
            [(cx + sx * in1, cy + sy * arm2), (cx + sx * in1, cy + sy * in1), (cx + sx * arm2, cy + sy * in1)],
            fill=col_lo,
            width=max(2, lw // 2),
        )
        in2 = in1 + max(6, lw)
        arm3 = int(arm * 0.34)
        draw.line(
            [(cx + sx * in2, cy + sy * arm3), (cx + sx * in2, cy + sy * in2), (cx + sx * arm3, cy + sy * in2)],
            fill=(col_hi[0], col_hi[1], col_hi[2], min(255, int(col_hi[3] * 0.72))),
            width=max(2, lw // 3),
        )
        r = max(3, lw // 2 + 1)
        draw.ellipse(
            [cx + sx * (in2 + r + 3) - r, cy + sy * (in2 + r + 3) - r, cx + sx * (in2 + r + 3) + r, cy + sy * (in2 + r + 3) + r],
            fill=col_hi,
        )


# =============================================================================
# 1. Five-Element Sculpted Full-Bleed Card Frames (4x: 2048x3072 -> 512x768)
# =============================================================================

ELEMENT_THEMES = {
    "Metal": ("金", (218, 184, 96),  (138, 108, 48), (248, 232, 168)),
    "Wood":  ("木", (86, 174, 118),  (42, 98, 64),   (168, 230, 186)),
    "Water": ("水", (68, 178, 174),  (28, 96, 102),  (164, 238, 232)),
    "Fire":  ("火", (216, 92, 58),   (132, 44, 26),  (250, 182, 124)),
    "Earth": ("土", (198, 146, 78),  (116, 80, 38),  (238, 204, 140)),
}


def _make_jade_medallion(size: int, hi_rgb=(188, 158, 96), spec_rgb=(244, 226, 172)) -> Image.Image:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    c = (size - 1) * 0.5
    dx = (xx - c) / (size * 0.5)
    dy = (yy - c) / (size * 0.5)
    dist = np.sqrt(dx * dx + dy * dy)

    shadow = np.clip((0.99 - dist) * 6.0, 0.0, 1.0) * 165.0
    outer_rim = np.exp(-((dist - 0.88) / 0.055) ** 2)
    inner_rim = np.exp(-((dist - 0.77) / 0.032) ** 2)
    rim = np.clip(outer_rim + inner_rim * 0.75, 0.0, 1.0)
    inner = np.clip((0.75 - dist) * 18.0, 0.0, 1.0)
    spec = np.exp(-((dx + 0.24) ** 2 + (dy + 0.30) ** 2) / 0.105)
    rim_glint = np.exp(-((dx + 0.42) ** 2 + (dy + 0.42) ** 2) / 0.16) * outer_rim
    glow = np.clip(1.0 - dist * 0.88, 0.0, 1.0)

    jr = 14.0 + 46.0 * glow + 150.0 * spec
    jg = 68.0 + 116.0 * glow + 156.0 * spec
    jb = 72.0 + 104.0 * glow + 142.0 * spec

    shade = np.clip(-dy * 0.58 + 0.56, 0.24, 1.18)
    br = hi_rgb[0] * shade + spec_rgb[0] * (0.30 * np.clip(-dy, 0.0, 1.0) + 0.45 * rim_glint)
    bg = hi_rgb[1] * shade + spec_rgb[1] * (0.30 * np.clip(-dy, 0.0, 1.0) + 0.45 * rim_glint)
    bb = hi_rgb[2] * shade + spec_rgb[2] * (0.30 * np.clip(-dy, 0.0, 1.0) + 0.45 * rim_glint)

    r = jr * inner + br * rim * (1.0 - inner * 0.72)
    g = jg * inner + bg * rim * (1.0 - inner * 0.72)
    b = jb * inner + bb * rim * (1.0 - inner * 0.72)
    a = np.clip(np.maximum(np.maximum(inner * 254.0, rim * 255.0), shadow * (dist < 0.99)), 0.0, 255.0)

    rgba = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255), a], axis=-1).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def make_card_frame(elem_key: str) -> Image.Image:
    W, H = 2048, 3072  # 4x supersampled -> 512x768
    pad = 64  # 16px final drop-shadow margin
    glyph, hi_rgb, lo_rgb, spec_rgb = ELEMENT_THEMES[elem_key]

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # 1) Soft baked contact shadow strictly OUTSIDE card silhouette (art window 100% alpha=0)
    sh_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh_layer).rounded_rectangle([pad + 8, pad + 20, W - pad + 8, H - pad + 24], radius=52, fill=(3, 4, 6, 224))
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=28))
    sh_arr = np.asarray(sh_layer).copy()
    hole_m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(hole_m).rounded_rectangle([pad + 12, pad + 12, W - pad - 12, H - pad - 12], radius=40, fill=255)
    sh_arr[np.asarray(hole_m) > 128, 3] = 0
    canvas.alpha_composite(Image.fromarray(sh_arr, "RGBA"))

    x0, y0, x1, y1 = pad, pad, W - pad, H - pad
    div_y = int(H * 0.542)

    # 2) Subtle element-tinted bottom lacquer underglow + inner Song fret in lower text zone ONLY
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    in_bot = (xx >= x0 + 24) & (xx <= x1 - 24) & (yy >= div_y) & (yy <= y1 - 24)
    nx_b = (xx - W * 0.5) / (W * 0.44)
    ny_b = (yy - (y1 - 120.0)) / (H * 0.24)
    bot_glow = np.exp(-(nx_b * nx_b * 0.85 + ny_b * ny_b * 1.1)) * 0.34
    bot_arr = np.zeros((H, W, 4), dtype=np.float32)
    bot_arr[..., 0] = np.clip(hi_rgb[0] * 0.72, 0, 255)
    bot_arr[..., 1] = np.clip(hi_rgb[1] * 0.72, 0, 255)
    bot_arr[..., 2] = np.clip(hi_rgb[2] * 0.72, 0, 255)
    bot_arr[..., 3] = np.where(in_bot, np.clip(bot_glow * 255.0, 0, 120), 0.0)
    canvas.alpha_composite(Image.fromarray(bot_arr.astype(np.uint8), "RGBA"))

    # 3) Top centered arched dark-lacquer gilded title plaque (clean symmetrical arch!)
    hdr_h = 336
    hdr_arr = np.zeros((H, W, 4), dtype=np.float32)
    nx = (xx - W * 0.5) / (W * 0.44)
    arch_drop = (1.0 - np.clip(nx * nx, 0.0, 1.0)) * 34.0
    in_hdr = (xx >= x0 + 24) & (xx <= x1 - 24) & (yy >= y0 + 22) & (yy <= y0 + hdr_h - 34 + arch_drop)
    v_t = np.clip((yy - (y0 + 22)) / max(1.0, hdr_h - 22), 0.0, 1.0)
    noise = _xuan_noise(H, W, seed=hash(elem_key) % 9999, amp=4.0)
    hdr_arr[..., 0] = np.clip(18.0 + (1.0 - v_t) * 18.0 + noise, 0, 255)
    hdr_arr[..., 1] = np.clip(21.0 + (1.0 - v_t) * 17.0 + noise, 0, 255)
    hdr_arr[..., 2] = np.clip(27.0 + (1.0 - v_t) * 18.0 + noise, 0, 255)
    hdr_arr[..., 3] = np.where(in_hdr, 244.0, 0.0)
    canvas.alpha_composite(Image.fromarray(hdr_arr.astype(np.uint8), "RGBA"))

    # 4) Multi-layer sculpted beveled metallic bezel + inner text-zone hairline fret
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame, "RGBA")

    fd.rounded_rectangle([x0, y0, x1, y1], radius=48, outline=(22, 19, 16, 255), width=28)
    fd.rounded_rectangle([x0 + 10, y0 + 10, x1 - 10, y1 - 10], radius=40, outline=(*lo_rgb, 252), width=20)
    fd.rounded_rectangle([x0 + 20, y0 + 20, x1 - 20, y1 - 20], radius=32, outline=(*hi_rgb, 248), width=9)
    fd.rounded_rectangle([x0 + 28, y0 + 28, x1 - 28, y1 - 28], radius=26, outline=(*spec_rgb, 115), width=3)
    # Top warm specular edge glint
    fd.line([(x0 + 110, y0 + 20), (x1 - 110, y0 + 20)], fill=(*spec_rgb, 230), width=6)

    # Subtle inset bronze fret frame around lower text region only (zero intrusion on art!)
    fd.rounded_rectangle([x0 + 52, div_y + 18, x1 - 52, y1 - 46], radius=22, outline=(*lo_rgb, 145), width=4)
    fd.rounded_rectangle([x0 + 62, div_y + 28, x1 - 62, y1 - 56], radius=16, outline=(*hi_rgb, 88), width=2)

    # Gilded arch trim framing bottom of title plaque
    pts_arc = []
    for px in range(x0 + 56, x1 - 56, 16):
        nx_p = (px - W * 0.5) / (W * 0.44)
        py = y0 + hdr_h - 34 + (1.0 - min(1.0, nx_p * nx_p)) * 34.0
        pts_arc.append((px, py))
    fd.line(pts_arc, fill=(*hi_rgb, 232), width=8)
    fd.line([(px, py - 5) for px, py in pts_arc], fill=(*spec_rgb, 125), width=3)

    # 5) Mid-card tapered gold calligraphy brush divider
    for dx in range(x0 + 64, x1 - 64, 4):
        t_mid = 1.0 - abs((dx - W * 0.5) / (W * 0.45))
        a_l = int(max(0.0, t_mid) ** 0.65 * 240)
        if a_l > 8:
            fd.line([(dx, div_y - 3), (dx, div_y + 3)], fill=(*hi_rgb, a_l), width=4)

    # 6) ENLARGED SINGLE sculpted element calligraphy seal at center of divider (~32px equivalent on screen!)
    scx, scy = W // 2, div_y
    sr = 132
    # Soft seal drop shadow
    fd.ellipse([scx - sr - 14, scy - sr - 10, scx + sr + 14, scy + sr + 18], fill=(4, 5, 8, 200))
    # Outer metallic bronze ring
    fd.ellipse([scx - sr - 10, scy - sr - 10, scx + sr + 10, scy + sr + 10], fill=(18, 20, 24, 255), outline=(*spec_rgb, 245), width=8)
    fd.ellipse([scx - sr + 4, scy - sr + 4, scx + sr - 4, scy + sr - 4], fill=(int(lo_rgb[0] * 0.85), int(lo_rgb[1] * 0.85), int(lo_rgb[2] * 0.85), 255), outline=(*hi_rgb, 240), width=6)
    fd.ellipse([scx - sr + 18, scy - sr + 18, scx + sr - 18, scy + sr - 18], fill=(int(lo_rgb[0] * 0.62), int(lo_rgb[1] * 0.62), int(lo_rgb[2] * 0.62), 255), outline=(*spec_rgb, 160), width=3)
    font_seal = _load_cjk_font(154, prefer_song=False)
    bbox = fd.textbbox((0, 0), glyph, font=font_seal)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    fd.text((scx - tw // 2 - bbox[0] + 4, scy - th // 2 - bbox[1] + 2), glyph, font=font_seal, fill=(6, 6, 8, 220))
    fd.text((scx - tw // 2 - bbox[0], scy - th // 2 - bbox[1] - 4), glyph, font=font_seal, fill=(252, 246, 232, 255))

    # 7) 1.35x ENLARGED Sculpted Jade Cost Medallion at Top-Left corner (center ~ 10.6%, 7.2%)
    mcx, mcy = x0 + 154, y0 + 156
    mr = 168  # 1.35x larger than previous 124 (scaled to 4x)!
    orb_img = _make_jade_medallion(mr * 2 + 44, hi_rgb=hi_rgb, spec_rgb=spec_rgb)
    frame.alpha_composite(orb_img, (mcx - orb_img.width // 2, mcy - orb_img.height // 2))

    # 8) Song-dynasty symmetrical corner scroll frets
    _draw_song_corner_fret(fd, x0 + 36, y0 + 36, x1 - 36, y1 - 36, arm=118, col_hi=(*spec_rgb, 240), col_lo=(*lo_rgb, 220), lw=7)

    canvas.alpha_composite(frame)
    return _lanczos_down(canvas, 512, 768)


def make_card_art_feather_mask() -> Image.Image:
    """4x smooth vertical ink-wash transition blending full-bleed card art into rich textured dark xuan-paper."""
    W, H = 2048, 3072
    pad = 88
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / float(H)
    t = np.clip((yn - 0.37) / 0.165, 0.0, 1.0)
    smooth = t * t * (3.0 - 2.0 * t)
    noise = _xuan_noise(H, W, seed=777, amp=5.2)

    m_img = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m_img).rounded_rectangle([pad, pad, W - pad, H - pad], radius=36, fill=255)
    card_mask = np.asarray(m_img, dtype=np.float32) / 255.0

    # Warm dark xuan-lacquer subtle vignette gradient (richer & warmer than flat cold grey!)
    nx = (xx - W * 0.5) / (W * 0.5)
    vignette = np.clip(1.0 - 0.35 * nx * nx, 0.65, 1.0)
    r = np.clip((18.0 + (1.0 - yn) * 11.0) * vignette + noise, 0, 255)
    g = np.clip((20.0 + (1.0 - yn) * 10.0) * vignette + noise, 0, 255)
    b = np.clip((25.0 + (1.0 - yn) * 12.0) * vignette + noise, 0, 255)
    a = np.clip(smooth * 252.0 * card_mask, 0, 255)
    rgba = np.stack([r, g, b, a], axis=-1).astype(np.uint8)
    return _lanczos_down(Image.fromarray(rgba, "RGBA"), 512, 768)


# =============================================================================
# 2. Bronze Bagua Wu-Xing Astrolabe Compass (4x: 2048x2048 -> 512x512)
#    + HOLLOW Ring Halo NodeGlow (ZERO solid washout over Chinese glyphs!)
# =============================================================================

def make_wuxing_astrolabe() -> tuple[Image.Image, Image.Image]:
    S = 2048
    c = S // 2
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dist = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / (S * 0.5)
    noise = _xuan_noise(S, S, seed=301, amp=4.2)

    disc_a = np.clip((0.97 - dist) / 0.14, 0.0, 1.0)
    disc_a = (disc_a * disc_a * (3.0 - 2.0 * disc_a)) * 228.0
    radial_warm = np.clip(1.0 - dist * 0.65, 0.35, 1.0)
    r = np.clip(15.0 * radial_warm + 7.0 + noise, 0, 255)
    g = np.clip(18.0 * radial_warm + 7.0 + noise, 0, 255)
    b = np.clip(23.0 * radial_warm + 8.0 + noise, 0, 255)
    base = Image.fromarray(np.stack([r, g, b, disc_a], axis=-1).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(base, "RGBA")

    bronze_spec = (242, 214, 138, 235)
    bronze_hi = (206, 174, 104, 230)
    bronze_lo = (132, 106, 62, 165)
    bronze_faint = (164, 136, 84, 92)

    # Ornate concentric astrolabe rings & Bagua engraved outer ticks
    for rad, col, w in (
        (910, bronze_lo, 10),
        (884, bronze_hi, 7),
        (848, bronze_spec, 4),
        (680, bronze_faint, 4),
        (350, bronze_hi, 6),
        (316, bronze_faint, 4),
    ):
        d.ellipse([c - rad, c - rad, c + rad, c + rad], outline=col, width=w)
    for k in range(48):
        ang = k * math.tau / 48.0
        is_maj = (k % 6 == 0)
        r0 = 848 if is_maj else 864
        r1 = 884
        d.line(
            [(c + math.cos(ang) * r0, c + math.sin(ang) * r0), (c + math.cos(ang) * r1, c + math.sin(ang) * r1)],
            fill=bronze_spec if is_maj else bronze_faint,
            width=6 if is_maj else 3,
        )

    # 5 Curved clockwise Sheng-cycle golden flow arcs + arrowheads
    arc_r = 628
    elems = [
        ("金", (228, 196, 114), (132, 106, 50)),
        ("水", (76, 192, 192),  (30, 96, 104)),
        ("木", (94, 188, 126),  (42, 104, 66)),
        ("火", (226, 98, 62),   (134, 44, 26)),
        ("土", (204, 152, 82),  (118, 82, 38)),
    ]
    for i in range(5):
        a_start = -math.pi / 2 + i * math.tau / 5.0 + 0.30
        a_end = -math.pi / 2 + (i + 1) * math.tau / 5.0 - 0.32
        pts = [
            (c + math.cos(a_start + (a_end - a_start) * t / 32.0) * arc_r,
             c + math.sin(a_start + (a_end - a_start) * t / 32.0) * arc_r)
            for t in range(33)
        ]
        d.line(pts, fill=(214, 182, 108, 205), width=10)
        px, py = pts[-1]
        p_prev = pts[-4]
        vx, vy = px - p_prev[0], py - p_prev[1]
        vl = max(1e-4, math.hypot(vx, vy))
        vx, vy = vx / vl, vy / vl
        d.polygon(
            [
                (px + vx * 16, py + vy * 16),
                (px - vx * 34 - vy * 22, py - vy * 34 + vx * 22),
                (px - vx * 34 + vy * 22, py - vy * 34 - vx * 22),
            ],
            fill=(238, 208, 130, 240),
        )

    # 5 Sculpted round jade element medallions at pentagon vertices
    font_node = _load_cjk_font(156, prefer_song=True)
    for i, (ch, hi_c, lo_c) in enumerate(elems):
        ang = -math.pi / 2 + i * math.tau / 5.0
        nx, ny = int(c + math.cos(ang) * arc_r), int(c + math.sin(ang) * arc_r)
        nr = 142
        d.ellipse([nx - nr - 12, ny - nr - 8, nx + nr + 12, ny + nr + 16], fill=(3, 4, 6, 195))
        d.ellipse([nx - nr - 8, ny - nr - 8, nx + nr + 8, ny + nr + 8], fill=(*lo_c, 255), outline=(228, 198, 124, 250), width=10)
        d.ellipse(
            [nx - nr + 16, ny - nr + 16, nx + nr - 16, ny + nr - 16],
            fill=(int(lo_c[0] * 0.58), int(lo_c[1] * 0.58), int(lo_c[2] * 0.58), 255),
            outline=(*hi_c, 235),
            width=6,
        )
        bb = d.textbbox((0, 0), ch, font=font_node)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text((nx - tw // 2 - bb[0] + 4, ny - th // 2 - bb[1] + 4), ch, font=font_node, fill=(4, 5, 7, 230))
        d.text((nx - tw // 2 - bb[0], ny - th // 2 - bb[1]), ch, font=font_node, fill=(252, 246, 234, 255))

    # HOLLOW RING HALO NodeGlow (256x256 baked at 512x512):
    # Strictly alpha=0 for dist < 0.44 so center Chinese glyph NEVER gets washed out!
    gs = 512
    gy, gx = np.mgrid[0:gs, 0:gs].astype(np.float32)
    gd = np.sqrt(((gx - gs * 0.5) / (gs * 0.5)) ** 2 + ((gy - gs * 0.5) / (gs * 0.5)) ** 2)
    ring_core = np.exp(-((gd - 0.67) / 0.085) ** 2) * 1.0
    ring_outer = np.exp(-((gd - 0.72) / 0.16) ** 2) * 0.55
    inner_cut = np.clip((gd - 0.48) / 0.09, 0.0, 1.0)
    outer_cut = np.clip((0.98 - gd) / 0.08, 0.0, 1.0)
    halo = np.clip((ring_core + ring_outer) * inner_cut * outer_cut, 0.0, 1.0)

    glow_arr = np.zeros((gs, gs, 4), dtype=np.uint8)
    glow_arr[..., 0] = 255
    glow_arr[..., 1] = 244
    glow_arr[..., 2] = 204
    glow_arr[..., 3] = np.clip(halo * 255.0, 0, 255).astype(np.uint8)

    return _lanczos_down(base, 512, 512), _lanczos_down(Image.fromarray(glow_arr, "RGBA"), 256, 256)


# =============================================================================
# 3. Feathered Ink TopBar, Scroll Enemy Plaque, Glossy Bars & 4x Lacquer Buttons
# =============================================================================

def make_topbar_ink_fade() -> Image.Image:
    W, H = 2048, 256
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / float(H - 1)
    a = np.clip((1.0 - yn) ** 1.32 * 228.0, 0, 255)
    noise = _xuan_noise(H, W, seed=401, amp=3.0)
    r = np.clip(10.0 + noise, 0, 255)
    g = np.clip(13.0 + noise, 0, 255)
    b = np.clip(18.0 + noise, 0, 255)
    img = Image.fromarray(np.stack([r, g, b, a], axis=-1).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    line_y = int(H * 0.66)
    for x in range(48, W - 48, 28):
        fade_x = math.sin(math.pi * (x / W)) ** 0.35
        d.line([(x, line_y), (x + 14, line_y)], fill=(204, 174, 110, int(125 * fade_x)), width=2)
    return _lanczos_down(img, 1024, 128)


def make_enemy_plaque_scroll() -> Image.Image:
    """Lightweight ink-scroll enemy plaque with brushed flying-white feathered left/right tails."""
    W, H = 1024, 256
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx / float(W - 1)) * 2.0 - 1.0
    ny = (yy / float(H - 1)) * 2.0 - 1.0
    hx = np.clip((1.0 - np.abs(nx)) / 0.13, 0.0, 1.0)
    hx = hx * hx * (3.0 - 2.0 * hx)
    hy = np.clip((1.0 - np.abs(ny)) / 0.13, 0.0, 1.0)
    hy = hy * hy * (3.0 - 2.0 * hy)
    noise = _xuan_noise(H, W, seed=402, amp=4.0)
    r = np.clip(12.0 + noise + (1.0 - ny) * 6.0, 0, 255)
    g = np.clip(15.0 + noise + (1.0 - ny) * 6.0, 0, 255)
    b = np.clip(20.0 + noise + (1.0 - ny) * 7.0, 0, 255)
    a = np.clip(hx * hy * 224.0, 0, 255)
    img = Image.fromarray(np.stack([r, g, b, a], axis=-1).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    for px in range(40, W - 40, 4):
        t = math.sin(math.pi * (px - 40) / max(1, W - 80)) ** 0.52
        d.line([(px, 16), (px + 4, 16)], fill=(208, 178, 110, int(215 * t)), width=3)
        d.line([(px, H - 17), (px + 4, H - 17)], fill=(172, 144, 86, int(145 * t)), width=2)
    return _lanczos_down(img, 512, 128)


def make_glossy_bar_fill(rgb_top: tuple[int, int, int], rgb_bot: tuple[int, int, int]) -> Image.Image:
    W, H = 512, 64
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / float(H - 1)
    spec = np.exp(-((yn - 0.18) / 0.16) ** 2) * 52.0
    r = np.clip(rgb_top[0] * (1.0 - yn) + rgb_bot[0] * yn + spec, 0, 255)
    g = np.clip(rgb_top[1] * (1.0 - yn) + rgb_bot[1] * yn + spec, 0, 255)
    b = np.clip(rgb_top[2] * (1.0 - yn) + rgb_bot[2] * yn + spec, 0, 255)
    a = np.full((H, W), 255.0, dtype=np.float32)
    return _lanczos_down(Image.fromarray(np.stack([r, g, b, a], axis=-1).astype(np.uint8), "RGBA"), 256, 32)


def make_lacquer_button(w_out: int, h_out: int, *, style: str) -> Image.Image:
    """4x supersampled sculpted imperial lacquer button & cinnabar End-Turn seal."""
    W, H = w_out * 4, h_out * 4
    pad = 24
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    cut = 32
    x0, y0, x1, y1 = pad, pad, W - pad, H - pad
    poly = [
        (x0 + cut, y0), (x1 - cut, y0),
        (x1, y0 + cut), (x1, y1 - cut),
        (x1 - cut, y1), (x0 + cut, y1),
        (x0, y1 - cut), (x0, y0 + cut),
    ]
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(px, py + 14) for px, py in poly], fill=(2, 3, 5, 205))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=16)))

    mask_im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_im).polygon(poly, fill=255)
    mask = np.asarray(mask_im, dtype=np.float32) / 255.0

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = np.clip((yy - y0) / max(1.0, y1 - y0), 0.0, 1.0)
    noise = _xuan_noise(H, W, seed=500 + hash(style) % 97, amp=4.0)

    if style == "crimson":
        top_c, bot_c = (166, 40, 28), (74, 16, 12)
        border_hi, border_lo = (242, 208, 122, 254), (160, 122, 56, 228)
        glow_c = (240, 96, 56)
    elif style == "ready":
        top_c, bot_c = (56, 46, 26), (26, 22, 16)
        border_hi, border_lo = (250, 218, 124, 255), (186, 148, 66, 232)
        glow_c = (242, 198, 92)
    elif style == "disabled":
        top_c, bot_c = (20, 22, 26), (11, 13, 16)
        border_hi, border_lo = (118, 108, 86, 150), (68, 62, 50, 125)
        glow_c = None
    elif style == "hover":
        top_c, bot_c = (48, 44, 34), (22, 24, 29)
        border_hi, border_lo = (242, 208, 120, 250), (162, 132, 70, 212)
        glow_c = (224, 188, 96)
    else:  # idle lacquer
        top_c, bot_c = (32, 36, 44), (14, 17, 22)
        border_hi, border_lo = (202, 170, 104, 218), (112, 92, 54, 180)
        glow_c = None

    r = top_c[0] * (1.0 - yn) + bot_c[0] * yn + noise
    g = top_c[1] * (1.0 - yn) + bot_c[1] * yn + noise
    b = top_c[2] * (1.0 - yn) + bot_c[2] * yn + noise

    if glow_c is not None:
        nx = (xx - W * 0.5) / (W * 0.5)
        ny = (yy - H * 0.5) / (H * 0.5)
        rad_g = np.exp(-(nx * nx + ny * ny) / 0.78) * (0.34 if style == "ready" else 0.28)
        r += (glow_c[0] - r) * rad_g
        g += (glow_c[1] - g) * rad_g
        b += (glow_c[2] - b) * rad_g

    alpha_scale = 186.0 if style == "disabled" else 244.0
    body = Image.fromarray(
        np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255), mask * alpha_scale], axis=-1).astype(np.uint8),
        "RGBA",
    )
    canvas.alpha_composite(body)

    d = ImageDraw.Draw(canvas, "RGBA")
    d.polygon(poly, outline=(20, 17, 14, 235 if style != "disabled" else 170), width=10)
    d.polygon(poly, outline=border_hi, width=6)
    # Sculpted cloud-ear notches on left/right center edges for authentic Song wooden-tablet silhouette
    mid_y = (y0 + y1) // 2
    for ex in (x0, x1):
        d.ellipse([ex - 10, mid_y - 16, ex + 10, mid_y + 16], fill=border_hi, outline=(24, 18, 12, 230), width=3)
    inner_poly = [
        (x0 + cut + 12, y0 + 12), (x1 - cut - 12, y0 + 12),
        (x1 - 12, y0 + cut + 12), (x1 - 12, y1 - cut - 12),
        (x1 - cut - 12, y1 - 12), (x0 + cut + 12, y1 - 12),
        (x0 + 12, y1 - cut - 12), (x0 + 12, y0 + cut + 12),
    ]
    d.polygon(inner_poly, outline=(border_lo[0], border_lo[1], border_lo[2], 165 if style != "disabled" else 90), width=3)
    if style != "disabled":
        d.line([(x0 + cut + 14, y0 + 8), (x1 - cut - 14, y0 + 8)], fill=(252, 236, 178, 228), width=4)
        d.line([(x0 + cut + 14, y1 - 8), (x1 - cut - 14, y1 - 8)], fill=(5, 6, 8, 215), width=4)
    if style in {"crimson", "ready"}:
        _draw_song_corner_fret(d, x0 + 22, y0 + 22, x1 - 22, y1 - 22, arm=58, col_hi=border_hi, col_lo=border_lo, lw=6)

    return _lanczos_down(canvas, w_out, h_out)


def make_keycap_bronze_seal() -> Image.Image:
    """4x circular sculpted bronze-rimmed jade keycap seal (replaces flat grey keycap rectangles!)."""
    S = 512
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    c = (S - 1) * 0.5
    dx = (xx - c) / (S * 0.5)
    dy = (yy - c) / (S * 0.5)
    dist = np.sqrt(dx * dx + dy * dy)
    shadow = np.clip((0.99 - dist) * 6.0, 0.0, 1.0) * 160.0
    rim = np.exp(-((dist - 0.84) / 0.075) ** 2)
    inner = np.clip((0.77 - dist) * 18.0, 0.0, 1.0)
    spec = np.exp(-((dx + 0.25) ** 2 + (dy + 0.28) ** 2) / 0.14)

    shade = np.clip(-dy * 0.55 + 0.58, 0.28, 1.15)
    br, bg, bb = 212.0 * shade + 36.0 * spec, 178.0 * shade + 30.0 * spec, 102.0 * shade + 18.0 * spec
    ir, ig, ib = 18.0 + 24.0 * spec, 22.0 + 26.0 * spec, 28.0 + 30.0 * spec

    r = ir * inner + br * rim * (1.0 - inner * 0.72)
    g = ig * inner + bg * rim * (1.0 - inner * 0.72)
    b = ib * inner + bb * rim * (1.0 - inner * 0.72)
    a = np.clip(np.maximum(np.maximum(inner * 246.0, rim * 255.0), shadow * (dist < 0.99)), 0, 255)
    return _lanczos_down(Image.fromarray(np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255), a], axis=-1).astype(np.uint8), "RGBA"), 128, 128)


def make_sword_totem_assets() -> tuple[Image.Image, Image.Image, Image.Image]:
    """4x Ancient Sword Vertical Stele Totem + Sculpted Jade Slot Socket + Cinnabar Chain Lock Seal."""
    # 1) Vertical Totem Stele Backdrop (1024x2048 -> 256x512)
    W, H = 1024, 2048
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx / float(W - 1)) * 2.0 - 1.0
    ny = (yy / float(H - 1)) * 2.0 - 1.0
    hx = np.clip((1.0 - np.abs(nx)) / 0.14, 0.0, 1.0)
    hy = np.clip((1.0 - np.abs(ny)) / 0.08, 0.0, 1.0)
    mask = (hx * hx * (3.0 - 2.0 * hx)) * (hy * hy * (3.0 - 2.0 * hy))
    noise = _xuan_noise(H, W, seed=955, amp=4.0)
    r = np.clip(14.0 + noise + (1.0 - np.abs(nx)) * 6.0, 0, 255)
    g = np.clip(17.0 + noise + (1.0 - np.abs(nx)) * 6.0, 0, 255)
    b = np.clip(22.0 + noise + (1.0 - np.abs(nx)) * 8.0, 0, 255)
    stele = Image.fromarray(np.stack([r, g, b, mask * 228.0], axis=-1).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(stele, "RGBA")

    # Faint engraved ancient Chinese Jian sword silhouette down the vertical central meridian!
    cx = W // 2
    blade_poly = [(cx, 96), (cx + 52, 260), (cx + 38, 1520), (cx - 38, 1520), (cx - 52, 260)]
    d.polygon(blade_poly, fill=(198, 168, 102, 28), outline=(218, 186, 114, 96))
    # Central spirit meridian line glowing softly down sword spine
    d.line([(cx, 140), (cx, 1840)], fill=(238, 206, 128, 145), width=6)
    d.line([(cx, 160), (cx, 1820)], fill=(255, 242, 194, 185), width=2)
    # Ornate bronze cross-guard at ~74% height & pommel at bottom
    d.polygon([(cx - 170, 1510), (cx + 170, 1510), (cx + 120, 1565), (cx - 120, 1565)], fill=(192, 158, 86, 56), outline=(228, 196, 118, 125))
    d.ellipse([cx - 46, 1785, cx + 46, 1877], fill=(196, 162, 92, 64), outline=(232, 200, 122, 140), width=5)
    # Stele outer beveled chamfered bronze frame + corner frets
    d.rounded_rectangle([28, 24, W - 28, H - 24], radius=28, outline=(212, 180, 108, 230), width=7)
    d.rounded_rectangle([42, 38, W - 42, H - 38], radius=20, outline=(144, 118, 66, 130), width=3)
    _draw_song_corner_fret(d, 56, 52, W - 56, H - 52, arm=76, col_hi=(236, 206, 132, 225), col_lo=(146, 118, 66, 160), lw=5)

    # 2) Sculpted Jade Slot Socket (1024x384 -> 256x96)
    sw, sh = 1024, 384
    sock = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sock, "RGBA")
    cut = 28
    sp = [(16 + cut, 16), (sw - 16 - cut, 16), (sw - 16, 16 + cut), (sw - 16, sh - 16 - cut),
          (sw - 16 - cut, sh - 16), (16 + cut, sh - 16), (16, sh - 16 - cut), (16, 16 + cut)]
    ds.polygon(sp, fill=(18, 22, 28, 232), outline=(212, 180, 108, 236))
    ds.line(sp + [sp[0]], fill=(212, 180, 108, 236), width=7)
    ds.line([(16 + cut + 10, 24), (sw - 16 - cut - 10, 24)], fill=(252, 236, 182, 180), width=3)

    # 3) Cinnabar Dark-Ink Demon Seal Perimeter Frame (1024x384 -> 256x96, clean interior with ZERO lines crossing text!)
    lk = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lk, "RGBA")
    dl.polygon(sp, fill=(26, 10, 12, 238), outline=(222, 64, 46, 248))
    dl.line(sp + [sp[0]], fill=(228, 72, 52, 250), width=8)
    sp_in = [(28 + cut, 28), (sw - 28 - cut, 28), (sw - 28, 28 + cut), (sw - 28, sh - 28 - cut),
             (sw - 28 - cut, sh - 28), (28 + cut, sh - 28), (28, sh - 28 - cut), (28, 28 + cut)]
    dl.line(sp_in + [sp_in[0]], fill=(156, 46, 36, 175), width=3)
    # Subtle perimeter iron-link rivets strictly along top & bottom borders (interior stays 100% clear for text!)
    for k in range(1, 9):
        mx = int(sw * (0.12 + 0.76 * (k / 9.0)))
        for my in (22, sh - 22):
            dl.rounded_rectangle([mx - 14, my - 5, mx + 14, my + 5], radius=4, fill=(42, 22, 22, 235), outline=(216, 152, 96, 195), width=2)

    return _lanczos_down(stele, 256, 512), _lanczos_down(sock, 256, 96), _lanczos_down(lk, 256, 96)


def make_tactical_skill_icons() -> dict[str, Image.Image]:
    """Bake 8 tactical skill/deck icons + 3 top-right nav icons at 512x512 -> 128x128 Lanczos."""
    out: dict[str, Image.Image] = {}
    gold = (232, 198, 114, 255)
    gold_hi = (254, 242, 198, 255)
    jade = (72, 196, 184, 255)
    jade_lo = (32, 104, 102, 255)
    cinnabar = (218, 72, 48, 255)
    ink = (22, 20, 18, 255)

    def _new():
        im = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        return im, ImageDraw.Draw(im, "RGBA")

    # 1) Swap (八卦换牌): twin yin-yang curved arrows
    im, d = _new()
    d.arc([88, 88, 424, 424], 200, 350, fill=jade, width=32)
    d.arc([88, 88, 424, 424], 20, 170, fill=gold, width=32)
    d.polygon([(414, 206), (456, 254), (376, 266)], fill=jade)
    d.polygon([(98, 306), (56, 258), (136, 246)], fill=gold)
    d.ellipse([206, 206, 306, 306], fill=jade_lo, outline=gold_hi, width=10)
    out["T_Icon_Skill_Swap.png"] = _lanczos_down(im, 128, 128)

    # 2) Shift (五行转象): pentagram 5-element cycle ring
    im, d = _new()
    d.ellipse([96, 96, 416, 416], outline=gold, width=14)
    cols = [(232, 198, 114, 255), (72, 196, 196, 255), (96, 196, 128, 255), (226, 86, 56, 255), (196, 146, 78, 255)]
    pts = [(256 + math.cos(-math.pi / 2 + k * math.tau / 5) * 160, 256 + math.sin(-math.pi / 2 + k * math.tau / 5) * 160) for k in range(5)]
    for k in range(5):
        d.line([pts[k], pts[(k + 2) % 5]], fill=(214, 182, 108, 165), width=8)
    for (px, py), col in zip(pts, cols):
        d.ellipse([px - 42, py - 42, px + 42, py + 42], fill=col, outline=gold_hi, width=6)
    out["T_Icon_Skill_Shift.png"] = _lanczos_down(im, 128, 128)

    # 3) Judge (判官勾魂): mystic ghost mask / brush seal
    im, d = _new()
    d.polygon([(256, 68), (404, 176), (376, 376), (256, 444), (136, 376), (108, 176)], fill=(68, 38, 86, 245), outline=gold)
    d.line([(256, 68), (404, 176), (376, 376), (256, 444), (136, 376), (108, 176), (256, 68)], fill=gold, width=12)
    d.polygon([(164, 214), (228, 232), (176, 266)], fill=jade)
    d.polygon([(348, 214), (284, 232), (336, 266)], fill=jade)
    d.line([(208, 336), (256, 314), (304, 336)], fill=cinnabar, width=16)
    out["T_Icon_Skill_Judge.png"] = _lanczos_down(im, 128, 128)

    # 4) Anvil Ultimate (铁砧大招): gilded forge anvil + flame spark
    im, d = _new()
    d.polygon([(92, 236), (420, 236), (384, 308), (168, 308)], fill=gold, outline=ink)
    d.rectangle([196, 308, 344, 376], fill=(168, 134, 68, 255), outline=ink, width=8)
    d.polygon([(128, 376), (412, 376), (432, 424), (108, 424)], fill=gold, outline=ink)
    d.polygon([(256, 72), (316, 168), (274, 224), (238, 224), (196, 168)], fill=cinnabar, outline=gold_hi)
    out["T_Icon_Skill_Anvil.png"] = _lanczos_down(im, 128, 128)

    # 5) Card Fusion (双卡熔炼): two overlapping gilded cards + fusion star
    im, d = _new()
    d.rounded_rectangle([96, 126, 286, 392], radius=20, fill=(44, 52, 66, 245), outline=gold, width=12)
    d.rounded_rectangle([226, 98, 416, 364], radius=20, fill=(76, 38, 32, 248), outline=gold_hi, width=12)
    d.polygon([(256, 178), (276, 234), (334, 254), (276, 274), (256, 330), (236, 274), (178, 254), (236, 234)], fill=gold_hi)
    out["T_Icon_Skill_Forge.png"] = _lanczos_down(im, 128, 128)

    # 6) Thunder Tribulation (引雷渡劫): bold sky-gold lightning bolt
    im, d = _new()
    bolt = [(296, 56), (144, 268), (244, 268), (198, 456), (376, 226), (272, 226)]
    d.polygon(bolt, fill=gold_hi, outline=cinnabar)
    d.line(bolt + [bolt[0]], fill=(198, 146, 54, 255), width=10)
    out["T_Icon_Skill_Thunder.png"] = _lanczos_down(im, 128, 128)

    # 7) Deck Draw (抽牌卡叠) & 8) Deck Discard (弃牌卡叠)
    im, d = _new()
    for off, col in ((36, (34, 68, 72, 235)), (18, (42, 92, 96, 245)), (0, (54, 134, 132, 255))):
        d.rounded_rectangle([120 + off, 92 + off, 344 + off, 384 + off], radius=22, fill=col, outline=gold, width=10)
    d.polygon([(232, 168), (294, 242), (254, 242), (254, 314), (210, 314), (210, 242), (170, 242)], fill=gold_hi)
    out["T_Icon_Deck_Draw.png"] = _lanczos_down(im, 128, 128)

    im, d = _new()
    for off, col in ((36, (44, 42, 46, 235)), (18, (60, 56, 62, 245)), (0, (82, 74, 78, 255))):
        d.rounded_rectangle([120 + off, 92 + off, 344 + off, 384 + off], radius=22, fill=col, outline=gold, width=10)
    d.polygon([(232, 314), (294, 240), (254, 240), (254, 168), (210, 168), (210, 240), (170, 240)], fill=cinnabar)
    out["T_Icon_Deck_Discard.png"] = _lanczos_down(im, 128, 128)

    # 9) Nav Map (秘境舆图)
    im, d = _new()
    d.polygon([(82, 124), (198, 92), (198, 388), (82, 420)], fill=(198, 174, 126, 245), outline=gold)
    d.polygon([(198, 92), (314, 124), (314, 420), (198, 388)], fill=(166, 142, 98, 245), outline=gold)
    d.polygon([(314, 124), (430, 92), (430, 388), (314, 420)], fill=(198, 174, 126, 245), outline=gold)
    d.line([(132, 286), (256, 224), (372, 266)], fill=cinnabar, width=14)
    d.ellipse([352, 246, 392, 286], fill=cinnabar, outline=gold_hi, width=6)
    out["T_Icon_Nav_Map.png"] = _lanczos_down(im, 128, 128)

    # 10) Nav Bag (随身乾坤囊)
    im, d = _new()
    d.ellipse([108, 174, 404, 434], fill=(124, 76, 42, 252), outline=gold, width=12)
    d.polygon([(176, 94), (336, 94), (300, 184), (212, 184)], fill=(148, 92, 52, 252), outline=gold)
    d.rectangle([188, 168, 324, 198], fill=cinnabar, outline=gold_hi, width=6)
    d.ellipse([220, 266, 292, 338], fill=gold, outline=ink, width=6)
    out["T_Icon_Nav_Bag.png"] = _lanczos_down(im, 128, 128)

    # 11) Nav Audio (古琴音律)
    im, d = _new()
    d.polygon([(92, 206), (186, 206), (292, 114), (292, 398), (186, 306), (92, 306)], fill=gold, outline=ink)
    d.arc([270, 164, 376, 348], -55, 55, fill=jade, width=22)
    d.arc([314, 114, 444, 398], -58, 58, fill=gold_hi, width=20)
    out["T_Icon_Nav_Audio.png"] = _lanczos_down(im, 128, 128)

    return out


def make_sculpted_energy_orb() -> Image.Image:
    S = 512
    orb = _make_jade_medallion(S, hi_rgb=(204, 172, 104), spec_rgb=(250, 234, 182))
    d = ImageDraw.Draw(orb, "RGBA")
    c = S // 2
    for k in range(8):
        ang = k * math.pi / 4.0
        px = c + math.cos(ang) * (S * 0.425)
        py = c + math.sin(ang) * (S * 0.425)
        d.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(250, 234, 180, 245), outline=(92, 70, 32, 230), width=2)
    for dx, dy in ((0, -72), (0, 72), (-72, 0), (72, 0)):
        d.line([(c, c), (c + dx, c + dy)], fill=(198, 250, 242, 82), width=4)
    return _lanczos_down(orb, 256, 256)


def make_tooltip_scroll() -> Image.Image:
    """4x supersampled warm dark xuan-paper imperial scroll with sculpted cylindrical bronze/wood rollers."""
    W, H = 2048, 1024
    pad_x, pad_y = 64, 44
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad_x + 8, pad_y + 18, W - pad_x + 8, H - pad_y + 20], radius=28, fill=(2, 3, 5, 215))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=22)))

    x0, y0, x1, y1 = pad_x, pad_y, W - pad_x, H - pad_y
    mask_im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_im).rounded_rectangle([x0, y0, x1, y1], radius=22, fill=255)
    mask = np.asarray(mask_im, dtype=np.float32) / 255.0

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = np.clip((yy - y0) / max(1.0, y1 - y0), 0.0, 1.0)
    nx = (xx - W * 0.5) / (W * 0.46)
    warm_center = np.clip(1.0 - 0.30 * nx * nx, 0.70, 1.0)
    noise = _xuan_noise(H, W, seed=609, amp=4.8)
    # Warm aged xuan-ink parchment tone instead of sterile cold grey
    r = np.clip((26.0 - yn * 7.0) * warm_center + noise, 0, 255)
    g = np.clip((24.0 - yn * 6.0) * warm_center + noise, 0, 255)
    b = np.clip((22.0 - yn * 4.0) * warm_center + noise, 0, 255)
    canvas.alpha_composite(Image.fromarray(np.stack([r, g, b, mask * 246.0], axis=-1).astype(np.uint8), "RGBA"))

    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle([x0, y0, x1, y1], radius=22, outline=(210, 178, 108, 238), width=8)
    d.rounded_rectangle([x0 + 16, y0 + 16, x1 - 16, y1 - 16], radius=14, outline=(156, 128, 72, 135), width=4)

    # Sculpted Left & Right cylindrical scroll rollers with gilded bronze end-caps!
    for rx in (x0 - 8, x1 - 24):
        d.rounded_rectangle([rx, y0 + 12, rx + 32, y1 - 12], radius=10, fill=(92, 66, 36, 252), outline=(224, 192, 118, 245), width=4)
        # Vertical specular highlight stripe down roller cylinder
        d.line([(rx + 10, y0 + 24), (rx + 10, y1 - 24)], fill=(246, 224, 162, 185), width=5)
        # Top & bottom bronze finials
        d.rounded_rectangle([rx - 6, y0 - 8, rx + 38, y0 + 24], radius=8, fill=(214, 180, 104, 255), outline=(92, 68, 30, 240), width=3)
        d.rounded_rectangle([rx - 6, y1 - 24, rx + 38, y1 + 8], radius=8, fill=(214, 180, 104, 255), outline=(92, 68, 30, 240), width=3)

    _draw_song_corner_fret(d, x0 + 36, y0 + 32, x1 - 36, y1 - 32, arm=76, col_hi=(232, 202, 128, 232), col_lo=(146, 118, 66, 175), lw=5)
    return _lanczos_down(canvas, 512, 256)


# =============================================================================
# 4. Crisp 128x128 Sculpted Game Icons (baked at 256x256 -> Lanczos)
# =============================================================================

def make_icon_sword() -> Image.Image:
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    blade = [(64, 192), (186, 40), (216, 40), (216, 70), (92, 200)]
    d.polygon(blade, fill=(244, 234, 206, 255), outline=(146, 118, 62, 255))
    d.line([(82, 184), (202, 54)], fill=(255, 254, 246, 245), width=7)
    d.polygon([(52, 146), (110, 204), (96, 218), (38, 160)], fill=(218, 184, 102, 255), outline=(92, 70, 32, 255))
    d.line([(68, 188), (36, 220)], fill=(138, 46, 34, 255), width=16)
    d.ellipse([20, 208, 48, 236], fill=(230, 196, 114, 255), outline=(92, 70, 32, 255), width=3)
    return _lanczos_down(img, 128, 128)


def make_icon_shield() -> Image.Image:
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    c = S // 2
    pts = [(c + math.cos(k * math.pi / 4 + math.pi / 8) * 98, c + math.sin(k * math.pi / 4 + math.pi / 8) * 98) for k in range(8)]
    d.polygon(pts, fill=(48, 142, 132, 252), outline=(228, 196, 114, 255))
    pts_in = [(c + math.cos(k * math.pi / 4 + math.pi / 8) * 76, c + math.sin(k * math.pi / 4 + math.pi / 8) * 76) for k in range(8)]
    d.polygon(pts_in, fill=(26, 90, 88, 255), outline=(156, 232, 220, 230))
    d.ellipse([c - 34, c - 34, c + 34, c + 34], fill=(232, 202, 124, 245), outline=(42, 34, 20, 225), width=4)
    d.ellipse([c - 12, c - 12, c + 12, c + 12], fill=(32, 106, 102, 255))
    return _lanczos_down(img, 128, 128)


def make_icon_scroll() -> Image.Image:
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([54, 46, 202, 210], radius=12, fill=(232, 212, 168, 255), outline=(152, 118, 60, 255), width=6)
    d.rounded_rectangle([38, 36, 218, 66], radius=12, fill=(196, 156, 82, 255), outline=(88, 66, 30, 255), width=4)
    d.rounded_rectangle([38, 190, 218, 220], radius=12, fill=(196, 156, 82, 255), outline=(88, 66, 30, 255), width=4)
    for lx in (90, 128, 166):
        d.line([(lx, 84), (lx, 174)], fill=(78, 56, 34, 220), width=7)
    return _lanczos_down(img, 128, 128)


def make_icon_flame() -> Image.Image:
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    outer = [(128, 24), (178, 94), (194, 156), (168, 214), (128, 232), (88, 214), (62, 156), (80, 96)]
    inner = [(128, 76), (156, 134), (154, 186), (128, 212), (102, 186), (100, 134)]
    d.polygon(outer, fill=(222, 78, 44, 255), outline=(136, 38, 20, 255))
    d.polygon(inner, fill=(252, 206, 98, 255))
    return _lanczos_down(img, 128, 128)


def make_icon_poise(full: bool) -> Image.Image:
    """Sculpted Luminous Jade/Gold Poise Diamond Crystal replacing debug text `破防[实实]`."""
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    c = S // 2
    if full:
        glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(glow).polygon([(c, 16), (230, c), (c, 240), (26, c)], fill=(246, 202, 90, 175))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(radius=14)))
        d = ImageDraw.Draw(img, "RGBA")
        d.polygon([(c, 26), (218, c), (c, 230), (38, c)], fill=(224, 176, 68, 255), outline=(255, 242, 184, 255))
        d.polygon([(c, 26), (218, c), (c, c)], fill=(250, 224, 132, 255))
        d.polygon([(c, 26), (38, c), (c, c)], fill=(238, 202, 102, 255))
        d.polygon([(c, 62), (180, c), (c, 194), (76, c)], fill=(255, 248, 214, 205))
    else:
        d.polygon([(c, 34), (208, c), (c, 222), (48, c)], fill=(32, 36, 44, 215), outline=(132, 122, 104, 195))
        d.line([(86, 94), (170, 162)], fill=(14, 16, 20, 235), width=11)
        d.line([(164, 90), (94, 166)], fill=(14, 16, 20, 235), width=7)
    return _lanczos_down(img, 128, 128)


def make_icon_relic_socket() -> Image.Image:
    """Native 4:1 wide chamfered bronze-jade plaque (1024x256 -> 256x64) so vertical edges NEVER stretch into fat `【】` bars."""
    W, H = 1024, 256
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    cut = 28
    pad = 14
    pts = [
        (pad + cut, pad), (W - pad - cut, pad),
        (W - pad, pad + cut), (W - pad, H - pad - cut),
        (W - pad - cut, H - pad), (pad + cut, H - pad),
        (pad, H - pad - cut), (pad, pad + cut),
    ]
    d.polygon(pts, fill=(17, 21, 27, 238), outline=(206, 174, 104, 235))
    d.line(pts + [pts[0]], fill=(208, 176, 106, 235), width=6)
    pad2, cut2 = 26, 22
    pts_in = [
        (pad2 + cut2, pad2), (W - pad2 - cut2, pad2),
        (W - pad2, pad2 + cut2), (W - pad2, H - pad2 - cut2),
        (W - pad2 - cut2, H - pad2), (pad2 + cut2, H - pad2),
        (pad2, H - pad2 - cut2), (pad2, pad2 + cut2),
    ]
    d.line(pts_in + [pts_in[0]], fill=(138, 114, 66, 130), width=3)
    d.line([(pad + cut + 12, pad + 5), (W - pad - cut - 12, pad + 5)], fill=(246, 226, 168, 165), width=3)
    return _lanczos_down(img, 256, 64)


# =============================================================================
# 5. Sweeping Song-Ink Water Tidal Slash VFX (512x512 baked at 1024x1024)
# =============================================================================

def make_water_tidal_vfx() -> tuple[Image.Image, Image.Image]:
    S = 1024
    c = S * 0.5
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = (xx - c) / (S * 0.5)
    dy = (yy - c) / (S * 0.5)
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    rng = np.random.default_rng(808)
    streaks = np.zeros((S, S), dtype=np.float32)
    for freq, amp, ph in ((11.0, 0.36, 0.3), (23.0, 0.26, 1.4), (47.0, 0.22, 2.7)):
        streaks += np.sin(r * freq * 3.1 + ang * 2.5 + ph) * amp
    fine_ink = rng.normal(0.0, 0.12, size=(S, S)).astype(np.float32)

    # Layer A: Wide dramatic sweeping crescent tidal wave arc spanning ~220 degrees with high contrast foam crest
    arc_mask = np.exp(-((r - 0.62) / (0.18 + 0.085 * np.cos(ang - 0.3))) ** 2)
    ang_env = np.clip(np.cos((ang + 0.25) * 0.68), 0.0, 1.0) ** 0.78
    feibai = np.clip(0.76 + streaks * 0.52 + fine_ink, 0.0, 1.30)
    intensity_a = np.clip(arc_mask * ang_env * feibai * 1.55, 0.0, 1.0)

    core = np.clip((intensity_a - 0.50) / 0.50, 0.0, 1.0)
    ra = np.clip(18.0 + 82.0 * intensity_a + 165.0 * core, 0, 255)
    ga = np.clip(98.0 + 136.0 * intensity_a + 65.0 * core, 0, 255)
    ba = np.clip(118.0 + 130.0 * intensity_a + 52.0 * core, 0, 255)
    aa = np.clip(intensity_a * 252.0, 0, 255)
    vfx_a = Image.fromarray(np.stack([ra, ga, ba, aa], axis=-1).astype(np.uint8), "RGBA")

    # Layer B: Counter-sweeping ink spray droplets + concentric water-ink ripples
    img_b = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    db = ImageDraw.Draw(img_b, "RGBA")
    for k in range(42):
        a_d = -2.0 + k * 0.10 + rng.uniform(-0.04, 0.04)
        rad_d = S * rng.uniform(0.22, 0.47)
        px = c + math.cos(a_d) * rad_d
        py = c + math.sin(a_d) * rad_d * 0.78
        sz = rng.uniform(9.0, 28.0)
        tx = px + math.cos(a_d + 1.4) * sz * 2.6
        ty = py + math.sin(a_d + 1.4) * sz * 1.9
        col_d = (155, 248, 244, int(rng.uniform(170, 245))) if k % 2 == 0 else (28, 138, 152, int(rng.uniform(175, 245)))
        db.line([(px, py), (tx, ty)], fill=col_d, width=max(4, int(sz * 0.50)))
        db.ellipse([px - sz * 0.48, py - sz * 0.48, px + sz * 0.48, py + sz * 0.48], fill=col_d)
    for rr, alpha_r, w_r in ((235, 200, 9), (330, 150, 7), (418, 98, 5)):
        db.ellipse([c - rr, c - rr * 0.56, c + rr, c + rr * 0.56], outline=(126, 236, 238, alpha_r), width=w_r)
    vfx_b = img_b.filter(ImageFilter.GaussianBlur(radius=1.1))

    return _lanczos_down(vfx_a, 512, 512), _lanczos_down(vfx_b, 512, 512)


# =============================================================================
# 6. Phase D5 — 4x Supersampled All-5-Element Song-Ink VFX Pack (2048 -> 512)
# =============================================================================

def make_vfx_metal_cross_slash() -> Image.Image:
    """4x gilded gold X-cross dry-brush sword slash + metallic sparks (2048 -> 512)."""
    S = 2048
    c = S * 0.5
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = (xx - c) / (S * 0.5)
    dy = (yy - c) / (S * 0.5)
    rng = np.random.default_rng(901)

    # Two intersecting curved sword-qi slashes forming a sharp dramatic X
    d1 = np.abs(dx * 0.72 + dy * 0.69 - 0.12 * np.sin(dx * 3.0))
    d2 = np.abs(dx * 0.69 - dy * 0.72 + 0.12 * np.sin(dy * 3.0))
    r = np.sqrt(dx * dx + dy * dy)
    env = np.clip(1.0 - (r / 0.94) ** 2.2, 0.0, 1.0)
    feibai = np.clip(0.78 + 0.35 * np.sin((dx - dy) * 38.0) + rng.normal(0.0, 0.10, (S, S)), 0.0, 1.25)

    slash1 = np.exp(-(d1 / (0.068 * (0.45 + 0.55 * env))) ** 2) * env
    slash2 = np.exp(-(d2 / (0.062 * (0.45 + 0.55 * env))) ** 2) * env
    core_star = np.exp(-(r / 0.18) ** 2) * 0.85
    inten = np.clip((np.maximum(slash1, slash2) * feibai * 1.45) + core_star, 0.0, 1.0)

    hi = np.clip((inten - 0.52) / 0.48, 0.0, 1.0)
    red = np.clip(168.0 * inten + 87.0 * hi, 0, 255)
    grn = np.clip(134.0 * inten + 114.0 * hi, 0, 255)
    blu = np.clip(54.0 * inten + 168.0 * hi, 0, 255)
    alp = np.clip(inten * 252.0, 0, 255)
    img = Image.fromarray(np.stack([red, grn, blu, alp], axis=-1).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    # Crisp gilded sparks radiating from X intersection
    for _ in range(44):
        ang = rng.uniform(0, math.tau)
        dist = rng.uniform(160, 880)
        px, py = c + math.cos(ang) * dist, c + math.sin(ang) * dist
        ln = rng.uniform(28, 95)
        d.line([(px, py), (px + math.cos(ang) * ln, py + math.sin(ang) * ln)], fill=(254, 238, 174, int(rng.uniform(160, 245))), width=int(rng.uniform(4, 10)))
    return _lanczos_down(img, 512, 512)


def make_vfx_fire_ink_pillar() -> Image.Image:
    """4x seamless swirling cinnabar-charcoal Song-ink flame arcs + dry-brush feibai wisps + ember trails (2048 -> 512)."""
    S = 2048
    c = S * 0.5
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = (xx - c) / (S * 0.5)
    dy = (yy - c) / (S * 0.5)
    r = np.sqrt(dx * dx + dy * dy)
    rng = np.random.default_rng(922)

    # Continuous 2D vortex rotation (100% C-infinity smooth everywhere — ZERO atan2 branch-cut seam!)
    theta = r * 2.55
    cs, sn = np.cos(theta), np.sin(theta)
    rx = dx * cs - dy * sn
    ry = dx * sn + dy * cs

    # Integer-harmonic polar dry-brush feibai streaks (strictly 2*pi periodic -> zero seam!)
    ang = np.arctan2(dy, dx)
    streaks = (
        0.34 * np.sin(r * 26.0 - ang * 3.0 + 0.4)
        + 0.24 * np.sin(r * 52.0 + ang * 2.0 + 1.7)
        + 0.18 * np.cos(r * 96.0 - ang * 5.0 + 2.6)
    )
    fine_ink = rng.normal(0.0, 0.09, size=(S, S)).astype(np.float32)

    # Twin rising vortex flame crescents using smooth rotated coordinates (rx, ry)
    arc1 = np.exp(-((r - (0.55 + 0.09 * rx)) / (0.15 + 0.05 * ry)) ** 2) * np.clip(0.58 - 0.68 * ry + 0.35 * rx, 0.0, 1.0) ** 1.15
    arc2 = np.exp(-((r - (0.37 - 0.07 * ry)) / (0.13 + 0.04 * rx)) ** 2) * np.clip(0.62 + 0.62 * rx - 0.28 * ry, 0.0, 1.0) ** 1.15

    # Central S-curved rising karmic flame tongue
    spine_x = 0.15 * np.sin(dy * 4.8) + 0.06 * np.cos(dy * 9.4)
    plume_w = 0.23 * (1.0 - 0.50 * np.clip((-dy + 0.25) * 0.6, 0.0, 1.0))
    plume = np.exp(-((dx - spine_x) / np.maximum(0.065, plume_w)) ** 2) * np.exp(-((dy + 0.05) / 0.66) ** 2) * 0.88

    feibai = np.clip(0.76 + streaks * 0.46 + fine_ink, 0.0, 1.28)
    inten = np.clip(np.maximum(np.maximum(arc1 * 1.28, arc2 * 1.18), plume) * feibai * 1.38, 0.0, 1.0)

    # Song-ink palette: outer dark scorched charcoal ink -> rich cinnabar (#C84B31) -> warm amber-gold core
    char_smoke = np.clip(inten * 2.8, 0.0, 1.0) * (1.0 - np.clip((inten - 0.34) * 2.3, 0.0, 1.0))
    body = np.clip((inten - 0.16) / 0.84, 0.0, 1.0)
    core = np.clip((inten - 0.62) / 0.38, 0.0, 1.0)

    red = np.clip(24.0 * char_smoke + 204.0 * body + 44.0 * core, 0, 255)
    grn = np.clip(16.0 * char_smoke + 64.0 * body + 126.0 * core, 0, 255)
    blu = np.clip(14.0 * char_smoke + 38.0 * body + 80.0 * core, 0, 255)
    alp = np.clip(inten * 248.0, 0, 255)
    img = Image.fromarray(np.stack([red, grn, blu, alp], axis=-1).astype(np.uint8), "RGBA")

    # Fine curved ember brush wisps (zero circles, zero parallel stripes!)
    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    do = ImageDraw.Draw(overlay, "RGBA")
    for k in range(32):
        a0 = rng.uniform(-math.pi, math.pi)
        rr = S * rng.uniform(0.16, 0.44)
        px = c + math.cos(a0) * rr
        py = c + math.sin(a0) * rr * 0.90
        tang = a0 + 1.35 + rng.uniform(-0.22, 0.22)
        ln = rng.uniform(34.0, 86.0)
        mx = px + math.cos(tang - 0.25) * (ln * 0.52)
        my = py + math.sin(tang - 0.25) * (ln * 0.52) - 18.0
        tx = px + math.cos(tang) * ln
        ty = py + math.sin(tang) * ln - 36.0
        col_e = (232, 166, 88, int(rng.uniform(155, 225))) if k % 3 != 0 else (192, 64, 42, int(rng.uniform(160, 225)))
        do.line([(px, py), (mx, my), (tx, ty)], fill=col_e, width=int(rng.uniform(4, 8)))
    img.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(radius=1.1)))
    return _lanczos_down(img, 512, 512)


def make_vfx_wood_jade_vines() -> Image.Image:
    """4x spiraling celadon-jade ink vines + drifting leaves (2048 -> 512)."""
    S = 2048
    c = S * 0.5
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    rng = np.random.default_rng(903)

    # 3 interwoven calligraphic spiral ink vines
    for strand, (col_main, col_hi, phase) in enumerate((
        ((32, 118, 76, 232), (144, 236, 174, 225), 0.0),
        ((24, 96, 68, 220), (118, 224, 162, 210), 2.1),
        ((52, 148, 92, 225), (186, 248, 202, 215), 4.2),
    )):
        pts = []
        for k in range(120):
            t = k / 119.0
            ang = phase + t * math.tau * 2.15
            rad = (120.0 + 760.0 * t) * (0.88 + 0.12 * math.sin(t * 9.0 + strand))
            pts.append((c + math.cos(ang) * rad, c + math.sin(ang) * rad * 0.86))
        for k in range(len(pts) - 1):
            w_seg = max(6, int(34 * math.sin(math.pi * k / len(pts)) + 8))
            d.line([pts[k], pts[k + 1]], fill=col_main, width=w_seg)
            d.line([pts[k], pts[k + 1]], fill=col_hi, width=max(3, w_seg // 3))
        # Ink bamboo/willow leaf blades budding along the vine
        for k in range(12, len(pts) - 8, 9):
            px, py = pts[k]
            ang_l = rng.uniform(0, math.tau)
            ln = rng.uniform(55, 115)
            wd = rng.uniform(18, 34)
            tip = (px + math.cos(ang_l) * ln, py + math.sin(ang_l) * ln)
            mid1 = (px + math.cos(ang_l) * ln * 0.5 - math.sin(ang_l) * wd, py + math.sin(ang_l) * ln * 0.5 + math.cos(ang_l) * wd)
            mid2 = (px + math.cos(ang_l) * ln * 0.5 + math.sin(ang_l) * wd, py + math.sin(ang_l) * ln * 0.5 - math.cos(ang_l) * wd)
            d.polygon([(px, py), mid1, tip, mid2], fill=(64, 174, 108, 228), outline=(188, 248, 204, 200))
    return _lanczos_down(img.filter(ImageFilter.GaussianBlur(radius=1.2)), 512, 512)


def make_vfx_earth_bagua_wall() -> Image.Image:
    """4x rising ochre-gold Bagua basalt shield wall + seismic fissures (2048 -> 512)."""
    S = 2048
    c = S // 2
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    rng = np.random.default_rng(904)

    # Translucent glowing octagonal Bagua barrier rings
    for rad, fill_c, out_c, lw in (
        (820, (132, 92, 40, 56), (222, 174, 86, 232), 18),
        (680, (176, 126, 56, 72), (246, 212, 126, 238), 12),
        (460, (198, 152, 74, 62), (252, 230, 162, 220), 8),
    ):
        pts = [(c + math.cos(k * math.pi / 4 + math.pi / 8) * rad, c + math.sin(k * math.pi / 4 + math.pi / 8) * rad) for k in range(8)]
        d.polygon(pts, fill=fill_c, outline=out_c)
        d.line(pts + [pts[0]], fill=out_c, width=lw)

    # 8-trigram bars on the octagon rim
    for k in range(8):
        ang = k * math.pi / 4.0
        tx = c + math.cos(ang) * 748
        ty = c + math.sin(ang) * 748
        nx, ny = -math.sin(ang), math.cos(ang)
        for row_i in (-26, 0, 26):
            rx = tx + math.cos(ang) * row_i
            ry = ty + math.sin(ang) * row_i
            d.line([(rx - nx * 46, ry - ny * 46), (rx + nx * 46, ry + ny * 46)], fill=(252, 228, 152, 230), width=10)

    # Jagged seismic basalt crack lines radiating from center
    for k in range(10):
        ang = k * math.tau / 10.0 + rng.uniform(-0.12, 0.12)
        px, py = float(c), float(c)
        for step in range(6):
            nxt = (px + math.cos(ang + rng.uniform(-0.35, 0.35)) * 115, py + math.sin(ang + rng.uniform(-0.35, 0.35)) * 115)
            d.line([(px, py), nxt], fill=(246, 206, 118, 220 - step * 25), width=max(4, 16 - step * 2))
            px, py = nxt
    return _lanczos_down(img, 512, 512)


def make_vfx_ultimate_ink_flash() -> Image.Image:
    """4x circular ink-wash shockwave enso ring + hand-torn weathered bronze-cinnabar archaic seal (ZERO hard rectangular box!)."""
    S = 2048
    c = S * 0.5
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = (xx - c) / (S * 0.5)
    dy = (yy - c) / (S * 0.5)
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    rng = np.random.default_rng(955)

    # Organic hand-torn xuan-paper / dry-brush enso ink shockwave ring (no hard geometric rays or square frame!)
    torn_jitter = (
        0.032 * np.sin(ang * 7.0 + 0.4)
        + 0.021 * np.cos(ang * 13.0 - 1.1)
        + 0.014 * np.sin(ang * 23.0 + 2.2)
    )
    feibai = np.clip(
        0.74 + 0.32 * np.sin(r * 34.0 + ang * 4.0) + 0.18 * np.cos(ang * 19.0 - r * 18.0) + rng.normal(0.0, 0.09, (S, S)),
        0.0, 1.25,
    )
    outer_enso = np.exp(-((r - (0.58 + torn_jitter)) / (0.11 + 0.035 * np.sin(ang * 3.0 + 0.8))) ** 2) * feibai
    inner_mist = np.exp(-((r - (0.34 + torn_jitter * 0.5)) / 0.085) ** 2) * feibai * 0.78

    # Circular weathered bronze-cinnabar archaic seal medallion mask (radius ~0.245, organic carved stone grain, ZERO square!)
    seal_edge = 0.245 + 0.007 * np.sin(ang * 11.0) + 0.005 * np.cos(ang * 19.0 + 0.7) + 0.003 * np.sin(ang * 31.0)
    seal_disc = np.clip((seal_edge - r) / 0.012, 0.0, 1.0)
    seal_rim = np.exp(-((r - (seal_edge - 0.016)) / 0.011) ** 2) * seal_disc
    stone_grain = _xuan_noise(S, S, seed=957, amp=1.0)
    erode = np.clip(0.92 + 0.08 * stone_grain, 0.72, 1.0)

    wave_a = np.clip(np.maximum(outer_enso * 0.88, inner_mist), 0.0, 1.0)
    # Deep charcoal-ink outer wave with tarnished bronze-gold highlights
    gold_tint = np.clip((wave_a - 0.42) / 0.58, 0.0, 1.0)
    red = 24.0 * wave_a + 188.0 * gold_tint
    grn = 22.0 * wave_a + 154.0 * gold_tint
    blu = 20.0 * wave_a + 88.0 * gold_tint
    alp = wave_a * 212.0

    # Composite circular aged cinnabar + tarnished bronze seal over center
    s_mask = seal_disc * erode
    red = red * (1.0 - s_mask) + (152.0 + 62.0 * seal_rim) * s_mask
    grn = grn * (1.0 - s_mask) + (42.0 + 132.0 * seal_rim) * s_mask
    blu = blu * (1.0 - s_mask) + (32.0 + 68.0 * seal_rim) * s_mask
    alp = np.maximum(alp, s_mask * 238.0)

    img = Image.fromarray(
        np.stack([np.clip(red, 0, 255), np.clip(grn, 0, 255), np.clip(blu, 0, 255), np.clip(alp, 0, 255)], axis=-1).astype(np.uint8),
        "RGBA",
    )
    d = ImageDraw.Draw(img, "RGBA")
    # Circular archaic bronze inner ring + 8 Bagua notches + carved seal glyph 「斩」
    ir = int(S * 0.105)
    d.arc([c - ir, c - ir, c + ir, c + ir], 12, 168, fill=(226, 194, 124, 210), width=7)
    d.arc([c - ir, c - ir, c + ir, c + ir], 192, 348, fill=(226, 194, 124, 210), width=7)
    f_seal = _load_cjk_font(236, prefer_song=False)
    bb = d.textbbox((0, 0), "斩", font=f_seal)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text((c - tw * 0.5 - bb[0], c - th * 0.5 - bb[1] - 6), "斩", font=f_seal, fill=(244, 232, 204, 246))
    return _lanczos_down(img, 512, 512)


# =============================================================================
# 7. Phase D5.2 — 4x Supersampled Song-Dynasty 10-Layer Scroll Map Pack (9 Assets)
# =============================================================================

def make_map_scroll_backdrop() -> Image.Image:
    """4x supersampled 16:9 aged dark-gold xuan-paper horizontal scroll backdrop (2048x1152 -> 1024x576)."""
    W, H = 2048, 1152
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pad_x, pad_y = 76, 30
    x0, y0, x1, y1 = pad_x, pad_y, W - pad_x, H - pad_y

    # Soft outer drop shadow
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 8, y0 + 16, x1 + 8, y1 + 18], radius=24, fill=(2, 3, 5, 220))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=22)))

    # Aged dark-ink xuan-parchment body with warm radial center + subtle fiber grain
    mask_im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_im).rounded_rectangle([x0, y0, x1, y1], radius=20, fill=255)
    mask = np.asarray(mask_im, dtype=np.float32) / 255.0

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.48)
    ny = (yy - H * 0.5) / (H * 0.48)
    vign = np.clip(1.0 - 0.34 * (nx * nx * 0.85 + ny * ny * 0.95), 0.56, 1.0)
    noise = _xuan_noise(H, W, seed=972, amp=4.6)

    # Low-contrast distant Song-ink mountain ranges watermark (keeps foreground nodes 100% crisp!)
    ridge1 = H * 0.72 - 115.0 * np.sin(xx * 0.0042 + 0.6) - 48.0 * np.cos(xx * 0.0115 - 0.3) - 20.0 * np.sin(xx * 0.025)
    ridge2 = H * 0.81 - 74.0 * np.sin(xx * 0.0058 + 2.4) - 34.0 * np.cos(xx * 0.0145 + 1.1)
    mtn1 = np.clip((yy - ridge1) / 36.0, 0.0, 1.0) * np.exp(-np.maximum(0.0, yy - ridge1) / 260.0)
    mtn2 = np.clip((yy - ridge2) / 28.0, 0.0, 1.0) * np.exp(-np.maximum(0.0, yy - ridge2) / 210.0)
    mtn_shade = mtn1 * 9.0 + mtn2 * 12.0

    r = np.clip((35.0 * vign - mtn_shade * 0.55) + noise, 0, 255)
    g = np.clip((31.0 * vign - mtn_shade * 0.45) + noise, 0, 255)
    b = np.clip((25.0 * vign - mtn_shade * 0.30) + noise, 0, 255)
    canvas.alpha_composite(Image.fromarray(np.stack([r, g, b, mask * 246.0], axis=-1).astype(np.uint8), "RGBA"))

    # Faint Lanruo Temple pagoda silhouette watermark on right-middle ridge (very low contrast)
    wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dw = ImageDraw.Draw(wm, "RGBA")
    px_t, py_t = int(W * 0.79), int(H * 0.66)
    ink_wm = (16, 15, 13, 86)
    for tier_i, (tw_t, th_t) in enumerate(((180, 48), (144, 42), (110, 38), (78, 34))):
        ty_b = py_t - tier_i * 44
        dw.rectangle([px_t - tw_t * 0.36, ty_b - th_t, px_t + tw_t * 0.36, ty_b], fill=ink_wm)
        dw.polygon([
            (px_t - tw_t * 0.62, ty_b - th_t + 6),
            (px_t - tw_t * 0.46, ty_b - th_t - 16),
            (px_t + tw_t * 0.46, ty_b - th_t - 16),
            (px_t + tw_t * 0.62, ty_b - th_t + 6),
        ], fill=ink_wm)
    dw.polygon([(px_t - 14, py_t - 180), (px_t, py_t - 224), (px_t + 14, py_t - 180)], fill=ink_wm)
    # Subtle pale moon halo behind pagoda
    dw.ellipse([px_t - 110, py_t - 340, px_t + 110, py_t - 120], fill=(198, 178, 126, 18))
    canvas.alpha_composite(wm.filter(ImageFilter.GaussianBlur(radius=3.0)))

    d = ImageDraw.Draw(canvas, "RGBA")
    # Outer beveled tarnished bronze frame & inner antique silk rule
    d.rounded_rectangle([x0, y0, x1, y1], radius=20, outline=(206, 174, 102, 238), width=7)
    d.rounded_rectangle([x0 + 18, y0 + 18, x1 - 18, y1 - 18], radius=14, outline=(146, 118, 66, 145), width=3)
    # Subtle top header rule & bottom layer ruler divider
    d.line([(x0 + 46, y0 + 124), (x1 - 46, y0 + 124)], fill=(186, 154, 88, 130), width=3)
    d.line([(x0 + 46, y1 - 112), (x1 - 46, y1 - 112)], fill=(186, 154, 88, 115), width=2)
    _draw_song_corner_fret(d, x0 + 34, y0 + 30, x1 - 34, y1 - 30, arm=86, col_hi=(232, 200, 126, 225), col_lo=(146, 118, 66, 165), lw=5)

    # Carved left & right wooden-bronze scroll rollers with finials
    for rx in (x0 - 24, x1 - 18):
        d.rounded_rectangle([rx, y0 + 14, rx + 42, y1 - 14], radius=12, fill=(78, 54, 30, 252), outline=(218, 186, 112, 244), width=4)
        d.line([(rx + 12, y0 + 28), (rx + 12, y1 - 28)], fill=(244, 220, 158, 175), width=5)
        d.rounded_rectangle([rx - 8, y0 - 12, rx + 50, y0 + 26], radius=10, fill=(208, 174, 98, 255), outline=(86, 62, 28, 245), width=3)
        d.rounded_rectangle([rx - 8, y1 - 26, rx + 50, y1 + 12], radius=10, fill=(208, 174, 98, 255), outline=(86, 62, 28, 245), width=3)

    return _lanczos_down(canvas, 1024, 576)


def make_map_node_icons_and_rings() -> dict[str, Image.Image]:
    """Bake 6 circular Song-ink map node seals (512->128) + 2 hollow status rings (512->256)."""
    out: dict[str, Image.Image] = {}
    gold = (224, 190, 112, 255)
    gold_hi = (248, 232, 176, 255)
    bronze = (158, 126, 68, 255)
    cinnabar = (198, 62, 42, 255)
    jade = (72, 176, 158, 255)
    ivory = (242, 234, 214, 255)
    ink = (18, 20, 24, 255)

    def _medallion(bg_rgb: tuple[int, int, int], rim_col: tuple[int, int, int, int] = gold) -> tuple[Image.Image, ImageDraw.ImageDraw]:
        S = 512
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([44, 52, S - 44, S - 36], fill=(4, 5, 8, 195))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(radius=14)))
        d = ImageDraw.Draw(im, "RGBA")
        d.ellipse([48, 48, S - 48, S - 48], fill=(*bg_rgb, 246), outline=rim_col, width=14)
        d.ellipse([70, 70, S - 70, S - 70], outline=(rim_col[0], rim_col[1], rim_col[2], 145), width=5)
        return im, d

    # 1) T_Icon_Map_Combat (双剑妖纹)
    im, d = _medallion((26, 30, 36))
    for sgn in (-1, 1):
        p0 = (256 - sgn * 102, 362)
        p1 = (256 + sgn * 106, 134)
        d.line([p0, p1], fill=ivory, width=24)
        d.line([p0, p1], fill=gold_hi, width=8)
        gx, gy = 256 - sgn * 62, 320
        d.line([(gx - 34, gy - sgn * 24), (gx + 34, gy + sgn * 24)], fill=gold, width=16)
        d.ellipse([p0[0] - 16, p0[1] - 16, p0[0] + 16, p0[1] + 16], fill=cinnabar, outline=gold, width=4)
    d.polygon([(256, 214), (278, 256), (256, 298), (234, 256)], fill=cinnabar, outline=gold_hi)
    out["T_Icon_Map_Combat.png"] = _lanczos_down(im, 128, 128)

    # 2) T_Icon_Map_Elite (鬼面铜令)
    im, d = _medallion((46, 22, 26), rim_col=(228, 152, 86, 255))
    # Horned bronze demon mask
    d.polygon([(148, 160), (118, 96), (192, 138)], fill=gold)
    d.polygon([(364, 160), (394, 96), (320, 138)], fill=gold)
    d.polygon([(256, 114), (366, 178), (344, 344), (256, 396), (168, 344), (146, 178)], fill=(86, 34, 32, 250), outline=gold)
    d.line([(256, 114), (366, 178), (344, 344), (256, 396), (168, 344), (146, 178), (256, 114)], fill=gold, width=10)
    d.polygon([(176, 216), (234, 234), (190, 266)], fill=gold_hi)
    d.polygon([(336, 216), (278, 234), (322, 266)], fill=gold_hi)
    d.line([(198, 314), (256, 294), (314, 314)], fill=ivory, width=14)
    for fx in (212, 240, 272, 300):
        d.polygon([(fx - 8, 310), (fx, 340), (fx + 8, 310)], fill=ivory)
    out["T_Icon_Map_Elite.png"] = _lanczos_down(im, 128, 128)

    # 3) T_Icon_Map_Event (灯笼画卷)
    im, d = _medallion((22, 38, 42), rim_col=(186, 206, 152, 255))
    d.line([(256, 94), (256, 146)], fill=gold, width=10)
    d.rounded_rectangle([194, 138, 318, 166], radius=8, fill=gold, outline=ink, width=4)
    d.ellipse([156, 156, 356, 346], fill=(176, 86, 46, 245), outline=gold, width=10)
    d.ellipse([198, 174, 314, 328], fill=(232, 172, 86, 235), outline=gold_hi, width=5)
    d.rounded_rectangle([198, 336, 314, 364], radius=8, fill=gold, outline=ink, width=4)
    for tx in (228, 256, 284):
        d.line([(tx, 364), (tx, 412)], fill=cinnabar, width=9)
    out["T_Icon_Map_Event.png"] = _lanczos_down(im, 128, 128)

    # 4) T_Icon_Map_Shop (古钱锦囊)
    im, d = _medallion((38, 32, 22), rim_col=gold_hi)
    d.ellipse([128, 128, 384, 384], fill=(196, 154, 72, 252), outline=gold_hi, width=14)
    d.ellipse([160, 160, 352, 352], fill=(166, 124, 52, 252), outline=bronze, width=8)
    d.rectangle([216, 216, 296, 296], fill=(38, 32, 22, 255), outline=gold_hi, width=10)
    for px, py in ((256, 176), (256, 336), (176, 256), (336, 256)):
        d.ellipse([px - 10, py - 10, px + 10, py + 10], fill=gold_hi)
    out["T_Icon_Map_Shop.png"] = _lanczos_down(im, 128, 128)

    # 5) T_Icon_Map_Forge (青铜铸炉)
    im, d = _medallion((24, 38, 34), rim_col=jade)
    # Ritual ding furnace + warm amber flame
    d.polygon([(256, 110), (308, 198), (276, 236), (236, 236), (204, 198)], fill=cinnabar, outline=gold_hi)
    d.polygon([(256, 148), (280, 202), (256, 228), (232, 202)], fill=gold_hi)
    d.rounded_rectangle([144, 228, 368, 336], radius=40, fill=(134, 114, 72, 252), outline=gold_hi, width=10)
    d.line([(168, 272), (344, 272)], fill=jade, width=10)
    d.line([(186, 332), (168, 396)], fill=gold, width=20)
    d.line([(326, 332), (344, 396)], fill=gold, width=20)
    d.line([(256, 336), (256, 398)], fill=bronze, width=18)
    out["T_Icon_Map_Forge.png"] = _lanczos_down(im, 128, 128)

    # 6) T_Icon_Map_Boss (黑山血月兽首大印)
    im, d = _medallion((54, 16, 18), rim_col=(236, 186, 98, 255))
    # Outer imperial octagonal bronze crest + crimson blood moon + dark horned silhouette
    pts_oct = [(256 + math.cos(k * math.pi / 4 + math.pi / 8) * 212, 256 + math.sin(k * math.pi / 4 + math.pi / 8) * 212) for k in range(8)]
    d.line(pts_oct + [pts_oct[0]], fill=(224, 78, 52, 235), width=10)
    d.ellipse([136, 110, 376, 350], fill=(154, 34, 28, 230), outline=gold, width=6)
    # Sweeping Black Mountain demon horns & crown
    d.polygon([(156, 210), (96, 112), (186, 168), (218, 126), (256, 174), (294, 126), (326, 168), (416, 112), (356, 210), (332, 348), (256, 404), (180, 348)], fill=(28, 14, 16, 250), outline=gold_hi)
    d.line([(156, 210), (96, 112), (186, 168), (218, 126), (256, 174), (294, 126), (326, 168), (416, 112), (356, 210)], fill=gold_hi, width=8)
    d.polygon([(184, 242), (242, 260), (196, 284)], fill=(238, 188, 92, 255))
    d.polygon([(328, 242), (270, 260), (316, 284)], fill=(238, 188, 92, 255))
    d.polygon([(236, 326), (256, 368), (276, 326)], fill=cinnabar, outline=gold_hi)
    out["T_Icon_Map_Boss.png"] = _lanczos_down(im, 128, 128)

    # 7) T_UI_Map_NodeRing_Active (Hollow dual cinnabar-gold breathing halo, center 100% transparent!)
    S = 512
    c = S * 0.5
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    r = np.sqrt(((xx - c) / c) ** 2 + ((yy - c) / c) ** 2)
    ring_out = np.exp(-((r - 0.84) / 0.085) ** 2)
    ring_in = np.exp(-((r - 0.72) / 0.045) ** 2)
    halo = np.clip(ring_out * 0.88 + ring_in * 0.96, 0.0, 1.0)
    halo = np.where(r < 0.62, 0.0, halo)
    red = np.clip(226.0 * ring_out + 246.0 * ring_in, 0, 255)
    grn = np.clip(112.0 * ring_out + 206.0 * ring_in, 0, 255)
    blu = np.clip(48.0 * ring_out + 106.0 * ring_in, 0, 255)
    alp = np.clip(halo * 245.0, 0, 255)
    ring_act = Image.fromarray(np.stack([red, grn, blu, alp], axis=-1).astype(np.uint8), "RGBA")
    da = ImageDraw.Draw(ring_act, "RGBA")
    for k in range(4):
        a = k * math.pi / 2.0
        px, py = c + math.cos(a) * (c * 0.84), c + math.sin(a) * (c * 0.84)
        da.polygon([(px, py - 18), (px + 18, py), (px, py + 18), (px - 18, py)], fill=gold_hi, outline=cinnabar)
    out["T_UI_Map_NodeRing_Active.png"] = _lanczos_down(ring_act, 256, 256)

    # 8) T_UI_Map_NodeRing_Cleared (Hollow tarnished-gold ink check ring, center 100% transparent!)
    ring_clr = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dc = ImageDraw.Draw(ring_clr, "RGBA")
    dc.ellipse([48, 48, S - 48, S - 48], outline=(176, 148, 86, 220), width=12)
    dc.ellipse([66, 66, S - 66, S - 66], outline=(128, 106, 62, 140), width=4)
    # Small cinnabar-gold cleared checkmark seal at top-right rim
    bx, by = int(S * 0.78), int(S * 0.22)
    dc.ellipse([bx - 56, by - 56, bx + 56, by + 56], fill=(154, 46, 36, 244), outline=gold_hi, width=8)
    dc.line([(bx - 26, by + 2), (bx - 6, by + 24), (bx + 28, by - 22)], fill=ivory, width=13)
    out["T_UI_Map_NodeRing_Cleared.png"] = _lanczos_down(ring_clr, 256, 256)

    return out


def _try_recraft_icon(prompt: str, api_key: str, target_size: int = 128) -> Image.Image | None:
    """Optional Recraft V4 API icon fetch (only invoked when --provider recraft and RECRAFT_API_KEY set)."""
    if not api_key:
        return None
    payload = json.dumps({
        "prompt": prompt,
        "style": "vector_illustration",
        "size": "1024x1024",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://external.api.recraft.ai/v1/images/generations",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        url = data.get("data", [{}])[0].get("url")
        if not url:
            return None
        with urllib.request.urlopen(url, timeout=30) as img_resp:
            im = Image.open(io.BytesIO(img_resp.read())).convert("RGBA")
        return _lanczos_down(im, target_size, target_size)
    except Exception as exc:
        print(f"[WARN] Recraft icon fetch failed ({type(exc).__name__}); falling back to studio_procedural.")
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Bake 4x supersampled Song-Dynasty StudioInk UI atlas.")
    parser.add_argument(
        "--provider",
        choices=("studio_procedural", "recraft"),
        default="studio_procedural",
        help="Texture synthesis provider (default: studio_procedural; optional: recraft via RECRAFT_API_KEY).",
    )
    args = parser.parse_args()

    recraft_key = os.environ.get("RECRAFT_API_KEY", "").strip()
    use_recraft = False
    if args.provider == "recraft":
        if recraft_key:
            use_recraft = True
            print("[INFO] Provider=recraft enabled via RECRAFT_API_KEY (icons upgraded via Recraft API with fallback).")
        else:
            print("[WARN] --provider recraft requested, but RECRAFT_API_KEY is empty; falling back to studio_procedural.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Image.Image] = {}

    for el in ("Metal", "Wood", "Water", "Fire", "Earth"):
        outputs[f"T_CardFrame_{el}.png"] = make_card_frame(el)
    outputs["T_CardArt_FeatherMask.png"] = make_card_art_feather_mask()

    astro, node_glow = make_wuxing_astrolabe()
    outputs["T_UI_WuXing_Astrolabe_Base.png"] = astro
    outputs["T_UI_WuXing_NodeGlow.png"] = node_glow

    outputs["T_UI_TopBar_InkFade.png"] = make_topbar_ink_fade()
    outputs["T_UI_EnemyPlaque_Scroll.png"] = make_enemy_plaque_scroll()
    outputs["T_UI_Bar_HP_Fill.png"] = make_glossy_bar_fill((218, 72, 52), (144, 34, 24))
    outputs["T_UI_Bar_Shield_Fill.png"] = make_glossy_bar_fill((88, 198, 184), (36, 118, 114))
    outputs["T_UI_Btn_Lacquer_Idle.png"] = make_lacquer_button(384, 96, style="idle")
    outputs["T_UI_Btn_Lacquer_Hover.png"] = make_lacquer_button(384, 96, style="hover")
    outputs["T_UI_Btn_Lacquer_ReadyGlow.png"] = make_lacquer_button(384, 96, style="ready")
    outputs["T_UI_Btn_Lacquer_Disabled.png"] = make_lacquer_button(384, 96, style="disabled")
    outputs["T_UI_Btn_EndTurn_Seal.png"] = make_lacquer_button(384, 112, style="crimson")
    outputs["T_UI_Keycap_BronzeSeal.png"] = make_keycap_bronze_seal()
    outputs["T_UI_Energy_Orb_Sculpted.png"] = make_sculpted_energy_orb()
    outputs["T_UI_Tooltip_Scroll.png"] = make_tooltip_scroll()

    stele_bg, slot_sock, slot_lock = make_sword_totem_assets()
    outputs["T_UI_SwordTotem_Backdrop.png"] = stele_bg
    outputs["T_UI_SwordSlot_Socket.png"] = slot_sock
    outputs["T_UI_SwordSlot_LockedSeal.png"] = slot_lock
    outputs.update(make_tactical_skill_icons())

    recraft_prompts = {
        "T_Icon_Attack_Sword.png": "Song dynasty gilded bronze Chinese jian sword game icon, transparent background",
        "T_Icon_Shield_Buckler.png": "Song dynasty octagonal jade and bronze bagua shield icon, transparent background",
        "T_Icon_Draw_Scroll.png": "Ancient Chinese bamboo scroll game icon, gilded bronze rollers, transparent background",
        "T_Icon_Burn_Flame.png": "Chinese cinnabar ink flame game icon, gold core, transparent background",
    }
    icon_builders = {
        "T_Icon_Attack_Sword.png": make_icon_sword,
        "T_Icon_Shield_Buckler.png": make_icon_shield,
        "T_Icon_Draw_Scroll.png": make_icon_scroll,
        "T_Icon_Burn_Flame.png": make_icon_flame,
    }
    for fname, fn in icon_builders.items():
        im = _try_recraft_icon(recraft_prompts[fname], recraft_key, 128) if use_recraft else None
        outputs[fname] = im if im is not None else fn()

    outputs["T_Icon_Poise_Full.png"] = make_icon_poise(True)
    outputs["T_Icon_Poise_Broken.png"] = make_icon_poise(False)
    outputs["T_Icon_Relic_Socket.png"] = make_icon_relic_socket()

    vfx_a, vfx_b = make_water_tidal_vfx()
    outputs["T_VFX_Water_TidalArc_A.png"] = vfx_a
    outputs["T_VFX_Water_TidalArc_B.png"] = vfx_b
    outputs["T_VFX_Metal_CrossSlash.png"] = make_vfx_metal_cross_slash()
    outputs["T_VFX_Fire_InkPillar.png"] = make_vfx_fire_ink_pillar()
    outputs["T_VFX_Wood_JadeVines.png"] = make_vfx_wood_jade_vines()
    outputs["T_VFX_Earth_BaguaWall.png"] = make_vfx_earth_bagua_wall()
    outputs["T_VFX_Ultimate_InkFlash.png"] = make_vfx_ultimate_ink_flash()
    outputs["T_UI_Map_ScrollBackdrop.png"] = make_map_scroll_backdrop()
    outputs.update(make_map_node_icons_and_rings())

    for fname, im in outputs.items():
        dst = OUT_DIR / fname
        im.save(dst, "PNG")
        print(f"Baked {fname:32s} {im.size[0]:4d}x{im.size[1]:<4d} ({dst.stat().st_size} bytes)")
    print(f"TOTAL_BAKED={len(outputs)} PROVIDER={'recraft' if use_recraft else 'studio_procedural'}")


if __name__ == "__main__":
    main()
