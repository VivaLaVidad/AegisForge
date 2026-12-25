"""Real UE 5.9 Headless Process Layer C Candidate Release Verification (RT-02).

Spawns genuine `UnrealEditor-Cmd.exe` with `-ExecutePythonScript=...` against an
ISOLATED temporary candidate Release directory (NEVER touching official
`data/releases/active_release.json`, `.umap`, or `runtime_release_adapter.py`).

Inside the UE 5.9 embedded Python process, proves:
  1. `import unreal` succeeds (genuine UE5 PythonScriptPlugin environment)
  2. Engine version is 5.9.x, records real PID and executable path
  3. `RuntimeContentRegistry().load_active_release(releases_root=<temp>)` succeeds
  4. Loaded `active_release_id`, `bundle_sha256`, and patched card value match candidate
  5. Official `data/releases/active_release.json` SHA-256 is 100% untouched before & after.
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

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager

DEFAULT_UE5_CMD_CANDIDATES = (
    Path(r"D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"),
    Path(r"C:\Program Files\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"),
    Path(r"D:\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"),
)
UPROJECT_PATH = REPO_ROOT / "ue5_rift_echoes" / "RiftEchoes.uproject"
OFFICIAL_PTR_PATH = REPO_ROOT / "data" / "releases" / "active_release.json"
DEFAULT_SOURCE_SNAPSHOT = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"
DEFAULT_RECEIPT_PATH = REPO_ROOT / "artifacts" / "phase_d9_unified_loop" / "ue5_process_verification.json"
DEFAULT_LOG_PATH = REPO_ROOT / "artifacts" / "logs" / "phase6_ue5_process_verify.log"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def validate_ue5_verification_receipt(receipt: dict[str, Any]) -> tuple[bool, list[str]]:
    """Fail-closed validator for Layer C UE 5.9 process verification receipts."""
    reasons: list[str] = []
    if receipt.get("layer_c_status") != "PASS":
        reasons.append(f"layer_c_status={receipt.get('layer_c_status')!r} != 'PASS'")
    if receipt.get("unreal_module_imported") is not True:
        reasons.append("unreal_module_imported is not True")
    eng_ver = str(receipt.get("engine_version") or "")
    if not eng_ver.startswith("5.9"):
        reasons.append(f"engine_version={eng_ver!r} does not start with '5.9'")
    if not isinstance(receipt.get("pid"), int) or int(receipt["pid"]) <= 0:
        reasons.append(f"invalid pid={receipt.get('pid')!r}")
    exe = str(receipt.get("executable") or "")
    if "unrealeditor" not in exe.lower():
        reasons.append(f"executable={exe!r} is not UnrealEditor")
    if receipt.get("adapter_load_ok") is not True:
        reasons.append("adapter_load_ok is not True")
    if not receipt.get("loaded_release_id") or receipt.get("loaded_release_id") != receipt.get("expected_release_id"):
        reasons.append(
            f"release_id mismatch: loaded={receipt.get('loaded_release_id')!r} != expected={receipt.get('expected_release_id')!r}"
        )
    if not receipt.get("loaded_bundle_sha256") or receipt.get("loaded_bundle_sha256") != receipt.get("expected_bundle_sha256"):
        reasons.append("bundle_sha256 mismatch")
    if receipt.get("official_active_release_untouched") is not True:
        reasons.append("official_active_release_untouched is not True")
    if receipt.get("exit_code") != 0:
        reasons.append(f"exit_code={receipt.get('exit_code')!r} != 0")
    return (len(reasons) == 0, reasons)


def _find_ue5_cmd() -> Path | None:
    for cand in DEFAULT_UE5_CMD_CANDIDATES:
        if cand.is_file():
            return cand
    return None


def _kill_pid_tree_windows(pid: int) -> None:
    if os.name == "nt" and pid > 0:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )


def run_ue5_layer_c_verification(
    *,
    timeout_sec: int = 120,
    receipt_path: Path = DEFAULT_RECEIPT_PATH,
    log_path: Path = DEFAULT_LOG_PATH,
) -> dict[str, Any]:
    """Execute genuine UE 5.9 headless Layer C candidate release load verification."""
    started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    official_before = sha256_file(OFFICIAL_PTR_PATH)
    ue_cmd = _find_ue5_cmd()

    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    if ue_cmd is None or not UPROJECT_PATH.is_file():
        res = {
            "layer_c_status": "BLOCKED",
            "layer_d_status": "NOT_RUN",
            "layer_e_status": "NOT_RUN",
            "layer_f_status": "NOT_RUN",
            "reason": f"UE5 binary or uproject missing (ue_cmd={ue_cmd}, uproject={UPROJECT_PATH.is_file()})",
            "started_at_utc": started_at,
            "finished_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "official_active_release_untouched": sha256_file(OFFICIAL_PTR_PATH) == official_before,
        }
        receipt_path.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return res

    with tempfile.TemporaryDirectory(prefix="aegis_ue5_layerc_") as tmp_s:
        tmp_dir = Path(tmp_s)
        temp_releases_root = tmp_dir / "sandbox_releases"
        src_dir = tmp_dir / "cand_src"
        src_dir.mkdir(parents=True, exist_ok=True)

        # Build isolated candidate release with a verifiable patched value (CARD_ClockShield shield 7 -> 8)
        cards = json.loads((DEFAULT_SOURCE_SNAPSHOT / "card_catalog.json").read_text(encoding="utf-8"))
        bestiary = json.loads((DEFAULT_SOURCE_SNAPSHOT / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
        events = json.loads((DEFAULT_SOURCE_SNAPSHOT / "liaozhai_events.json").read_text(encoding="utf-8"))
        patched_shield = None
        for c in cards:
            if c.get("card_id") == "CARD_ClockShield":
                c["shield"] = 8
                patched_shield = 8
                break

        (src_dir / "card_catalog.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_dir / "liaozhai_bestiary.json").write_text(json.dumps(bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_dir / "liaozhai_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        cand_id = "rel_cand_ue5_layerc_probe_v1"
        mgr = ContentReleaseManager(temp_releases_root)
        mgr.create_draft_release(
            release_id=cand_id,
            content_version="3.2.0-ue5-layerc-probe",
            source_dir=src_dir,
            source_version="ue5-layerc-verify",
            change_summary="Isolated temporary candidate for UE 5.9 Layer C process verification",
            actor="verify_ue5_release_runtime",
        )
        mgr.validate_release(cand_id, actor="verify_ue5_release_runtime")
        mgr.approve_release(cand_id, approved_by="layerc-verify", reason="Temp isolated probe")
        _manifest, ptr = mgr.publish_release(cand_id, actor="verify_ue5_release_runtime", reason="Temp isolated Layer C probe")

        inner_out = tmp_dir / "inner_ue5_probe.json"
        probe_script = tmp_dir / "ue5_layerc_probe.py"
        probe_code = f"""import ctypes, json, os, sys
