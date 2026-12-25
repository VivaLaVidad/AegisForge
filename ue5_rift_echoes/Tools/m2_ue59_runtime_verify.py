"""Real Unreal Engine 5.9 Automation Verification Script for Phase 2 M2.

Invoked inside real UE 5.9 (`UnrealEditor-Cmd.exe RiftEchoes.uproject -ExecutePythonScript=...`):
1. Verifies real UE 5.9 engine runtime, embedded Python 3.13, registered UClasses, and T_CARD_EmberSlash asset.
2. Verifies M1 Active Release (`rel_m1_copy_aligned_v1`) loads via pure-stdlib `RuntimeContentRegistry`.
3. Benchmarks 20 real iterations of pointer/manifest/hash/parse/build latency inside UE 5.9.
4. Verifies tamper fail-closed (`FILE_HASH_MISMATCH`) + Last-Known-Good preservation inside UE 5.9.
5. Executes `CARD_EmberSlash` via shared `resolve_card_on_target` against Wave-1 enemies and logs state diffs.
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
import sys
import tempfile
from pathlib import Path

import unreal

from aegis_tools import rift_table_game
from aegis_tools.runtime_release_adapter import (
    ReleaseErrorCode,
    RuntimeContentRegistry,
)
from apps.liaozhai_combat_kernel.resolver import resolve_card_on_target


def main() -> None:
    engine_ver = str(unreal.SystemLibrary.get_engine_version())
    project_dir = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
    py_ver = sys.version.split()[0]

    unreal.log(f"[M2_UE59_VERIFY] Engine={engine_ver} Python={py_ver} ProjectDir={project_dir}")

    # 1. Verify UE 5.9 UClasses & vertical-slice card Texture2D asset
    gm_cls = rift_table_game.RiftTableGameMode
    hud_cls = rift_table_game.RiftTableHUD
    pc_cls = rift_table_game.RiftTableController
    assert gm_cls is not None and hud_cls is not None and pc_cls is not None

    ember_tex = unreal.load_asset("/Game/RiftTable/Textures/T_CARD_EmberSlash")
    map_exists = unreal.EditorAssetLibrary.does_asset_exist("/Game/RiftTable/Maps/L_RiftTable_Main")
    assert map_exists, "Map /Game/RiftTable/Maps/L_RiftTable_Main missing!"
    assert ember_tex is not None, "Texture /Game/RiftTable/Textures/T_CARD_EmberSlash missing!"

    # 2. Verify M1 Active Release loading inside real UE 5.9
    reg = RuntimeContentRegistry(project_dir=project_dir)
    res = reg.load_active_release()
    assert res.ok, f"Release load failed inside UE 5.9: {res.to_log_dict()}"
    assert res.active_release_id == "rel_m1_copy_aligned_v1"
    assert res.card_count == 24
    assert res.wave_count == 5
    assert res.event_count == 4

    ember = reg.get_vertical_slice_card()
    assert ember is not None and ember.card_id == "CARD_EmberSlash"
    assert "×1.65" in ember.desc_zh and "×2" not in ember.desc_zh

    # Also verify rift_table_game's module-level loader resolved the exact same release
    rt_res = rift_table_game._ensure_release_loaded(force_reload=True)
    assert rt_res.ok and rt_res.active_release_id == res.active_release_id
    assert rt_res.manifest_sha256 == res.manifest_sha256

    # 3. Real 20-iteration performance baseline inside UE 5.9
    samples: list[dict[str, float]] = []
    for _ in range(20):
        r_bench = reg.load_active_release()
        assert r_bench.ok
        samples.append(r_bench.timing.to_dict())

    def _agg(key: str) -> dict[str, float]:
        vals = sorted(s[key] for s in samples)
        p95_idx = min(len(vals) - 1, int(round(0.95 * (len(vals) - 1))))
        return {
            "min_ms": round(vals[0], 4),
            "mean_ms": round(statistics.mean(vals), 4),
            "p95_ms": round(vals[p95_idx], 4),
            "max_ms": round(vals[-1], 4),
        }

    perf_summary = {
        k: _agg(k)
        for k in ("pointer_ms", "manifest_ms", "hash_ms", "parse_ms", "build_ms", "total_ms")
    }

    # 4. Tamper fail-closed + Last-Known-Good preservation inside UE 5.9
    with tempfile.TemporaryDirectory(prefix="m2_ue59_tamper_") as tmp_dir:
        tamper_root = Path(tmp_dir) / "releases"
        shutil.copytree((project_dir.parent / "data" / "releases").resolve(), tamper_root)
        cpath = tamper_root / "snapshots" / "rel_m1_copy_aligned_v1" / "card_catalog.json"
        cpath.write_text(cpath.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        fail_res = reg.load_active_release(releases_root=tamper_root)
        assert not fail_res.ok
        assert fail_res.error_code == ReleaseErrorCode.FILE_HASH_MISMATCH
        assert fail_res.failed_file == "card_catalog.json"
        assert fail_res.used_last_known_good is True
        assert reg.active_snapshot is not None
        assert reg.active_snapshot.release_id == "rel_m1_copy_aligned_v1"

    # 5. Execute vertical slice card CARD_EmberSlash via shared combat kernel inside UE 5.9
    waves = reg.export_runtime_waves()
    enm1 = dict(waves[0]["enemies"][1])  # 阴司纸人卒 (hp=36, shield=6, weakness=FIRE)
    enm1.update(
        {
            "max_hp": enm1["hp"],
            "max_stagger": enm1["stagger"],
            "broken": False,
            "statuses": list(enm1.get("initial_statuses", [])),
            "burn_stacks": 0,
        }
    )
    enm1_before = {"name": enm1["name"], "hp": enm1["hp"], "shield": enm1["shield"], "statuses": list(enm1["statuses"])}
    kres1 = resolve_card_on_target(
        ember.to_runtime_dict(),
        enm1,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=ember.damage,
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )
    enm1_after = {"name": enm1["name"], "hp": enm1["hp"], "shield": enm1["shield"], "statuses": list(enm1["statuses"])}
    assert enm1_before["hp"] == 22 and enm1_after["hp"] == 4 and enm1_after["shield"] == 0, (enm1_before, enm1_after)
    assert "FIRE" in enm1_after["statuses"]

    enm_wood = {
        "name": "画皮恶鬼",
        "hp": 60,
        "max_hp": 60,
        "shield": 0,
        "atk": 10,
        "weakness": "METAL",
        "stagger": 5,
        "max_stagger": 5,
        "broken": False,
        "statuses": ["WOOD"],
        "burn_stacks": 0,
    }
    kres_wood = resolve_card_on_target(
        ember.to_runtime_dict(),
        enm_wood,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=ember.damage,
        weapon_level=0,
        is_first_strike=False,
        shift_weak_next=False,
    )
    assert kres_wood["reaction_kind"] == "SHENG"
    assert enm_wood["hp"] == 37 and enm_wood["burn_stacks"] == 5

    evidence = {
        "status": "PASS",
        "execution_mode": "UE5_HEADLESS_COMMANDLET",
        "engine_version": engine_ver,
        "embedded_python": py_ver,
        "project_dir": str(project_dir),
        "map_exists": bool(map_exists),
        "ember_texture_loaded": ember_tex.get_path_name(),
        "registered_uclasses": [gm_cls.__name__, pc_cls.__name__, hud_cls.__name__],
        "release_load_result": res.to_log_dict(),
        "vertical_slice_card": {
            "card_id": ember.card_id,
            "name_zh": ember.name_zh,
            "tag_zh": ember.tag_zh,
            "desc_zh": ember.desc_zh,
            "cost": ember.cost,
            "damage": ember.damage,
            "element": ember.element,
            "apply_status": ember.apply_status,
            "release_id": ember.release_id,
            "manifest_sha256": ember.manifest_sha256,
        },
        "tamper_check": {
            "error_code": fail_res.error_code.value,
            "failed_file": fail_res.failed_file,
            "used_last_known_good": fail_res.used_last_known_good,
            "lkg_release_id": fail_res.active_release_id,
        },
        "combat_execution_wave1_weakness": {
            "before": enm1_before,
            "after": enm1_after,
            "kernel_result": kres1,
        },
        "combat_execution_wuxing_sheng_x165": {
            "before_hp": 60,
            "after_hp": enm_wood["hp"],
            "burn_stacks": enm_wood["burn_stacks"],
            "reaction_kind": kres_wood["reaction_kind"],
        },
        "perf_20_runs_ms": perf_summary,
    }

    out_path = os.environ.get("M2_UE59_EVIDENCE_OUT", "").strip()
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    unreal.log(f"[M2_UE59_VERIFY_PASS] {json.dumps(evidence['release_load_result'], ensure_ascii=False)}")
    unreal.log(
        f"[M2_UE59_VERIFY_COMBAT] card={ember.card_id} release={ember.release_id} "
        f"wave1_target={enm1_before['name']} hp={enm1_before['hp']}->{enm1_after['hp']} "
        f"shield={enm1_before['shield']}->{enm1_after['shield']} sheng_x165_hp=60->{enm_wood['hp']} burn=+{enm_wood['burn_stacks']}"
    )


if __name__ == "__main__":
    main()
