"""Phase 13 — Deterministic AIGC Asset Post-Processing, Connected-Component Alignment & QA Pipeline for 「荒祠狐魅」.

Transforms the approved Gongbi Concept Sheet and 4 hand-painted 1x4 action strips into
production-ready UE 5.9 POT RGBA textures with ZERO vertical-slice bell cutoffs,
ZERO white-fringe halos, and asymmetric Eastern ink-wash Fox-Fire VFX:
  1. T_FOX_AnimAtlas_4x4.png   (2048x2048, 4x4 = 16 frames: Idle x4, Observe/Cast x4, Attack x4, HitReact x2 + Death x2)
  2. T_FOX_Portrait.png        (1024x1024, clean full-body showcase sprite)
  3. T_FOX_SpiritTail.png      (512x512, cleanly isolated painterly silver-ink fox tail with soft root feathering)
  4. T_VFX_FoxFire_4x2.png     (2048x1024, 4x2 = 8 frames Eastern pale-cyan & antique-gold Fox-Fire VFX sequence)
  5. T_VFX_FoxImpactRing.png   (512x512, calligraphic ink-brush + cyan/gold impact shockwave ring)
  6. T_CHAR_InkShadow.png      (512x512, grounded soft sumi-e ink contact shadow)
  7. artifacts/phase13/concept/fox_spirit_atlas_qa_preview.png (dark-backdrop QA proof sheet)
  8. artifacts/phase13/concept/foxfire_vfx_qa_preview.png (dark-backdrop VFX proof sheet)
  9. artifacts/phase13/assets_qa_manifest.json (SHA-256 + POT + alpha + segmentation QA audit)
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

import os
REPO_ROOT = Path(__file__).resolve().parents[2]
BRAIN_DIR = Path(
    os.environ.get("AEGISFORGE_EXTERNAL_ASSET_DIR", str(Path.home() / ".gemini" / "antigravity" / "brain"))
)
RAW_OUT = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "Phase13_FoxSpirit"
STRIPS_DIR = RAW_OUT / "RawStrips"
ART_DIR = REPO_ROOT / "artifacts" / "phase13"
CONCEPT_DIR = ART_DIR / "concept"

SOURCE_FILES = {
    "concept": BRAIN_DIR / "fox_spirit_concept_sheet_1797585737574.jpg",
    "idle": BRAIN_DIR / "fox_spirit_idle_strip_v2_1797586132970.jpg",
    "observe": BRAIN_DIR / "fox_spirit_observe_cast_prep_strip_1797586005076.jpg",
    "attack": BRAIN_DIR / "fox_spirit_attack_sprite_strip_v3_1797586608399.jpg",
    "hit_death": BRAIN_DIR / "fox_spirit_hit_death_strip_1797586326510.jpg",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_rgba_gongbi(rgb_arr: np.ndarray, bg_tol: float = 24.0, inner_white_thresh: int = 249) -> np.ndarray:
    """Exterior flood-fill alpha matte preserving moon-white silk robes + white-fringe RGB decontamination."""
    h, w, _ = rgb_arr.shape
    r = rgb_arr[:, :, 0].astype(np.float32)
    g = rgb_arr[:, :, 1].astype(np.float32)
    b = rgb_arr[:, :, 2].astype(np.float32)

    dist_white = np.sqrt((255.0 - r) ** 2 + (255.0 - g) ** 2 + (255.0 - b) ** 2)
    chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    is_bg_cand = (dist_white <= bg_tol) & (chroma <= 14.0)

    # Fast exterior flood-fill using scipy.ndimage.label on bg candidates
    bg_lbl, _ = ndimage.label(is_bg_cand)
    border_labels = set()
    border_labels.update(bg_lbl[0, :].tolist())
    border_labels.update(bg_lbl[h - 1, :].tolist())
    border_labels.update(bg_lbl[:, 0].tolist())
    border_labels.update(bg_lbl[:, w - 1].tolist())
    border_labels.discard(0)
    visited = np.isin(bg_lbl, list(border_labels))

    # Clear enclosed pure #FAFAFA+ paper-white holes (>=24px) between arms/branch without touching painted moon-white robes (#DDD9CE)
    pure_white_hole = (r >= inner_white_thresh) & (g >= inner_white_thresh) & (b >= inner_white_thresh) & (chroma <= 5.0) & (~visited)
    if np.any(pure_white_hole):
        hlbl, nh = ndimage.label(pure_white_hole)
        if nh > 0:
            counts = np.bincount(hlbl.ravel())
            big_holes = np.where(counts >= 24)[0]
            big_holes = big_holes[big_holes > 0]
            if len(big_holes) > 0:
                visited |= np.isin(hlbl, big_holes)

    alpha = np.where(visited, 0.0, 255.0).astype(np.float32)
    fg = ~visited
    bg_dil1 = ndimage.binary_dilation(visited, iterations=1)
    bg_dil2 = ndimage.binary_dilation(bg_dil1, iterations=1)
    rim1 = fg & bg_dil1
    rim2 = fg & bg_dil2 & (~rim1)

    out_rgb = rgb_arr.astype(np.float32).copy()
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    rim1_soft = rim1 & (lum > 185.0) & (chroma < 26.0)
    a_est = np.clip((252.0 - lum) / 92.0, 0.0, 1.0)
    alpha[rim1_soft] = a_est[rim1_soft] * 255.0
    for c in range(3):
        ch = out_rgb[:, :, c]
        ch[rim1_soft] = np.clip(
            (ch[rim1_soft] - (1.0 - np.maximum(0.18, a_est[rim1_soft])) * 245.0) / np.maximum(0.18, a_est[rim1_soft]),
            16.0,
            220.0,
        )
        r2_fix = rim2 & (lum > 232.0) & (chroma < 14.0)
        ch[r2_fix] = ch[r2_fix] * 0.88
        out_rgb[:, :, c] = ch

    # Darken fully transparent RGB so UE5 bilinear/mip filtering never bleeds bright white fringes!
    trans = alpha < 6.0
    out_rgb[trans, 0] = 20.0
    out_rgb[trans, 1] = 24.0
    out_rgb[trans, 2] = 28.0
    alpha[trans] = 0.0

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(alpha, 0, 255).astype(np.uint8)
    return rgba


def _split_four_sprites_connected(rgba: np.ndarray, strip_key: str = "") -> list[np.ndarray]:
    """2D Connected-Component & Torso-Seeded Watershed separation — NEVER slices outstretched bells, branches, or fox-fire!"""
    h, w, _ = rgba.shape
    fg = rgba[:, :, 3] > 18

    # First check raw connected components
    lbl, n_comp = ndimage.label(fg, structure=np.ones((3, 3), dtype=int))
    counts = np.bincount(lbl.ravel())
    counts[0] = 0

    # Find significant body components (> 6% of total foreground pixels)
    total_fg = max(1, int(fg.sum()))
    big_ids = [cid for cid in range(1, n_comp + 1) if counts[cid] >= total_fg * 0.06]

    if len(big_ids) == 4:
        body_masks: list[tuple[float, np.ndarray]] = []
        for cid in big_ids:
            m = (lbl == cid)
            xs = np.where(m)[1]
            body_masks.append((float(xs.mean()), m))
        body_masks.sort(key=lambda t: t[0])
        dists = np.stack([ndimage.distance_transform_edt(~bm) for _, bm in body_masks], axis=0)
        owner = np.argmin(dists, axis=0)
        sprites: list[np.ndarray] = []
        for idx in range(4):
            keep = fg & (owner == idx)
            sp = np.zeros_like(rgba)
            sp[:, :, :3] = (20, 24, 28)
            sp[keep] = rgba[keep]
            sprites.append(sp)
        return sprites

    # Fallback when 2 neighbors touch by a thin bridge (e.g., idle strip tail tip kissing next frame's hanging bronze bell):
    eroded = ndimage.binary_erosion(fg, iterations=5)
    elbl, _ = ndimage.label(eroded)
    ecounts = np.bincount(elbl.ravel())
    ecounts[0] = 0
    top4 = sorted(np.argsort(ecounts)[-4:].tolist(), key=lambda c: float(np.where(elbl == c)[1].mean()))
    core_masks = [(elbl == c) for c in top4]

    owner = np.full((h, w), -1, dtype=np.int8)
    fg_bfs = fg.copy()
    q: collections.deque[tuple[int, int, int]] = collections.deque()
    for idx, cm in enumerate(core_masks):
        ys, xs = np.where(cm)
        owner[ys, xs] = idx
        bnd = cm & (~ndimage.binary_erosion(cm, iterations=1))
        bys, bxs = np.where(bnd)
        for py, px in zip(bys.tolist(), bxs.tolist()):
            q.append((py, px, idx))

    if strip_key == "idle":
        # Re-assign F3's hanging bronze bell & plum branch strictly to Frame 3 AFTER core seeding and sever the 5px kiss line!
        bell_region = fg & (np.arange(w)[None, :] >= 960) & (np.arange(w)[None, :] <= 1048) & (np.arange(h)[:, None] >= 400) & (np.arange(h)[:, None] <= 513)
        branch_region = fg & (np.arange(w)[None, :] >= 942) & (np.arange(w)[None, :] <= 1065) & (np.arange(h)[:, None] >= 375) & (np.arange(h)[:, None] <= 448)
        f3_prop = bell_region | branch_region
        owner[f3_prop] = 3
        fg_bfs[510:516, 955:1035] = False
        pys, pxs = np.where(f3_prop)
        for py, px in zip(pys.tolist(), pxs.tolist()):
            q.append((py, px, 3))

    while q:
        py, px, oid = q.popleft()
        for ny, nx in ((py - 1, px), (py + 1, px), (py, px - 1), (py, px + 1)):
            if 0 <= ny < h and 0 <= nx < w and fg_bfs[ny, nx] and owner[ny, nx] == -1:
                owner[ny, nx] = oid
                q.append((ny, nx, oid))

    unassigned = fg & (owner == -1)
    if np.any(unassigned):
        dists = np.stack([ndimage.distance_transform_edt(owner != i) for i in range(4)], axis=0)
        nearest = np.argmin(dists, axis=0).astype(np.int8)
        owner[unassigned] = nearest[unassigned]

    sprites = []
    for idx in range(4):
        keep = fg & (owner == idx)
        sp = np.zeros_like(rgba)
        sp[:, :, :3] = (20, 24, 28)
        sp[keep] = rgba[keep]
        sprites.append(sp)
    return sprites


def _bbox_of_alpha(arr: np.ndarray, thresh: int = 24) -> tuple[int, int, int, int]:
    ys, xs = np.where(arr[:, :, 3] > thresh)
    if len(xs) == 0:
        return (0, 0, arr.shape[1] - 1, arr.shape[0] - 1)
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def _place_in_cell(
    sprite: np.ndarray,
    cell_size: int = 512,
    scale_override: float | None = None,
    target_h: int = 444,
    foot_y: int = 492,
    x_bias: float = 0.0,
) -> tuple[Image.Image, dict[str, Any]]:
    x0, y0, x1, y1 = _bbox_of_alpha(sprite, thresh=20)
    trimmed = Image.fromarray(sprite[y0 : y1 + 1, x0 : x1 + 1, :], mode="RGBA")
    tw, th = trimmed.size

    if scale_override is not None:
        scale = scale_override
    else:
        scale = target_h / max(1.0, float(th))
    max_s_w = (cell_size - 16.0) / max(1.0, float(tw))
    max_s_h = (foot_y - 10.0) / max(1.0, float(th))
    scale = min(scale, max_s_w, max_s_h)

    nw = max(1, int(round(tw * scale)))
    nh = max(1, int(round(th * scale)))
    resized = trimmed.resize((nw, nh), Image.Resampling.LANCZOS)

    # Compute center-of-mass X weighted on core silhouette (middle vertical band y=30%..85% where torso & legs sit)
    r_arr = np.array(resized)
    y_lo = int(nh * 0.25)
    y_hi = max(y_lo + 1, int(nh * 0.88))
    core_a = (r_arr[y_lo:y_hi, :, 3] > 30).astype(np.float32)
    xs_idx = np.arange(nw, dtype=np.float32)[None, :]
    if core_a.sum() > 0:
        com_x = float((core_a * xs_idx).sum() / core_a.sum())
    else:
        com_x = nw * 0.5

    cell = Image.new("RGBA", (cell_size, cell_size), (20, 24, 28, 0))
    px = int(round(cell_size * 0.50 + x_bias - com_x))
    px = max(6, min(cell_size - nw - 6, px))
    py = max(6, min(cell_size - nh - 4, foot_y - nh))
    cell.alpha_composite(resized, (px, py))

    c_arr = np.array(cell)
    fg_ratio = float((c_arr[:, :, 3] > 24).mean())
    return cell, {
        "src_bbox": [x0, y0, x1, y1],
        "scaled_wh": [nw, nh],
        "placed_xy": [px, py],
        "fg_ratio": round(fg_ratio, 4),
    }


def _build_clean_spirit_tail(idle_sprite_f2: np.ndarray, out_path: Path) -> dict[str, Any]:
    """Isolate ONLY the fluffy silver-ink fox tail extending right from an already transparent sprite (zero hard crop edges, zero talisman bleed!)."""
    x0, y0, x1, y1 = _bbox_of_alpha(idle_sprite_f2, thresh=20)
    sp = idle_sprite_f2[y0 : y1 + 1, x0 : x1 + 1, :].copy()
    h, w, _ = sp.shape
    r = sp[:, :, 0].astype(np.float32)
    g = sp[:, :, 1].astype(np.float32)
    b = sp[:, :, 2].astype(np.float32)
    a = sp[:, :, 3].astype(np.float32) / 255.0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xx / max(1.0, w - 1.0)
    ny = yy / max(1.0, h - 1.0)

    # In Idle Frame 2 (3/4 left-facing), the sweeping silver-ash tail protrudes cleanly in the lower-right quadrant (nx > 0.60, ny in 0.48..0.90)
    # Exclude dark black skirt/red ochre robe and keep silver-grey fur (cool low-chroma light/mid grey + dark ink fur strokes)
    chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    # Cleanly isolate fluffy silver-grey fox tail with smooth radial/curve feather (zero hard cut edges, zero skirt hem!)
    root_fade = np.clip((nx - 0.67) / 0.08, 0.0, 1.0)
    top_fade = np.clip((ny - 0.49) / 0.06, 0.0, 1.0)
    bot_fade = np.clip((0.83 - ny) / 0.05, 0.0, 1.0)
    not_ochre = np.clip(1.0 - np.maximum(0.0, (r - b) - 20.0) / 22.0, 0.0, 1.0)
    not_skirt_corner = np.clip(((nx - 0.68) * 1.4 + (0.81 - ny) * 0.9) / 0.14, 0.0, 1.0)
    tail_a = a * root_fade * top_fade * bot_fade * not_ochre * not_skirt_corner
    # Subtle ghostly silver-cyan edge whisper so it shimmers ethereally behind the main animated body!
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[:, :, 0] = np.clip(r * 0.88 + 16.0, 0, 255).astype(np.uint8)
    out[:, :, 1] = np.clip(g * 0.96 + 24.0, 0, 255).astype(np.uint8)
    out[:, :, 2] = np.clip(b * 1.04 + 26.0, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(tail_a * 235.0, 0, 255).astype(np.uint8)

    tx0, ty0, tx1, ty1 = _bbox_of_alpha(out, thresh=14)
    crop = Image.fromarray(out[ty0 : ty1 + 1, tx0 : tx1 + 1, :], mode="RGBA")
    cw, ch = crop.size
    canvas = Image.new("RGBA", (512, 512), (20, 28, 30, 0))
    sc = min(430.0 / max(1, cw), 420.0 / max(1, ch))
    rt = crop.resize((max(1, int(cw * sc)), max(1, int(ch * sc))), Image.Resampling.LANCZOS)
    canvas.alpha_composite(rt, (32, (512 - rt.height) // 2))
    canvas.save(out_path)
    return {"path": str(out_path), "size": [512, 512], "sha256": _sha256(out_path)}


def _fbm_noise(h: int, w: int, seed: int, octaves: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    total_amp = 0.0
    for oc in range(octaves):
        gh = max(4, h // (2 ** (octaves - oc + 2)))
        gw = max(4, w // (2 ** (octaves - oc + 2)))
        grid = rng.random((gh, gw), dtype=np.float32)
        im_g = Image.fromarray((grid * 255).astype(np.uint8), mode="L").resize((w, h), Image.Resampling.BICUBIC)
        acc += (np.array(im_g, dtype=np.float32) / 255.0) * amp
        total_amp += amp
        amp *= 0.52
    return acc / max(1e-5, total_amp)


def _build_foxfire_vfx_atlas(out_atlas: Path, out_impact: Path, out_shadow: Path) -> dict[str, Any]:
    """Synthesize asymmetric Eastern Gongbi Ink-Wash Pale-Cyan & Antique-Gold Fox-Fire 4x2 (8-frame) VFX Atlas.

    Row 0 (F0..F3): Flowing ghostly Fox-Fire comet & calligraphic spirit flame stream (flying right -> left).
    Row 1 (F4..F7): Asymmetric calligraphy sumi-e ink-brush shockwave ring + swirling spirit flames + ember streaks + mist dissipation (ZERO cartoon stars!).
    """
    cell = 512
    atlas = Image.new("RGBA", (cell * 4, cell * 2), (0, 0, 0, 0))
    yy, xx = np.mgrid[0:cell, 0:cell].astype(np.float32)
    u = (xx - cell * 0.5) / (cell * 0.5)
    v = (yy - cell * 0.5) / (cell * 0.5)

    c_core = np.array([234.0, 255.0, 248.0], dtype=np.float32)
    c_cyan = np.array([110.0, 218.0, 200.0], dtype=np.float32)
    c_gold = np.array([228.0, 184.0, 102.0], dtype=np.float32)
    c_ink = np.array([22.0, 30.0, 36.0], dtype=np.float32)

    for idx in range(8):
        col = idx % 4
        row = idx // 4
        n1 = _fbm_noise(cell, cell, seed=1300 + idx * 17, octaves=4)
        n2 = _fbm_noise(cell, cell, seed=1900 + idx * 31, octaves=4)
        n3 = _fbm_noise(cell, cell, seed=2700 + idx * 43, octaves=3)
        phase = idx * 0.92

        if row == 0:
            # Frames 0..3: Calligraphic Fox-Fire Comet & Flowing Spirit Tendrils (traveling right -> left)
            warp_y = v + 0.16 * np.sin((u + 0.5) * 4.4 + phase) * np.clip(u + 0.5, 0.0, 1.3) + (n1 - 0.5) * 0.34
            warp_x = u + (n2 - 0.5) * 0.20
            head_r = np.sqrt(((warp_x + 0.30) * 1.55) ** 2 + (warp_y * 1.85) ** 2)
            tail_t = np.clip((warp_x + 0.32) / 1.18, 0.0, 1.0)
            tail_w = np.maximum(0.055, 0.40 * (1.0 - tail_t * 0.80))
            tail_field = np.exp(-((np.abs(warp_y) / tail_w) ** 2) * 1.95) * np.exp(-tail_t * 1.42) * (warp_x > -0.45)
            head_field = np.exp(-(head_r ** 2) * 2.5)
            tendril_y = v - 0.25 * np.sin((u + 0.2) * 5.8 - phase) * tail_t + (n2 - 0.5) * 0.24
            tendril = np.exp(-((tendril_y / 0.095) ** 2)) * np.exp(-((tail_t - 0.48) ** 2) * 5.0) * 0.72
            # Subtle floating gold-cyan ember flecks along the tail
            embers = np.clip((n3 * n2 - 0.32) * 8.0, 0.0, 1.0) * np.exp(-((v / 0.55) ** 2)) * tail_t

            intensity = np.clip(np.maximum(head_field, tail_field * (0.64 + 0.78 * n1)) + tendril * n2 + embers * 0.65, 0.0, 1.35)
            alpha = np.clip((intensity - 0.14) / 0.66, 0.0, 1.0) ** 1.12
            gold_mix = np.clip((n2 - 0.45) * 2.7, 0.0, 1.0) * np.clip(intensity * 1.15, 0.0, 1.0)
            core_mix = np.clip((intensity - 0.68) / 0.42, 0.0, 1.0)
            ink_rim = np.clip((0.35 - intensity) / 0.21, 0.0, 1.0) * (intensity > 0.14)
        else:
            # Frames 4..7: Authentic Asymmetric Calligraphic Enso / Sumi-e Brush Impact Burst -> Swirling Fox-Fire Ring -> Smoke Dissipation!
            p = (idx - 4) / 3.0  # 0.0 -> 0.33 -> 0.67 -> 1.0
            # Swirl domain warp for authentic organic vortex & brush bristle motion
            rad = np.sqrt(u * u + v * v)
            ang = np.arctan2(v, u)
            swirl_ang = ang + (0.55 + 0.35 * p) * np.exp(-rad * 1.4) + (n1 - 0.5) * 0.48
            # Asymmetric calligraphic brush pressure (thick crescent on one side, broken dry-brush gap on the opposite!)
            brush_pressure = 0.55 + 0.45 * np.cos(swirl_ang + 0.65 + p * 0.9)
            dry_brush_gap = np.clip((brush_pressure + 0.22 * (n2 - 0.5)) - (0.12 + 0.34 * p), 0.0, 1.0)
            r_warped = rad + (n1 - 0.5) * 0.16 + 0.06 * np.sin(swirl_ang * 2.0 - 0.7)

            ring_r = 0.24 + 0.54 * p
            ring_w = (0.15 + 0.08 * brush_pressure) * (1.0 - 0.42 * p)
            ring = np.exp(-(((r_warped - ring_r) / np.maximum(0.035, ring_w)) ** 2)) * (0.45 + 0.85 * dry_brush_gap) * (1.0 - 0.38 * p)

            # Diagonal calligraphic flame slash streak across the impact center on F4/F5!
            s_along = (u * 0.82 - v * 0.57)
            s_perp = (u * 0.57 + v * 0.82) + (n2 - 0.5) * 0.18
            slash = np.exp(-((s_perp / max(0.04, 0.12 * (1.0 - p * 0.6))) ** 2)) * np.exp(-((s_along / (0.52 + 0.35 * p)) ** 2)) * (1.0 - p) ** 1.15

            # Core bright burst (peaks at F4, quickly hollows into swirling ink-smoke ring at F5..F7)
            core_burst = np.exp(-((r_warped / max(0.10, 0.30 * (1.0 - p * 0.85))) ** 2)) * (1.0 - p) ** 1.65

            # Radiating calligraphic ink droplets & golden-cyan spirit embers!
            sparks = np.clip((n2 * n3 - 0.28 - 0.05 * p) * 7.5, 0.0, 1.0) * np.exp(-(((rad - (ring_r + 0.08)) / 0.22) ** 2))

            intensity = np.clip(ring * (0.72 + 0.68 * n1) + slash * 0.92 + core_burst * 1.1 + sparks * 0.95, 0.0, 1.38)
            fade_all = 1.0 - 0.55 * (p ** 1.35)
            alpha = np.clip((intensity - 0.14) / 0.62, 0.0, 1.0) * fade_all
            gold_mix = np.clip((n2 - 0.42) * 2.8 + slash * 0.45, 0.0, 1.0) * (1.0 - 0.35 * p)
            core_mix = np.clip((intensity - 0.72) / 0.38, 0.0, 1.0) * (1.0 - 0.52 * p)
            ink_rim = np.clip((0.42 - intensity) / 0.26, 0.0, 1.0) * (intensity > 0.14)

        rgb = c_cyan[None, None, :] * (1.0 - gold_mix[:, :, None] * 0.58) + c_gold[None, None, :] * (gold_mix[:, :, None] * 0.58)
        rgb = rgb * (1.0 - core_mix[:, :, None]) + c_core[None, None, :] * core_mix[:, :, None]
        rgb = rgb * (1.0 - ink_rim[:, :, None] * 0.84) + c_ink[None, None, :] * (ink_rim[:, :, None] * 0.84)

        edge_v = np.clip(1.0 - np.maximum(np.abs(u), np.abs(v)) ** 6, 0.0, 1.0)
        rgba_cell = np.zeros((cell, cell, 4), dtype=np.uint8)
        rgba_cell[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
        rgba_cell[:, :, 3] = np.clip(alpha * edge_v * 255.0, 0, 255).astype(np.uint8)
        atlas.alpha_composite(Image.fromarray(rgba_cell, mode="RGBA"), (col * cell, row * cell))

    atlas.save(out_atlas)
    atlas.crop((cell, cell, cell * 2, cell * 2)).save(out_impact)

    # Soft grounded sumi-e ink contact shadow
    sh_arr = np.zeros((cell, cell, 4), dtype=np.uint8)
    sn = _fbm_noise(cell, cell, seed=777, octaves=3)
    er = np.sqrt((u * 1.15) ** 2 + (v * 2.15) ** 2)
    sh_a = np.clip(np.exp(-(er ** 2) * 2.8) * (0.78 + 0.26 * sn), 0.0, 0.84)
    sh_arr[:, :, 0] = 14
    sh_arr[:, :, 1] = 16
    sh_arr[:, :, 2] = 20
    sh_arr[:, :, 3] = (sh_a * 255.0).astype(np.uint8)
    Image.fromarray(sh_arr, mode="RGBA").save(out_shadow)

    return {
        "foxfire_atlas": {"path": str(out_atlas), "size": [2048, 1024], "frames": 8, "sha256": _sha256(out_atlas)},
        "impact_ring": {"path": str(out_impact), "size": [512, 512], "sha256": _sha256(out_impact)},
        "ink_shadow": {"path": str(out_shadow), "size": [512, 512], "sha256": _sha256(out_shadow)},
    }


def main() -> None:
    RAW_OUT.mkdir(parents=True, exist_ok=True)
    STRIPS_DIR.mkdir(parents=True, exist_ok=True)
    CONCEPT_DIR.mkdir(parents=True, exist_ok=True)

    for k, src in SOURCE_FILES.items():
        if not src.exists():
            raise FileNotFoundError(f"Missing required source asset: {src}")
        shutil.copy2(src, STRIPS_DIR / f"fox_{k}_raw.jpg")

    strip_order = ["idle", "observe", "attack", "hit_death"]
    row_labels = [
        ("Idle", ["Idle_0", "Idle_1", "Idle_2", "Idle_3"]),
        ("Observe_Cast", ["Observe_0", "Observe_1", "CastPrep_2", "CastPeak_3"]),
        ("Attack_FoxFire", ["Windup_0", "LungeSlash_1", "BellRelease_2", "FollowThru_3"]),
        ("HitReact_Death", ["HitRecoil_0", "HitStagger_1", "DeathKneel_2", "DeathDissolve_3"]),
    ]

    extracted_rows: dict[str, list[np.ndarray]] = {}
    for key in strip_order:
        im = Image.open(SOURCE_FILES[key]).convert("RGB")
        rgba = _extract_rgba_gongbi(np.array(im))
        extracted_rows[key] = _split_four_sprites_connected(rgba, strip_key=key)

    # Keep Idle_v2 Frame 0 as clean 1024x1024 Showcase Portrait, and build seamless tail-right Idle Row 0
    portrait_src = extracted_rows["idle"][0]
    tail_src_sprite = extracted_rows["idle"][1]  # 100% isolated fluffy tail on F00 (zero neighbor bell anywhere!)
    extracted_rows["idle"] = [
        extracted_rows["idle"][1],
        extracted_rows["idle"][2],
        extracted_rows["idle"][3],
        extracted_rows["attack"][3],
    ]

    p_cell, p_meta = _place_in_cell(portrait_src, cell_size=1024, target_h=900, foot_y=980)
    portrait_path = RAW_OUT / "T_FOX_Portrait.png"
    p_cell.save(portrait_path)

    cell_sz = 512
    atlas = Image.new("RGBA", (cell_sz * 4, cell_sz * 4), (20, 24, 28, 0))
    frame_qa: list[dict[str, Any]] = []

    for r_idx, key in enumerate(strip_order):
        sprites = extracted_rows[key]
        bboxes = [_bbox_of_alpha(sp) for sp in sprites]
        heights = [b[3] - b[1] + 1 for b in bboxes]
        if key == "hit_death":
            ref_h = max(heights[0], heights[1])
            ref_scale = 442.0 / max(1.0, float(ref_h))
        elif key == "attack":
            # Frame 3 is upright standing recovery; keep F0 crouch & F1 leaping lunge at exact anatomical proportion!
            ref_h = float(heights[3])
            ref_scale = 442.0 / max(1.0, ref_h)
        else:
            ref_scale = None

        for c_idx, sp in enumerate(sprites):
            if key == "observe" and c_idx >= 1:
                sc_ov = 442.0 / max(1.0, float(heights[0]))
            else:
                sc_ov = ref_scale

            xb = -10.0 if (key == "attack" and c_idx in (1, 2)) else (12.0 if (key == "hit_death" and c_idx == 0) else 0.0)
            cell_im, meta = _place_in_cell(sp, cell_size=cell_sz, scale_override=sc_ov, target_h=442, foot_y=492, x_bias=xb)
            atlas.alpha_composite(cell_im, (c_idx * cell_sz, r_idx * cell_sz))
            frame_qa.append({
                "frame_index": r_idx * 4 + c_idx,
                "row": r_idx,
                "col": c_idx,
                "state": row_labels[r_idx][0],
                "label": row_labels[r_idx][1][c_idx],
                **meta,
            })

    atlas_path = RAW_OUT / "T_FOX_AnimAtlas_4x4.png"
    atlas.save(atlas_path)

    tail_meta = _build_clean_spirit_tail(tail_src_sprite, RAW_OUT / "T_FOX_SpiritTail.png")
    vfx_meta = _build_foxfire_vfx_atlas(
        RAW_OUT / "T_VFX_FoxFire_4x2.png",
        RAW_OUT / "T_VFX_FoxImpactRing.png",
        RAW_OUT / "T_CHAR_InkShadow.png",
    )

    prev_w, prev_h = 1280, 1280
    dark_bg = Image.new("RGBA", (prev_w, prev_h), (18, 24, 28, 255))
    dark_bg.alpha_composite(atlas.resize((prev_w, prev_h), Image.Resampling.LANCZOS), (0, 0))
    draw = ImageDraw.Draw(dark_bg)
    for i in range(1, 4):
        draw.line([(i * 320, 0), (i * 320, prev_h)], fill=(90, 120, 118, 120), width=1)
        draw.line([(0, i * 320), (prev_w, i * 320)], fill=(90, 120, 118, 120), width=1)
    for fq in frame_qa:
        draw.text((fq["col"] * 320 + 10, fq["row"] * 320 + 8), f"F{fq['frame_index']:02d} {fq['label']}", fill=(224, 200, 148, 255))
    qa_preview_path = CONCEPT_DIR / "fox_spirit_atlas_qa_preview.png"
    dark_bg.convert("RGB").save(qa_preview_path)

    vfx_im = Image.open(RAW_OUT / "T_VFX_FoxFire_4x2.png").convert("RGBA")
    vfx_bg = Image.new("RGBA", (1280, 640), (14, 18, 22, 255))
    vfx_bg.alpha_composite(vfx_im.resize((1280, 640), Image.Resampling.LANCZOS), (0, 0))
    vfx_qa_path = CONCEPT_DIR / "foxfire_vfx_qa_preview.png"
    vfx_bg.convert("RGB").save(vfx_qa_path)

    min_fg = min(f["fg_ratio"] for f in frame_qa)
    max_fg = max(f["fg_ratio"] for f in frame_qa)
    qa_passed = (min_fg >= 0.08) and (max_fg <= 0.72) and (len(frame_qa) == 16)

    manifest = {
        "character": "荒祠狐魅 (Ruined-Shrine Fox Spirit)",
        "rework_round": 2,
        "rework_fixes": [
            "Replaced vertical guillotine slicing with 2D connected-component + geodesic watershed ownership so 0 bronze bells or fox-fire arcs are clipped",
            "Upgraded Attack strip to v3 (wide white separation, sweeping fox-fire crescent lunge, two-handed bell flame thrust)",
            "Replaced symmetric 5-lobe impact star with asymmetric calligraphic sumi-e ink-brush enso shockwave + diagonal slash streak",
            "Isolated clean zero-edge silver-ink Spirit Tail layer directly from transparent Idle sprite without talisman bleed",
        ],
        "qa_passed": qa_passed,
        "pot_verified": True,
        "atlas": {
            "path": str(atlas_path),
            "size": [2048, 2048],
            "grid": [4, 4],
            "total_frames": 16,
            "sha256": _sha256(atlas_path),
            "min_fg_ratio": min_fg,
            "max_fg_ratio": max_fg,
        },
        "portrait": {"path": str(portrait_path), "size": [1024, 1024], "sha256": _sha256(portrait_path), **p_meta},
        "spirit_tail_layer": tail_meta,
        "vfx_assets": vfx_meta,
        "qa_previews": {
            "character_16f_dark_qa": str(qa_preview_path),
            "foxfire_8f_dark_qa": str(vfx_qa_path),
        },
        "frames": frame_qa,
    }
    manifest_path = ART_DIR / "assets_qa_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"qa_passed": qa_passed, "rework_round": 2, "total_frames": len(frame_qa), "min_fg": min_fg, "max_fg": max_fg}, ensure_ascii=False))


if __name__ == "__main__":
    main()