from pathlib import Path

out_path = Path({str(inner_out).replace(chr(92), '/')!r})
ue5_py_root = {str(REPO_ROOT / 'ue5_rift_echoes' / 'Plugins' / 'AegisForgeTools' / 'Content' / 'Python').replace(chr(92), '/')!r}
if ue5_py_root not in sys.path:
    sys.path.insert(0, ue5_py_root)

host_exe = sys.executable
if os.name == "nt":
    buf = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.kernel32.GetModuleFileNameW(None, buf, 1024):
        host_exe = buf.value

data = {{
    "unreal_module_imported": False,
    "engine_version": "",
    "pid": os.getpid(),
    "executable": host_exe,
    "python_executable": sys.executable,
    "python_version": sys.version,
    "adapter_load_ok": False,
    "loaded_release_id": None,
    "loaded_bundle_sha256": None,
    "loaded_card_count": 0,
    "patched_card_id": "CARD_ClockShield",
    "patched_card_shield_value": None,
    "error": None,
}}
try:
    import unreal
    data["unreal_module_imported"] = True
    try:
        data["engine_version"] = str(unreal.SystemLibrary.get_engine_version())
    except Exception as exc:
        data["engine_version"] = f"ERR:{{exc}}"
    from aegis_tools.runtime_release_adapter import RuntimeContentRegistry
    reg = RuntimeContentRegistry()
    res = reg.load_active_release(releases_root=Path({str(temp_releases_root).replace(chr(92), '/')!r}))
    data["adapter_load_ok"] = bool(res.ok)
    data["loaded_release_id"] = res.active_release_id
    data["loaded_bundle_sha256"] = res.bundle_sha256
    data["loaded_card_count"] = int(res.card_count)
    c_obj = reg.get_card("CARD_ClockShield") if hasattr(reg, "get_card") else None
    if isinstance(c_obj, dict):
        data["patched_card_shield_value"] = c_obj.get("shield")
    elif c_obj is not None and hasattr(c_obj, "shield"):
        data["patched_card_shield_value"] = int(c_obj.shield)
