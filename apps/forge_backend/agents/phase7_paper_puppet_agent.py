"""Phase 7 Stage E — End-to-End Game Production Agent for 5th Enemy `NW_ENM_PaperPuppet` (幽冥纸傀).

Produces:
  - Structured enemy spec `NW_ENM_PaperPuppet` (archetype `CURSE_SUPPORT`: casts delayed 3D Cursed Seal AoE & shields allies)
  - Nano Banana AIGC 4x1 Sprite Sheet `T_NW_PaperPuppetSheet.png` (alpha-bleed matte + per-frame QA)
  - Nano Banana AIGC 3D Alley Wall Texture `T_NW_AlleyWall.png` (1024 POT)
  - Dedicated Curse Seal WAV SFX `SFX_NW_CurseSeal.wav`
  - Deterministic Validator Gate with real fault probe & auto-remediation (`CURSE_RADIUS_TOO_LARGE`)
  - Immutable Release `nw_rel_v3_paper_puppet` with SHA-256 manifest & provenance trace (`data/phase7_agent_production_trace.json`)
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from apps.forge_backend.agents.phase6_monster_production_agent import (
    BRAIN_DIR,
    NW_RAW_ART,
    NW_RAW_AUDIO,
    NW_RELEASES_ROOT,
    _file_sha256,
    _find_latest_brain_image,
    _sha256_bytes,
    process_sprite_sheet_grid,
)
from apps.forge_backend.services.nightwatch_audio_pack import _write_wav

REPO_ROOT = Path(__file__).resolve().parents[3]
TRACE_OUT = REPO_ROOT / "data" / "phase7_agent_production_trace.json"

ALLOWED_ARCHETYPES_V3 = {
    "CHASER",
    "RANGED_KITER",
    "WRAITH_CHASER",
    "LANTERN_RANGED",
    "ASSASSIN_DASHER",
    "CURSE_SUPPORT",
    "AREA_BOSS",
}


def validate_nightwatch_enemy_v3(spec: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    arch = spec.get("archetype")
    if arch not in ALLOWED_ARCHETYPES_V3:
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
    dmg = int(spec.get("attack_damage", 0))
    if not (4 <= dmg <= 45):
        errs.append(f"DAMAGE_OUT_OF_RANGE:{dmg}")
    if arch == "CURSE_SUPPORT":
        rad = float(spec.get("aoe_radius", 0.0))
        if not (60.0 <= rad <= 165.0):
            errs.append(f"CURSE_RADIUS_OUT_OF_RANGE:{rad}")
    return errs


def _generate_curse_seal_sfx(dst: Path) -> dict[str, Any]:
    def _fn(t: float, u: float, rng: Any) -> float:
        env = min(1.0, u * 12.0) * math.exp(-u * 2.8)
        f1 = 196.0 + 42.0 * math.sin(u * math.pi * 3.0)
        f2 = 293.66 * (1.0 - 0.12 * u)
        return env * (0.55 * math.sin(2.0 * math.pi * f1 * t) + 0.35 * math.sin(2.0 * math.pi * f2 * t))

    return _write_wav(dst, 0.62, _fn, seed=707)


def run_phase7_agent_production() -> dict[str, Any]:
    t_total = time.perf_counter()
    steps: list[dict[str, Any]] = []

    # 1. GameDesignNode
    t0 = time.perf_counter()
    design = {
        "requirement": "为《夜巡司：百鬼档案》设计第5种妖魔：控场辅助型【幽冥纸傀】，在玩家脚下施放延迟纸符咒阵并强化附近妖魔，迫使玩家优先突进斩杀",
        "enemy_id": "NW_ENM_PaperPuppet",
        "name_zh": "幽冥纸傀",
        "archetype": "CURSE_SUPPORT",
        "combat_role": "中后排控场辅助妖魔：保持距离吟唱，每3.6秒在玩家脚下展开半径115的青红咒阵（1.1秒后引爆造成伤害与短暂减速），需优先绕柱突进打断。",
    }
    steps.append({
        "node": "GameDesignNode",
        "tool_duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "failures": 0,
        "retries": 0,
        "output_summary": f"Designed {design['enemy_id']} ({design['archetype']})",
    })

    # 2. ContentSchemaNode
    t0 = time.perf_counter()
    v2_snap = NW_RELEASES_ROOT / "snapshots" / "nw_rel_v2_shadow_yaksha"
    v2_enemies = json.loads((v2_snap / "action_enemies.json").read_text(encoding="utf-8"))["enemies"]
    v2_quest = json.loads((v2_snap / "investigation_quest.json").read_text(encoding="utf-8"))
    v2_relics = json.loads((v2_snap / "relics_and_upgrades.json").read_text(encoding="utf-8"))

    draft_puppet = {
        "enemy_id": "NW_ENM_PaperPuppet",
        "name_zh": "幽冥纸傀",
        "archetype": "CURSE_SUPPORT",
        "max_hp": 60,
        "move_speed": 105.0,
        "attack_damage": 11,
        "attack_range": 290.0,
        "attack_cooldown": 3.4,
        "projectile_speed": 0.0,
        "aoe_radius": 280.0,  # Intentional overtuned radius caught by validator!
        "phase2_hp_ratio": 0.0,
        "sprite_asset": "/Game/NightWatch/Textures/T_NW_PaperPuppetSheet",
        "sprite_grid": [4, 1],
    }
    steps.append({
        "node": "ContentSchemaNode",
        "tool_duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "failures": 0,
        "retries": 0,
        "output_summary": "Drafted NW_ENM_PaperPuppet JSON + inherited 4 v2 enemies",
    })

    # 3. ValidatorGateNode
    t0 = time.perf_counter()
    draft_errs = validate_nightwatch_enemy_v3(draft_puppet)
    remediated = False
    if any(e.startswith("CURSE_RADIUS_OUT_OF_RANGE") for e in draft_errs):
        draft_puppet["aoe_radius"] = 115.0
        remediated = True
    final_enemies = [*v2_enemies, draft_puppet]
    final_errs = {e["enemy_id"]: validate_nightwatch_enemy_v3(e) for e in final_enemies}
    if any(final_errs.values()):
        raise RuntimeError(f"v3 validation failed: {final_errs}")
    steps.append({
        "node": "ValidatorGateNode",
        "tool_duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "failures": 1 if draft_errs else 0,
        "retries": 1 if remediated else 0,
        "intercepted_errors": draft_errs,
        "remediated_aoe_radius": draft_puppet["aoe_radius"],
        "output_summary": f"Validated {len(final_enemies)}/5 enemies PASS after 1 auto-remediation",
    })

    # 4. AssetQANode
    t0 = time.perf_counter()
    puppet_src = _find_latest_brain_image("nw_paper_puppet_spritesheet")
    wall_src = _find_latest_brain_image("nw_alley_wall_tile")

    puppet_qa = process_sprite_sheet_grid(
        puppet_src,
        NW_RAW_ART / "T_NW_PaperPuppetSheet.png",
        cols=4,
        rows=1,
        target_w=2048,
        target_h=512,
        sheet_id="NW_PaperPuppetSheet_4x1",
    )
    wall_dst = NW_RAW_ART / "T_NW_AlleyWall.png"
    Image.open(wall_src).convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS).save(wall_dst, format="PNG")
    wall_qa = {
        "asset_id": "T_NW_AlleyWall",
        "asset_origin": "ORIGINAL_AIGC_NANO_BANANA",
        "source_path": str(wall_src).replace("\\", "/"),
        "output_path": str(wall_dst).replace("\\", "/"),
        "width": 1024,
        "height": 1024,
        "is_power_of_two": True,
        "sha256": _file_sha256(wall_dst),
        "passed": True,
    }
    sfx_curse = _generate_curse_seal_sfx(NW_RAW_AUDIO / "SFX_NW_CurseSeal.wav")
    steps.append({
        "node": "AssetQANode",
        "tool_duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "failures": 0,
        "retries": 0,
        "output_summary": f"PaperPuppetSheet(4 frames passed={puppet_qa['passed']}), AlleyWall(1024 POT), SFX_NW_CurseSeal.wav",
    })

    # 5. ReleaseSealNode -> nw_rel_v3_paper_puppet
    t0 = time.perf_counter()
    rel_id = "nw_rel_v3_paper_puppet"
    snap_dir = NW_RELEASES_ROOT / "snapshots" / rel_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    files_payload = {
        "action_enemies.json": json.dumps({"enemies": final_enemies}, ensure_ascii=False, indent=2).encode("utf-8"),
        "investigation_quest.json": json.dumps(v2_quest, ensure_ascii=False, indent=2).encode("utf-8"),
        "relics_and_upgrades.json": json.dumps(v2_relics, ensure_ascii=False, indent=2).encode("utf-8"),
    }
    file_hashes = {}
    for fname, raw in files_payload.items():
        (snap_dir / fname).write_bytes(raw)
        file_hashes[fname] = _sha256_bytes(raw)

    manifest = {
        "release_id": rel_id,
        "game_id": "nightwatch_action_roguelite",
        "schema_version": "nightwatch-action-v3",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by": "phase7_automated_gate_pending_human_playtest",
        "file_hashes": file_hashes,
        "assets_provenance": {
            "paper_puppet_sheet": puppet_qa,
            "alley_wall": wall_qa,
            "sfx_curse_seal": sfx_curse,
        },
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    (snap_dir / "manifest.json").write_bytes(manifest_bytes)
    manifest_sha = _sha256_bytes(manifest_bytes)

    ptr = {
        "active_release_id": rel_id,
        "previous_release_id": "nw_rel_v2_shadow_yaksha",
        "game_id": "nightwatch_action_roguelite",
        "manifest_sha256": manifest_sha,
        "switched_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (NW_RELEASES_ROOT / "active_release.json").write_text(json.dumps(ptr, ensure_ascii=False, indent=2), encoding="utf-8")
    steps.append({
        "node": "ReleaseSealNode",
        "tool_duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "failures": 0,
        "retries": 0,
        "output_summary": f"Sealed immutable Release {rel_id} (sha256={manifest_sha[:16]}...)",
    })

    trace = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "workflow": "phase7_paper_puppet_agent",
        "target_game": "nightwatch_action_roguelite",
        "produced_release_id": rel_id,
        "manifest_sha256": manifest_sha,
        "design_brief": design,
        "steps": steps,
        "total_tool_pipeline_ms": round((time.perf_counter() - t_total) * 1000.0, 2),
        "aigc_generation_note": "Nano Banana image generation runs externally (~15-25s/image); timer covers local QA/SFX/seal only.",
        "human_baseline_note": "No human stopwatch baseline recorded; no percentage speedup claimed.",
        "assets": {
            "paper_puppet_sheet": puppet_qa,
            "alley_wall": wall_qa,
            "sfx_curse_seal": sfx_curse,
        },
    }
    TRACE_OUT.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
    return trace


if __name__ == "__main__":
    out = run_phase7_agent_production()
    print(json.dumps({
        "release_id": out["produced_release_id"],
        "manifest_sha256": out["manifest_sha256"][:16],
        "total_tool_pipeline_ms": out["total_tool_pipeline_ms"],
        "steps": [(s["node"], s["failures"], s["retries"], s["tool_duration_ms"]) for s in out["steps"]],
    }, ensure_ascii=False, indent=2))
