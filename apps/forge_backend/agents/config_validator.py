"""4-Layer Deterministic ConfigValidator with Trigger-Cycle Infinite-Loop Detection."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from pydantic import ValidationError

from apps.forge_backend.schemas.datatables import DataTableBundle, RelicSynergyRow

MIN_SAFE_ICD_SEC = 0.15
MAX_SAFE_MULTIPLICATIVE_MAG = 0.45


@dataclass(frozen=True)
class ValidationIssue:
    layer: str
    code: str
    target_row: str
    message: str
    repair_hint: str


@dataclass
class ValidationReport:
    is_valid: bool
    bundle_sha256: str | None = None
    issues: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "is_valid": self.is_valid,
            "bundle_sha256": self.bundle_sha256,
            "issue_count": len(self.issues),
            "issues": [
                {
                    "layer": item.layer,
                    "code": item.code,
                    "target_row": item.target_row,
                    "message": item.message,
                    "repair_hint": item.repair_hint,
                }
                for item in self.issues
            ],
        }


class ConfigValidator:
    """Deterministic 4-layer gatekeeper preventing broken FKs, infinite proc loops, and arbitrage."""

    @classmethod
    def validate_raw(cls, payload: dict[str, object]) -> ValidationReport:
        try:
            bundle = DataTableBundle.model_validate(payload)
        except ValidationError as exc:
            issues = [
                ValidationIssue(
                    layer="L1_SCHEMA",
                    code="SCHEMA_VALIDATION_ERROR",
                    target_row=".".join(str(part) for part in err.get("loc", ())),
                    message=err.get("msg", "Invalid schema"),
                    repair_hint="Ensure all fields match strict Pydantic schema with no extra keys.",
                )
                for err in exc.errors()
            ]
            return ValidationReport(is_valid=False, bundle_sha256=None, issues=issues)
        return cls.validate_bundle(bundle)

    @classmethod
    def validate_bundle(cls, bundle: DataTableBundle) -> ValidationReport:
        issues: list[ValidationIssue] = []

        # Layer 2: Cross-table FK & duplicate RowName checks
        enemy_ids = cls._check_unique_ids(
            [row.row_name for row in bundle.enemies_and_affixes],
            "DT_EnemiesAndAffixes",
            issues,
        )
        cls._check_unique_ids(
            [row.row_name for row in bundle.relics_and_synergies],
            "DT_RelicsAndSynergies",
            issues,
        )
        cls._check_unique_ids(
            [row.row_name for row in bundle.chamber_layouts],
            "DT_ChamberLayouts",
            issues,
        )
        cls._check_unique_ids(
            [row.row_name for row in bundle.mystery_events_and_personas],
            "DT_MysteryEventsAndPersonas",
            issues,
        )

        for chamber in bundle.chamber_layouts:
            for ref_enemy in chamber.enemy_pool_ids:
                if ref_enemy not in enemy_ids:
                    issues.append(
                        ValidationIssue(
                            layer="L2_FOREIGN_KEY",
                            code="FK_BROKEN_ENEMY_REF",
                            target_row=chamber.row_name,
                            message=(
                                f"Chamber '{chamber.row_name}' references unknown enemy/affix "
                                f"'{ref_enemy}' not present in DT_EnemiesAndAffixes."
                            ),
                            repair_hint=(
                                f"Add '{ref_enemy}' to DT_EnemiesAndAffixes or replace with a valid row."
                            ),
                        )
                    )

        # Layer 3A: Hard ICD floor, directed trigger-cycle infinite loop detector, and arbitrage guard
        max_discount = max(
            [bundle.global_max_discount_pct]
            + [row.max_discount_pct for row in bundle.mystery_events_and_personas]
        )

        for relic in bundle.relics_and_synergies:
            if relic.internal_cooldown_sec < MIN_SAFE_ICD_SEC:
                issues.append(
                    ValidationIssue(
                        layer="L3_SAFETY_DOMAIN",
                        code="ICD_BELOW_SAFE_FLOOR",
                        target_row=relic.row_name,
                        message=(
                            f"Relic '{relic.row_name}' has internal_cooldown_sec="
                            f"{relic.internal_cooldown_sec:.3f}s < {MIN_SAFE_ICD_SEC:.2f}s."
                        ),
                        repair_hint=f"Set internal_cooldown_sec >= {MIN_SAFE_ICD_SEC:.2f}s.",
                    )
                )

            discounted_buy_floor = relic.buy_price_gold * (1.0 - max_discount)
            if relic.sell_price_gold >= discounted_buy_floor:
                issues.append(
                    ValidationIssue(
                        layer="L3_ECONOMY_ARBITRAGE",
                        code="RELIC_RESELL_ARBITRAGE",
                        target_row=relic.row_name,
                        message=(
                            f"Relic '{relic.row_name}' sell_price_gold={relic.sell_price_gold} >= "
                            f"max discounted buy price {discounted_buy_floor:.2f} "
                            f"(buy={relic.buy_price_gold}, max_discount={max_discount:.2f})."
                        ),
                        repair_hint=(
                            f"Lower sell_price_gold strictly below {int(discounted_buy_floor)}."
                        ),
                    )
                )

        cls._detect_infinite_proc_cycles(bundle.relics_and_synergies, issues)

        # Layer 4: Damage bucket multiplier overflow & anomaly guardrail
        for relic in bundle.relics_and_synergies:
            if (
                relic.damage_bucket == "MULTIPLICATIVE"
                and relic.magnitude > MAX_SAFE_MULTIPLICATIVE_MAG
            ):
                issues.append(
                    ValidationIssue(
                        layer="L4_BALANCE_GUARD",
                        code="MULTIPLIER_OVERFLOW_RISK",
                        target_row=relic.row_name,
                        message=(
                            f"Relic '{relic.row_name}' multiplicative magnitude={relic.magnitude:.2f} "
                            f"exceeds safe cap {MAX_SAFE_MULTIPLICATIVE_MAG:.2f}."
                        ),
                        repair_hint=(
                            f"Reduce magnitude <= {MAX_SAFE_MULTIPLICATIVE_MAG:.2f} or switch to ADDITIVE."
                        ),
                    )
                )

        return ValidationReport(
            is_valid=len(issues) == 0,
            bundle_sha256=bundle.compute_sha256(),
            issues=issues,
        )

    @staticmethod
    def _check_unique_ids(
        row_names: list[str],
        table_name: str,
        issues: list[ValidationIssue],
    ) -> set[str]:
        seen: set[str] = set()
        for name in row_names:
            if name in seen:
                issues.append(
                    ValidationIssue(
                        layer="L2_FOREIGN_KEY",
                        code="DUPLICATE_ROW_NAME",
                        target_row=f"{table_name}.{name}",
                        message=f"Duplicate row_name '{name}' detected in {table_name}.",
                        repair_hint="Ensure every RowName is globally unique within its DataTable.",
                    )
                )
            seen.add(name)
        return seen

    @staticmethod
    def _detect_infinite_proc_cycles(
        relics: list[RelicSynergyRow],
        issues: list[ValidationIssue],
    ) -> None:
        """Build a directed graph between relics where A emits an event that triggers B."""
        by_trigger: dict[str, list[RelicSynergyRow]] = defaultdict(list)
        for relic in relics:
            by_trigger[relic.trigger_event].append(relic)

        relic_by_name = {r.row_name: r for r in relics}
        adj: dict[str, list[str]] = defaultdict(list)
        for relic in relics:
            for emitted in relic.emitted_trigger_events:
                for target in by_trigger.get(emitted, []):
                    adj[relic.row_name].append(target.row_name)

        visited_global: set[str] = set()
        reported_cycles: set[tuple[str, ...]] = set()

        def dfs(node: str, stack: list[str], in_stack: set[str]) -> None:
            visited_global.add(node)
            stack.append(node)
            in_stack.add(node)
            for nxt in adj.get(node, []):
                if nxt in in_stack:
                    cycle_start = stack.index(nxt)
                    cycle_nodes = stack[cycle_start:]
                    sig = tuple(sorted(cycle_nodes))
                    if sig in reported_cycles:
                        continue
                    cycle_relics = [relic_by_name[name] for name in cycle_nodes]
                    # A trigger cycle is dangerous if any relic has low ICD (< 0.35s)
                    # OR they do not share a mutex guard tag.
                    shared_mutex = (
                        set.intersection(*(set(r.mutex_tags) for r in cycle_relics))
                        if cycle_relics
                        else set()
                    )
                    min_icd = min(r.internal_cooldown_sec for r in cycle_relics)
                    if min_icd < 0.35 or not shared_mutex:
                        reported_cycles.add(sig)
                        chain_str = " -> ".join(cycle_nodes + [nxt])
                        issues.append(
                            ValidationIssue(
                                layer="L3_INFINITE_LOOP_GRAPH",
                                code="INFINITE_PROC_CYCLE_RISK",
                                target_row=",".join(cycle_nodes),
                                message=(
                                    f"Directed trigger cycle detected ({chain_str}) with "
                                    f"min_icd={min_icd:.2f}s and shared_mutex={sorted(shared_mutex)}."
                                ),
                                repair_hint=(
                                    "Raise internal_cooldown_sec >= 0.35s on all cycle nodes AND "
                                    "assign a shared mutex_tag to break recursive re-triggering."
                                ),
                            )
                        )
                elif nxt not in visited_global:
                    dfs(nxt, stack, in_stack)
            stack.pop()
            in_stack.remove(node)

        for relic in relics:
            if relic.row_name not in visited_global:
                dfs(relic.row_name, [], set())
