"""Phase D5 C.2 — Deterministic SSIM Visual Regression Gate & 12-Class Synthetic Fault Injection Benchmark.

Pure `numpy + Pillow` zero-heavy-dependency deterministic visual regression gate (< 150 ms/frame):
  1. Global & Multi-Region Structural Similarity (SSIM) across TopBar / Arena / SwordHUD / HandBand / Astrolabe
  2. Viewport 4-Edge Purple/Void Letterbox Detector
  3. Blown-Out White-Cardboard / Overexposed Hit-Flash Detector
  4. Missing-Glyph Tofu-Box / Blackout Patch Detector
  5. Color-Channel Inversion & Global Luminance Anomaly Detector

Self-validates on a real 16:9 UE 5.9 baseline screenshot via:
  - 12 controlled synthetic visual fault injections
  - 4 clean micro-noise control frames (verifies low False Positive Rate <= 10%)
Outputs `artifacts/phase_d5/visual_regression_benchmark.json` & `visual_regression_report.md`.
"""
from __future__ import annotations

import datetime
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_JSON = REPO_ROOT / "artifacts" / "phase_d5" / "visual_regression_benchmark.json"
OUT_MD = REPO_ROOT / "artifacts" / "phase_d5" / "visual_regression_report.md"

DEFAULT_BASELINE_CANDIDATES = [
    REPO_ROOT / "artifacts" / "phase_d5" / "screenshots" / "d5_01_wave1_sword_forge_hud.png",
    REPO_ROOT / "artifacts" / "phase_d4" / "screenshots" / "d4_01_wave1_16x9_studio_hud.png",
]


def _box_mean_2d(img: np.ndarray, k: int = 7) -> np.ndarray:
    """Fast O(H*W) separable box filter using cumulative sums (zero scipy dependency)."""
    pad = k // 2
    padded = np.pad(img, ((pad, pad), (pad, pad)), mode="edge")
    cs = np.cumsum(padded, axis=0)
    cs = np.vstack([np.zeros((1, cs.shape[1]), dtype=cs.dtype), cs])
    v = (cs[k:] - cs[:-k]) / float(k)
    cs2 = np.cumsum(v, axis=1)
    cs2 = np.hstack([np.zeros((cs2.shape[0], 1), dtype=cs2.dtype), cs2])
    return (cs2[:, k:] - cs2[:, :-k]) / float(k)


def compute_ssim_fast(img_a: np.ndarray, img_b: np.ndarray, *, downsample: int = 4) -> float:
    """Deterministic luminance SSIM (downsampled for <15ms runtime at 1600x900)."""
    a = img_a[::downsample, ::downsample].astype(np.float32)
    b = img_b[::downsample, ::downsample].astype(np.float32)
    if a.ndim == 3:
        ya = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
        yb = 0.299 * b[:, :, 0] + 0.587 * b[:, :, 1] + 0.114 * b[:, :, 2]
    else:
        ya, yb = a, b
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    mu_a = _box_mean_2d(ya, 7)
    mu_b = _box_mean_2d(yb, 7)
    sig_a2 = np.maximum(0.0, _box_mean_2d(ya * ya, 7) - mu_a * mu_a)
    sig_b2 = np.maximum(0.0, _box_mean_2d(yb * yb, 7) - mu_b * mu_b)
    sig_ab = _box_mean_2d(ya * yb, 7) - mu_a * mu_b
    num = (2.0 * mu_a * mu_b + c1) * (2.0 * sig_ab + c2)
    den = (mu_a * mu_a + mu_b * mu_b + c1) * (sig_a2 + sig_b2 + c2)
    return float(np.clip((num / np.maximum(den, 1e-6)).mean(), -1.0, 1.0))


def _region_boxes(w: int, h: int) -> dict[str, tuple[int, int, int, int]]:
    return {
        "top_bar": (0, 0, w, int(h * 0.11)),
        "sword_hud": (0, int(h * 0.20), int(w * 0.18), int(h * 0.52)),
        "enemy_plaques": (int(w * 0.35), int(h * 0.10), int(w * 0.96), int(h * 0.32)),
        "center_arena": (int(w * 0.22), int(h * 0.28), int(w * 0.80), int(h * 0.68)),
        "astrolabe": (0, int(h * 0.52), int(w * 0.17), int(h * 0.72)),
        "hand_band": (int(w * 0.18), int(h * 0.66), int(w * 0.82), h),
        "right_console": (int(w * 0.82), int(h * 0.58), w, h),
    }


