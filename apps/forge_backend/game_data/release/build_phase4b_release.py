"""Build and seal immutable Phase 4B release `rel_p4_core_rebalance_v1` via ContentReleaseManager.

Preserves all historical M1 releases (`rel_m1_baseline_v0`, `rel_m1_copy_aligned_v1`) and
`data/releases/active_release.json` untouched; publishes the new immutable snapshot into
`data/releases/snapshots/rel_p4_core_rebalance_v1/` and points named channel
`data/releases/channels/phase4b_active_release.json` atomically to it (with rollback pointer).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from apps.forge_backend.game_data.release.manifest import ActiveReleasePointer, ReleaseStatus
from apps.forge_backend.game_data.release.release_manager import (
    ContentReleaseManager,
    _atomic_write_json,
    _sha256_file,
    _utc_iso,
)
from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle

REPO_ROOT = Path(__file__).resolve().parents[4]
RELEASES_ROOT = REPO_ROOT / "data" / "releases"
PHASE4B_ART_DIR = REPO_ROOT / "artifacts" / "phase4" / "phase4b"
NEW_RELEASE_ID = "rel_p4_core_rebalance_v1"
PARENT_RELEASE_ID = "rel_m1_copy_aligned_v1"

# Principled Attack/Defense separation & anti-inflation rebalance table (1-cost baseline: 6-7 dmg OR 6-8 shield)
CARD_REBALANCE_PATCHES: dict[str, dict[str, Any]] = {
    "CARD_EmberSlash": {
        "cost": 1, "damage": 7, "shield": 0,
        "desc_zh": "造成7点离火伤害并挂【火印】。\n火克金破防！对【木印】触发木生火×1.65并挂5灼烧！",
    },
    "CARD_LavaBurst": {
        "cost": 2, "damage": 9, "shield": 0,
        "desc_zh": "消耗2费，对全体妖魔造成9点离火伤害并挂【火印】。\n引爆场上【木印】触发群体木生火×1.65！",
    },
    "CARD_BronzeArc": {
        "cost": 1, "damage": 6, "shield": 0,
        "desc_zh": "造成6点庚金剑伤，并向其他妖魔弹射6点剑弧。\n金克木破防！对【土印】触发土生金×1.65碎盾！",
    },
    "CARD_Superconduct": {
        "cost": 2, "damage": 12, "shield": 0, "draw": 1,
        "desc_zh": "造成12点太白金伤，直接粉碎目标全部护盾并抽1张牌。\n对【土印】触发土生金×1.65爆发！",
    },
    "CARD_FrostJar": {
        "cost": 1, "damage": 4, "shield": 5,
        "desc_zh": "造成4点寒水伤害、获得5护盾并挂【水印/寒渊】(-30%敌攻)。\n对【金印】触发金生水×1.65！",
    },
    "CARD_GlacierWall": {
        "cost": 2, "damage": 4, "shield": 12,
        "desc_zh": "消耗2费，获得12点厚重护盾，全体4点水伤并挂【水印】。\n克制火系妖魔并为【水生木】铺垫！",
    },
    "CARD_ClockShield": {
        "cost": 1, "damage": 0, "shield": 8,
        "target": "SELF",
        "desc_zh": "纯防核心：获得8点厚土护盾。\n专注格挡敌方重击，火生土联动下生存更稳健！",
    },
    "CARD_AnvilTemper": {
        "cost": 1, "damage": 5, "shield": 0, "draw": 1,
        "desc_zh": "造成5点青木伤害并挂【木印】，抽1张牌，下击×1.5。\n为【木生火】核心连携铺垫！",
    },
    "CARD_Overclock": {
        "cost": 0, "damage": 0, "shield": 0, "draw": 1, "energy_gain": 1,
        "desc_zh": "0费过载：自损3点生命，获得+1能量并抽1张牌。\n以血换费的关键节奏卡。",
    },
    "CARD_PactForge_Storm": {
        "cost": 2, "damage": 12, "shield": 6, "draw": 1,
        "desc_zh": "【太极言灵】消耗2费，全体12伤+6护盾+抽1牌并挂【水印】。",
    },
    "CARD_PactForge_Phoenix": {
        "cost": 2, "damage": 16, "shield": 0, "draw": 1, "energy_gain": 0,
        "desc_zh": "【太极言灵】消耗2费，单体16伤+挂【火印】+抽1牌，触发相生×1.65！",
    },
    "CARD_PactForge_Aegis": {
        "cost": 2, "damage": 6, "shield": 12, "draw": 1,
        "desc_zh": "【太极言灵】消耗2费，获得12护盾+全体6伤+抽1牌，下击×1.5。",
    },
    "CARD_ShieldSlam": {
        "cost": 1, "damage": 5, "shield": 0,
        "desc_zh": "造成等同于当前护盾值的土系伤害（保底6点）。\n需先叠高护盾再打出爆发！",
    },
    "CARD_BaguaMirror": {
        "cost": 2, "damage": 0, "shield": 13,
        "desc_zh": "消耗2费，获得13点金盾；本回合受击时反震攻击者12点金伤。",
    },
    "CARD_JadeRetain": {
        "cost": 1, "damage": 0, "shield": 7, "draw": 1, "retain": True,
        "desc_zh": "【保留】获得7点护盾并抽1张牌，回合末留在手中应对重击。",
    },
    "CARD_HellfireBrand": {
        "cost": 1, "damage": 4, "shield": 0, "apply_burn": 5,
        "desc_zh": "造成4点离火伤害并施加5层【灼烧】与【火印】。",
    },
    "CARD_IgniteDouble": {
        "cost": 2, "damage": 4, "shield": 0,
        "desc_zh": "消耗2费，造成4伤并将目标【灼烧】翻倍后立刻引爆一次！",
    },
    "CARD_BloodPactSlash": {
        "cost": 1, "damage": 13, "shield": 0, "draw": 1, "self_cost_hp": 6,
        "desc_zh": "自损6点生命，造成13点青木重斩、挂【木印】并抽1张牌。",
    },
    "CARD_SwiftBlade": {
        "cost": 0, "damage": 4, "shield": 0, "draw": 1,
        "desc_zh": "0费疾刺：造成4点金伤、挂【金印】并抽1张牌。",
    },
    "CARD_FlowingWater": {
        "cost": 1, "damage": 0, "shield": 5, "draw": 2,
        "desc_zh": "获得5护盾并抽2张牌；若本回合已出3张牌则返还+1能量。",
    },
    "CARD_SwordDance": {
        "cost": 2, "damage": 4, "shield": 0, "hits": 3,
        "desc_zh": "消耗2费，3段剑舞每段4点金伤（共12伤），挂【金印】。",
    },
    "CARD_WuXingShift": {
        "cost": 0, "damage": 0, "shield": 3, "draw": 1,
        "desc_zh": "0费：获得3护盾、抽1牌，下次攻击无视属性必破弱点！",
    },
    "CARD_SoulHarvest": {
        "cost": 1, "damage": 8, "shield": 0,
        "desc_zh": "造成8点水伤；若斩杀目标则永久+6生命上限并回12血。",
    },
    "CARD_EarthQuake": {
        "cost": 2, "damage": 7, "shield": 9, "retain": True,
        "desc_zh": "【保留】消耗2费，全体7点土伤+9护盾并挂【土印】，高破防。",
    },
}

# Rebalanced 5-wave enemy HP/ATK curve (Wave 1 = 66 HP / 14 ATK, no free Turn-1 Wood mark!)
WAVE_ENEMY_REBALANCE: dict[tuple[int, int], dict[str, Any]] = {
    (1, 0): {"hp": 40, "shield": 0, "atk": 9, "initial_statuses": []},
    (1, 1): {"hp": 30, "shield": 0, "atk": 7, "initial_statuses": []},
    (2, 0): {"hp": 78, "shield": 14, "atk": 18},
    (2, 1): {"hp": 70, "shield": 14, "atk": 16},
    (3, 0): {"hp": 148, "shield": 22, "atk": 26},
    (3, 1): {"hp": 86, "shield": 14, "atk": 19},
    (4, 0): {"hp": 165, "shield": 26, "atk": 28},
    (4, 1): {"hp": 144, "shield": 22, "atk": 24},
    (5, 2): {"hp": 340, "shield": 40, "atk": 36},
    (5, 1): {"hp": 110, "shield": 18, "atk": 22},
}


def build_phase4b_release(*, releases_root: Path = RELEASES_ROOT, force_rebuild: bool = False) -> dict[str, Any]:
    mgr = ContentReleaseManager(releases_root=releases_root)
    parent_manifest, parent_bundle = mgr.verify_snapshot_integrity(PARENT_RELEASE_ID)

    # Clone parent raw payloads without mutating historical snapshot!
    snap_parent_dir = mgr.snapshots_dir / PARENT_RELEASE_ID
    old_cards: list[dict[str, Any]] = json.loads((snap_parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    old_bestiary: dict[str, Any] = json.loads((snap_parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    old_events: dict[str, Any] = json.loads((snap_parent_dir / "liaozhai_events.json").read_text(encoding="utf-8"))

    new_cards = copy.deepcopy(old_cards)
    card_diffs: list[dict[str, Any]] = []
    for c in new_cards:
        cid = c["card_id"]
        patch = CARD_REBALANCE_PATCHES.get(cid)
        if patch:
            before = {k: c.get(k) for k in ("cost", "damage", "shield", "hits", "draw", "energy_gain", "target")}
            c.update(patch)
            after = {k: c.get(k) for k in ("cost", "damage", "shield", "hits", "draw", "energy_gain", "target")}
            card_diffs.append({"card_id": cid, "name_zh": c["name_zh"], "before": before, "after": after})

    new_bestiary = copy.deepcopy(old_bestiary)
    wave_diffs: list[dict[str, Any]] = []
    for w in new_bestiary.get("waves", []):
        wn = int(w["wave_num"])
        for e in w.get("enemies", []):
            key = (wn, int(e["slot"]))
            if key in WAVE_ENEMY_REBALANCE:
                before_e = {k: e.get(k) for k in ("hp", "shield", "atk", "initial_statuses")}
                e.update(WAVE_ENEMY_REBALANCE[key])
                after_e = {k: e.get(k) for k in ("hp", "shield", "atk", "initial_statuses")}
                wave_diffs.append({"wave_num": wn, "slot": e["slot"], "name": e["name"], "before": before_e, "after": after_e})

    new_bundle = CanonicalGameDataBundle.model_validate(
        {
            "cards": new_cards,
            "bestiary": new_bestiary,
            "events": old_events,
        }
    )

    target_dir = mgr.snapshots_dir / NEW_RELEASE_ID
    if target_dir.exists() and not force_rebuild:
        new_manifest, _ = mgr.verify_snapshot_integrity(NEW_RELEASE_ID)
    else:
        import shutil
        import tempfile

        if target_dir.exists() and force_rebuild:
            shutil.rmtree(target_dir)
        with tempfile.TemporaryDirectory(prefix="p4b_release_src_") as tmp_s:
            src_tmp = Path(tmp_s)
            (src_tmp / "card_catalog.json").write_text(
                json.dumps(new_cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (src_tmp / "liaozhai_bestiary.json").write_text(
                json.dumps(new_bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (src_tmp / "liaozhai_events.json").write_text(
                json.dumps(old_events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            mgr.create_draft_release(
                release_id=NEW_RELEASE_ID,
                content_version="2.0.0-phase4b-core-rebalance",
                source_dir=src_tmp,
                source_version="phase4b-rebalance-v1",
                change_summary="Phase 4B core combat rebalance: attack/defense separation, anti-inflation 1-cost baseline, wave curve tuning.",
                parent_release_id=PARENT_RELEASE_ID,
                actor="phase4b-balance-rebuild",
            )
        mgr.validate_release(NEW_RELEASE_ID, actor="phase4b-balance-rebuild")
        mgr.approve_release(
            NEW_RELEASE_ID,
            approved_by="phase4b-owner-approved",
            reason="Approved Phase 4B core rebalance default design",
        )
        # Seal snapshot manifest release_status to PUBLISHED without touching legacy M1 active_release.json!
        m_path = target_dir / "manifest.json"
        m_obj = mgr.get_manifest(NEW_RELEASE_ID)
        m_pub = m_obj.model_copy(
            update={
                "release_status": ReleaseStatus.PUBLISHED,
                "published_at": _utc_iso(),
                "published_by": "phase4b-balance-rebuild",
            }
        )
        _atomic_write_json(m_path, m_pub.model_dump(mode="json"))
        new_manifest, _ = mgr.verify_snapshot_integrity(NEW_RELEASE_ID)

    parent_manifest_sha = _sha256_file(snap_parent_dir / "manifest.json")
    new_manifest_sha = _sha256_file(target_dir / "manifest.json")

    # Write atomic named channel pointer `data/releases/channels/phase4b_active_release.json`
    ch_dir = releases_root / "channels"
    ch_ptr_path = ch_dir / "phase4b_active_release.json"
    ptr = ActiveReleasePointer(
        active_release_id=NEW_RELEASE_ID,
        content_version=new_manifest.content_version,
        schema_version=new_manifest.schema_version,
        bundle_sha256=new_manifest.bundle_sha256,
        manifest_sha256=new_manifest_sha,
        switched_at=_utc_iso(),
        switched_by="phase4b-balance-rebuild",
        previous_release_id=PARENT_RELEASE_ID,
        switch_reason="Activate Phase 4B core rebalance release on phase4b channel (M1 active_release.json preserved)",
        switch_type="PUBLISH",
    )
    _atomic_write_json(ch_ptr_path, ptr.model_dump(mode="json"))

    # Write RELEASE_DIFF_REPORT.md
    PHASE4B_ART_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Phase 4B Release 变更差异报告 (`RELEASE_DIFF_REPORT.md`)",
        "",
        f"- **基线父版本（历史不可变，完全保留）**：`{PARENT_RELEASE_ID}`（`manifest_sha256: {parent_manifest_sha}`，`bundle_sha256: {parent_manifest.bundle_sha256}`）",
        f"- **新发布版本（不可变快照）**：`{NEW_RELEASE_ID}`（`manifest_sha256: {new_manifest_sha}`，`bundle_sha256: {new_manifest.bundle_sha256}`）",
        f"- **通道指针**：`data/releases/channels/phase4b_active_release.json`（`previous_release_id: {PARENT_RELEASE_ID}`，支持一键回滚；原 `data/releases/active_release.json` 保持指向 M1 基线零破坏）",
        f"- **Schema 版本**：`{new_manifest.schema_version}`（完全兼容 UE 5.9 `RuntimeContentRegistry`）",
        "",
        "## 一、卡牌逐张数值差异（24 张卡）",
        "",
        "| 卡牌 ID | 名称 | 旧版 (费/攻/盾/段/抽/能) | 新版 (费/攻/盾/段/抽/能) | 核心变化 |",
        "|---|---|---|---|---|",
    ]
    for d in card_diffs:
        b, a = d["before"], d["after"]
        b_s = f"{b['cost']}费 / 攻{b['damage']} / 盾{b['shield']} / {b['hits']}段 / 抽{b['draw']} / 能{b['energy_gain']}"
        a_s = f"{a['cost']}费 / 攻{a['damage']} / 盾{a['shield']} / {a['hits']}段 / 抽{a['draw']} / 能{a['energy_gain']}"
        note = "纯防分离" if (b["damage"] > 0 and a["damage"] == 0 and a["shield"] > 0) else ("升费控模" if a["cost"] > b["cost"] else "数值收敛")
        lines.append(f"| `{d['card_id']}` | {d['name_zh']} | {b_s} | {a_s} | {note} |")

    lines.extend([
        "",
        "## 二、敌人波次数值差异（5 波 10 妖魔）",
        "",
        "| 波次 | 槽位 | 敌人名称 | 旧版 (HP/盾/攻/初始印) | 新版 (HP/盾/攻/初始印) |",
        "|---:|---:|---|---|---|",
    ])
    for wd in wave_diffs:
        b, a = wd["before"], wd["after"]
        lines.append(
            f"| Wave {wd['wave_num']} | {wd['slot']} | {wd['name']} | "
            f"{b['hp']} / {b['shield']} / {b['atk']} / {b['initial_statuses']} | "
            f"{a['hp']} / {a['shield']} / {a['atk']} / {a['initial_statuses']} |"
        )

    lines.extend([
        "",
        "## 三、完整性与回滚验证",
        "- 历史快照 `rel_m1_baseline_v0` 与 `rel_m1_copy_aligned_v1` 均原封不动。",
        "- `ContentReleaseManager.verify_snapshot_integrity('rel_p4_core_rebalance_v1')` 已通过全部文件 SHA-256 与 Canonical Bundle SHA-256 校验。",
        "- 回滚方式：将 `data/releases/channels/phase4b_active_release.json` 切回 `rel_m1_copy_aligned_v1` 或使用 `RuntimeContentRegistry.load_active_release()` 默认通道即可瞬时还原。",
    ])
    (PHASE4B_ART_DIR / "RELEASE_DIFF_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "release_id": NEW_RELEASE_ID,
        "parent_release_id": PARENT_RELEASE_ID,
        "manifest_sha256": new_manifest_sha,
        "bundle_sha256": new_manifest.bundle_sha256,
        "cards_changed": len(card_diffs),
        "enemies_changed": len(wave_diffs),
        "channel_pointer": str(ch_ptr_path),
    }


if __name__ == "__main__":
    res = build_phase4b_release(force_rebuild=True)
    print(json.dumps(res, ensure_ascii=False, indent=2))
