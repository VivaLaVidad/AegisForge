"""Automated 16:9 Pixel, Geometry & Audio Audit for Phase D5 Sword Forge + All-5 VFX Delivery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from audit_phase_d4_screenshots import audit_hand_overlap, audit_log, audit_screenshot

REPO_ROOT = Path(__file__).resolve().parents[1]
ART_DIR = REPO_ROOT / "artifacts" / "phase_d5"
SHOT_DIR = ART_DIR / "screenshots"
LOG_PATH = ART_DIR / "pie_d5_gui.log"
UMAP_PATH = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"

EXPECTED_SHOTS = [
    "d5_01_sword_4slots_hud.png",
    "d5_02_fire_or_metal_vfx_lunge.png",
    "d5_03_sword_ultimate_and_boss_seal.png",
    "d5_04_water_16x9_tidal_vfx.png",
    "d5_05_hover_sword_and_card_polish.png",
    "d5_06_map_scroll_16x9.png",
    "d5_07_card_reward_picker_16x9.png",
]


def _audit_non_overlapping_rects(rects: list[list[float]]) -> dict:
    overlaps = 0
    for i in range(len(rects)):
        x1, y1, w1, h1 = rects[i]
        for j in range(i + 1, len(rects)):
            x2, y2, w2, h2 = rects[j]
            if x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1:
                overlaps += 1
    return {"count": len(rects), "overlap_pairs": overlaps, "zero_overlap": (len(rects) > 0 and overlaps == 0)}


def main() -> None:
    shot_results = []
    for fname in EXPECTED_SHOTS:
        p = SHOT_DIR / fname
        if p.is_file():
            shot_results.append(audit_screenshot(p))
        else:
            shot_results.append({"file": fname, "missing": True, "is_16x9_1600x900": False, "zero_purple_border_pass": False})

    run_summary = json.loads((ART_DIR / "pie_d5_run_summary.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_d5_run_summary.json").is_file() else {}
    log_audit = audit_log(LOG_PATH)
    frame_metrics = json.loads((ART_DIR / "pie_frame_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_frame_metrics.json").is_file() else {}
    vram_metrics = json.loads((ART_DIR / "pie_vram_metrics.json").read_text(encoding="utf-8-sig")) if (ART_DIR / "pie_vram_metrics.json").is_file() else {}
    hand6_audit = audit_hand_overlap(run_summary.get("hand_rects_wave5", []))
    reward_items = run_summary.get("reward_cards_audit", [])
    reward_rects = [item["rect"] for item in reward_items if isinstance(item, dict) and "rect" in item]
    reward_gap_audit = audit_hand_overlap(reward_rects)
    reward_audit = {
        "cards_count": len(reward_items),
        "all_art_loaded": bool(reward_items) and all(bool(x.get("has_art_tex")) for x in reward_items),
        "all_frame_loaded": bool(reward_items) and all(bool(x.get("has_frame_tex")) for x in reward_items),
        "zero_overlap": bool(reward_gap_audit.get("zero_overlap")),
        "min_gap_px": reward_gap_audit.get("min_gap_px"),
        "cards": reward_items,
    }
    map_items = run_summary.get("map_nodes_audit", [])
    map_rects = [item["rect"] for item in map_items if isinstance(item, dict) and "rect" in item]
    map_audit = _audit_non_overlapping_rects(map_rects)
    umap_sha = hashlib.sha256(UMAP_PATH.read_bytes()).hexdigest() if UMAP_PATH.is_file() else ""

    report = {
        "screenshots": shot_results,
        "all_screenshots_present": all(not r.get("missing") for r in shot_results),
        "all_16x9_1600x900": all(r.get("is_16x9_1600x900") for r in shot_results),
        "all_zero_purple_border_pass": all(r.get("zero_purple_border_pass") for r in shot_results),
        "wave5_6card_hand_audit": hand6_audit,
        "reward_3card_audit": reward_audit,
        "map_nodes_audit": map_audit,
        "log_audit": log_audit,
        "frame_metrics": frame_metrics,
        "vram_metrics": vram_metrics,
        "umap_sha256": umap_sha,
    }
    (ART_DIR / "ui_audit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "all_screenshots_present": report["all_screenshots_present"],
        "all_16x9_1600x900": report["all_16x9_1600x900"],
        "resolutions": [(r["file"], f"{r.get('width')}x{r.get('height')}") for r in shot_results],
        "all_zero_purple_border_pass": report["all_zero_purple_border_pass"],
        "wave5_6card_zero_overlap": hand6_audit.get("zero_overlap"),
        "wave5_6card_min_gap_px": hand6_audit.get("min_gap_px"),
        "reward_3card_all_art_loaded": reward_audit["all_art_loaded"],
        "reward_3card_all_frame_loaded": reward_audit["all_frame_loaded"],
        "reward_3card_zero_overlap": reward_audit["zero_overlap"],
        "reward_3card_min_gap_px": reward_audit["min_gap_px"],
        "map_nodes_count": map_audit["count"],
        "map_nodes_zero_overlap": map_audit["zero_overlap"],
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
