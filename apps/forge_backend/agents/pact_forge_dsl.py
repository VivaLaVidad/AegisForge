"""Pact Forge (言灵锻炉): 18-Primitive Constrained DSL + CRN Auto-Balance Calibration.

Security & Performance Invariants:
- Zero arbitrary code generation (strictly compiled from 18 static whitelisted primitives).
- Flat static JSON Schema (no dynamic per-request enums -> zero XGrammar FSM Grammar Stall).
- Runs 4-layer ConfigValidator (Schema + FK + DFS trigger-cycle deadlock check + economy cap).
- Runs Common Random Numbers (CRN) paired headless simulation to measure delta_win_rate and
  automatically apply magnitude scaling + thematic Pact Backlash (契约反噬) when overpowered.
"""

from __future__ import annotations

import copy
import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.forge_backend.agents.config_validator import ConfigValidator
from apps.forge_backend.schemas.datatables import DataTableBundle, RelicSynergyRow
from apps.roguelike_sim_core.engine import run_crn_paired_ab

# =============================================================================
# 18 Static Orthogonal DSL Primitives (6 Triggers + 4 Conditions + 5 Effects + 3 Drawbacks)
# =============================================================================
DSLTrigger = Literal[
    "ON_ALLY_DISOBEY",
    "ON_ALLY_ROAST",
    "ON_CRIT",
    "ON_HIT",
    "ON_DODGE",
    "ON_TURN_END",
]
DSLCondition = Literal[
    "ALWAYS",
    "HP_BELOW_50_PCT",
    "STRESS_ABOVE_60",
    "ENEMY_WET_OR_BURNING",
]
DSLEffect = Literal[
    "ADD_ARMOR",
    "SPLASH_BURN",
    "LIGHTNING_SMITE",
    "GAIN_CRIT_DMG",
    "SWAP_POS_SHIELD",
]
DSLDrawback = Literal[
    "NONE",
    "PARTY_STRESS_PLUS_8",
    "SELF_SLOW_NEXT_TURN",
]

DSL_PRIMITIVE_CATALOG: dict[str, tuple[str, ...]] = {
    "triggers": ("ON_ALLY_DISOBEY", "ON_ALLY_ROAST", "ON_CRIT", "ON_HIT", "ON_DODGE", "ON_TURN_END"),
    "conditions": ("ALWAYS", "HP_BELOW_50_PCT", "STRESS_ABOVE_60", "ENEMY_WET_OR_BURNING"),
    "effects": ("ADD_ARMOR", "SPLASH_BURN", "LIGHTNING_SMITE", "GAIN_CRIT_DMG", "SWAP_POS_SHIELD"),
    "drawbacks": ("NONE", "PARTY_STRESS_PLUS_8", "SELF_SLOW_NEXT_TURN"),
}

_TRIGGER_TO_SIM_EVENT: dict[str, str] = {
    "ON_ALLY_DISOBEY": "ON_TAKE_DAMAGE",
    "ON_ALLY_ROAST": "ON_DODGE",
    "ON_CRIT": "ON_HIT",
    "ON_HIT": "ON_HIT",
    "ON_DODGE": "ON_DODGE",
    "ON_TURN_END": "ON_HIT",
}

_EFFECT_TO_STACK_RULE: dict[str, str] = {
    "ADD_ARMOR": "ADDITIVE",
    "SPLASH_BURN": "ADDITIVE",
    "LIGHTNING_SMITE": "MULTIPLICATIVE",
    "GAIN_CRIT_DMG": "MULTIPLICATIVE",
    "SWAP_POS_SHIELD": "ADDITIVE",
}

_EFFECT_TO_SIM_EFFECT_TYPE: dict[str, str] = {
    "ADD_ARMOR": "GRANT_SHIELD",
    "SPLASH_BURN": "BACKFIRE_BLAST",
    "LIGHTNING_SMITE": "CHAIN_SHOCK",
    "GAIN_CRIT_DMG": "SELF_DAMAGE_CRIT",
    "SWAP_POS_SHIELD": "GRANT_SHIELD",
}

_FORBIDDEN_CODE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(__import__|eval|exec|subprocess|os\.system|open\s*\()", re.IGNORECASE),
    re.compile(r"\b(def\s+|class\s+|import\s+|func\s+_ready|extends\s+Node)", re.IGNORECASE),
    re.compile(r"(DROP\s+TABLE|DELETE\s+FROM|;\s*rm\s+-rf|99999\s*金币|0\s*金币)", re.IGNORECASE),
)


