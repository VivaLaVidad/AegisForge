"""Phase 14 Stage A — Irreversible Visual Quality Baseline Manifest & Automated Visual Regression Gate.

Builds and enforces a deterministic quality firewall over all approved visual, UI, card,
material, audio, Release, and runtime-entry assets of 《聊斋志异·五行铸剑》.

Usage:
  python ue5_rift_echoes/Tools/phase14_visual_regression_gate.py --init-baseline
  python ue5_rift_echoes/Tools/phase14_visual_regression_gate.py --check
  python ue5_rift_echoes/Tools/phase14_visual_regression_gate.py --compare <baseline_shot> <candidate_shot>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_DIR = REPO_ROOT / "artifacts" / "phase14" / "visual_baseline"
BASELINE_SHOTS_DIR = BASELINE_DIR / "screenshots"
MANIFEST_PATH = BASELINE_DIR / "visual_baseline_sha256_manifest.json"
GATE_REPORT_PATH = BASELINE_DIR / "visual_regression_gate_last_run.json"

# Protected asset categories (zero deletion, zero unauthorized overwrite, zero resolution downgrade!)
PROTECTED_DIRS: dict[str, tuple[Path, tuple[str, ...]]] = {
    "legacy_gongbi_and_ui_raw": (
        REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopArt",
        (".png",),
    ),
    "phase13_fox_spirit_raw": (
        REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "Phase13_FoxSpirit",
        (".png", ".wav"),
    ),
    "phase13_ue5_textures": (
        REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Textures" / "Phase13",
        (".uasset",),
    ),
    "phase13_ue5_audio": (
        REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Audio" / "Phase13",
        (".uasset",),
    ),
    "phase13_ue5_materials": (
        REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Materials",
        (".uasset",),
    ),
}

PROTECTED_EXPLICIT_FILES: dict[str, Path] = {
    "active_release_pointer": REPO_ROOT / "data" / "releases" / "active_release.json",
    "uproject": REPO_ROOT / "ue5_rift_echoes" / "RiftEchoes.uproject",
    "launcher_bat": REPO_ROOT / "启动_神盾工坊_UE59与控制台.bat",
    "ue_init_entry": REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python" / "init_unreal.py",
    "phase13_stage_driver": REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python" / "aegis_tools" / "phase13_liaozhai_25d_stage.py",
    "shared_combat_resolver": REPO_ROOT / "apps" / "liaozhai_combat_kernel" / "resolver.py",
}

# Only strict immutable visual/release assets are hash-locked against ANY silent overwrite;
# runtime Python scripts are tracked separately (hash-recorded, allowed to evolve ONLY via audited PRs/gates).
IMMUTABLE_CATEGORIES = frozenset({
    "legacy_gongbi_and_ui_raw",
    "phase13_fox_spirit_raw",
    "phase13_ue5_textures",
    "phase13_ue5_audio",
    "phase13_ue5_materials",
})

BASELINE_SCREENSHOT_SOURCES: dict[str, dict[str, Any]] = {
    "wave1_idle_baseline": {
        "src": REPO_ROOT / "artifacts" / "phase13" / "after" / "01_after_wave1_idle.png",
        "map": "/Game/RiftTable/Maps/L_LanruoCourtyard_VS",
        "state": "WAVE1_PLAYER_TURN_IDLE",
        "camera": {"loc": [0.0, 960.0, 210.0], "rot": [0.0, -4.0, -90.0], "fov": 46.0},
    },
    "fox_observe_baseline": {
        "src": REPO_ROOT / "artifacts" / "phase13" / "after" / "02_fox_observe_telegraph.png",
        "map": "/Game/RiftTable/Maps/L_LanruoCourtyard_VS",
        "state": "WAVE1_FOX_OBSERVE_CAST_PEAK",
        "camera": {"loc": [0.0, 960.0, 210.0], "rot": [0.0, -4.0, -90.0], "fov": 46.0},
    },
    "fox_fire_lunge_baseline": {
        "src": REPO_ROOT / "artifacts" / "phase13" / "after" / "03_fox_fire_prep_orbs.png",
        "map": "/Game/RiftTable/Maps/L_LanruoCourtyard_VS",
        "state": "WAVE1_FOX_FIRE_LUNGE_ORBS",
        "camera": {"loc": [0.0, 960.0, 210.0], "rot": [0.0, -4.0, -90.0], "fov": 46.0},
    },
    "fox_death_dissolve_baseline": {
        "src": REPO_ROOT / "artifacts" / "phase13" / "after" / "07a_fox_death_kneel.png",
        "map": "/Game/RiftTable/Maps/L_LanruoCourtyard_VS",
        "state": "WAVE1_FOX_DEATH_DISSOLVE",
        "camera": {"loc": [0.0, 960.0, 210.0], "rot": [0.0, -4.0, -90.0], "fov": 46.0},
    },
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_output(args: list[str]) -> str:
    res = subprocess.run(["git", *args], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    return res.stdout.strip()


def _image_metrics(path: Path) -> dict[str, Any]:
    im = Image.open(path).convert("RGB")
    w, h = im.size
    arr = np.asarray(im, dtype=np.float32) / 255.0
    # Crop active gameplay viewport area (left ~79% width, middle ~78% height excluding UE editor chrome)
    vp = arr[int(h * 0.14) : int(h * 0.92), : int(w * 0.78), :]
    lum = 0.299 * vp[:, :, 0] + 0.587 * vp[:, :, 1] + 0.114 * vp[:, :, 2]
    # Sharpness proxy: mean absolute gradient magnitude (Laplacian/Sobel-like edge energy)
    gx = np.abs(np.diff(lum, axis=1)).mean()
    gy = np.abs(np.diff(lum, axis=0)).mean()
    edge_energy = float(gx + gy)
    # Colorfulness / saturation stats (detect neon blowouts or greyscale washouts)
    mx = vp.max(axis=2)
    mn = vp.min(axis=2)
    sat = np.where(mx > 1e-4, (mx - mn) / np.maximum(mx, 1e-4), 0.0)
    # 16x16 coarse structural fingerprint for fast SSIM-like correlation check
    thumb = np.asarray(Image.fromarray((vp * 255).astype(np.uint8)).resize((32, 18), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    hist_r, _ = np.histogram(vp[:, :, 0], bins=8, range=(0.0, 1.0), density=True)
    hist_g, _ = np.histogram(vp[:, :, 1], bins=8, range=(0.0, 1.0), density=True)
    hist_b, _ = np.histogram(vp[:, :, 2], bins=8, range=(0.0, 1.0), density=True)
    return {
        "width": w,
        "height": h,
        "mean_luma": round(float(lum.mean()), 4),
        "std_luma": round(float(lum.std()), 4),
        "edge_energy": round(edge_energy, 5),
        "mean_saturation": round(float(sat.mean()), 4),
        "neon_pixel_ratio": round(float(((sat > 0.85) & (mx > 0.85)).mean()), 5),
        "rgb_hist_8": [
            [round(float(x), 4) for x in hist_r],
            [round(float(x), 4) for x in hist_g],
            [round(float(x), 4) for x in hist_b],
        ],
        "thumb_mean_rgb": [round(float(thumb[:, :, c].mean()), 4) for c in range(3)],
    }


def compare_visual_frames(baseline_img: Path, candidate_img: Path) -> dict[str, Any]:
    """Compare a candidate gameplay frame against a locked VISUAL_QUALITY_BASELINE frame."""
    b = _image_metrics(baseline_img)
    c = _image_metrics(candidate_img)

    # Compute normalized histogram cosine similarity & coarse structural correlation
    bh = np.array(b["rgb_hist_8"], dtype=np.float32).ravel()
    ch = np.array(c["rgb_hist_8"], dtype=np.float32).ravel()
    hist_cos = float(np.dot(bh, ch) / max(1e-6, np.linalg.norm(bh) * np.linalg.norm(ch)))

    b_im = np.asarray(Image.open(baseline_img).convert("RGB").resize((160, 90), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    c_im = np.asarray(Image.open(candidate_img).convert("RGB").resize((160, 90), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    # Compare gameplay viewport slice only (left 78%, mid 78%)
    bv = b_im[12:82, :124, :]
    cv = c_im[12:82, :124, :]
    mae = float(np.abs(bv - cv).mean())
    b_flat = bv.ravel() - bv.mean()
    c_flat = cv.ravel() - cv.mean()
    struct_corr = float(np.dot(b_flat, c_flat) / max(1e-6, np.linalg.norm(b_flat) * np.linalg.norm(c_flat)))

    failures: list[str] = []
    if c["width"] < b["width"] or c["height"] < b["height"]:
        failures.append(f"RESOLUTION_DOWNGRADE: candidate {c['width']}x{c['height']} < baseline {b['width']}x{b['height']}")
    if c["edge_energy"] < b["edge_energy"] * 0.72:
        failures.append(f"SHARPNESS_DROP: edge_energy {c['edge_energy']} < 72% of baseline {b['edge_energy']}")
    if hist_cos < 0.85:
        failures.append(f"PALETTE_DRIFT: color histogram cosine {hist_cos:.4f} < 0.85")
    if c["neon_pixel_ratio"] > max(0.06, b["neon_pixel_ratio"] * 2.5 + 0.02):
        failures.append(f"NEON_BLOWOUT: neon_pixel_ratio {c['neon_pixel_ratio']} exceeds baseline {b['neon_pixel_ratio']}")
    if struct_corr < 0.72:
        failures.append(f"COMPOSITION_REGRESSION: structural correlation {struct_corr:.4f} < 0.72 (mae={mae:.4f})")

    return {
        "passed": len(failures) == 0,
        "baseline_path": str(baseline_img),
        "candidate_path": str(candidate_img),
        "hist_cosine": round(hist_cos, 4),
        "structural_corr": round(struct_corr, 4),
        "viewport_mae": round(mae, 4),
        "baseline_metrics": b,
        "candidate_metrics": c,
        "failures": failures,
    }


def init_baseline() -> dict[str, Any]:
    BASELINE_SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    active_rel = json.loads((REPO_ROOT / "data" / "releases" / "active_release.json").read_text(encoding="utf-8"))

    assets_by_cat: dict[str, list[dict[str, Any]]] = {}
    total_files = 0
    for cat, (root_dir, exts) in PROTECTED_DIRS.items():
        entries: list[dict[str, Any]] = []
        if root_dir.is_dir():
            for p in sorted(root_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in exts:
                    continue
                if cat == "phase13_ue5_materials" and not (
                    p.name.startswith("M_Liaozhai_")
                    or p.name.startswith("M_P13_")
                    or p.name.startswith("MI_P13_")
                    or p.name.startswith("MI_CHAR_")
                    or p.name.startswith("MI_BG_")
                    or p.name.startswith("M_HD25D_")
                ):
                    continue
                rec: dict[str, Any] = {
                    "rel_path": p.relative_to(REPO_ROOT).as_posix(),
                    "size_bytes": p.stat().st_size,
                    "sha256": _sha256(p),
                }
                if p.suffix.lower() == ".png":
                    with Image.open(p) as im:
                        rec["width"], rec["height"] = im.size
                entries.append(rec)
                total_files += 1
        assets_by_cat[cat] = entries

    tracked_files: dict[str, dict[str, Any]] = {}
    for key, fp in PROTECTED_EXPLICIT_FILES.items():
        if fp.is_file():
            tracked_files[key] = {
                "rel_path": fp.relative_to(REPO_ROOT).as_posix(),
                "size_bytes": fp.stat().st_size,
                "sha256": _sha256(fp),
                "immutable": key in {"active_release_pointer", "uproject", "shared_combat_resolver"},
            }
            total_files += 1

    baseline_shots: dict[str, dict[str, Any]] = {}
    for skey, sinfo in BASELINE_SCREENSHOT_SOURCES.items():
        src: Path = sinfo["src"]
        if not src.is_file():
            raise FileNotFoundError(f"Missing baseline screenshot source: {src}")
        dst = BASELINE_SHOTS_DIR / f"{skey}.png"
        shutil.copy2(src, dst)
        baseline_shots[skey] = {
            "rel_path": dst.relative_to(REPO_ROOT).as_posix(),
            "source_rel_path": src.relative_to(REPO_ROOT).as_posix(),
            "sha256": _sha256(dst),
            "map": sinfo["map"],
            "state": sinfo["state"],
            "camera": sinfo["camera"],
            "metrics": _image_metrics(dst),
        }

    manifest = {
        "baseline_id": "VISUAL_QUALITY_BASELINE",
        "git_tag": "visual-baseline-approved",
        "backup_branches": [
            "backup/phase12-b81e0b3",
            "backup/phase13-visual-baseline-d81a44a",
        ],
        "git_head": _git_output(["rev-parse", "HEAD"]),
        "git_branch": _git_output(["branch", "--show-current"]),
        "verified_ancestors": {
            "phase11_763c4da": _git_output(["rev-parse", "763c4da"]),
            "phase12_b81e0b3": _git_output(["rev-parse", "b81e0b3"]),
            "phase12_1_4f6f48e": _git_output(["rev-parse", "4f6f48e"]),
            "phase13_d81a44a": _git_output(["rev-parse", "d81a44a"]),
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
        "active_official_release": active_rel,
        "total_protected_files": total_files,
        "immutable_categories": sorted(IMMUTABLE_CATEGORIES),
        "protected_assets": assets_by_cat,
        "tracked_entry_files": tracked_files,
        "visual_baseline_screenshots": baseline_shots,
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def check_baseline() -> dict[str, Any]:
    if not MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"Missing baseline manifest: {MANIFEST_PATH}. Run --init-baseline first.")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    violations: list[str] = []
    checked_immutable = 0
    checked_shots = 0

    for cat in manifest["immutable_categories"]:
        for rec in manifest["protected_assets"].get(cat, []):
            fp = REPO_ROOT / rec["rel_path"]
            checked_immutable += 1
            if not fp.is_file():
                violations.append(f"DELETED_ASSET: {rec['rel_path']}")
                continue
            cur_sha = _sha256(fp)
            if cur_sha != rec["sha256"]:
                violations.append(f"MODIFIED_IMMUTABLE_ASSET: {rec['rel_path']} (expected {rec['sha256'][:12]}, got {cur_sha[:12]})")
            if "width" in rec and fp.suffix.lower() == ".png":
                with Image.open(fp) as im:
                    w, h = im.size
                if w < rec["width"] or h < rec["height"]:
                    violations.append(f"RESOLUTION_DOWNGRADE: {rec['rel_path']} ({w}x{h} < {rec['width']}x{rec['height']})")

    for key, rec in manifest["tracked_entry_files"].items():
        fp = REPO_ROOT / rec["rel_path"]
        if not fp.is_file():
            violations.append(f"DELETED_ENTRY_FILE: {rec['rel_path']}")
            continue
        if rec.get("immutable") and _sha256(fp) != rec["sha256"]:
            violations.append(f"MODIFIED_LOCKED_FILE: {rec['rel_path']} ({key})")

    shot_results: dict[str, Any] = {}
    for skey, srec in manifest["visual_baseline_screenshots"].items():
        bp = REPO_ROOT / srec["rel_path"]
        sp = REPO_ROOT / srec["source_rel_path"]
        checked_shots += 1
        if not bp.is_file():
            violations.append(f"DELETED_BASELINE_SHOT: {srec['rel_path']}")
            continue
        if _sha256(bp) != srec["sha256"]:
            violations.append(f"TAMPERED_BASELINE_SHOT: {srec['rel_path']}")
            continue
        if sp.is_file():
            cmp_res = compare_visual_frames(bp, sp)
            shot_results[skey] = {
                "passed": cmp_res["passed"],
                "hist_cosine": cmp_res["hist_cosine"],
                "structural_corr": cmp_res["structural_corr"],
                "failures": cmp_res["failures"],
            }
            if not cmp_res["passed"]:
                violations.extend([f"VISUAL_REGRESSION[{skey}]: {f}" for f in cmp_res["failures"]])

    # Verify read-only Git tag & backup branches (or verified ancestor commits on fresh clones) exist!
    tag_commit = _git_output(["rev-list", "-n", "1", "visual-baseline-approved"])
    if not tag_commit:
        expected_d81 = manifest.get("verified_ancestors", {}).get("phase13_d81a44a", "")
        if (
            expected_d81
            and subprocess.run(
                ["git", "merge-base", "--is-ancestor", expected_d81, "HEAD"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                check=False,
            ).returncode
            == 0
        ):
            tag_commit = expected_d81
        else:
            violations.append("MISSING_GIT_TAG: visual-baseline-approved")
    ancestor_map = {
        "backup/phase12-b81e0b3": manifest.get("verified_ancestors", {}).get("phase12_b81e0b3", ""),
        "backup/phase13-visual-baseline-d81a44a": manifest.get("verified_ancestors", {}).get("phase13_d81a44a", ""),
    }
    for bname in manifest.get("backup_branches", []):
        has_ref = bool(
            _git_output(["rev-parse", "--verify", f"refs/heads/{bname}"])
            or _git_output(["rev-parse", "--verify", f"refs/remotes/origin/{bname}"])
        )
        if not has_ref:
            anc_sha = ancestor_map.get(bname, "")
            has_anc = bool(
                anc_sha
                and subprocess.run(
                    ["git", "merge-base", "--is-ancestor", anc_sha, "HEAD"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    check=False,
                ).returncode
                == 0
            )
            if not has_anc:
                violations.append(f"MISSING_BACKUP_BRANCH: {bname}")

    report = {
        "gate_passed": len(violations) == 0,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "checked_immutable_assets": checked_immutable,
        "checked_baseline_shots": checked_shots,
        "git_tag_commit": tag_commit,
        "shot_comparisons": shot_results,
        "violations": violations,
    }
    GATE_REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init-baseline", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--compare", nargs=2, metavar=("BASELINE", "CANDIDATE"))
    args = ap.parse_args()

    if args.init_baseline:
        m = init_baseline()
        print(json.dumps({
            "action": "init_baseline",
            "total_protected_files": m["total_protected_files"],
            "baseline_shots": len(m["visual_baseline_screenshots"]),
            "manifest": str(MANIFEST_PATH),
        }, ensure_ascii=False))
        return 0
    if args.compare:
        res = compare_visual_frames(Path(args.compare[0]), Path(args.compare[1]))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["passed"] else 2
    rep = check_baseline()
    print(json.dumps({
        "action": "check",
        "gate_passed": rep["gate_passed"],
        "checked_immutable_assets": rep["checked_immutable_assets"],
        "checked_baseline_shots": rep["checked_baseline_shots"],
        "violations_count": len(rep["violations"]),
    }, ensure_ascii=False))
    return 0 if rep["gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
