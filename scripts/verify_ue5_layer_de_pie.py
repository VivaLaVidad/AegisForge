"""Phase D9-CloseLastGaps Task 2 — UE 5.9 Layer D + Layer E (1600x900 GUI PIE) Sandbox Release Verifier.

Spawns real `UnrealEditor.exe` against an ISOLATED temporary candidate Release
(`CARD_ClockShield` shield 7 -> 8) via `AEGISFORGE_RELEASES_ROOT` + `AEGISFORGE_RELEASE_CHANNEL=default`:
  - NEVER touches `data/releases/active_release.json` or either `.umap`
  - Verifies Layer D structured log `[UE5_LAYER_D_CONTENT_VERIFIED]`
  - Captures Layer E real 16:9 PIE screenshot (`artifacts/phase_d9_unified_loop/ue5_layer_e_sandbox_release_pie.png`)
  - Programmatically checks `REAL_RUNTIME_ERROR == 0`, `LogScript: Error == 0`, `max_purple_void_ratio == 0.0`
  - Verifies SHA-256 zero drift on both `.umap` files and `data/releases/active_release.json`.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager
from apps.forge_harness.state_store import atomic_write_json_file

UE5_EDITOR_EXE = Path(r"D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe")
UPROJECT_PATH = REPO_ROOT / "ue5_rift_echoes" / "RiftEchoes.uproject"
DRIVER_SCRIPT = REPO_ROOT / "ue5_rift_echoes" / "Tools" / "ue5_layer_de_pie_driver.py"
SOURCE_SNAPSHOT = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"

OFFICIAL_PTR = REPO_ROOT / "data" / "releases" / "active_release.json"
UMAP_VS = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"
UMAP_MAIN = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_RiftTable_Main.umap"

OUT_SHOT = REPO_ROOT / "artifacts" / "phase_d9_unified_loop" / "ue5_layer_e_sandbox_release_pie.png"
OUT_JSON = REPO_ROOT / "artifacts" / "phase_d9_unified_loop" / "ue5_layer_de_verification.json"
OUT_LOG = REPO_ROOT / "artifacts" / "logs" / "phase_d9_ue5_layer_de_pie.log"


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def _purple_void_ratio(img_path: Path) -> float:
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    px = im.load()
    band = max(4, min(w, h) // 40)
    total = 0
    purple = 0
    for y in list(range(band)) + list(range(h - band, h)):
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            total += 1
            if r > 90 and b > 100 and (r - g) > 25 and (b - g) > 25:
                purple += 1
    for x in list(range(band)) + list(range(w - band, w)):
        for y in range(0, h, 2):
            r, g, b = px[x, y]
            total += 1
            if r > 90 and b > 100 and (r - g) > 25 and (b - g) > 25:
                purple += 1
    return round(purple / max(1, total), 6)


def _kill_tree(pid: int) -> None:
    if os.name == "nt" and pid > 0:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, check=False)


def main() -> int:
    before_hashes = {
        "active_release.json": _sha256(OFFICIAL_PTR),
        "L_LanruoCourtyard_VS.umap": _sha256(UMAP_VS),
        "L_RiftTable_Main.umap": _sha256(UMAP_MAIN),
    }
    started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    t0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="aegis_ue5_layerde_") as tmp_s:
        tmp_dir = Path(tmp_s)
        sb_releases = tmp_dir / "sandbox_releases"
        src_dir = tmp_dir / "cand_src"
        src_dir.mkdir(parents=True, exist_ok=True)

        cards = json.loads((SOURCE_SNAPSHOT / "card_catalog.json").read_text(encoding="utf-8"))
        bestiary = json.loads((SOURCE_SNAPSHOT / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
        events = json.loads((SOURCE_SNAPSHOT / "liaozhai_events.json").read_text(encoding="utf-8"))
        for c in cards:
            if c.get("card_id") == "CARD_ClockShield":
                c["shield"] = 8
                break
        (src_dir / "card_catalog.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_dir / "liaozhai_bestiary.json").write_text(json.dumps(bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_dir / "liaozhai_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        cand_id = "rel_cand_ue5_layerde_pie_v1"
        mgr = ContentReleaseManager(sb_releases)
        mgr.create_draft_release(
            release_id=cand_id,
            content_version="3.2.0-layer-de-pie",
            source_dir=src_dir,
            source_version="layer-de-pie-verify",
            change_summary="Isolated candidate (CARD_ClockShield shield 7->8) for Layer D+E PIE verification",
            actor="verify_ue5_layer_de_pie",
        )
        mgr.validate_release(cand_id, actor="verify_ue5_layer_de_pie")
        mgr.approve_release(cand_id, approved_by="layer-de-verify", reason="Temp isolated PIE probe")
        _m, ptr = mgr.publish_release(cand_id, actor="verify_ue5_layer_de_pie", reason="Temp isolated PIE probe")

        inner_receipt = tmp_dir / "inner_layer_de.json"
        env = dict(os.environ)
        env["AEGISFORGE_PIE_AUDIT"] = "1"
        env["AEGISFORGE_RELEASES_ROOT"] = str(sb_releases)
        env["AEGISFORGE_RELEASE_CHANNEL"] = "default"
        env["AEGISFORGE_LAYER_DE_OUT"] = str(inner_receipt)
        env["AEGISFORGE_LAYER_DE_SHOT"] = str(OUT_SHOT)
        env["AEGISFORGE_EXPECTED_RELEASE_ID"] = cand_id
        env["AEGISFORGE_EXPECTED_BUNDLE_SHA"] = ptr.bundle_sha256
        env["AEGISFORGE_EXPECTED_CARD_ID"] = "CARD_ClockShield"
        env["AEGISFORGE_EXPECTED_NEW_VAL"] = "8"
        env["D5_PIE_RES_X"] = "1600"
        env["D5_PIE_RES_Y"] = "900"

        proj_fwd = str(UPROJECT_PATH).replace("\\", "/")
        drv_fwd = str(DRIVER_SCRIPT).replace("\\", "/")
        cmd = [
            str(UE5_EDITOR_EXE),
            proj_fwd,
            f"-ExecCmds=py {drv_fwd}",
            "-unattended",
            "-nopause",
            "-nosplash",
            "-stdout",
            "-FullStdOutLogOutput",
            "-SCCProvider=None",
        ]

        OUT_LOG.parent.mkdir(parents=True, exist_ok=True)
        timed_out = False
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        spawned_pid = proc.pid
        try:
            out_txt, _ = proc.communicate(timeout=150)
            exit_code = int(proc.returncode)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc.pid)
            try:
                out_txt, _ = proc.communicate(timeout=10)
            except Exception:
                out_txt = "<timeout>"
            exit_code = -9

        OUT_LOG.write_text(out_txt or "", encoding="utf-8")
        inner = json.loads(inner_receipt.read_text(encoding="utf-8")) if inner_receipt.is_file() else {}

    elapsed_sec = round(time.perf_counter() - t0, 2)
    after_hashes = {
        "active_release.json": _sha256(OFFICIAL_PTR),
        "L_LanruoCourtyard_VS.umap": _sha256(UMAP_VS),
        "L_RiftTable_Main.umap": _sha256(UMAP_MAIN),
    }
    zero_drift = before_hashes == after_hashes

    log_lines = (out_txt or "").splitlines()
    runtime_errors = [l for l in log_lines if "REAL_RUNTIME_ERROR" in l]
    script_errors = [l for l in log_lines if "LogScript: Error" in l]
    layer_d_log_lines = [l for l in log_lines if "[UE5_LAYER_D_CONTENT_VERIFIED]" in l]

    shot_exists = OUT_SHOT.is_file()
    purple_ratio = _purple_void_ratio(OUT_SHOT) if shot_exists else 1.0
    shot_wh = list(Image.open(OUT_SHOT).size) if shot_exists else [0, 0]

    layer_d_pass = bool(inner.get("layer_d", {}).get("ok") and len(layer_d_log_lines) >= 1)
    layer_e_pass = bool(
        shot_exists
        and len(runtime_errors) == 0
        and len(script_errors) == 0
        and purple_ratio == 0.0
        and not timed_out
        and zero_drift
    )

    report = {
        "started_at_utc": started_at,
        "finished_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "elapsed_sec": elapsed_sec,
        "timed_out": timed_out,
        "spawned_pid": spawned_pid,
        "exit_code": exit_code,
        "engine_version": inner.get("engine_version"),
        "candidate_release_id": cand_id,
        "candidate_bundle_sha256": ptr.bundle_sha256,
        "layer_d_status": "PASS" if layer_d_pass else "FAIL",
        "layer_e_status": "PASS" if layer_e_pass else "FAIL",
        "layer_f_status": "BLOCKED",
        "layer_f_reason": "UE 5.9 PythonScriptPlugin is UncookedOnly (editor-only); standalone Win64 Shipping EXE requires C++ migration.",
        "layer_d_detail": inner.get("layer_d"),
        "layer_d_log_lines": layer_d_log_lines,
        "layer_e_screenshot_path": str(OUT_SHOT.relative_to(REPO_ROOT)).replace("\\", "/"),
        "layer_e_screenshot_wh": shot_wh,
        "max_purple_void_ratio": purple_ratio,
        "real_runtime_error_count": len(runtime_errors),
        "log_script_error_count": len(script_errors),
        "protected_assets_before_sha256": before_hashes,
        "protected_assets_after_sha256": after_hashes,
        "protected_assets_zero_drift": zero_drift,
        "log_path": str(OUT_LOG.relative_to(REPO_ROOT)).replace("\\", "/"),
    }
    atomic_write_json_file(OUT_JSON, report)
    print(json.dumps({
        "layer_d_status": report["layer_d_status"],
        "layer_e_status": report["layer_e_status"],
        "layer_f_status": report["layer_f_status"],
        "engine_version": report["engine_version"],
        "candidate_release_id": cand_id,
        "card_shield_value": (report["layer_d_detail"] or {}).get("new_val"),
        "screenshot_wh": shot_wh,
        "max_purple_void_ratio": purple_ratio,
        "real_runtime_error_count": len(runtime_errors),
        "log_script_error_count": len(script_errors),
        "protected_assets_zero_drift": zero_drift,
        "elapsed_sec": elapsed_sec,
    }, ensure_ascii=False, indent=2))
    return 0 if (layer_d_pass and layer_e_pass) else 1


if __name__ == "__main__":
    raise SystemExit(main())
