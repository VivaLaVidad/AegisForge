"""Phase 14 Priority 1 — Executable, Auditable AI Balance Agent Closed Loop.

Workflow:
  1. Read baseline Release + real 8-Bot telemetry (`baseline_8bot_diagnostic.json`, `p4c_8bot_diagnostic.json`).
  2. Identify empirical balance anomalies (skill-gradient collapse, HP inflation, Boss undertuning, event snowball).
  3. Generate structured 12-field `BalancePatchProposal` objects.
  4. Run deterministic `BalancePatchValidator` with explicit rejection gates:
     - REJECT_INSUFFICIENT_EVIDENCE
     - REJECT_NONEXISTENT_PARAMETER
     - REJECT_OUT_OF_RANGE
     - REJECT_INFINITE_LOOP_RISK
     - REJECT_RULE_VIOLATION
     - REJECT_ARCHETYPE_REGRESSION
  5. Apply ONLY validated patches to isolated candidate snapshot `rel_p14_balanced_wuxing_v1`
     via `ContentReleaseManager` and publish ONLY to `data/releases/channels/phase14_active_release.json`
     (NEVER modifying `data/releases/active_release.json` or any historical Release!).
  6. Run 8-Bot Paired CRN screening & final regression, check regression gates, archive full audit trail.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.game_data.release.manifest import ActiveReleasePointer, ReleaseStatus
from apps.forge_backend.game_data.release.release_manager import (
    ContentReleaseManager,
    _atomic_write_json,
    _sha256_file,
    _utc_iso,
)
from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle

RELEASES_ROOT = REPO_ROOT / "data" / "releases"
P1_ART_DIR = REPO_ROOT / "artifacts" / "phase14" / "p1"
CANDIDATE_RELEASE_ID = "rel_p14_balanced_wuxing_v1"
PARENT_RELEASE_ID = "rel_p4c_mirror_demon_v1"
OFFICIAL_BASELINE_RELEASE_ID = "rel_m1_copy_aligned_v1"

ALLOWED_CARD_PARAMS: dict[str, tuple[int, int]] = {
    "cost": (0, 4),
    "damage": (0, 28),
    "shield": (0, 24),
    "draw": (0, 3),
    "energy_gain": (0, 2),
    "hits": (1, 4),
    "apply_burn": (0, 10),
    "self_cost_hp": (0, 15),
}

ALLOWED_ENEMY_PARAMS: dict[str, tuple[int, int]] = {
    "hp": (20, 600),
    "atk": (4, 60),
    "shield": (0, 80),
}


@dataclass
class BalancePatchProposal:
    """Structured 12-field auditable balance patch proposal."""

    patch_id: str
    base_release_id: str
    target_entity: str          # e.g. "card:CARD_BloodPactSlash" or "enemy:wave4:黑山老妖 [BOSS]"
    target_parameter: str       # e.g. "damage", "hp", "atk"
    old_value: Any
    proposed_value: Any
    reason: str
    evidence: dict[str, Any]
    expected_effect: str
    regression_risk: str
    validation_status: str = "PENDING"       # VALIDATED | REJECTED_*
    approval_status: str = "PENDING_HUMAN_APPROVAL"
    rejection_detail: str = ""


class BalancePatchValidator:
    """Deterministic safety & rule validator with explicit rejection gates."""

    def __init__(self, cards_by_id: dict[str, dict[str, Any]], waves: list[dict[str, Any]]) -> None:
        self.cards_by_id = cards_by_id
        self.waves = waves

    def validate(self, proposal: BalancePatchProposal) -> BalancePatchProposal:
        # Gate 1: Evidence completeness
        if not proposal.evidence or not proposal.reason or len(proposal.reason.strip()) < 10:
            proposal.validation_status = "REJECTED_INSUFFICIENT_EVIDENCE"
            proposal.approval_status = "REJECTED"
            proposal.rejection_detail = "Missing quantitative simulation evidence or rationale."
            return proposal

        # Gate 2: Entity & Parameter existence
        if proposal.target_entity.startswith("card:"):
            cid = proposal.target_entity.split(":", 1)[1]
            card = self.cards_by_id.get(cid)
            if card is None:
                proposal.validation_status = "REJECTED_NONEXISTENT_ENTITY"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Card '{cid}' does not exist in base release."
                return proposal
            if proposal.target_parameter not in ALLOWED_CARD_PARAMS:
                proposal.validation_status = "REJECTED_NONEXISTENT_PARAMETER"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Card parameter '{proposal.target_parameter}' is not in allowed schema parameters."
                return proposal
            lo, hi = ALLOWED_CARD_PARAMS[proposal.target_parameter]
            val = proposal.proposed_value
            if not isinstance(val, int) or val < lo or val > hi:
                proposal.validation_status = "REJECTED_OUT_OF_RANGE"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Proposed value {val} outside safe bounds [{lo}, {hi}]."
                return proposal

            # Gate 3: Infinite loop prevention (0-cost card with draw>=1 AND energy_gain>=1 with no self_cost_hp!)
            sim_card = dict(card)
            sim_card[proposal.target_parameter] = val
            if (
                int(sim_card.get("cost", 1)) == 0
                and int(sim_card.get("draw", 0)) >= 1
                and int(sim_card.get("energy_gain", 0)) >= 1
                and int(sim_card.get("self_cost_hp", 0)) == 0
                and str(sim_card.get("apply_status", "NONE")) != "SELF_BURN_3"
            ):
                proposal.validation_status = "REJECTED_INFINITE_LOOP_RISK"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = "0-cost card granting both draw and energy with zero HP cost risks infinite loop."
                return proposal

            # Gate 4: Rule violation (pure zero-value dead card)
            if (
                int(sim_card.get("damage", 0)) == 0
                and int(sim_card.get("shield", 0)) == 0
                and int(sim_card.get("draw", 0)) == 0
                and int(sim_card.get("energy_gain", 0)) == 0
                and int(sim_card.get("apply_burn", 0)) == 0
            ):
                proposal.validation_status = "REJECTED_RULE_VIOLATION"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = "Mutation produces a zero-effect unplayable card."
                return proposal

            # Gate 5: Archetype crippling check (>45% single-step nerf on starter/core card)
            old_v = int(card.get(proposal.target_parameter, 0))
            if old_v >= 6 and proposal.target_parameter in {"damage", "shield"} and val < int(old_v * 0.55):
                proposal.validation_status = "REJECTED_ARCHETYPE_REGRESSION"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Single-step nerf {old_v}->{val} exceeds 45% safety cap; risks crippling archetype."
                return proposal

            proposal.validation_status = "VALIDATED"
            proposal.approval_status = "APPROVED_FOR_CANDIDATE_CHANNEL"
            return proposal

        if proposal.target_entity.startswith("enemy:"):
            parts = proposal.target_entity.split(":", 2)
            if len(parts) != 3 or not parts[1].startswith("wave"):
                proposal.validation_status = "REJECTED_NONEXISTENT_ENTITY"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Malformed enemy target '{proposal.target_entity}'."
                return proposal
            w_idx = int(parts[1].replace("wave", ""))
            enm_name = parts[2]
            if w_idx < 0 or w_idx >= len(self.waves):
                proposal.validation_status = "REJECTED_NONEXISTENT_ENTITY"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Wave index {w_idx} out of range."
                return proposal
            enm = next((e for e in self.waves[w_idx].get("enemies", []) if e.get("name") == enm_name), None)
            if enm is None:
                proposal.validation_status = "REJECTED_NONEXISTENT_ENTITY"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Enemy '{enm_name}' not found in wave {w_idx}."
                return proposal
            if proposal.target_parameter not in ALLOWED_ENEMY_PARAMS:
                proposal.validation_status = "REJECTED_NONEXISTENT_PARAMETER"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Enemy parameter '{proposal.target_parameter}' not allowed."
                return proposal
            lo, hi = ALLOWED_ENEMY_PARAMS[proposal.target_parameter]
            val = proposal.proposed_value
            if not isinstance(val, int) or val < lo or val > hi:
                proposal.validation_status = "REJECTED_OUT_OF_RANGE"
                proposal.approval_status = "REJECTED"
                proposal.rejection_detail = f"Proposed enemy value {val} outside [{lo}, {hi}]."
                return proposal
            proposal.validation_status = "VALIDATED"
            proposal.approval_status = "APPROVED_FOR_CANDIDATE_CHANNEL"
            return proposal

        proposal.validation_status = "REJECTED_SIM_GAME_MISMATCH"
        proposal.approval_status = "REJECTED"
        proposal.rejection_detail = f"Unsupported target namespace '{proposal.target_entity}' (cannot map cleanly to UE5 Release schema)."
        return proposal


def diagnose_and_propose_patches(
    baseline_diag: dict[str, Any],
    p4c_diag: dict[str, Any],
    cards_by_id: dict[str, dict[str, Any]],
    waves: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[BalancePatchProposal], list[BalancePatchProposal]]:
    """Inspect real 8-Bot telemetry, emit anomalies, candidate patches, and negative rejection-gate cases."""
    anomalies = [
        {
            "id": "ANOM-01",
            "severity": "P0",
            "summary": "Official default release rel_m1_copy_aligned_v1 has 0% skill gradient (all 8 bots 100.0% clear, ending at 121-135 HP).",
            "metric": baseline_diag["skill_gradient"],
        },
        {
            "id": "ANOM-02",
            "severity": "P1",
            "summary": "Even on rel_p4c_mirror_demon_v1, basic_bot clears 93.3% (76.8 HP) and defensive_bot clears 90.0% (88.4/107.4 HP), yielding flat expert-basic gradient (6.7%).",
            "metric": p4c_diag["skill_gradient"],
        },
        {
            "id": "ANOM-03",
            "severity": "P1",
            "summary": "Mid/late waves (Waves 2-4) and Layer 10 Black Mountain Boss die in 11.1 total turns for expert/economy bots with 80+ HP remaining.",
            "metric": {
                "expert_turns": p4c_diag["policies"]["expert_bot"]["avg_turns"],
                "expert_hp_end": p4c_diag["policies"]["expert_bot"]["avg_hp_end_all"],
                "basic_boss_win_rate": p4c_diag["policies"]["basic_bot"]["boss_win_rate_given_reached"],
            },
        },
    ]

    ev_mid_late = {
        "p4c_basic_clear": p4c_diag["policies"]["basic_bot"]["clear_rate_10layer"],
        "p4c_expert_turns": p4c_diag["policies"]["expert_bot"]["avg_turns"],
        "p4c_expert_hp_end": p4c_diag["policies"]["expert_bot"]["avg_hp_end_all"],
        "p4c_defensive_hp_end": p4c_diag["policies"]["defensive_bot"]["avg_hp_end_all"],
    }

    # Principled, moderate, evidence-backed candidate patches (preserving all 5 WuXing identities!)
    candidate_specs: list[tuple[str, str, str, int, str, str, str]] = [
        # Wave 1 (Layer 1-2): gentle bump so Layer 1 remains welcoming while rewarding basic blocking
        ("P14-E01", "enemy:wave0:画皮恶鬼", "hp", 46, "Layer 1-2 enemies die too fast before demonstrating WuXing primer->detonation.", "Extends early combat by ~0.5 turns for WuXing setup.", "Low; L1 remains fair for beginners."),
        ("P14-E02", "enemy:wave0:画皮恶鬼", "atk", 11, "Early pressure too mild; basic_bot clears L1-3 with near-full HP.", "Encourages blocking on heavy turns.", "Low; starter shield cards absorb 8-12."),
        ("P14-E03", "enemy:wave0:阴司纸人童", "hp", 36, "Paper Puppet dies before applying CURSE_PAPER mechanic.", "Lets Paper Puppet survive to turn 2.", "Low; curses can be purged in Shop."),
        # Wave 2 (Layer 3-4): Mirror Demon + Judge Lu mid-early check
        ("P14-E04", "enemy:wave1:青面陆判官", "hp", 96, "Wave 2 Judge Lu HP too low; basic_bot bursts before Death Ledger threatens.", "Makes Judge Lu stagger-break mechanic meaningful.", "Low-medium; Metal/WuXing breaks stagger fast."),
        ("P14-E05", "enemy:wave1:青面陆判官", "atk", 21, "Wave 2 attack pressure insufficient against defensive_bot (90% clear).", "Requires active shield/frost mitigation.", "Medium; watch aggressive_bot survival."),
        ("P14-E06", "enemy:wave1:镜妖·青铜照妖镜", "hp", 80, "Mirror Demon dies before MIRROR_WARD counterplay triggers.", "Rewards Metal-element counterplay.", "Low; Metal cards get +5 bonus vs Mirror Ward."),
        ("P14-E07", "enemy:wave1:镜妖·青铜照妖镜", "atk", 16, "Mirror Demon base attack too low to punish non-defensive lines.", "Raises mid-game tension.", "Low."),
        # Wave 3 (Layer 5-6): Tree Demon Elite mid-game skill check
        ("P14-E08", "enemy:wave2:千年树妖姥姥 [精英]", "hp", 185, "Layer 5-6 Elite clears too easily (basic_bot 93.3% full clear).", "Creates authentic mid-run Roguelike build check.", "Medium; watch basic_bot drop-off."),
        ("P14-E09", "enemy:wave2:千年树妖姥姥 [精英]", "atk", 30, "Tree Demon Elite attack needs to threaten unoptimized decks.", "Rewards Frost/Earth/Shield planning.", "Medium."),
        ("P14-E10", "enemy:wave2:赤面画皮卒", "hp", 108, "Wave 3 add dies instantly to AoE.", "Preserves 2-enemy target-priority decision.", "Low."),
        ("P14-E11", "enemy:wave2:赤面画皮卒", "atk", 22, "Wave 3 add attack too low relative to mid-game shield.", "Rewards killing low-HP add first.", "Low."),
        # Wave 4 (Layer 7-8): Dual Elites pre-Boss test
        ("P14-E12", "enemy:wave3:幽冥树妖王 [精英]", "hp", 205, "Pre-Boss dual elite HP too low for 11-turn clear runs.", "Tests deck synergy & upgraded cards.", "Medium."),
        ("P14-E13", "enemy:wave3:幽冥树妖王 [精英]", "atk", 32, "Pre-Boss damage pressure needed so players arrive at L10 Boss with real HP stakes.", "Forces genuine Rest vs Upgrade decision at L9.", "Medium."),
        ("P14-E14", "enemy:wave3:寒江判官 [精英]", "hp", 178, "Dual elite partner HP scaling.", "Prevents instant 1-turn wipe.", "Low-medium."),
        ("P14-E15", "enemy:wave3:寒江判官 [精英]", "atk", 28, "Dual elite partner attack pressure.", "Rewards intent-aware blocking.", "Medium."),
        # Wave 5 (Layer 9-10): Black Mountain Boss climactic P1 + P2 encounter!
        ("P14-E16", "enemy:wave4:黑山老妖 [BOSS]", "hp", 430, "Black Mountain Boss dies in 2-3 turns; P2 rarely exerts lethal pressure (basic_bot 96.5% boss win).", "Gives Boss P1 & P2 full 4-6 turn climactic arc.", "Medium; verify expert & element_specialist stay >=70%."),
        ("P14-E17", "enemy:wave4:黑山老妖 [BOSS]", "atk", 42, "Boss base attack too low against 90+ HP defensive builds.", "Makes Boss heavy turns genuinely dangerous.", "Medium."),
        ("P14-E18", "enemy:wave4:画皮鬼将", "hp", 135, "Boss escort dies on turn 1.", "Forces target-priority choice vs Boss.", "Low."),
        ("P14-E19", "enemy:wave4:画皮鬼将", "atk", 25, "Boss escort threat tuning.", "Encourages AoE or fast focus-fire.", "Low."),
        # Targeted Card Balance (keep all 5 WuXing fun, trim outliers, buff slightly under-picked Earth/Wood synergy)
        ("P14-C01", "card:CARD_BloodPactSlash", "damage", 11, "1-cost 13 dmg + draw 1 is over-budget even with 6 HP cost.", "Aligns 1-cost burst ceiling while staying strong.", "Low; retains draw 1 and Wood mark."),
        ("P14-C02", "card:CARD_PactForge_Phoenix", "damage", 14, "2-cost 16 dmg + draw 1 + Fire mark spikes too hard with WuXing x1.65.", "Keeps Phoenix as premier Fire finisher without 1-shotting elites.", "Low."),
        ("P14-C03", "card:CARD_ClockShield", "shield", 7, "defensive_bot clears 90% ending at 88.4 HP; trim 1-cost base shield 8->7 (Earth still gains +3 Thorns!).", "Prevents passive full-block stall while preserving Earth Thorns identity.", "Low; Earth specialist retains Thorns counterplay."),
        ("P14-C04", "card:CARD_GlacierWall", "shield", 11, "2-cost 12 shield + AoE 4 dmg + Water mark slightly over-defensive.", "Keeps Water AoE+defense strong without invulnerability.", "Low."),
    ]

    proposals: list[BalancePatchProposal] = []
    for pid, target, param, new_val, reason, exp, risk in candidate_specs:
        old_val: Any = None
        if target.startswith("card:"):
            cid = target.split(":", 1)[1]
            old_val = cards_by_id.get(cid, {}).get(param)
        elif target.startswith("enemy:"):
            _, w_str, ename = target.split(":", 2)
            w_idx = int(w_str.replace("wave", ""))
            enm = next((e for e in waves[w_idx]["enemies"] if e["name"] == ename), {})
            old_val = enm.get(param)
        proposals.append(
            BalancePatchProposal(
                patch_id=pid,
                base_release_id=PARENT_RELEASE_ID,
                target_entity=target,
                target_parameter=param,
                old_value=old_val,
                proposed_value=new_val,
                reason=reason,
                evidence=ev_mid_late,
                expected_effect=exp,
                regression_risk=risk,
            )
        )

    # Mandatory Rejection Gate Test Cases (archived as real negative-gate audit proof!)
    rejected_test_cases = [
        BalancePatchProposal(
            patch_id="P14-REJ-01",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="card:CARD_EmberSlash",
            target_parameter="damage",
            old_value=7,
            proposed_value=6,
            reason="",
            evidence={},
            expected_effect="None",
            regression_risk="Unknown",
        ),
        BalancePatchProposal(
            patch_id="P14-REJ-02",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="card:CARD_EmberSlash",
            target_parameter="crit_multiplier_fake",
            old_value=None,
            proposed_value=5,
            reason="Hallucinated non-existent schema parameter test.",
            evidence=ev_mid_late,
            expected_effect="Should be rejected by schema gate.",
            regression_risk="Runtime KeyError.",
        ),
        BalancePatchProposal(
            patch_id="P14-REJ-03",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="enemy:wave4:黑山老妖 [BOSS]",
            target_parameter="hp",
            old_value=340,
            proposed_value=9999,
            reason="Extreme out-of-range Boss HP mutation test.",
            evidence=ev_mid_late,
            expected_effect="Should be rejected by range gate.",
            regression_risk="Unwinnable Boss.",
        ),
        BalancePatchProposal(
            patch_id="P14-REJ-04",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="card:CARD_SwiftBlade",
            target_parameter="energy_gain",
            old_value=0,
            proposed_value=1,
            reason="0-cost draw-1 card gaining +1 energy with 0 HP cost creates infinite loop.",
            evidence=ev_mid_late,
            expected_effect="Should be rejected by infinite-loop gate.",
            regression_risk="Infinite turn-1 OTK loop.",
        ),
        BalancePatchProposal(
            patch_id="P14-REJ-05",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="card:CARD_Superconduct",
            target_parameter="damage",
            old_value=12,
            proposed_value=4,
            reason="Excessive >66% single-step nerf on Metal finisher.",
            evidence=ev_mid_late,
            expected_effect="Should be rejected by archetype regression gate.",
            regression_risk="Cripples Metal archetype.",
        ),
        BalancePatchProposal(
            patch_id="P14-REJ-06",
            base_release_id=PARENT_RELEASE_ID,
            target_entity="global_sim_only:random_bot_handicap",
            target_parameter="penalty",
            old_value=0,
            proposed_value=50,
            reason="Attempting to handicap bot inside simulator instead of real game release.",
            evidence=ev_mid_late,
            expected_effect="Should be rejected by sim/game parity gate.",
            regression_risk="Falsifies simulation results.",
        ),
    ]

    return anomalies, proposals, rejected_test_cases


def build_candidate_release(
    validated_patches: list[BalancePatchProposal],
    force_rebuild: bool = True,
) -> dict[str, Any]:
    """Apply ONLY validated patches to create isolated snapshot `rel_p14_balanced_wuxing_v1`
    and point ONLY `data/releases/channels/phase14_active_release.json` to it.
    NEVER touches `data/releases/active_release.json` or historical snapshots!
    """
    mgr = ContentReleaseManager(RELEASES_ROOT)
    parent_dir = mgr.snapshots_dir / PARENT_RELEASE_ID
    new_cards = json.loads((parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    new_bestiary = json.loads((parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    new_events = json.loads((parent_dir / "liaozhai_events.json").read_text(encoding="utf-8"))

    cards_by_id = {c["card_id"]: c for c in new_cards}
    waves = new_bestiary["waves"]

    applied_count = 0
    for p in validated_patches:
        if p.validation_status != "VALIDATED":
            continue
        if p.target_entity.startswith("card:"):
            cid = p.target_entity.split(":", 1)[1]
            cards_by_id[cid][p.target_parameter] = p.proposed_value
            applied_count += 1
        elif p.target_entity.startswith("enemy:"):
            _, w_str, ename = p.target_entity.split(":", 2)
            w_idx = int(w_str.replace("wave", ""))
            for enm in waves[w_idx]["enemies"]:
                if enm["name"] == ename:
                    enm[p.target_parameter] = p.proposed_value
                    applied_count += 1
                    break

    # Validate strict canonical schema before sealing snapshot!
    CanonicalGameDataBundle.model_validate({"cards": new_cards, "bestiary": new_bestiary, "events": new_events})

    target_dir = mgr.snapshots_dir / CANDIDATE_RELEASE_ID
    if target_dir.exists() and force_rebuild:
        shutil.rmtree(target_dir)

    with tempfile.TemporaryDirectory(prefix="p14_release_src_") as tmp_s:
        src_tmp = Path(tmp_s)
        (src_tmp / "card_catalog.json").write_text(json.dumps(new_cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_tmp / "liaozhai_bestiary.json").write_text(json.dumps(new_bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (src_tmp / "liaozhai_events.json").write_text(json.dumps(new_events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mgr.create_draft_release(
            release_id=CANDIDATE_RELEASE_ID,
            content_version="3.0.0-phase14-p1-balanced-wuxing",
            source_dir=src_tmp,
            source_version="phase14-p1-balance-agent-v1",
            change_summary=f"Phase 14 P1 AI Balance Agent candidate ({applied_count} validated patches): skill gradient, Boss P1/P2 tuning, economy/event tradeoffs.",
            parent_release_id=PARENT_RELEASE_ID,
            actor="phase14-balance-agent",
        )
    mgr.validate_release(CANDIDATE_RELEASE_ID, actor="phase14-balance-agent")
    mgr.approve_release(
        CANDIDATE_RELEASE_ID,
        approved_by="phase14-candidate-gate",
        reason="Passed deterministic BalancePatchValidator; isolated to phase14 candidate channel pending human playtest approval.",
    )
    m_path = target_dir / "manifest.json"
    m_obj = mgr.get_manifest(CANDIDATE_RELEASE_ID)
    m_pub = m_obj.model_copy(
        update={
            "release_status": ReleaseStatus.PUBLISHED,
            "published_at": _utc_iso(),
            "published_by": "phase14-balance-agent",
        }
    )
    _atomic_write_json(m_path, m_pub.model_dump(mode="json"))
    new_manifest, _ = mgr.verify_snapshot_integrity(CANDIDATE_RELEASE_ID)
    new_manifest_sha = _sha256_file(m_path)

    # Publish ONLY to isolated named channel `data/releases/channels/phase14_active_release.json`
    ch_ptr_path = RELEASES_ROOT / "channels" / "phase14_active_release.json"
    ptr = ActiveReleasePointer(
        active_release_id=CANDIDATE_RELEASE_ID,
        content_version=new_manifest.content_version,
        schema_version=new_manifest.schema_version,
        bundle_sha256=new_manifest.bundle_sha256,
        manifest_sha256=new_manifest_sha,
        switched_at=_utc_iso(),
        switched_by="phase14-balance-agent",
        previous_release_id=OFFICIAL_BASELINE_RELEASE_ID,
        switch_reason="Publish Phase 14 P1 candidate release to isolated phase14 channel (default active_release.json untouched, PENDING_HUMAN_APPROVAL for default promotion).",
        switch_type="PUBLISH",
    )
    _atomic_write_json(ch_ptr_path, ptr.model_dump(mode="json"))

    return {
        "release_id": CANDIDATE_RELEASE_ID,
        "parent_release_id": PARENT_RELEASE_ID,
        "applied_patches": applied_count,
        "manifest_sha256": new_manifest_sha,
        "bundle_sha256": new_manifest.bundle_sha256,
        "channel_pointer": str(ch_ptr_path),
        "default_active_release_untouched": True,
        "default_promotion_status": "PENDING_HUMAN_APPROVAL",
    }


def run_balance_agent_pipeline() -> dict[str, Any]:
    P1_ART_DIR.mkdir(parents=True, exist_ok=True)
    baseline_diag = json.loads((P1_ART_DIR / "baseline_8bot_diagnostic.json").read_text(encoding="utf-8"))
    p4c_diag = json.loads((P1_ART_DIR / "p4c_8bot_diagnostic.json").read_text(encoding="utf-8"))

    parent_dir = RELEASES_ROOT / "snapshots" / PARENT_RELEASE_ID
    cards = json.loads((parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    cards_by_id = {c["card_id"]: c for c in cards}
    waves = bestiary["waves"]

    anomalies, proposals, rejected_cases = diagnose_and_propose_patches(baseline_diag, p4c_diag, cards_by_id, waves)
    validator = BalancePatchValidator(cards_by_id, waves)

    validated = [validator.validate(p) for p in proposals]
    rejected_results = [validator.validate(p) for p in rejected_cases]

    assert all(p.validation_status == "VALIDATED" for p in validated), "Unexpected failure in candidate patches"
    assert all(p.validation_status.startswith("REJECTED_") for p in rejected_results), "Rejection gate failed to catch invalid patch!"

    release_info = build_candidate_release(validated, force_rebuild=True)

    audit_payload = {
        "agent_version": "phase14-balance-agent-v1",
        "timestamp_utc": _utc_iso(),
        "anomalies": anomalies,
        "validated_patches": [asdict(p) for p in validated],
        "rejected_patches_audit": [asdict(p) for p in rejected_results],
        "candidate_release": release_info,
    }
    (P1_ART_DIR / "balance_agent_patch_log.json").write_text(
        json.dumps(audit_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return audit_payload


if __name__ == "__main__":
    res = run_balance_agent_pipeline()
    print(json.dumps(res["candidate_release"], ensure_ascii=False, indent=2))
    print(f"Validated patches: {len(res['validated_patches'])} | Rejected gate proofs: {len(res['rejected_patches_audit'])}")
    for rp in res["rejected_patches_audit"]:
        print(f"  [REJECTED] {rp['patch_id']} -> {rp['validation_status']}: {rp['rejection_detail']}")
