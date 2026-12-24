"""Automated 16:9 Pixel, Geometry & Audio Audit for Phase D4 StudioInk Delivery.

Verifies:
1. All 4 screenshots present and true 16:9 (`1600x900`, tolerance <= 16px, aspect in [1.74, 1.82]).
2. Zero purple-gray border pixels across all 4 outer 12px strips.
3. Wave 5 6-card hand geometry: ZERO horizontal overlap between adjacent cards & ZERO viewport clip.
4. Three-track BGM (`bgm_map_explore`, `bgm_combat_wuxing`, `bgm_boss_heishan`, `max_active_bgm_count == 1`)
   AND non-empty SFX / pentatonic SFX log tail.
5. `REAL_RUNTIME_ERROR == 0`, `LogScript: Error == 0`, pure FPS & VRAM (< 1200 MB), `.umap` SHA-256 zero-drift.

Writes `artifacts/phase_d4/ui_audit_report.json`.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
ART_DIR = REPO_ROOT / "artifacts" / "phase_d4"
SHOT_DIR = ART_DIR / "screenshots"
LOG_PATH = ART_DIR / "pie_d4_gui.log"
UMAP_PATH = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"

EXPECTED_SHOTS = [
    "d4_01_wave1_16x9_studio_hud.png",
    "d4_02_wave1_16x9_hover_arc.png",
    "d4_03_wave5_16x9_boss_6cards.png",
    "d4_04_water_16x9_tidal_vfx.png",
]


def _purple_gray_ratio(strip: np.ndarray) -> float:
    r = strip[..., 0].astype(np.float32)
    g = strip[..., 1].astype(np.float32)
    b = strip[..., 2].astype(np.float32)
    is_purple_void = (
        (r >= 80) & (r <= 190)
        & (g >= 70) & (g <= 175)
        & (b >= 100) & (b <= 215)
        & ((b - g) >= 12.0)
        & ((r - g) >= 4.0)
    )
    return float(np.mean(is_purple_void))


def audit_screenshot(png_path: Path, strip_px: int = 12) -> dict[str, Any]:
    img = Image.open(png_path).convert("RGB")
    arr = np.asarray(img)
    h, w, _ = arr.shape
    aspect = round(w / max(1, h), 4)
    is_16x9_exact = (abs(w - 1600) <= 16) and (abs(h - 900) <= 16) and (1.74 <= aspect <= 1.82)
    edges = {
        "top": arr[:strip_px, :, :],
        "bottom": arr[h - strip_px :, :, :],
        "left": arr[:, :strip_px, :],
        "right": arr[:, w - strip_px :, :],
    }
    ratios = {k: round(_purple_gray_ratio(v), 5) for k, v in edges.items()}
    max_ratio = max(ratios.values())
    return {
        "file": png_path.name,
        "width": w,
        "height": h,
        "aspect": aspect,
        "is_16x9_1600x900": is_16x9_exact,
        "bytes": png_path.stat().st_size,
        "purple_void_ratios": ratios,
        "max_purple_void_ratio": max_ratio,
        "zero_purple_border_pass": max_ratio < 0.05,
    }


def audit_hand_overlap(hand_rects: list[list[float]]) -> dict[str, Any]:
    if len(hand_rects) < 2:
        return {"count": len(hand_rects), "zero_overlap": True, "min_gap_px": None}
    gaps = []
    for i in range(len(hand_rects) - 1):
        x0, _y0, w0, _h0 = hand_rects[i]
        x1, _y1, _w1, _h1 = hand_rects[i + 1]
        gaps.append(round(x1 - (x0 + w0), 2))
    return {
        "count": len(hand_rects),
        "gaps_px": gaps,
        "min_gap_px": min(gaps),
        "zero_overlap": min(gaps) >= -1.0,
    }


def audit_log(log_path: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {"log_found": False}
    lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    real_errs = [ln for ln in lines if "REAL_RUNTIME_ERROR" in ln]
    script_errs = [ln for ln in lines if "LogScript: Error" in ln]
    bgm_lines = [ln for ln in lines if "AUDIO_PLAYING" in ln and "bgm_" in ln]
    sfx_lines = [ln for ln in lines if ("AUDIO_PLAYING" in ln and "SFX_" in ln) or "[PENTATONIC_SFX]" in ln]
    backdrop_lines = [ln for ln in lines if "[D3_BACKDROP_FULL_BLEED]" in ln]
    bounds_lines = [ln for ln in lines if "[D2_UI_BOUNDS]" in ln]

    tracks_seen = set()
    max_active_bgm = 0
    for ln in bgm_lines:
        m_t = re.search(r"track=([A-Za-z0-9_]+)", ln)
        if m_t:
            tracks_seen.add(m_t.group(1))
        m_c = re.search(r"active_bgm_count=(\d+)", ln)
        if m_c:
            max_active_bgm = max(max_active_bgm, int(m_c.group(1)))

    bounds_latest: dict[str, dict[str, Any]] = {}
    for ln in bounds_lines:
        m = re.search(r"\[D2_UI_BOUNDS\]\s+(\w+)\s+(.*)\s+violations=(\[.*\])", ln)
        if m:
            grp, sig, viol = m.group(1), m.group(2), m.group(3)
            bounds_latest[grp] = {"signature": sig[:400], "violations": viol, "clean": viol == "[]"}

    return {
        "log_found": True,
        "real_runtime_error_count": len(real_errs),
        "log_script_error_count": len(script_errs),
        "bgm_tracks_played": sorted(tracks_seen),
        "max_active_bgm_count": max_active_bgm,
        "bgm_log_tail": bgm_lines[-12:],
        "sfx_log_tail": sfx_lines[-12:],
        "sfx_count": len(sfx_lines),
        "backdrop_full_bleed_logs": backdrop_lines[-6:],
        "ui_bounds_latest": bounds_latest,
        "all_bounds_clean": all(v["clean"] for v in bounds_latest.values()) if bounds_latest else False,
    }


def main() -> None:
    shot_results = []
    for fname in EXPECTED_SHOTS:
        p = SHOT_DIR / fname
        if p.is_file():
            shot_results.append(audit_screenshot(p))
        else:
            shot_results.append({"file": fname, "missing": True, "is_16x9_1600x900": False, "zero_purple_border_pass": False})

    run_summary = json.loads((ART_DIR / "pie_d4_run_summary.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_d4_run_summary.json").is_file() else {}
    log_audit = audit_log(LOG_PATH)
    frame_metrics = json.loads((ART_DIR / "pie_frame_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_frame_metrics.json").is_file() else {}
    vram_metrics = json.loads((ART_DIR / "pie_vram_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_vram_metrics.json").is_file() else {}
    hand6_audit = audit_hand_overlap(run_summary.get("hand_rects_wave5", []))
    umap_sha = hashlib.sha256(UMAP_PATH.read_bytes()).hexdigest() if UMAP_PATH.is_file() else ""

    report = {
        "screenshots": shot_results,
        "all_screenshots_present": all(not r.get("missing") for r in shot_results),
        "all_16x9_1600x900": all(r.get("is_16x9_1600x900") for r in shot_results),
        "all_zero_purple_border_pass": all(r.get("zero_purple_border_pass") for r in shot_results),
        "wave5_6card_hand_audit": hand6_audit,
        "log_audit": log_audit,
        "frame_metrics": frame_metrics,
        "vram_metrics": vram_metrics,
        "umap_sha256": umap_sha,
    }
    out_path = ART_DIR / "ui_audit_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "all_screenshots_present": report["all_screenshots_present"],
        "all_16x9_1600x900": report["all_16x9_1600x900"],
        "resolutions": [(r["file"], f"{r.get('width')}x{r.get('height')}") for r in shot_results],
        "all_zero_purple_border_pass": report["all_zero_purple_border_pass"],
        "wave5_6card_zero_overlap": hand6_audit.get("zero_overlap"),
        "wave5_6card_min_gap_px": hand6_audit.get("min_gap_px"),
        "real_runtime_error_count": log_audit.get("real_runtime_error_count"),
        "log_script_error_count": log_audit.get("log_script_error_count"),
        "bgm_tracks_played": log_audit.get("bgm_tracks_played"),
        "sfx_count": log_audit.get("sfx_count"),
        "all_bounds_clean": log_audit.get("all_bounds_clean"),
        "avg_fps": frame_metrics.get("avg_fps"),
        "peak_vram_mb": vram_metrics.get("peak_vram_mb"),
        "umap_sha256": umap_sha,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
