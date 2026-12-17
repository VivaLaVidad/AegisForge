"""Phase 8 Stage D1 & E — Three Real Agent Game-Production Cases & Release `nw_rel_v4_blood_mask`.

Executes:
  - Case 1 (Design New Elite Demon): `NW_ENM_BloodMask` (血灯傩面·赤煞, `MASK_BERSERKER`: alternates
    Golden Mask Guard reflecting melee until staggered by Spirit Lantern [E], then Heavy Crimson Cleave).
  - Case 2 (AIGC Asset Production): Processes Nano Banana 4x1 Sprite Sheet `T_NW_BloodMaskSheet.png`
    with alpha-bleeding & per-frame QA + synthesizes `SFX_NW_MaskRoar.wav` (10th SoundWave).
  - Case 3 (Gameplay Feedback Fix): Diagnoses "玩家经常被影刃夜叉突刺击中，且无法理解攻击预警" ->
    extends `NW_ENM_ShadowYaksha` `dash_telegraph_sec` from `0.55s` to `0.85s`, enables `dual_rail_warning=True`,
    validates via deterministic gate (intercepting deliberate fault `GUARD_DURATION_OUT_OF_RANGE`),
    and seals immutable Release `nw_rel_v4_blood_mask` with full before/after provenance!
"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.forge_backend.agents.phase6_monster_production_agent import (
    NW_RAW_ART,
    NW_RAW_AUDIO,
    NW_RELEASES_ROOT,
    _find_latest_brain_image,
    _sha256_bytes,
    process_sprite_sheet_grid,
)
from apps.forge_backend.services.nightwatch_audio_pack import _write_wav

REPO_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE_OUT = REPO_ROOT / "data" / "phase8_agent_cases_evidence.json"

ALLOWED_ARCHETYPES_V4 = {
    "CHASER",
    "RANGED_KITER",
    "WRAITH_CHASER",
    "LANTERN_RANGED",
    "ASSASSIN_DASHER",
    "CURSE_SUPPORT",
    "MASK_BERSERKER",
    "AREA_BOSS",
}


def validate_nightwatch_enemy_v4(spec: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    arch = spec.get("archetype")
    if arch not in ALLOWED_ARCHETYPES_V4:
        errs.append(f"INVALID_ARCHETYPE:{arch}")
    hp = int(spec.get("max_hp", 0))
    if not (25 <= hp <= 400):
        errs.append(f"HP_OUT_OF_RANGE:{hp}")
    spd = float(spec.get("move_speed", 0.0))
    if not (45.0 <= spd <= 340.0):
        errs.append(f"MOVE_SPEED_OUT_OF_RANGE:{spd}")
    cd = float(spec.get("attack_cooldown", 0.0))
    if cd < 0.45:
        errs.append(f"ATTACK_COOLDOWN_TOO_FAST:{cd}")
    if arch == "MASK_BERSERKER":
        gd = float(spec.get("guard_duration_sec", 0.0))
        if not (1.0 <= gd <= 3.5):
            errs.append(f"GUARD_DURATION_OUT_OF_RANGE:{gd}")
    if arch == "ASSASSIN_DASHER":
        tele = float(spec.get("dash_telegraph_sec", 0.55))
        if tele < 0.70:
            errs.append(f"DASH_TELEGRAPH_TOO_SHORT:{tele}")
    return errs


def _generate_mask_roar_sfx(dst: Path) -> dict[str, Any]:
    def _fn(t: float, u: float, rng: Any) -> float:
        env = min(1.0, u * 10.0) * math.exp(-u * 2.4)
        base = 110.0 * (1.0 - 0.25 * u)
        return env * (
            0.55 * math.sin(2.0 * math.pi * base * t)
            + 0.30 * math.sin(2.0 * math.pi * (base * 1.498) * t)
            + 0.18 * math.sin(2.0 * math.pi * (base * 2.98) * t) * math.exp(-u * 4.0)
        )

    return _write_wav(dst, 0.78, _fn, seed=808)


def run_phase8_agent_cases() -> dict[str, Any]:
    t_total = time.perf_counter()
    v3_snap = NW_RELEASES_ROOT / "snapshots" / "nw_rel_v3_paper_puppet"
    v3_enemies = json.loads((v3_snap / "action_enemies.json").read_text(encoding="utf-8"))["enemies"]
    v3_quest = json.loads((v3_snap / "investigation_quest.json").read_text(encoding="utf-8"))
    v3_relics = json.loads((v3_snap / "relics_and_upgrades.json").read_text(encoding="utf-8"))

    # --- Case 3: Diagnose & Fix ShadowYaksha Dash Telegraph Readability ---
    yaksha_before = None
    updated_enemies: list[dict[str, Any]] = []
    for e in v3_enemies:
        ec = dict(e)
        if ec["enemy_id"] == "NW_ENM_ShadowYaksha":
            yaksha_before = {"dash_telegraph_sec": ec.get("dash_telegraph_sec", 0.55), "dual_rail_warning": False}
            ec["dash_telegraph_sec"] = 0.85
            ec["dual_rail_warning"] = True
        updated_enemies.append(ec)

    # --- Case 1: Design Original Elite Demon `NW_ENM_BloodMask` (血灯傩面·赤煞) ---
    draft_mask = {
        "enemy_id": "NW_ENM_BloodMask",
        "name_zh": "血灯傩面·赤煞",
        "archetype": "MASK_BERSERKER",
        "max_hp": 96,
        "move_speed": 118.0,
        "attack_damage": 16,
        "attack_range": 105.0,
        "attack_cooldown": 2.2,
        "guard_duration_sec": 6.0,  # Deliberate overtuned draft caught by validator!
        "projectile_speed": 0.0,
        "aoe_radius": 0.0,
        "phase2_hp_ratio": 0.0,
        "sprite_asset": "/Game/NightWatch/Textures/T_NW_BloodMaskSheet",
        "sprite_grid": [4, 1],
    }
    draft_errs = validate_nightwatch_enemy_v4(draft_mask)
    remediated = False
    if any(e.startswith("GUARD_DURATION_OUT_OF_RANGE") for e in draft_errs):
        draft_mask["guard_duration_sec"] = 2.0
        remediated = True
    updated_enemies.append(draft_mask)

    final_errs = {e["enemy_id"]: validate_nightwatch_enemy_v4(e) for e in updated_enemies}
    if any(final_errs.values()):
        raise RuntimeError(f"v4 validation failed: {final_errs}")

    # --- Case 2: Process Nano Banana 4x1 Sprite Sheet + Synthesize `SFX_NW_MaskRoar.wav` ---
    mask_src = _find_latest_brain_image("nw_blood_mask_spritesheet")
    mask_qa = process_sprite_sheet_grid(
        mask_src,
        NW_RAW_ART / "T_NW_BloodMaskSheet.png",
        cols=4,
        rows=1,
        target_w=2048,
        target_h=512,
        sheet_id="NW_BloodMaskSheet_4x1",
    )
    sfx_mask = _generate_mask_roar_sfx(NW_RAW_AUDIO / "SFX_NW_MaskRoar.wav")

    # --- Seal Immutable Release `nw_rel_v4_blood_mask` ---
    rel_id = "nw_rel_v4_blood_mask"
    snap_dir = NW_RELEASES_ROOT / "snapshots" / rel_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    files_payload = {
        "action_enemies.json": json.dumps({"enemies": updated_enemies}, ensure_ascii=False, indent=2).encode("utf-8"),
        "investigation_quest.json": json.dumps(v3_quest, ensure_ascii=False, indent=2).encode("utf-8"),
        "relics_and_upgrades.json": json.dumps(v3_relics, ensure_ascii=False, indent=2).encode("utf-8"),
    }
    file_hashes = {}
    for fname, raw in files_payload.items():
        (snap_dir / fname).write_bytes(raw)
        file_hashes[fname] = _sha256_bytes(raw)

    manifest = {
        "release_id": rel_id,
        "game_id": "nightwatch_action_roguelite",
        "schema_version": "nightwatch-action-v4",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by": "phase8_automated_gate_pending_human_playtest",
        "file_hashes": file_hashes,
        "assets_provenance": {"blood_mask_sheet": mask_qa, "sfx_mask_roar": sfx_mask},
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    (snap_dir / "manifest.json").write_bytes(manifest_bytes)
    manifest_sha = _sha256_bytes(manifest_bytes)

    ptr = {
        "active_release_id": rel_id,
        "previous_release_id": "nw_rel_v3_paper_puppet",
        "game_id": "nightwatch_action_roguelite",
        "manifest_sha256": manifest_sha,
        "switched_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (NW_RELEASES_ROOT / "active_release.json").write_text(json.dumps(ptr, ensure_ascii=False, indent=2), encoding="utf-8")

    evidence = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "produced_release_id": rel_id,
        "manifest_sha256": manifest_sha,
        "total_tool_pipeline_ms": round((time.perf_counter() - t_total) * 1000.0, 2),
        "case1_new_elite_design": {
            "enemy_id": "NW_ENM_BloodMask",
            "archetype": "MASK_BERSERKER",
            "intercepted_errors": draft_errs,
            "auto_remediated": remediated,
            "final_guard_duration_sec": draft_mask["guard_duration_sec"],
        },
        "case2_aigc_asset_qa": {"blood_mask_sheet": mask_qa, "sfx_mask_roar": sfx_mask},
        "case3_shadow_yaksha_telegraph_fix": {
            "player_issue": "玩家经常被影刃夜叉突刺击中，且无法理解攻击预警",
            "before": yaksha_before,
            "after": {"dash_telegraph_sec": 0.85, "dual_rail_warning": True},
        },
    }
    EVIDENCE_OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return evidence


if __name__ == "__main__":
    res = run_phase8_agent_cases()
    print(json.dumps({
        "release_id": res["produced_release_id"],
        "manifest_sha256": res["manifest_sha256"][:16],
        "case1_remediated": res["case1_new_elite_design"]["auto_remediated"],
        "case3_after": res["case3_shadow_yaksha_telegraph_fix"]["after"],
        "total_tool_pipeline_ms": res["total_tool_pipeline_ms"],
    }, ensure_ascii=False, indent=2))
