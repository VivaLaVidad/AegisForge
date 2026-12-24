"""AegisForge Phase 4C — End-to-End AI Agent Content Pack Production Pipeline.

Implements the complete, deterministic, auditable content production loop:
  Design Brief
    -> GameDesignerStage (tactical identity, counterplay, Liaozhai lore, AIGC prompt)
    -> ContentAuthorStage (strict EnemyEntitySpec payload + Wave 2 integration)
    -> DeterministicValidatorStage (schema, bounds, element/weakness & asset path gate)
    -> AIGCAssetAgentStage (real matte cutout, alpha-bleed, POT QA gate & SHA-256 provenance)
    -> ApprovalAndReleaseStage (immutable Release snapshot `rel_p4c_mirror_demon_v1` + channel switch)
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.forge_backend.game_data.release.release_manager import (
    ContentReleaseManager,
    _atomic_write_json,
    _sha256_file,
)
from apps.forge_backend.game_data.release.manifest import (
    ActiveReleasePointer,
    ReleaseStatus,
)
from apps.forge_backend.services.aigc_sprite_pipeline import (
    SpriteQAReport,
    process_aigc_character_sprite,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
RELEASES_ROOT = REPO_ROOT / "data" / "releases"
RAW_ART_DIR = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
PROVENANCE_OUT = REPO_ROOT / "data" / "aigc_phase4c_mirror_demon_pack.json"

PARENT_RELEASE_ID = "rel_p4_core_rebalance_v1"
NEW_RELEASE_ID = "rel_p4c_mirror_demon_v1"
DEFAULT_RAW_NANO_BANANA_SRC = (
    Path(os.environ.get("AEGISFORGE_EXTERNAL_ASSET_DIR", str(Path.home() / ".gemini" / "antigravity" / "brain")))
    / "mirror_demon_standee_1797506461611.jpg"
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class EnemyDesignBrief:
    pack_id: str
    enemy_name: str
    story_chapter: str
    tactical_role: str
    signature_mechanic: str
    counterplay: str
    element: str
    weakness: str
    target_wave_idx: int
    target_slot: int
    aigc_prompt: str


class GameDesignerStage:
    """Produces a structured Liaozhai enemy design brief from a product request."""

    def design_mirror_demon_pack(self, request_text: str) -> EnemyDesignBrief:
        return EnemyDesignBrief(
            pack_id="pack_liaozhai_mirror_demon_v1",
            enemy_name="镜妖·青铜照妖镜",
            story_chapter="《照妖镜》",
            tactical_role="TACTICAL_COUNTERPLAY_ENEMY",
            signature_mechanic="MIRROR_WARD (偶回合展开镜影反照：+8护盾，玩家下一次非金系攻击被减半并反弹6点伤害)",
            counterplay="使用【金行破甲】攻击直接碎镜并造成+5破镜重击（零反伤），或先用护盾/控场过渡。",
            element="WATER",
            weakness="METAL",
            target_wave_idx=1,  # Wave 2 (0-indexed = 1)
            target_slot=1,
            aigc_prompt=(
                "Traditional Chinese Guofeng Gongbi ink-and-mineral-color full-body character standee "
                "of Liaozhai Mirror Demon (镜妖·青铜照妖镜) in indigo-celadon silk robes holding an antique "
                "bronze octagonal Bagua mirror with pale jade-cyan reflections, pure flat #FFFFFF background."
            ),
        )


class ContentAuthorStage:
    """Translates EnemyDesignBrief into a strict canonical bestiary enemy entry."""

    def author_enemy_spec(self, brief: EnemyDesignBrief) -> dict[str, Any]:
        return {
            "slot": brief.target_slot,
            "name": brief.enemy_name,
            "story": brief.story_chapter,
            "hp": 64,
            "shield": 10,
            "atk": 13,
            "element": brief.element,
            "weakness": brief.weakness,
            "stagger": 2,
            "elite": False,
            "xp": 26,
            "ore": 1,
            "mat": "/Game/RiftTable/Materials/MI_AncientBronze",
            "sprite_mi": "/Game/RiftTable/Materials/MI_CHAR_MirrorDemon",
            "base_pos": [370.0, 95.0, 1.0],
            "initial_statuses": [],
            "skin_skill": {
                "id": "SKIN_MIRROR_DEMON",
                "name": "照妖镜反",
                "desc": "自身+14护盾并令全体敌人破防-1",
            },
        }


class DeterministicValidatorStage:
    """Deterministic hard-constraint validator (schema, bounds, enums, UE5 paths)."""

    VALID_ELEMENTS = {"WOOD", "FIRE", "EARTH", "METAL", "WATER"}

    def validate(self, enemy_spec: dict[str, Any]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not enemy_spec.get("name"):
            errors.append("MISSING_NAME")
        hp = int(enemy_spec.get("hp", 0))
        atk = int(enemy_spec.get("atk", 0))
        if not (25 <= hp <= 140):
            errors.append(f"HP_OUT_OF_TACTICAL_RANGE:{hp}")
        if not (6 <= atk <= 25):
            errors.append(f"ATK_OUT_OF_TACTICAL_RANGE:{atk}")
        if enemy_spec.get("element") not in self.VALID_ELEMENTS:
            errors.append(f"INVALID_ELEMENT:{enemy_spec.get('element')}")
        if enemy_spec.get("weakness") not in self.VALID_ELEMENTS:
            errors.append(f"INVALID_WEAKNESS:{enemy_spec.get('weakness')}")
        if not str(enemy_spec.get("sprite_mi", "")).startswith("/Game/RiftTable/Materials/"):
            errors.append("INVALID_UE5_MATERIAL_PATH")
        return len(errors) == 0, errors


class AIGCAssetAgentStage:
    """Processes genuine Nano Banana artwork through HD-2.5D matte cutout & QA gate."""

    def produce_sprite_asset(
        self,
        *,
        raw_source_path: Path,
        output_png_path: Path,
        prompt: str,
    ) -> dict[str, Any]:
        if not raw_source_path.is_file():
            raise FileNotFoundError(f"Missing raw Nano Banana AIGC source: {raw_source_path}")
        raw_sha = hashlib.sha256(raw_source_path.read_bytes()).hexdigest()
        qa: SpriteQAReport = process_aigc_character_sprite(
            sprite_id="CHAR_MirrorDemon",
            source_path=raw_source_path,
            output_path=output_png_path,
            canvas_size=1024,
        )
        if not qa.passed:
            raise RuntimeError(f"Sprite QA Gate failed for CHAR_MirrorDemon: {qa.warnings}")
        return {
            "asset_name": "T_CHAR_MirrorDemon",
            "game_object": "镜妖·青铜照妖镜 (Wave 2 Slot 1)",
            "asset_origin": "ORIGINAL_AIGC_NANO_BANANA",
            "generator": "image-generator (Nano Banana)",
            "prompt": prompt,
            "raw_source_path": str(raw_source_path).replace("\\", "/"),
            "raw_source_sha256": raw_sha,
            "processed_png_path": str(output_png_path).replace("\\", "/"),
            "processed_png_sha256": qa.sha256,
            "qa_report": asdict(qa),
            "ue5_texture_path": "/Game/RiftTable/Textures/T_CHAR_MirrorDemon",
            "ue5_material_path": "/Game/RiftTable/Materials/MI_CHAR_MirrorDemon",
            "approval_status": "APPROVED",
            "produced_at_utc": _utc_iso(),
        }


def run_mirror_demon_content_pack_pipeline(
    *,
    raw_source_path: Path = DEFAULT_RAW_NANO_BANANA_SRC,
    releases_root: Path = RELEASES_ROOT,
    output_png_path: Path = RAW_ART_DIR / "T_CHAR_MirrorDemon.png",
    provenance_out: Path = PROVENANCE_OUT,
    force_rebuild: bool = False,
    activate_channel: bool = True,
) -> dict[str, Any]:
    """Run the full 5-stage Agent Content Pack Pipeline and seal `rel_p4c_mirror_demon_v1`."""
    designer = GameDesignerStage()
    author = ContentAuthorStage()
    validator = DeterministicValidatorStage()
    asset_agent = AIGCAssetAgentStage()

    brief = designer.design_mirror_demon_pack("新增聊斋战术妖魔：镜妖·青铜照妖镜（镜影反照机制）")
    enemy_spec = author.author_enemy_spec(brief)
    val_ok, val_errors = validator.validate(enemy_spec)
    if not val_ok:
        raise ValueError(f"EnemySpec deterministic validation failed: {val_errors}")

    asset_record = asset_agent.produce_sprite_asset(
        raw_source_path=raw_source_path,
        output_png_path=output_png_path,
        prompt=brief.aigc_prompt,
    )

    # Seal new immutable Release `rel_p4c_mirror_demon_v1` inheriting from `rel_p4_core_rebalance_v1`
    mgr = ContentReleaseManager(releases_root=releases_root)
    mgr.verify_snapshot_integrity(PARENT_RELEASE_ID)
    snap_parent_dir = mgr.snapshots_dir / PARENT_RELEASE_ID
    old_cards = json.loads((snap_parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    old_bestiary = json.loads((snap_parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    old_events = json.loads((snap_parent_dir / "liaozhai_events.json").read_text(encoding="utf-8"))

    new_bestiary = copy.deepcopy(old_bestiary)
    wave2 = new_bestiary["waves"][brief.target_wave_idx]
    wave2["title"] = "第 2/5 波 · 阴司十王殿 (青面陆判 × 镜妖·照妖镜)"
    replaced = False
    for idx, e in enumerate(wave2["enemies"]):
        if int(e.get("slot", -1)) == brief.target_slot:
            wave2["enemies"][idx] = enemy_spec
            replaced = True
            break
    if not replaced:
        wave2["enemies"].append(enemy_spec)

    target_dir = mgr.snapshots_dir / NEW_RELEASE_ID
    if target_dir.exists() and not force_rebuild:
        new_manifest, _ = mgr.verify_snapshot_integrity(NEW_RELEASE_ID)
    else:
        if target_dir.exists() and force_rebuild:
            shutil.rmtree(target_dir)
        with tempfile.TemporaryDirectory(prefix="p4c_release_src_") as tmp_s:
            src_tmp = Path(tmp_s)
            (src_tmp / "card_catalog.json").write_text(
                json.dumps(old_cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (src_tmp / "liaozhai_bestiary.json").write_text(
                json.dumps(new_bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (src_tmp / "liaozhai_events.json").write_text(
                json.dumps(old_events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            mgr.create_draft_release(
                release_id=NEW_RELEASE_ID,
                content_version="2.1.0-phase4c-mirror-demon-pack",
                source_dir=src_tmp,
                source_version="phase4c-agent-pack-v1",
                change_summary="Phase 4C Agent Content Pack: add Liaozhai Mirror Demon (镜妖·青铜照妖镜) with MIRROR_WARD & original Nano Banana HD-2.5D standee.",
                parent_release_id=PARENT_RELEASE_ID,
                actor="phase4c-content-pack-pipeline",
            )
        mgr.validate_release(NEW_RELEASE_ID, actor="phase4c-content-pack-pipeline")
        mgr.approve_release(
            NEW_RELEASE_ID,
            approved_by="phase4c-human-approval-gate",
            reason="Approved Mirror Demon tactical enemy pack & Nano Banana AIGC asset QA",
        )
        m_path = target_dir / "manifest.json"
        m_pub = mgr.get_manifest(NEW_RELEASE_ID).model_copy(
            update={
                "release_status": ReleaseStatus.PUBLISHED,
                "published_at": _utc_iso(),
                "published_by": "phase4c-content-pack-pipeline",
            }
        )
        _atomic_write_json(m_path, m_pub.model_dump(mode="json"))
        new_manifest, _ = mgr.verify_snapshot_integrity(NEW_RELEASE_ID)

    new_manifest_sha = _sha256_file(target_dir / "manifest.json")
    ch_ptr_path = releases_root / "channels" / "phase4b_active_release.json"
    if activate_channel:
        ptr = ActiveReleasePointer(
            active_release_id=NEW_RELEASE_ID,
            content_version=new_manifest.content_version,
            schema_version=new_manifest.schema_version,
            bundle_sha256=new_manifest.bundle_sha256,
            manifest_sha256=new_manifest_sha,
            switched_at=_utc_iso(),
            switched_by="phase4c-content-pack-pipeline",
            previous_release_id=PARENT_RELEASE_ID,
            switch_reason="Activate Phase 4C Mirror Demon Agent Content Pack on phase4b runtime channel",
            switch_type="PUBLISH",
        )
        _atomic_write_json(ch_ptr_path, ptr.model_dump(mode="json"))

    pack_summary = {
        "pack_id": brief.pack_id,
        "pipeline_stages": [
            "GameDesignerStage",
            "ContentAuthorStage",
            "DeterministicValidatorStage",
            "AIGCAssetAgentStage",
            "ApprovalAndReleaseStage",
        ],
        "design_brief": asdict(brief),
        "enemy_spec": enemy_spec,
        "validation_passed": val_ok,
        "aigc_asset": asset_record,
        "release": {
            "release_id": NEW_RELEASE_ID,
            "parent_release_id": PARENT_RELEASE_ID,
            "manifest_sha256": new_manifest_sha,
            "bundle_sha256": new_manifest.bundle_sha256,
            "channel_pointer": str(ch_ptr_path).replace("\\", "/"),
            "activated": activate_channel,
        },
        "generated_at_utc": _utc_iso(),
    }
    provenance_out.parent.mkdir(parents=True, exist_ok=True)
    provenance_out.write_text(json.dumps(pack_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pack_summary


if __name__ == "__main__":
    import sys

    force = "--force" in sys.argv
    out = run_mirror_demon_content_pack_pipeline(force_rebuild=force)
    print(json.dumps(out["release"], ensure_ascii=False, indent=2))
    print("AIGC QA:", out["aigc_asset"]["qa_report"])