def _detect_purple_edge_ratio(rgb: np.ndarray) -> float:
    h, w, _ = rgb.shape
    band = max(6, int(min(w, h) * 0.015))
    strips = [
        rgb[:, :band, :].reshape(-1, 3),
        rgb[:, w - band :, :].reshape(-1, 3),
        rgb[:band, :, :].reshape(-1, 3),
        rgb[h - band :, :, :].reshape(-1, 3),
    ]
    px = np.concatenate(strips, axis=0).astype(np.int16)
    # Purple/violet-grey UE void margin signature: R and B distinctly above G, mid-low brightness
    is_purple = (px[:, 2] - px[:, 1] >= 12) & (px[:, 0] - px[:, 1] >= 8) & (px[:, 2] >= 55) & (px[:, 2] <= 210)
    return float(is_purple.mean())


def evaluate_frame_against_baseline(base_rgb: np.ndarray, cand_rgb: np.ndarray) -> dict[str, Any]:
    """Run full deterministic visual regression check on one candidate frame vs baseline."""
    t0 = time.perf_counter()
    if base_rgb.shape != cand_rgb.shape:
        return {
            "passed": False,
            "anomalies": [f"RESOLUTION_MISMATCH:{cand_rgb.shape}!=base:{base_rgb.shape}"],
            "global_ssim": 0.0,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    h, w, _ = base_rgb.shape
    anomalies: list[str] = []

    global_ssim = compute_ssim_fast(base_rgb, cand_rgb, downsample=4)
    if global_ssim < 0.945:
        anomalies.append(f"GLOBAL_SSIM_DROP:{global_ssim:.4f}")

    # Multi-region SSIM + local color/luma delta checks
    region_scores: dict[str, float] = {}
    boxes = _region_boxes(w, h)
    for rname, (x0, y0, x1, y1) in boxes.items():
        b_crop = base_rgb[y0:y1, x0:x1]
        c_crop = cand_rgb[y0:y1, x0:x1]
        r_ssim = compute_ssim_fast(b_crop, c_crop, downsample=2)
        region_scores[rname] = round(r_ssim, 4)
        # Regional SSIM threshold catches localized HUD overlap/clip/missing controls/tofu blocks
        r_thresh = 0.965 if rname in {"top_bar", "sword_hud", "astrolabe", "right_console"} else 0.955
        if r_ssim < r_thresh:
            anomalies.append(f"REGION_SSIM_DROP:{rname}={r_ssim:.4f}")

    # Edge purple border detector
    base_purple = _detect_purple_edge_ratio(base_rgb)
    cand_purple = _detect_purple_edge_ratio(cand_rgb)
    if cand_purple > max(0.03, base_purple + 0.025):
        anomalies.append(f"PURPLE_BORDER_DETECTED:{cand_purple:.4f}")

    # Dead-white silhouette / severe overexposure detector (pixels >= 246 on all channels)
    b_white = float(((base_rgb[:, :, 0] >= 246) & (base_rgb[:, :, 1] >= 246) & (base_rgb[:, :, 2] >= 246)).mean())
    c_white = float(((cand_rgb[:, :, 0] >= 246) & (cand_rgb[:, :, 1] >= 246) & (cand_rgb[:, :, 2] >= 246)).mean())
    if (c_white - b_white) > 0.008:
        anomalies.append(f"OVEREXPOSED_WHITE_PATCH:+{(c_white - b_white):.4f}")

    # Color channel inversion / severe chroma shift
    diff_ch = np.abs(cand_rgb[::4, ::4].astype(np.float32) - base_rgb[::4, ::4].astype(np.float32)).mean(axis=(0, 1))
    if float(diff_ch.max()) > 12.0:
        anomalies.append(f"COLOR_CHANNEL_SHIFT:max_delta={float(diff_ch.max()):.1f}")

    # Global luminance shift (darkened or washed out screen)
    b_luma = float(base_rgb[::4, ::4].mean())
    c_luma = float(cand_rgb[::4, ::4].mean())
    if abs(c_luma - b_luma) > 10.0:
        anomalies.append(f"GLOBAL_LUMA_ANOMALY:delta={c_luma - b_luma:+.1f}")

    # Patch-level max local error (catches small tofu glyph boxes or missing single icon!)
    diff_map = np.abs(cand_rgb.astype(np.float32) - base_rgb.astype(np.float32)).mean(axis=2)
    # Pool into 32x32 tiles
    gh, gw = h // 32, w // 32
    tiles = diff_map[: gh * 32, : gw * 32].reshape(gh, 32, gw, 32).mean(axis=(1, 3))
    max_tile_diff = float(tiles.max())
    if max_tile_diff > 28.0:
        anomalies.append(f"LOCAL_TILE_CORRUPTION:max_tile_diff={max_tile_diff:.1f}")

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "passed": len(anomalies) == 0,
        "anomalies": anomalies,
        "global_ssim": round(global_ssim, 4),
        "region_ssim": region_scores,
        "purple_edge_ratio": round(cand_purple, 4),
        "max_tile_diff": round(max_tile_diff, 2),
        "latency_ms": latency_ms,
    }


