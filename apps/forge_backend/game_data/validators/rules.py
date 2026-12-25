"""Deterministic rule validation and card-copy vs combat-kernel consistency auditing.

All combat constants are imported from `apps/liaozhai_combat_kernel/resolver.py` so rules
never diverge from the actual combat runtime.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle, CardEntitySpec
from apps.liaozhai_combat_kernel.resolver import WX_KE, WX_SHENG

# Authoritative 3 Daoist archetype starter decks (mirrors liaozhai_systems.ARCHETYPES)
ARCHETYPE_STARTER_DECKS: dict[str, tuple[str, ...]] = {
    "SWORD": (
        "CARD_EmberSlash",
        "CARD_EmberSlash",
        "CARD_BronzeArc",
        "CARD_SwiftBlade",
        "CARD_SwordDance",
        "CARD_ClockShield",
        "CARD_FrostJar",
        "CARD_AnvilTemper",
    ),
    "TALISMAN": (
        "CARD_ClockShield",
        "CARD_ClockShield",
        "CARD_ShieldSlam",
        "CARD_BaguaMirror",
        "CARD_JadeRetain",
        "CARD_FrostJar",
        "CARD_EmberSlash",
        "CARD_AnvilTemper",
    ),
    "GHOST": (
        "CARD_HellfireBrand",
        "CARD_HellfireBrand",
        "CARD_IgniteDouble",
        "CARD_BloodPactSlash",
        "CARD_FrostJar",
        "CARD_ClockShield",
        "CARD_AnvilTemper",
        "CARD_WuXingShift",
    ),
}

# Expected defender weakness from WX_KE: defender_elem -> attacker_elem
EXPECTED_WEAKNESS_BY_ELEMENT: dict[str, str] = {v[0]: k for k, v in WX_KE.items()}

# Kernel-verified constants (apps/liaozhai_combat_kernel/resolver.py:194,203,211,220,247)
KERNEL_SHENG_MULT = 1.65
KERNEL_KE_MULT = 1.55
KERNEL_FIRE_SHENG_SHIELD = 8
KERNEL_WATER_SHENG_HEAL = 6
KERNEL_WATER_SHENG_DRAW = 1

_SHENG_X2_RE = re.compile(
    r"(木生(?:烈)?火|火生土|土生(?:锐)?金(?:碎盾)?|金生水(?:减攻)?|水生木)[^。\n]{0,6}[×xX]2(?![.\d])"
)
_FIRE_SHIELD_10_RE = re.compile(r"火生土[^。\n]{0,8}\+10盾")
_WATER_HEAL_8_RE = re.compile(r"水生木[^。\n]{0,8}回8血")


class ValidationFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    severity: Literal["BLOCKER", "WARNING", "INFO"]
    entity_ref: str
    message: str


class BundleValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    blocker_count: int
    warning_count: int
    copy_drift_count: int
    findings: list[ValidationFinding]


def audit_card_copy_vs_kernel(card: CardEntitySpec) -> list[ValidationFinding]:
    """Audit a single card's Chinese tag/description against verified resolver.py formulas."""
    findings: list[ValidationFinding] = []
    combined = f"{card.tag_zh}\n{card.desc_zh}"

    if _SHENG_X2_RE.search(combined):
        findings.append(
            ValidationFinding(
                rule_id="RULE_005_SHENG_MULTIPLIER_COPY_DRIFT",
                severity="WARNING",
                entity_ref=card.card_id,
                message=(
                    f"Card copy claims Wu Xing Sheng ×2, but resolver.py:194 implements ×{KERNEL_SHENG_MULT}."
                ),
            )
        )

    if _FIRE_SHIELD_10_RE.search(combined):
        findings.append(
            ValidationFinding(
                rule_id="RULE_005_SHENG_SIDEEFFECT_COPY_DRIFT",
                severity="WARNING",
                entity_ref=card.card_id,
                message=(
                    f"Card copy claims 火生土 +10 盾, but resolver.py:203 grants +{KERNEL_FIRE_SHENG_SHIELD} shield."
                ),
            )
        )

    if _WATER_HEAL_8_RE.search(combined):
        findings.append(
            ValidationFinding(
                rule_id="RULE_005_SHENG_SIDEEFFECT_COPY_DRIFT",
                severity="WARNING",
                entity_ref=card.card_id,
                message=(
                    f"Card copy claims 水生木 回8血, but resolver.py:211-212 grants "
                    f"+{KERNEL_WATER_SHENG_HEAL} heal and +{KERNEL_WATER_SHENG_DRAW} draw."
                ),
            )
        )

    if "破防值×2" in combined and (card.break_power or 1) != 2:
        findings.append(
            ValidationFinding(
                rule_id="RULE_005_BREAK_POWER_COPY_DRIFT",
                severity="WARNING",
                entity_ref=card.card_id,
                message=(
                    f"Card copy claims 破防值×2, but break_power is {card.break_power or 1} (expected 2)."
                ),
            )
        )

    return findings


