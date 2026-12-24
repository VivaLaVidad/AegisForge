"""Generate Song-dynasty Dark Ink & Matte Gilded UI texture pack for AegisForge Phase D3.

Outputs 6 clean RGBA PNGs to `ue5_rift_echoes/RawAssets/UI/InkStyle/`:
- T_InkPanel_Dark.png     (512x256 dark xuan-paper ink panel + matte bronze frame + corner frets)
- T_InkBtn_Idle.png       (384x96 matte bronze dark-ink button)
- T_InkBtn_Accent.png     (384x96 warm-gold inner-glow active/hover button)
- T_InkBtn_Crimson.png    (384x112 deep cinnabar-lacquer primary CTA seal button)
- T_InkEnergy_Orb.png     (128x128 circular jade-teal & bronze gilded mana orb)
- T_InkTooltip_Scroll.png (512x256 dark xuan-paper scroll tooltip panel)
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "InkStyle"


def _paper_noise(h: int, w: int, seed: int, strength: float = 5.5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    fine = rng.normal(0.0, strength, size=(h, w))
    # Subtle horizontal brush fibers
    row_grain = rng.normal(0.0, strength * 0.45, size=(h, 1))
    return fine + row_grain


def _rounded_mask(w: int, h: int, radius: int) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    return np.asarray(m, dtype=np.float32) / 255.0


def _draw_corner_frets(draw: ImageDraw.ImageDraw, w: int, h: int, pad: int, arm: int, col: tuple[int, int, int, int], width: int = 2) -> None:
    # Minimalist Song-dynasty corner brackets (回纹折角)
    # Top-left
    draw.line([(pad, pad + arm), (pad, pad), (pad + arm, pad)], fill=col, width=width)
    draw.line([(pad + 5, pad + arm - 5), (pad + 5, pad + 5), (pad + arm - 5, pad + 5)], fill=(col[0], col[1], col[2], int(col[3] * 0.55)), width=1)
    # Top-right
    draw.line([(w - 1 - pad - arm, pad), (w - 1 - pad, pad), (w - 1 - pad, pad + arm)], fill=col, width=width)
    draw.line([(w - 1 - pad - arm + 5, pad + 5), (w - 1 - pad - 5, pad + 5), (w - 1 - pad - 5, pad + arm - 5)], fill=(col[0], col[1], col[2], int(col[3] * 0.55)), width=1)
    # Bottom-left
    draw.line([(pad, h - 1 - pad - arm), (pad, h - 1 - pad), (pad + arm, h - 1 - pad)], fill=col, width=width)
    draw.line([(pad + 5, h - 1 - pad - arm + 5), (pad + 5, h - 1 - pad - 5), (pad + arm - 5, h - 1 - pad - 5)], fill=(col[0], col[1], col[2], int(col[3] * 0.55)), width=1)
    # Bottom-right
    draw.line([(w - 1 - pad - arm, h - 1 - pad), (w - 1 - pad, h - 1 - pad), (w - 1 - pad, h - 1 - pad - arm)], fill=col, width=width)
    draw.line([(w - 1 - pad - arm + 5, h - 1 - pad - 5), (w - 1 - pad - 5, h - 1 - pad - 5), (w - 1 - pad - 5, h - 1 - pad - arm + 5)], fill=(col[0], col[1], col[2], int(col[3] * 0.55)), width=1)


def make_ink_rect(
    w: int,
    h: int,
    *,
    base_rgb: tuple[int, int, int],
    alpha: int,
    border_rgb: tuple[int, int, int],
    border_alpha: int,
    glow_rgb: tuple[int, int, int] | None = None,
    glow_strength: float = 0.0,
    radius: int = 8,
    seed: int = 42,
    scroll_ends: bool = False,
) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1.0, w - 1)) * 2.0 - 1.0
    ny = (yy / max(1.0, h - 1)) * 2.0 - 1.0
    # Subtle vertical lacquer gradient (slightly lighter at top edge)
    v_grad = (1.0 - (yy / max(1.0, h - 1))) * 9.0 - 4.0
    noise = _paper_noise(h, w, seed=seed, strength=4.2)

    r = np.full((h, w), float(base_rgb[0]), dtype=np.float32) + v_grad + noise
    g = np.full((h, w), float(base_rgb[1]), dtype=np.float32) + v_grad + noise
    b = np.full((h, w), float(base_rgb[2]), dtype=np.float32) + v_grad + noise

    if glow_rgb is not None and glow_strength > 0.0:
        # Soft inner perimeter warm halo
        edge_dist = np.minimum(np.minimum(xx, w - 1 - xx), np.minimum(yy, h - 1 - yy))
        glow_band = np.exp(-edge_dist / max(8.0, min(w, h) * 0.14)) * glow_strength
        r += (glow_rgb[0] - r) * glow_band
        g += (glow_rgb[1] - g) * glow_band
        b += (glow_rgb[2] - b) * glow_band

    mask = _rounded_mask(w, h, radius)
    a = np.clip(mask * float(alpha), 0.0, 255.0)
    rgba = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255), a], axis=-1).astype(np.uint8)
    img = Image.fromarray(rgba, mode="RGBA")
    draw = ImageDraw.Draw(img, "RGBA")

    # Outer crisp bronze frame + subtle inner hairline
    draw.rounded_rectangle(
        [1, 1, w - 2, h - 2],
        radius=max(2, radius - 1),
        outline=(border_rgb[0], border_rgb[1], border_rgb[2], border_alpha),
        width=2,
    )
    draw.rounded_rectangle(
        [4, 4, w - 5, h - 5],
        radius=max(1, radius - 3),
        outline=(border_rgb[0], border_rgb[1], border_rgb[2], int(border_alpha * 0.35)),
        width=1,
    )
    _draw_corner_frets(draw, w, h, pad=6, arm=min(18, h // 4), col=(border_rgb[0], border_rgb[1], border_rgb[2], min(255, int(border_alpha * 1.15))), width=2)

    if scroll_ends:
        # Subtle gilded left/right scroll end bars
        bar_col = (border_rgb[0], border_rgb[1], border_rgb[2], min(255, int(border_alpha * 1.1)))
        draw.rectangle([2, 10, 6, h - 11], fill=bar_col)
        draw.rectangle([w - 7, 10, w - 3, h - 11], fill=bar_col)
    return img


def make_energy_orb(size: int = 128) -> Image.Image:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    cx = cy = (size - 1) * 0.5
    dx = (xx - cx) / (size * 0.5)
    dy = (yy - cy) / (size * 0.5)
    dist = np.sqrt(dx * dx + dy * dy)

    rgba = np.zeros((size, size, 4), dtype=np.float32)
    # Soft outer dark drop shadow
    shadow = np.clip((1.0 - dist) * 6.0, 0.0, 1.0)
    # Matte bronze outer rim (0.82 .. 0.94)
    outer_rim = np.exp(-((dist - 0.87) / 0.055) ** 2)
    # Jade-teal inner luminous orb (0.0 .. 0.80)
    inner_mask = np.clip((0.81 - dist) * 14.0, 0.0, 1.0)
    # Off-center jade specular highlight
    spec = np.exp(-((dx + 0.24) ** 2 + (dy + 0.28) ** 2) / 0.16)
    center_glow = np.clip(1.0 - dist * 0.85, 0.0, 1.0)

    # Jade base: deep teal (#123B3A) -> bright jade (#3B9B8C) -> warm pale jade highlight
    jr = 18.0 + 46.0 * center_glow + 115.0 * spec
    jg = 58.0 + 104.0 * center_glow + 125.0 * spec
    jb = 58.0 + 92.0 * center_glow + 115.0 * spec

    # Bronze rim: #B89B5E -> highlight #E2C782
    br = 184.0 + 44.0 * np.clip(-dy * 0.6 + 0.4, 0.0, 1.0)
    bg = 155.0 + 40.0 * np.clip(-dy * 0.6 + 0.4, 0.0, 1.0)
    bb = 94.0 + 28.0 * np.clip(-dy * 0.6 + 0.4, 0.0, 1.0)

    r = jr * inner_mask + br * outer_rim * (1.0 - inner_mask * 0.65)
    g = jg * inner_mask + bg * outer_rim * (1.0 - inner_mask * 0.65)
    b = jb * inner_mask + bb * outer_rim * (1.0 - inner_mask * 0.65)
    a = np.clip(np.maximum(inner_mask * 246.0, outer_rim * 255.0), 0.0, 255.0)
    a = np.maximum(a, shadow * 90.0 * (dist < 0.98))

    rgba[..., 0] = np.clip(r, 0, 255)
    rgba[..., 1] = np.clip(g, 0, 255)
    rgba[..., 2] = np.clip(b, 0, 255)
    rgba[..., 3] = np.clip(a, 0, 255)

    img = Image.fromarray(rgba.astype(np.uint8), mode="RGBA")
    draw = ImageDraw.Draw(img, "RGBA")
    # 8 subtle Bagua compass dots on the bronze rim
    rad_dots = size * 0.435
    for k in range(8):
        ang = k * math.pi / 4.0
        px = cx + math.cos(ang) * rad_dots
        py = cy + math.sin(ang) * rad_dots
        draw.ellipse([px - 2.2, py - 2.2, px + 2.2, py + 2.2], fill=(242, 224, 174, 235))
    return img


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    specs = {
        "T_InkPanel_Dark.png": make_ink_rect(
            512, 256,
            base_rgb=(14, 17, 21), alpha=224,
            border_rgb=(184, 155, 94), border_alpha=155,
            radius=10, seed=101,
        ),
        "T_InkBtn_Idle.png": make_ink_rect(
            384, 96,
            base_rgb=(16, 19, 24), alpha=224,
            border_rgb=(184, 155, 94), border_alpha=140,
            radius=8, seed=102,
        ),
        "T_InkBtn_Accent.png": make_ink_rect(
            384, 96,
            base_rgb=(26, 25, 22), alpha=236,
            border_rgb=(212, 175, 55), border_alpha=230,
            glow_rgb=(212, 175, 55), glow_strength=0.26,
            radius=8, seed=103,
        ),
        "T_InkBtn_Crimson.png": make_ink_rect(
            384, 112,
            base_rgb=(96, 28, 22), alpha=242,
            border_rgb=(212, 175, 55), border_alpha=235,
            glow_rgb=(200, 75, 49), glow_strength=0.24,
            radius=9, seed=104,
        ),
        "T_InkEnergy_Orb.png": make_energy_orb(128),
        "T_InkTooltip_Scroll.png": make_ink_rect(
            512, 256,
            base_rgb=(15, 17, 21), alpha=242,
            border_rgb=(184, 155, 94), border_alpha=195,
            glow_rgb=(184, 155, 94), glow_strength=0.10,
            radius=8, seed=106, scroll_ends=True,
        ),
    }
    for fname, img in specs.items():
        dst = OUT_DIR / fname
        img.save(dst, "PNG")
        print(f"Generated {dst} ({img.size[0]}x{img.size[1]}, {dst.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