def _build_12_fault_injections(base_rgb: np.ndarray) -> list[tuple[str, str, np.ndarray]]:
    """Construct 12 realistic visual defect frames from copies of the real 16:9 baseline."""
    h, w, _ = base_rgb.shape
    cases: list[tuple[str, str, np.ndarray]] = []

    # 1. Left/Right purple-grey void borders
    f1 = base_rgb.copy()
    f1[:, :32] = [108, 86, 128]
    f1[:, w - 32 :] = [108, 86, 128]
    cases.append(("FI-01_purple_side_borders", "左右紫灰空边穿帮", f1))

    # 2. Hand card text overlap smudge
    f2 = base_rgb.copy()
    hy0, hy1 = int(h * 0.72), int(h * 0.96)
    hx0, hx1 = int(w * 0.30), int(w * 0.45)
    f2[hy0:hy1, hx0 + 38 : hx1 + 38] = base_rgb[hy0:hy1, hx0:hx1]
    cases.append(("FI-02_hand_card_overlap", "手牌文字重叠遮挡", f2))

    # 3. Bottom hand cards clipped/cut off
    f3 = base_rgb.copy()
    f3[int(h * 0.90) :, int(w * 0.18) : int(w * 0.82)] = [10, 12, 16]
    cases.append(("FI-03_bottom_hand_clipped", "底部手牌截断丢失", f3))

    # 4. Dead-white blown-out enemy cardboard flash
    f4 = base_rgb.copy()
    f4[int(h * 0.34) : int(h * 0.62), int(w * 0.56) : int(w * 0.70)] = [254, 254, 254]
    cases.append(("FI-04_dead_white_silhouette", "角色死白过曝纸片", f4))

    # 5. Missing-glyph tofu boxes (white/black hollow rectangles) in TopBar & plaques
    f5_im = Image.fromarray(base_rgb.copy())
    dr5 = ImageDraw.Draw(f5_im)
    for ox in range(0, 120, 24):
        dr5.rectangle([int(w * 0.04) + ox, 14, int(w * 0.04) + ox + 18, 36], fill=(0, 0, 0), outline=(255, 255, 255), width=2)
    cases.append(("FI-05_missing_glyph_tofu_box", "缺字豆腐块/黑框", np.asarray(f5_im)))

    # 6. Right-console button icons wiped out
    f6 = base_rgb.copy()
    f6[int(h * 0.68) : int(h * 0.94), int(w * 0.84) : int(w * 0.90)] = [22, 24, 28]
    cases.append(("FI-06_button_icons_missing", "战术按钮图标缺失", f6))

    # 7. Dual-Boss enemy plaques colliding / smeared together
    f7 = base_rgb.copy()
    py0, py1 = int(h * 0.13), int(h * 0.25)
    f7[py0:py1, int(w * 0.45) : int(w * 0.75)] = [180, 42, 36]
    cases.append(("FI-07_boss_plaque_collision", "双Boss血条铭牌撞车", f7))

    # 8. Sword Forge Four-Slot HUD missing / blacked out
    f8 = base_rgb.copy()
    f8[int(h * 0.22) : int(h * 0.48), int(w * 0.01) : int(w * 0.17)] = [14, 16, 20]
    cases.append(("FI-08_sword_hud_missing", "剑胚四相HUD消失", f8))

    # 9. Astrolabe neon overexposure bloom
    f9 = base_rgb.copy()
    f9[int(h * 0.54) : int(h * 0.70), int(w * 0.01) : int(w * 0.13)] = [0, 255, 240]
    cases.append(("FI-09_astrolabe_neon_overexposure", "五行罗盘荧光过曝", f9))

    # 10. RGB -> BGR color channel inversion
    f10 = base_rgb[:, :, ::-1].copy()
    cases.append(("FI-10_color_channel_inversion", "RGB/BGR色彩通道错位", f10))

    # 11. Global screen brightness washout
    f11 = np.clip(base_rgb.astype(np.int16) + 55, 0, 255).astype(np.uint8)
    cases.append(("FI-11_global_brightness_washout", "全屏亮度过曝异常", f11))

    # 12. TopBar relic badge overflow colliding into wave title / HP bar
    f12_im = Image.fromarray(base_rgb.copy())
    dr12 = ImageDraw.Draw(f12_im)
    dr12.rectangle([int(w * 0.16), 8, int(w * 0.44), 48], fill=(220, 170, 50), outline=(255, 240, 180), width=3)
    cases.append(("FI-12_topbar_relic_overflow", "顶栏遗物/波次溢出撞车", np.asarray(f12_im)))

    return cases


