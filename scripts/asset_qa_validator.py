"""Phase D5 C.4 — Zero-LLM Deterministic Texture Asset QA Gate.

Scans all source StudioInk PNGs (`artifacts/phase_d4/studio_ui_raw/*.png`) for:
  1. Resolution & aspect/multiple-of-16 rules
  2. Alpha-edge White Halo Ratio (semi-transparent fringe pixels with near-white RGB contamination)
  3. Song-Dynasty dark-ink gamut compliance (oversaturated neon-pixel ratio cap)
  4. Corrupted / fully-black / fully-transparent rejection

Also executes a built-in 4-defect synthetic fault-injection self-test (white halo, full transparent,
non-standard resolution, neon oversaturation) and requires 100% (4/4) interception.
Outputs `artifacts/phase_d5/asset_qa_report.json`.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_UI_DIR = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "StudioInk"
OUT_JSON = REPO_ROOT / "artifacts" / "phase_d5" / "asset_qa_report.json"

ALLOWED_DIM_MULTIPLE = 16


def inspect_png_array(arr: np.ndarray, asset_name: str, *, is_vfx: bool = False) -> dict[str, Any]:
    """Run deterministic Zero-LLM QA checks on an RGBA uint8 numpy array."""
    violations: list[str] = []
    if arr.ndim != 3 or arr.shape[2] < 3:
        return {"asset": asset_name, "passed": False, "violations": ["INVALID_IMAGE_CHANNELS"]}

    h, w, ch = arr.shape
    if ch == 3:
        alpha = np.full((h, w), 255, dtype=np.uint8)
        rgb = arr
    else:
        rgb = arr[:, :, :3]
        alpha = arr[:, :, 3]

    # 1. Resolution check
    if w < 32 or h < 32 or w > 2048 or h > 2048:
        violations.append(f"RESOLUTION_OUT_OF_RANGE:{w}x{h}")
    if (w % ALLOWED_DIM_MULTIPLE != 0) or (h % ALLOWED_DIM_MULTIPLE != 0):
        violations.append(f"NON_STANDARD_DIM_MULTIPLE:{w}x{h}")

    # 2. Fully transparent or fully black check
    visible_mask = alpha > 8
    visible_ratio = float(visible_mask.mean())
    if visible_ratio < 0.005:
        violations.append("FULLY_TRANSPARENT")
    else:
        vis_rgb = rgb[visible_mask].astype(np.float32)
        mean_luma = float((0.299 * vis_rgb[:, 0] + 0.587 * vis_rgb[:, 1] + 0.114 * vis_rgb[:, 2]).mean())
        if mean_luma < 3.0:
            violations.append("FULLY_BLACK")

    # 3. Alpha-edge White Halo Ratio (semi-transparent fringe contaminated with unpremultiplied white matting)
    # Exclude intentionally bright white-core VFX/glows from white-halo false positives
    fringe = (alpha >= 12) & (alpha <= 210)
    white_halo_ratio = 0.0
    if fringe.any():
        fr_rgb = rgb[fringe]
        # True matte white-halo = near pure white (all channels >= 238, low chroma diff <= 12)
        max_c = fr_rgb.max(axis=1)
        min_c = fr_rgb.min(axis=1)
        is_white_fringe = (min_c >= 238) & ((max_c - min_c) <= 12)
        white_halo_ratio = float(is_white_fringe.mean())
        halo_limit = 0.45 if (is_vfx or "NodeGlow" in asset_name or "Water_Tidal" in asset_name or "Ultimate" in asset_name) else 0.18
        if white_halo_ratio > halo_limit:
            violations.append(f"ALPHA_WHITE_HALO:{white_halo_ratio:.3f}>{halo_limit:.2f}")

    # 4. Song-dynasty dark-ink gamut compliance (cap high-saturation + high-value neon pixels)
    neon_ratio = 0.0
    if visible_mask.any():
        vr = rgb[visible_mask].astype(np.float32) / 255.0
        cmax = vr.max(axis=1)
        cmin = vr.min(axis=1)
        sat = np.where(cmax > 1e-5, (cmax - cmin) / np.maximum(cmax, 1e-5), 0.0)
        # Neon magenta/electric green/fluorescent cyan-pink check
        neon_mask = (sat > 0.86) & (cmax > 0.86)
        neon_ratio = float(neon_mask.mean())
        neon_limit = 0.35 if is_vfx else 0.16
        if neon_ratio > neon_limit:
            violations.append(f"NEON_GAMUT_POLLUTION:{neon_ratio:.3f}>{neon_limit:.2f}")

    return {
        "asset": asset_name,
        "width": int(w),
        "height": int(h),
        "visible_ratio": round(visible_ratio, 4),
        "white_halo_ratio": round(white_halo_ratio, 4),
        "neon_oversat_ratio": round(neon_ratio, 4),
        "violations": violations,
        "passed": len(violations) == 0,
    }


def inspect_png_file(path: Path) -> dict[str, Any]:
    try:
        with Image.open(path) as im:
            arr = np.asarray(im.convert("RGBA"))
    except Exception as exc:
        return {"asset": path.name, "passed": False, "violations": [f"CORRUPT_PNG:{type(exc).__name__}"]}
    is_vfx = path.name.startswith("T_VFX_")
    return inspect_png_array(arr, path.name, is_vfx=is_vfx)


def run_synthetic_defect_selftest() -> dict[str, Any]:
    """Inject 4 synthetic defective PNG arrays and assert 100% (4/4) interception."""
    cases: list[tuple[str, np.ndarray, str]] = []

    # Defect 1: Severe alpha white halo
    d1 = np.zeros((128, 128, 4), dtype=np.uint8)
    d1[20:108, 20:108] = [40, 40, 45, 255]
    d1[14:20, 14:114] = [252, 252, 252, 120]
    d1[108:114, 14:114] = [252, 252, 252, 120]
    cases.append(("synthetic_white_halo.png", d1, "ALPHA_WHITE_HALO"))

    # Defect 2: Fully transparent
    d2 = np.zeros((128, 128, 4), dtype=np.uint8)
    cases.append(("synthetic_fully_transparent.png", d2, "FULLY_TRANSPARENT"))

    # Defect 3: Non-standard odd dimensions
    d3 = np.full((91, 137, 4), [60, 58, 52, 255], dtype=np.uint8)
    cases.append(("synthetic_bad_dims.png", d3, "NON_STANDARD_DIM_MULTIPLE"))

    # Defect 4: Fluorescent neon magenta/green gamut pollution
    d4 = np.full((128, 128, 4), [255, 10, 235, 255], dtype=np.uint8)
    cases.append(("synthetic_neon_gamut.png", d4, "NEON_GAMUT_POLLUTION"))

    details = []
    caught = 0
    for name, arr, expected_code in cases:
        res = inspect_png_array(arr, name, is_vfx=False)
        hit = (not res["passed"]) and any(v.startswith(expected_code) for v in res["violations"])
        if hit:
            caught += 1
        details.append({
            "case": name,
            "expected_rule": expected_code,
            "caught": hit,
            "violations": res["violations"],
        })
    return {
        "total_defects": len(cases),
        "caught_defects": caught,
        "interception_rate": round(caught / max(1, len(cases)), 4),
        "all_caught": caught == len(cases),
        "cases": details,
    }


def run_qa_scan(raw_dir: Path = RAW_UI_DIR, out_json: Path = OUT_JSON) -> dict[str, Any]:
    pngs = sorted(raw_dir.glob("*.png"))
    results = [inspect_png_file(p) for p in pngs]
    passed = sum(1 for r in results if r["passed"])
    failed = [r for r in results if not r["passed"]]
    selftest = run_synthetic_defect_selftest()
    max_halo = max((float(r.get("white_halo_ratio", 0.0)) for r in results), default=0.0)
    max_neon = max((float(r.get("neon_oversat_ratio", 0.0)) for r in results), default=0.0)

    report = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zero_llm_deterministic": True,
        "scanned_dir": str(raw_dir.relative_to(REPO_ROOT)).replace("\\", "/") if raw_dir.is_relative_to(REPO_ROOT) else str(raw_dir),
        "summary": {
            "total_assets": len(results),
            "passed_assets": passed,
            "failed_assets": len(failed),
            "pass_rate": round(passed / max(1, len(results)), 4),
            "max_white_halo_ratio": round(max_halo, 4),
            "max_neon_oversat_ratio": round(max_neon, 4),
            "synthetic_defect_interception_rate": selftest["interception_rate"],
            "all_passed": (len(failed) == 0 and selftest["all_caught"]),
        },
        "synthetic_defect_selftest": selftest,
        "failed_items": failed,
        "assets": results,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_qa_scan()
    print(json.dumps(rep["summary"], ensure_ascii=False, indent=2))
    if not rep["summary"]["all_passed"]:
        for f in rep["failed_items"]:
            print("FAILED:", f)
        raise SystemExit(1)