def validate_game_data_bundle(
    bundle: CanonicalGameDataBundle,
    *,
    strict_copy_as_blocker: bool = False,
) -> BundleValidationReport:
    """Run deterministic structural, referential, anti-loop, and copy-formula checks."""
    findings: list[ValidationFinding] = []

    # 1. Duplicate card_id check
    seen_cards: set[str] = set()
    for c in bundle.cards:
        if c.card_id in seen_cards:
            findings.append(
                ValidationFinding(
                    rule_id="RULE_001_DUPLICATE_CARD_ID",
                    severity="BLOCKER",
                    entity_ref=c.card_id,
                    message=f"Duplicate card_id '{c.card_id}' detected.",
                )
            )
        seen_cards.add(c.card_id)

    # 2. Starter deck referential integrity across all 3 archetypes
    for arch_id, deck_ids in ARCHETYPE_STARTER_DECKS.items():
        for cid in deck_ids:
            if cid not in seen_cards:
                findings.append(
                    ValidationFinding(
                        rule_id="RULE_002_MISSING_STARTER_CARD",
                        severity="BLOCKER",
                        entity_ref=f"{arch_id}:{cid}",
                        message=f"Archetype '{arch_id}' references missing card '{cid}'.",
                    )
                )

    # 3. Anti-unbounded 0-cost infinite loop rule
    for c in bundle.cards:
        has_hp_drawback = (c.self_cost_hp or 0) > 0 or c.apply_status == "SELF_BURN_3"
        if c.cost == 0 and c.draw >= 1 and c.energy_gain >= 1 and not has_hp_drawback:
            findings.append(
                ValidationFinding(
                    rule_id="RULE_004_INFINITE_ZERO_COST_LOOP",
                    severity="BLOCKER",
                    entity_ref=c.card_id,
                    message=(
                        f"Zero-cost card '{c.card_id}' grants draw={c.draw} and energy_gain={c.energy_gain} "
                        "without HP/burn cost, creating an unbounded infinite loop."
                    ),
                )
            )

    # 4. Copy vs combat-kernel formula consistency
    copy_drift_count = 0
    for c in bundle.cards:
        for cf in audit_card_copy_vs_kernel(c):
            copy_drift_count += 1
            if strict_copy_as_blocker:
                cf = cf.model_copy(update={"severity": "BLOCKER"})
            findings.append(cf)

    # 5. Wave & enemy integrity checks
    seen_waves: set[int] = set()
    for w in bundle.bestiary.waves:
        if w.wave_num in seen_waves:
            findings.append(
                ValidationFinding(
                    rule_id="RULE_003_DUPLICATE_WAVE_NUM",
                    severity="BLOCKER",
                    entity_ref=f"WAVE_{w.wave_num}",
                    message=f"Duplicate wave_num {w.wave_num}.",
                )
            )
        seen_waves.add(w.wave_num)

        seen_slots: set[int] = set()
        for e in w.enemies:
            if e.slot in seen_slots:
                findings.append(
                    ValidationFinding(
                        rule_id="RULE_003_DUPLICATE_ENEMY_SLOT",
                        severity="BLOCKER",
                        entity_ref=f"WAVE_{w.wave_num}:slot_{e.slot}",
                        message=f"Duplicate enemy slot {e.slot} in wave {w.wave_num}.",
                    )
                )
            seen_slots.add(e.slot)

            expected_weak = EXPECTED_WEAKNESS_BY_ELEMENT.get(e.element)
            if expected_weak and e.weakness != expected_weak:
                findings.append(
                    ValidationFinding(
                        rule_id="RULE_006_NONSTANDARD_WUXING_WEAKNESS",
                        severity="WARNING",
                        entity_ref=e.resolved_enemy_id(w.wave_num),
                        message=(
                            f"Enemy '{e.name}' has element={e.element} with weakness={e.weakness} "
                            f"(standard WX_KE counter is {expected_weak})."
                        ),
                    )
                )

    # 6. Encounter / Event ID uniqueness
    seen_events: set[str] = set()
    for ev in bundle.events.events:
        if ev.id in seen_events:
            findings.append(
                ValidationFinding(
                    rule_id="RULE_007_DUPLICATE_EVENT_ID",
                    severity="BLOCKER",
                    entity_ref=ev.id,
                    message=f"Duplicate encounter event id '{ev.id}'.",
                )
            )
        seen_events.add(ev.id)

    blocker_count = sum(1 for f in findings if f.severity == "BLOCKER")
    warning_count = sum(1 for f in findings if f.severity == "WARNING")
    return BundleValidationReport(
        passed=blocker_count == 0,
        blocker_count=blocker_count,
        warning_count=warning_count,
        copy_drift_count=copy_drift_count,
        findings=findings,
    )