def _build_4_clean_controls(base_rgb: np.ndarray) -> list[tuple[str, str, np.ndarray]]:
    """Construct 4 benign control frames (identical, +/-1 LSB dither, gentle 1.5% brightness, JPEG Q95 roundtrip)."""
    rng = np.random.default_rng(202605)
    c1 = base_rgb.copy()
    noise1 = rng.integers(-1, 2, size=base_rgb.shape, dtype=np.int16)
    c2 = np.clip(base_rgb.astype(np.int16) + noise1, 0, 255).astype(np.uint8)
    c3 = np.clip(base_rgb.astype(np.float32) * 1.015, 0, 255).astype(np.uint8)
    noise2 = rng.integers(-2, 3, size=base_rgb.shape, dtype=np.int16)
    c4 = np.clip(base_rgb.astype(np.int16) + noise2, 0, 255).astype(np.uint8)
    return [
        ("CTRL-01_identical", "无故障完全一致对照", c1),
        ("CTRL-02_lsb_dither_1", "无故障±1像素微噪对照", c2),
        ("CTRL-03_gamma_1pct", "无故障1.5%光照微漂移对照", c3),
        ("CTRL-04_dither_2", "无故障±2像素渲染微噪对照", c4),
    ]


def run_benchmark(baseline_path: Path | None = None) -> dict[str, Any]:
    if baseline_path is None:
        baseline_path = next((p for p in DEFAULT_BASELINE_CANDIDATES if p.is_file()), None)
    if baseline_path is None or not baseline_path.is_file():
        raise FileNotFoundError("No 16:9 baseline screenshot found for visual regression benchmark")

    with Image.open(baseline_path) as im:
        base_rgb = np.asarray(im.convert("RGB"))
    h, w, _ = base_rgb.shape

    faults = _build_12_fault_injections(base_rgb)
    controls = _build_4_clean_controls(base_rgb)

    fault_results = []
    tp = 0
    fn = 0
    latencies: list[float] = []
    for fid, desc, arr in faults:
        r = evaluate_frame_against_baseline(base_rgb, arr)
        latencies.append(r["latency_ms"])
        detected = not r["passed"]
        if detected:
            tp += 1
        else:
            fn += 1
        fault_results.append({
            "case_id": fid,
            "description": desc,
            "expected_fault": True,
            "detected": detected,
            "global_ssim": r["global_ssim"],
            "anomalies": r["anomalies"],
            "latency_ms": r["latency_ms"],
        })

    control_results = []
    fp = 0
    tn = 0
    for cid, desc, arr in controls:
        r = evaluate_frame_against_baseline(base_rgb, arr)
        latencies.append(r["latency_ms"])
        false_alarm = not r["passed"]
        if false_alarm:
            fp += 1
        else:
            tn += 1
        control_results.append({
            "case_id": cid,
            "description": desc,
            "expected_fault": False,
            "detected": false_alarm,
            "global_ssim": r["global_ssim"],
            "anomalies": r["anomalies"],
            "latency_ms": r["latency_ms"],
        })

    recall = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    precision = tp / max(1, tp + fp)
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    avg_ms = sum(latencies) / max(1, len(latencies))

    report = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "baseline_screenshot": str(baseline_path.relative_to(REPO_ROOT)).replace("\\", "/") if baseline_path.is_relative_to(REPO_ROOT) else str(baseline_path),
        "baseline_resolution": f"{w}x{h}",
        "algorithm": "Pure NumPy+Pillow Multi-Region SSIM + Edge Purple + Luma/Tile Anomaly Gate",
        "summary": {
            "fault_cases_total": len(faults),
            "fault_cases_detected": tp,
            "clean_controls_total": len(controls),
            "false_positives": fp,
            "recall": round(recall, 4),
            "false_positive_rate": round(fpr, 4),
            "precision": round(precision, 4),
            "f1_score": round(f1, 4),
            "avg_frame_latency_ms": round(avg_ms, 2),
            "max_frame_latency_ms": round(max(latencies), 2) if latencies else 0.0,
            "meets_sla": bool(recall >= 0.916 and fpr <= 0.10 and avg_ms < 150.0),
        },
        "fault_cases": fault_results,
        "control_cases": control_results,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    s = report["summary"]
    md = [
        "# Phase D5 C.2 确定性 SSIM 视觉回归门禁与 12 类故障注入自证报告",
        "",
        f"- 基准截图: `{report['baseline_screenshot']}` (`{report['baseline_resolution']}`)",
        f"- 故障检出率 (Recall): **`{s['recall']*100:.1f}%`** (`{s['fault_cases_detected']}/{s['fault_cases_total']}`)",
        f"- 误报率 (FPR): **`{s['false_positive_rate']*100:.1f}%`** (`{s['false_positives']}/{s['clean_controls_total']}`)",
        f"- F1 分数: **`{s['f1_score']:.4f}`**",
        f"- 平均单帧检测耗时: **`{s['avg_frame_latency_ms']:.2f} ms`**（SLA `< 150 ms`）",
        "",
        "## 12 类合成故障注入检出明细",
        "",
        "| Case ID | 故障类型 | 检出 | Global SSIM | 触发门禁规则 | 耗时 (ms) |",
        "| :--- | :--- | :---: | :---: | :--- | :---: |",
    ]
    for r in fault_results:
        md.append(
            f"| `{r['case_id']}` | {r['description']} | {'PASS (检出)' if r['detected'] else 'MISS'} | {r['global_ssim']:.4f} | `{', '.join(r['anomalies'][:2])}` | {r['latency_ms']:.2f} |"
        )
    md.extend([
        "",
        "## 4 组无故障微噪对照样本",
        "",
        "| Case ID | 对照类型 | 误报 | Global SSIM | 耗时 (ms) |",
        "| :--- | :--- | :---: | :---: | :---: |",
    ])
    for r in control_results:
        md.append(
            f"| `{r['case_id']}` | {r['description']} | {'FP (误报)' if r['detected'] else 'CLEAN'} | {r['global_ssim']:.4f} | {r['latency_ms']:.2f} |"
        )
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_benchmark()
    print(json.dumps(rep["summary"], ensure_ascii=False, indent=2))
    if not rep["summary"]["meets_sla"]:
        raise SystemExit(1)