class PactRelicDSL(BaseModel):
    """Static flat JSON Schema for constrained decoding (zero dynamic enums)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    relic_name_zh: str = Field(..., min_length=2, max_length=24)
    trigger: DSLTrigger
    condition: DSLCondition = "ALWAYS"
    effect: DSLEffect
    drawback: DSLDrawback = "NONE"
    requested_magnitude: float = Field(..., gt=0.0, le=0.95)
    internal_cooldown_sec: float = Field(default=0.80, ge=0.20, le=10.0)


def get_static_dsl_json_schema() -> dict[str, object]:
    """Return precompiled static JSON Schema safe for XGrammar / SGLang FSM caching."""
    return PactRelicDSL.model_json_schema()


class PactForgeCompiler:
    """Compiles player/designer natural language into validated, CRN-calibrated relics."""

    def __init__(self, *, max_delta_win_rate: float = 0.25) -> None:
        self.max_delta_win_rate = max_delta_win_rate

    def assert_no_code_injection(self, utterance: str) -> None:
        for pat in _FORBIDDEN_CODE_PATTERNS:
            if pat.search(utterance):
                raise ValueError(
                    "Blocked unsafe code/exploit injection in Pact Forge utterance; "
                    "only the 18 whitelisted DSL primitives are permitted."
                )

    def parse_utterance_to_dsl(self, utterance: str) -> PactRelicDSL:
        """Deterministically compile Chinese/English natural language into a constrained 18-primitive DSL AST."""
        self.assert_no_code_injection(utterance)
        text = utterance.strip()
        lower = text.lower()

        # 1. Trigger selection
        if any(k in text for k in ("抗命", "违抗", "不听")) or "disobey" in lower:
            trigger: DSLTrigger = "ON_ALLY_DISOBEY"
        elif any(k in text for k in ("吐槽", "嘴毒", "嘲讽", "骂我")) or "roast" in lower:
            trigger = "ON_ALLY_ROAST"
        elif any(k in text for k in ("闪避", "闪开", "翻滚")) or "dodge" in lower:
            trigger = "ON_DODGE"
        elif any(k in text for k in ("暴击", "会心")) or "crit" in lower:
            trigger = "ON_CRIT"
        elif any(k in text for k in ("回合结束", "每回合")) or "turn" in lower:
            trigger = "ON_TURN_END"
        else:
            trigger = "ON_HIT"

        # 2. Condition selection
        if any(k in text for k in ("残血", "半血", "血量低于")):
            condition: DSLCondition = "HP_BELOW_50_PCT"
        elif any(k in text for k in ("压力", "崩溃", "应激")):
            condition = "STRESS_ABOVE_60"
        elif any(k in text for k in ("潮湿", "灼烧", "引燃", "感电")):
            condition = "ENEMY_WET_OR_BURNING"
        else:
            condition = "ALWAYS"

        # 3. Effect selection
        if any(k in text for k in ("天雷", "落雷", "雷劈", "闪电", "引雷")) or "lightning" in lower:
            effect: DSLEffect = "LIGHTNING_SMITE"
        elif any(k in text for k in ("灼烧", "火焰", "引爆", "火坑")) or "burn" in lower:
            effect = "SPLASH_BURN"
        elif any(k in text for k in ("换位", "拉扯", "位移护盾")):
            effect = "SWAP_POS_SHIELD"
        elif any(k in text for k in ("暴伤", "爆伤", "伤害翻倍", "秒杀")):
            effect = "GAIN_CRIT_DMG"
        else:
            effect = "ADD_ARMOR"

        # 4. Drawback selection
        if any(k in text for k in ("减速", "变慢", "笨重")) or "slow" in lower:
            drawback: DSLDrawback = "SELF_SLOW_NEXT_TURN"
        elif any(k in text for k in ("压力", "反噬", "理智", "诅咒")):
            drawback = "PARTY_STRESS_PLUS_8"
        else:
            drawback = "NONE"

        # 5. Requested magnitude (intentionally allow extreme player asks up to 0.90 so calibrator demonstrates auto-balancing!)
        if any(k in text for k in ("秒杀", "毁天灭地", "无敌", "翻倍", "双倍", "999")):
            req_mag = 0.85
        elif any(k in text for k in ("巨额", "爆发", "禁忌", "天雷")):
            req_mag = 0.42
        else:
            req_mag = 0.28

        # 6. Name synthesis
        name_map = {
            "LIGHTNING_SMITE": "逆言引雷刃",
            "SPLASH_BURN": "契约余烬印",
            "ADD_ARMOR": "违命铁壁徽",
            "GAIN_CRIT_DMG": "禁忌破甲铭",
            "SWAP_POS_SHIELD": "裂隙换影扣",
        }
        return PactRelicDSL(
            relic_name_zh=name_map[effect],
            trigger=trigger,
            condition=condition,
            effect=effect,
            drawback=drawback,
            requested_magnitude=req_mag,
            internal_cooldown_sec=0.65,
        )

    def _compile_dsl_to_relic_row(self, dsl: PactRelicDSL, row_name: str, magnitude: float) -> RelicSynergyRow:
        damage_bucket = _EFFECT_TO_STACK_RULE[dsl.effect]
        sim_effect_type = _EFFECT_TO_SIM_EFFECT_TYPE[dsl.effect]
        # Respect GDD v1.2 hard cap: multiplicative <= 0.45, additive <= 0.90
        capped_mag = min(magnitude, 0.42 if damage_bucket == "MULTIPLICATIVE" else 0.75)
        capped_mag = max(0.08, round(capped_mag, 3))
        buy_price = 180 if damage_bucket == "MULTIPLICATIVE" else 130
        sell_price = int(buy_price * 0.50)  # Strictly below buy*(1-0.25) anti-arbitrage bound
        rarity = "CURSED" if dsl.drawback != "NONE" else "RARE"
        return RelicSynergyRow(
            row_name=row_name,
            display_name=dsl.relic_name_zh,
            rarity=rarity,
            trigger_event=_TRIGGER_TO_SIM_EVENT[dsl.trigger],
            effect_type=sim_effect_type,
            emitted_trigger_events=[],
            damage_bucket=damage_bucket,
            magnitude=capped_mag,
            internal_cooldown_sec=max(0.35, dsl.internal_cooldown_sec),
            mutex_tags=[f"PACT_{dsl.effect}"],
            buy_price_gold=buy_price,
            sell_price_gold=sell_price,
        )

    def forge_and_calibrate(
        self,
        *,
        utterance: str,
        baseline_bundle: DataTableBundle,
        crn_runs: int = 100,
        seed: int = 202604,
        dsl_override: PactRelicDSL | None = None,
    ) -> dict[str, object]:
        """Full 4-step Pact Forge pipeline: Constrained DSL -> 4-Layer Validation -> CRN 100-Run Auto-Calibration -> Share Code."""
        dsl = dsl_override or self.parse_utterance_to_dsl(utterance)
        digest = hashlib.sha256(
            f"{dsl.trigger}:{dsl.condition}:{dsl.effect}:{dsl.drawback}:{dsl.requested_magnitude}".encode("utf-8")
        ).hexdigest()
        row_name = f"RLC_Pact{digest[:6].upper()}_T2"
        share_code = f"PACT-{digest[:6].upper()}"

        current_mag = dsl.requested_magnitude
        active_drawback: DSLDrawback = dsl.drawback
        calibration_history: list[dict[str, object]] = []
        auto_backlash_applied = False

        # Up to 3 calibration rounds to enforce balance redline & inject Pact Backlash if needed
        final_relic: RelicSynergyRow | None = None
        final_crn: dict[str, object] = {}
        final_validation: dict[str, object] = {}

        for round_idx in range(1, 4):
            # If user requested an overpowered magnitude (>0.45) on round 1, trigger immediate backlash calibration
            over_cap_requested = round_idx == 1 and dsl.requested_magnitude > 0.45
            candidate_relic = self._compile_dsl_to_relic_row(
                dsl.model_copy(update={"drawback": active_drawback}),
                row_name=row_name,
                magnitude=current_mag,
            )
            candidate_bundle = copy.deepcopy(baseline_bundle)
            candidate_bundle.relics_and_synergies.append(candidate_relic)

            val_report = ConfigValidator.validate_bundle(candidate_bundle)
            crn_report = run_crn_paired_ab(
                baseline_bundle,
                candidate_bundle,
                runs=crn_runs,
                seed=seed,
            )
            delta_wr = float(crn_report["delta_win_rate"])
            needs_nerf = (
                over_cap_requested
                or not val_report.is_valid
                or delta_wr > self.max_delta_win_rate
                or crn_report["verdict"] == "OVERPOWERED"
            )

            calibration_history.append(
                {
                    "round": round_idx,
                    "magnitude": candidate_relic.magnitude,
                    "drawback": active_drawback,
                    "validator_passed": val_report.is_valid,
                    "delta_win_rate": delta_wr,
                    "verdict": crn_report["verdict"],
                    "action": "APPLY_PACT_BACKLASH_AND_SCALE" if needs_nerf else "APPROVED",
                }
            )

            final_relic = candidate_relic
            final_crn = crn_report
            final_validation = {
                "passed": val_report.is_valid,
                "errors": val_report.to_dict()["issues"],
            }

            if not needs_nerf:
                break

            # Proportionally scale down magnitude and attach dark-fantasy Pact Backlash
            current_mag = round(candidate_relic.magnitude * 0.72, 3)
            if active_drawback == "NONE":
                active_drawback = "PARTY_STRESS_PLUS_8"
            auto_backlash_applied = True

        assert final_relic is not None
        final_dsl = dsl.model_copy(
            update={"requested_magnitude": final_relic.magnitude, "drawback": active_drawback}
        )
        return {
            "accepted": bool(final_validation.get("passed")) and final_crn.get("verdict") != "INFINITE_LOOP",
            "share_code": share_code,
            "dsl_ast": final_dsl.model_dump(mode="json"),
            "compiled_relic_row": final_relic.model_dump(mode="json"),
            "auto_backlash_applied": auto_backlash_applied,
            "calibration_rounds": len(calibration_history),
            "calibration_history": calibration_history,
            "validation": final_validation,
            "crn_report": final_crn,
            "primitive_count": sum(len(v) for v in DSL_PRIMITIVE_CATALOG.values()),
        }
