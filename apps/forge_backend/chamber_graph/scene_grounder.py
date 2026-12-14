"""ChamberSceneGraph spatial semantic grounding & Roguelike build combo matcher."""

from __future__ import annotations

from dataclasses import dataclass

from apps.forge_backend.schemas.datatables import ChamberLayoutRow, RelicSynergyRow, SemanticPropSpec


@dataclass(frozen=True)
class GroundedTacticalDirective:
    matched_prop: SemanticPropSpec | None
    detected_synergy: str | None
    wait_for_status_tag: str | None
    tactical_mode: str
    confidence: float
    explanation: str


class ChamberSceneGrounder:
    """Resolves colloquial Chinese game slang to exact 18m x 18m UE5 chamber props & combos."""

    @classmethod
    def ground_command(
        cls,
        *,
        utterance: str,
        chamber: ChamberLayoutRow,
        equipped_relics: list[RelicSynergyRow],
    ) -> GroundedTacticalDirective:
        text = utterance.strip()
        best_prop: SemanticPropSpec | None = None
        best_score = 0

        for prop in chamber.semantic_props:
            score = 0
            if prop.semantic_name in text:
                score = max(score, len(prop.semantic_name) + 10)
            for alias in prop.aliases:
                if alias in text:
                    score = max(score, len(alias) + 5)
            if score > best_score:
                best_score = score
                best_prop = prop

        effects = {r.effect_type for r in equipped_relics}
        detected_synergy: str | None = None
        wait_tag: str | None = None

        if ("潮湿" in text or "挂水" in text or "APPLY_WET" in effects) and (
            (best_prop and best_prop.element_tag == "ELECTRO") or "CHAIN_SHOCK" in effects
        ):
            detected_synergy = "ELECTRO_CHARGED"
            if "等我" in text or "挂水" in text or "潮湿" in text:
                wait_tag = "WET"
        elif best_prop and best_prop.element_tag == "FROST" and (
            "火" in text or "融化" in text or "SELF_DAMAGE_CRIT" in effects
        ):
            detected_synergy = "MELT"
            wait_tag = "FROST"

        if best_prop is not None and ("拽" in text or "拉" in text or "聚" in text):
            mode = "PULL_TO_PROP_AND_COMBO"
        elif best_prop is not None:
            mode = "ANCHOR_AT_PROP"
        else:
            mode = "STANDARD_SQUAD_ASSIST"

        confidence = 0.96 if best_prop is not None else 0.72
        prop_desc = best_prop.semantic_name if best_prop else "无特定机关"
        return GroundedTacticalDirective(
            matched_prop=best_prop,
            detected_synergy=detected_synergy,
            wait_for_status_tag=wait_tag,
            tactical_mode=mode,
            confidence=confidence,
            explanation=f"Anchored '{prop_desc}' | mode={mode} | synergy={detected_synergy}",
        )
