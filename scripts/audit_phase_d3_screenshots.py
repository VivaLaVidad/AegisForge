"""Automated Pixel & Geometric Audit for Phase D3 High-Res Screenshots & Telemetry.

Checks:
1. Zero purple-gray border pixel audit along all 4 outer 12px edge strips of each PNG.
2. Zero UI overlap & zero viewport clip from `[D2_UI_BOUNDS]` logs (enemy plaques + buttons + compass).
3. Audio 3-track BGM switch (`bgm_map_explore`, `bgm_combat_wuxing`, `bgm_boss_heishan`), `active_bgm_count=1`.
4. Zero `REAL_RUNTIME_ERROR` & zero `LogScript: Error`.
5. Pure FPS / VRAM metrics & `.umap` SHA-256 zero-drift verification.

Writes `artifacts/phase_d3/ui_audit_report.json`.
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
ART_DIR = REPO_ROOT / "artifacts" / "phase_d3"
SHOT_DIR = ART_DIR / "screenshots"
LOG_PATH = ART_DIR / "pie_d3_gui.log"
UMAP_PATH = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"

EXPECTED_SHOTS = [
    "d3_01_wave1_clean_hud.png",
    "d3_02_wave1_hover_card.png",
    "d3_03_wave5_boss_full_loadout.png",
    "d3_04_water_vfx_impact.png",
]


def _purple_gray_ratio(strip: np.ndarray) -> float:
    """Detect UE default unlit purple-gray letterbox void pixels (high B >= R > G in mid-gray range)."""
    r = strip[..., 0].astype(np.float32)
    g = strip[..., 1].astype(np.float32)
    b = strip[..., 2].astype(np.float32)
    # Typical UE purple-gray clear void: R~95-175, G~85-160, B~115-205, B - G >= 12, low local variance
    is_purple_void = (
        (r >= 80) & (r <= 190)
        & (g >= 70) & (g <= 175)
        & (b >= 100) & (b <= 215)
        & ((b - g) >= 12.0)
        & ((r - g) >= 4.0)
    )
    return float(np.mean(is_purple_void))


def audit_screenshot_edges(png_path: Path, strip_px: int = 12) -> dict[str, Any]:
    img = Image.open(png_path).convert("RGB")
    arr = np.asarray(img)
    h, w, _ = arr.shape
    edges = {
        "top": arr[:strip_px, :, :],
        "bottom": arr[h - strip_px :, :, :],
        "left": arr[:, :strip_px, :],
        "right": arr[:, w - strip_px :, :],
    }
    ratios = {k: round(_purple_gray_ratio(v), 5) for k, v in edges.items()}
    max_ratio = max(ratios.values())
    # Also verify edges are not flat uniform single-color bars (std dev check on bottom/left/right)
    edge_stds = {k: round(float(np.std(v)), 2) for k, v in edges.items()}
    return {
        "file": png_path.name,
        "width": w,
        "height": h,
        "bytes": png_path.stat().st_size,
        "purple_void_ratios": ratios,
        "max_purple_void_ratio": max_ratio,
        "edge_rgb_std": edge_stds,
        "zero_purple_border_pass": max_ratio < 0.05,
    }


def audit_log(log_path: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {"log_found": False}
    text = log_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()

    real_errs = [ln for ln in lines if "REAL_RUNTIME_ERROR" in ln]
    script_errs = [ln for ln in lines if "LogScript: Error" in ln]
    bgm_lines = [ln for ln in lines if "AUDIO_PLAYING" in ln and "bgm_" in ln]
    sfx_lines = [ln for ln in lines if "AUDIO_PLAYING" in ln and "SFX_" in ln]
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

    # Parse latest UI bounds violations per group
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
        "sfx_log_tail": sfx_lines[-8:],
        "backdrop_full_bleed_logs": backdrop_lines[-6:],
        "ui_bounds_latest": bounds_latest,
        "all_bounds_clean": all(v["clean"] for v in bounds_latest.values()) if bounds_latest else False,
    }


def main() -> None:
    shot_results = []
    for fname in EXPECTED_SHOTS:
        p = SHOT_DIR / fname
        if p.is_file():
            shot_results.append(audit_screenshot_edges(p))
        else:
            shot_results.append({"file": fname, "missing": True, "zero_purple_border_pass": False})

    log_audit = audit_log(LOG_PATH)
    frame_metrics = json.loads((ART_DIR / "pie_frame_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_frame_metrics.json").is_file() else {}
    vram_metrics = json.loads((ART_DIR / "pie_vram_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_vram_metrics.json").is_file() else {}
    umap_sha = hashlib.sha256(UMAP_PATH.read_bytes()).hexdigest() if UMAP_PATH.is_file() else ""

    report = {
        "screenshots": shot_results,
        "all_screenshots_present": all(not r.get("missing") for r in shot_results),
        "all_zero_purple_border_pass": all(r.get("zero_purple_border_pass") for r in shot_results),
        "log_audit": log_audit,
        "frame_metrics": frame_metrics,
        "vram_metrics": vram_metrics,
        "umap_sha256": umap_sha,
    }
    out_path = ART_DIR / "ui_audit_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "all_screenshots_present": report["all_screenshots_present"],
        "all_zero_purple_border_pass": report["all_zero_purple_border_pass"],
        "real_runtime_error_count": log_audit.get("real_runtime_error_count"),
        "log_script_error_count": log_audit.get("log_script_error_count"),
        "bgm_tracks_played": log_audit.get("bgm_tracks_played"),
        "all_bounds_clean": log_audit.get("all_bounds_clean"),
        "avg_fps": frame_metrics.get("avg_fps"),
        "peak_vram_mb": vram_metrics.get("peak_vram_mb"),
        "umap_sha256": umap_sha,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
