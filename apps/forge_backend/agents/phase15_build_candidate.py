"""Build isolated Phase 15 candidate release `rel_p15_product_quality_candidate_v1`."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.agents.phase14_balance_agent import (
    OFFICIAL_BASELINE_RELEASE_ID,
    BalancePatchProposal,
    BalancePatchValidator,
)
from apps.forge_backend.game_data.release.manifest import ActiveReleasePointer, ReleaseStatus
from apps.forge_backend.game_data.release.release_manager import (
    ContentReleaseManager,
    _atomic_write_json,
    _sha256_file,
    _utc_iso,
)
from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle

RELEASES_ROOT = REPO_ROOT / "data" / "releases"
PARENT_ID = "rel_p14_balanced_wuxing_v1"
NEW_ID = "rel_p15_product_quality_candidate_v1"


def build_phase15_candidate() -> dict:
    mgr = ContentReleaseManager(RELEASES_ROOT)
    parent_dir = mgr.snapshots_dir / PARENT_ID
    cards = json.loads((parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    events = json.loads((parent_dir / "liaozhai_events.json").read_text(encoding="utf-8"))

    cards_by_id = {c["card_id"]: c for c in cards}
    validator = BalancePatchValidator(cards_by_id, bestiary["waves"])

    patch = BalancePatchProposal(
        patch_id="P15-C01",
        base_release_id=PARENT_ID,
        target_entity="card:CARD_FrostJar",
        target_parameter="shield",
        old_value=5,
        proposed_value=4,
        reason="Water specialist achieved 100% (9/9) in Phase 14; trim FrostJar shield 5->4 so Water relies on Frost mitigation + Jin->Water energy rather than passive block.",
        evidence={"p14_water_win_rate": 1.0, "p14_frostjar_plays_basic": 449},
        expected_effect="Keeps Water viable while reducing universal auto-pick dominance.",
        regression_risk="Low; Frost -30% enemy attack and +4 dmg remain intact.",
    )
    res = validator.validate(patch)
    assert res.validation_status == "VALIDATED", res.rejection_detail
    cards_by_id["CARD_FrostJar"]["shield"] = 4

    CanonicalGameDataBundle.model_validate({"cards": cards, "bestiary": bestiary, "events": events})

    target_dir = mgr.snapshots_dir / NEW_ID
    if target_dir.exists():
        shutil.rmtree(target_dir)

    with tempfile.TemporaryDirectory(prefix="p15_release_src_") as tmp_s:
        src_tmp = Path(tmp_s)
        (src_tmp / "card_catalog.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_tmp / "liaozhai_bestiary.json").write_text(json.dumps(bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_tmp / "liaozhai_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mgr.create_draft_release(
            release_id=NEW_ID,
            content_version="3.1.0-phase15-product-quality",
            source_dir=src_tmp,
            source_version="phase15-product-quality-v1",
            change_summary="Phase 15 product quality candidate: Boss P1/P2 learnable cycle, Water FrostJar shield 5->4.",
            parent_release_id=PARENT_ID,
            actor="phase15-balance-agent",
        )
    mgr.validate_release(NEW_ID, actor="phase15-balance-agent")
    mgr.approve_release(NEW_ID, approved_by="phase15-candidate-gate", reason="Phase 15 candidate isolated verification")

    m_path = target_dir / "manifest.json"
    m_obj = mgr.get_manifest(NEW_ID)
    m_pub = m_obj.model_copy(update={"release_status": ReleaseStatus.PUBLISHED, "published_at": _utc_iso(), "published_by": "phase15-balance-agent"})
    _atomic_write_json(m_path, m_pub.model_dump(mode="json"))
    new_manifest, _ = mgr.verify_snapshot_integrity(NEW_ID)
    new_manifest_sha = _sha256_file(m_path)

    ch_ptr_path = RELEASES_ROOT / "channels" / "phase15_active_release.json"
    ptr = ActiveReleasePointer(
        active_release_id=NEW_ID,
        content_version=new_manifest.content_version,
        schema_version=new_manifest.schema_version,
        bundle_sha256=new_manifest.bundle_sha256,
        manifest_sha256=new_manifest_sha,
        switched_at=_utc_iso(),
        switched_by="phase15-balance-agent",
        previous_release_id=OFFICIAL_BASELINE_RELEASE_ID,
        switch_reason="Publish Phase 15 candidate to isolated phase15 channel (default active_release.json untouched).",
        switch_type="PUBLISH",
    )
    _atomic_write_json(ch_ptr_path, ptr.model_dump(mode="json"))
    return {"release_id": NEW_ID, "manifest_sha256": new_manifest_sha, "channel_pointer": str(ch_ptr_path)}


if __name__ == "__main__":
    print(json.dumps(build_phase15_candidate(), ensure_ascii=False, indent=2))