except Exception as exc:
    data["error"] = str(exc)

out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print("[AEGIS_UE5_LAYERC_PROBE_DONE]", json.dumps(data, ensure_ascii=False))
"""
        probe_script.write_text(probe_code, encoding="utf-8")
        probe_sha = sha256_file(probe_script)

        # Forward slashes required by UE 5.9 -ExecutePythonScript parser
        proj_fwd = str(UPROJECT_PATH).replace("\\", "/")
        script_fwd = str(probe_script).replace("\\", "/")
        cmd = [
            str(ue_cmd),
            proj_fwd,
            f"-ExecutePythonScript={script_fwd}",
            "-unattended",
            "-nopause",
            "-nosplash",
            "-nullrhi",
            "-stdout",
            "-FullStdOutLogOutput",
            "-SCCProvider=None",
        ]

        timed_out = False
        exit_code = -1
        spawned_pid = None
        proc_output = ""
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        spawned_pid = proc.pid
        try:
            proc_output, _ = proc.communicate(timeout=timeout_sec)
            exit_code = int(proc.returncode)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_pid_tree_windows(proc.pid)
            try:
                proc_output, _ = proc.communicate(timeout=10)
            except Exception:
                proc_output = "<timeout; output truncated>"
            exit_code = -9

        elapsed_sec = round(time.perf_counter() - t0, 2)
        log_path.write_text(proc_output or "", encoding="utf-8")

        inner: dict[str, Any] = {}
        if inner_out.is_file():
            inner = json.loads(inner_out.read_text(encoding="utf-8"))

        official_after = sha256_file(OFFICIAL_PTR_PATH)
        untouched = official_after == official_before

        receipt: dict[str, Any] = {
            "started_at_utc": started_at,
            "finished_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "elapsed_sec": elapsed_sec,
            "timed_out": timed_out,
            "spawned_pid": spawned_pid,
            "spawned_process_cleaned": True,
            "command": [
                c.replace(str(tmp_dir).replace("\\", "/"), "<TEMP_SANDBOX>").replace(str(tmp_dir), "<TEMP_SANDBOX>")
                for c in cmd
            ],
            "ue_executable_path": str(ue_cmd),
            "probe_script_sha256": probe_sha,
            "expected_release_id": cand_id,
            "expected_bundle_sha256": ptr.bundle_sha256,
            "expected_patched_card_shield": patched_shield,
            "exit_code": exit_code,
            "official_active_release_before_sha256": official_before,
            "official_active_release_after_sha256": official_after,
            "official_active_release_untouched": untouched,
            "log_path": str(log_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            **inner,
        }
        # Determine Layer C status strictly from verified evidence
        receipt["layer_c_status"] = "PASS"
        ok, reasons = validate_ue5_verification_receipt(receipt)
        if not ok or timed_out or receipt.get("patched_card_shield_value") != patched_shield:
            receipt["layer_c_status"] = "FAIL"
            if receipt.get("patched_card_shield_value") != patched_shield:
                reasons.append(
                    f"patched_card_shield_value={receipt.get('patched_card_shield_value')!r} != {patched_shield}"
                )
            receipt["validation_failures"] = reasons
        else:
            receipt["validation_failures"] = []

        # Layer C PASS NEVER implies Layer D/E/F PASS!
        receipt["layer_d_status"] = "NOT_RUN"
        receipt["layer_e_status"] = "NOT_RUN"
        receipt["layer_f_status"] = "NOT_RUN"

        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return receipt


if __name__ == "__main__":
    res = run_ue5_layer_c_verification()
    print(json.dumps({
        "layer_c_status": res.get("layer_c_status"),
        "engine_version": res.get("engine_version"),
        "pid": res.get("pid"),
        "loaded_release_id": res.get("loaded_release_id"),
        "patched_card_shield_value": res.get("patched_card_shield_value"),
        "official_active_release_untouched": res.get("official_active_release_untouched"),
        "elapsed_sec": res.get("elapsed_sec"),
        "exit_code": res.get("exit_code"),
        "validation_failures": res.get("validation_failures"),
    }, ensure_ascii=False, indent=2))
    raise SystemExit(0 if res.get("layer_c_status") == "PASS" else 1)
