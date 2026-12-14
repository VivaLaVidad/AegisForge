"""Fast headless 1000-run Roguelike Monte Carlo simulation & infinite-loop detector."""

from __future__ import annotations

import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from apps.forge_backend.schemas.datatables import DataTableBundle, RelicSynergyRow
from apps.roguelike_sim_core.archetypes import DEFAULT_ARCHETYPES, BuildArchetype

MAX_SAFE_PROCS_PER_SEC = 15
MAX_SAFE_SINGLE_TICK_DAMAGE = 650.0


@dataclass
class ArchetypeMetrics:
    archetype_code: str
    display_name: str
    runs: int
    clear_rate_floor10: float
    avg_death_floor: float
    avg_clear_sec: float
    top_relic_name: str
    top_relic_dominance_pct: float
    infinite_loop_runs: int


@dataclass
class SimBatchResult:
    candidate_config_sha256: str
    runs_count: int
    random_seed: int
    overall_clear_rate: float
    infinite_loop_alerts_count: int
    overflow_rate: float
    gold_sink_faucet_ratio: float
    duration_ms: int
    verdict: str
    archetype_metrics: list[ArchetypeMetrics] = field(default_factory=list)
    sample_boundary_seeds: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "candidate_config_sha256": self.candidate_config_sha256,
            "runs_count": self.runs_count,
            "random_seed": self.random_seed,
            "overall_clear_rate": round(self.overall_clear_rate, 4),
            "infinite_loop_alerts_count": self.infinite_loop_alerts_count,
            "overflow_rate": round(self.overflow_rate, 4),
            "gold_sink_faucet_ratio": round(self.gold_sink_faucet_ratio, 4),
            "duration_ms": self.duration_ms,
            "verdict": self.verdict,
            "sample_boundary_seeds": self.sample_boundary_seeds,
            "archetype_metrics": [
                {
                    "archetype_code": m.archetype_code,
                    "display_name": m.display_name,
                    "runs": m.runs,
                    "clear_rate_floor10": round(m.clear_rate_floor10, 4),
                    "avg_death_floor": round(m.avg_death_floor, 2),
                    "avg_clear_sec": round(m.avg_clear_sec, 2),
                    "top_relic_name": m.top_relic_name,
                    "top_relic_dominance_pct": round(m.top_relic_dominance_pct, 4),
                    "infinite_loop_runs": m.infinite_loop_runs,
                }
                for m in self.archetype_metrics
            ],
        }


def _detect_runtime_proc_rate(relics: list[RelicSynergyRow]) -> tuple[int, bool]:
    """Compute peak procs/sec for an equipped relic set using event trigger chains."""
    if not relics:
        return 0, False

    by_trigger: dict[str, list[RelicSynergyRow]] = defaultdict(list)
    for r in relics:
        by_trigger[r.trigger_event].append(r)

    # Check direct zero-ICD or cyclic low-ICD chain explosions within a 1.0s combat window
    for r in relics:
        if r.internal_cooldown_sec <= 0.05:
            return 60, True

    # Simulate 1.0s event cascade with dt=0.05s (20 ticks)
    cooldown_ready: dict[str, float] = {r.row_name: 0.0 for r in relics}
    total_procs = 0
    for tick in range(20):
        now = tick * 0.05
        queue: list[str] = ["ON_HIT"] if tick % 4 == 0 else []
        if tick % 10 == 0:
            queue.append("ON_TAKE_DAMAGE")
        if tick % 12 == 0:
            queue.append("ON_DODGE")

        step_guard = 0
        while queue and step_guard < 40:
            ev = queue.pop(0)
            step_guard += 1
            for relic in by_trigger.get(ev, []):
                if now + 1e-6 >= cooldown_ready[relic.row_name]:
                    total_procs += 1
                    cooldown_ready[relic.row_name] = now + max(relic.internal_cooldown_sec, 0.01)
                    if relic.emitted_trigger_events:
                        queue.extend(relic.emitted_trigger_events)
                    if total_procs > MAX_SAFE_PROCS_PER_SEC:
                        return total_procs, True
    return total_procs, False


def _simulate_single_run(
    bundle: DataTableBundle,
    archetype: BuildArchetype,
    run_seed: int,
) -> tuple[bool, int, float, int, int, bool, bool, list[str]]:
    """Simulate a 10-floor chamber climb for one player run."""
    rng = random.Random(run_seed)
    relic_pool = bundle.relics_and_synergies
    base_enemies = [e for e in bundle.enemies_and_affixes if e.entity_kind == "BASE_ENEMY"]
    if not base_enemies:
        base_enemies = bundle.enemies_and_affixes

    hp = archetype.base_hp
    max_hp = archetype.base_hp
    gold = 50
    gold_earned = 50
    gold_spent = 0
    equipped: list[RelicSynergyRow] = []
    equipped_names: set[str] = set()
    total_clear_sec = 0.0
    infinite_loop_hit = False
    overflow_hit = False

    # Starting draft: pick 1 relic biased toward archetype preference
    if relic_pool:
        preferred = [
            r
            for r in relic_pool
            if r.effect_type in archetype.preferred_effects
            or any(tag in archetype.preferred_tags for tag in r.mutex_tags)
        ]
        starter = rng.choice(preferred if preferred else relic_pool)
        equipped.append(starter)
        equipped_names.add(starter.row_name)

    for floor in range(1, 11):
        # Check infinite-loop proc cascade on current equipped loadout
        _, loop_detected = _detect_runtime_proc_rate(equipped)
        if loop_detected:
            infinite_loop_hit = True
            return (
                False,
                floor,
                total_clear_sec,
                gold_earned,
                gold_spent,
                True,
                True,
                [r.row_name for r in equipped],
            )

        # Compute player effective DPS & defense from damage buckets
        flat_bonus = 0.0
        additive_pct = 0.0
        mult_factor = 1.0
        shield_per_sec = 0.0
        heal_on_kill = 0.0
        self_dmg_ratio = 0.0
        gold_bonus_pct = 0.0

        has_wet = any(r.effect_type == "APPLY_WET" for r in equipped)
        has_shock = any(r.effect_type == "CHAIN_SHOCK" for r in equipped)
        combo_mult = 1.28 if (has_wet and has_shock) else 1.0

        for r in equipped:
            if r.effect_type == "GRANT_SHIELD":
                shield_per_sec += r.magnitude / max(r.internal_cooldown_sec, 0.25) * 0.22
            elif r.effect_type == "HEAL_HP":
                heal_on_kill += r.magnitude
            elif r.effect_type == "BONUS_GOLD":
                gold_bonus_pct += r.magnitude
            elif r.effect_type == "BACKFIRE_BLAST":
                flat_bonus += r.magnitude * 0.15
                self_dmg_ratio += 0.05
            else:
                if r.effect_type == "SELF_DAMAGE_CRIT":
                    self_dmg_ratio += 0.08
                if r.damage_bucket == "FLAT":
                    flat_bonus += r.magnitude * 0.65
                elif r.damage_bucket == "ADDITIVE":
                    additive_pct += r.magnitude
                elif r.damage_bucket == "MULTIPLICATIVE":
                    mult_factor *= 1.0 + r.magnitude

        eff_dps = (archetype.base_dps + flat_bonus) * (1.0 + additive_pct) * mult_factor * combo_mult
        # Partner Clockwork Shu baseline tactical assist
        eff_dps += 11.0 + floor * 1.4

        if eff_dps * 0.5 > MAX_SAFE_SINGLE_TICK_DAMAGE:
            overflow_hit = True

        # Chamber enemy wave scaled by floor (regular enemies F1-7, elites enter F8-10)
        regular_enemies = [e for e in base_enemies if "Elite" not in e.row_name] or base_enemies
        floor_enemy_pool = base_enemies if floor >= 8 else regular_enemies
        enemy_count = 2 + (floor // 3)
        floor_scale = 0.42 + floor * 0.085
        sample_enemies = [rng.choice(floor_enemy_pool) for _ in range(enemy_count)]
        total_enemy_hp = sum(e.max_hp for e in sample_enemies) * floor_scale * rng.uniform(0.88, 1.12)
        enemy_dps = (
            sum(e.attack_dps for e in sample_enemies)
            * (0.055 + floor * 0.011)
            * (1.0 - archetype.dodge_rate)
            * rng.uniform(0.82, 1.18)
        )

        # Discrete time-step combat (dt = 0.2s, max 45s per chamber)
        chamber_sec = 0.0
        dt = 0.2
        remaining_hp = total_enemy_hp
        while remaining_hp > 0.0 and hp > 0.0 and chamber_sec < 45.0:
            remaining_hp -= eff_dps * dt
            # Enemies thin out linearly as room HP drops
            alive_ratio = max(0.25, remaining_hp / max(total_enemy_hp, 1.0))
            incoming = max(0.0, (enemy_dps * alive_ratio - shield_per_sec) * dt)
            self_burn = min(eff_dps, 140.0) * self_dmg_ratio * 0.04 * dt
            hp -= incoming + self_burn
            chamber_sec += dt

        total_clear_sec += chamber_sec
        if hp <= 0.0 or remaining_hp > 0.0:
            return (
                False,
                floor,
                total_clear_sec,
                gold_earned,
                gold_spent,
                infinite_loop_hit,
                overflow_hit,
                [r.row_name for r in equipped],
            )

        # Post-chamber recovery & gold drop
        hp = min(max_hp, hp + heal_on_kill * enemy_count * 0.35 + max_hp * 0.22)
        floor_gold = int(
            sum(e.gold_drop for e in sample_enemies) * (1.0 + gold_bonus_pct) * rng.uniform(0.9, 1.1)
        )
        gold += floor_gold
        gold_earned += floor_gold

        # Relic reward / Black-market draft every 2 floors
        if floor % 2 == 0 and relic_pool:
            candidates = [r for r in relic_pool if r.row_name not in equipped_names]
            if candidates:
                affordable = [r for r in candidates if r.buy_price_gold <= gold]
                if affordable and rng.random() < archetype.shop_spend_ratio:
                    affordable.sort(
                        key=lambda r: (
                            r.effect_type in archetype.preferred_effects,
                            r.buy_price_gold,
                        ),
                        reverse=True,
                    )
                    chosen = affordable[0]
                    gold -= chosen.buy_price_gold
                    gold_spent += chosen.buy_price_gold
                    equipped.append(chosen)
                    equipped_names.add(chosen.row_name)
                elif floor % 4 == 0:
                    # Free chamber reward draft
                    chosen = rng.choice(candidates)
                    equipped.append(chosen)
                    equipped_names.add(chosen.row_name)

    return (
        True,
        10,
        total_clear_sec,
        gold_earned,
        gold_spent,
        infinite_loop_hit,
        overflow_hit,
        [r.row_name for r in equipped],
    )


def run_monte_carlo_balance_sim(
    bundle: DataTableBundle,
    runs: int = 1000,
    seed: int = 42,
) -> SimBatchResult:
    """Run deterministic Monte Carlo balance simulation across 4 Roguelike build archetypes."""
    t0 = time.perf_counter()
    archetypes = DEFAULT_ARCHETYPES
    per_arch = max(1, runs // len(archetypes))
    remainder = runs - per_arch * len(archetypes)

    total_clears = 0
    total_loop_alerts = 0
    total_overflows = 0
    total_gold_earned = 0
    total_gold_spent = 0
    arch_metrics: list[ArchetypeMetrics] = []
    scored_seeds: list[tuple[float, int]] = []

    seed_cursor = seed * 10007
    for idx, arch in enumerate(archetypes):
        count = per_arch + (1 if idx < remainder else 0)
        clears = 0
        death_floor_sum = 0
        clear_sec_sum = 0.0
        loop_runs = 0
        winning_relic_counter: Counter[str] = Counter()

        for i in range(count):
            run_seed = seed_cursor + idx * 100000 + i
            (
                cleared,
                reached_floor,
                clear_sec,
                earned,
                spent,
                loop_hit,
                overflow_hit,
                relic_names,
            ) = _simulate_single_run(bundle, arch, run_seed)

            total_gold_earned += earned
            total_gold_spent += spent
            if loop_hit:
                loop_runs += 1
                total_loop_alerts += 1
            if overflow_hit:
                total_overflows += 1
            if cleared:
                clears += 1
                total_clears += 1
                clear_sec_sum += clear_sec
                for r_name in relic_names:
                    winning_relic_counter[r_name] += 1
                scored_seeds.append((100.0 - clear_sec * 0.1, run_seed))
            else:
                death_floor_sum += reached_floor
                scored_seeds.append((float(reached_floor), run_seed))

        clear_rate = clears / max(count, 1)
        avg_death = (death_floor_sum / max(count - clears, 1)) if clears < count else 10.0
        avg_clear = (clear_sec_sum / clears) if clears > 0 else 0.0
        if winning_relic_counter and clears > 0:
            top_name, top_cnt = winning_relic_counter.most_common(1)[0]
            top_dom = top_cnt / clears
        else:
            top_name, top_dom = "NONE", 0.0

        arch_metrics.append(
            ArchetypeMetrics(
                archetype_code=arch.code,
                display_name=arch.display_name,
                runs=count,
                clear_rate_floor10=clear_rate,
                avg_death_floor=avg_death,
                avg_clear_sec=avg_clear,
                top_relic_name=top_name,
                top_relic_dominance_pct=top_dom,
                infinite_loop_runs=loop_runs,
            )
        )

    duration_ms = int((time.perf_counter() - t0) * 1000)
    overall_clear = total_clears / max(runs, 1)
    overflow_rate = total_overflows / max(runs, 1)
    sink_faucet = total_gold_spent / max(total_gold_earned, 1)

    if total_loop_alerts > 0 or overflow_rate > 0.05:
        verdict = "INFINITE_LOOP"
    elif overall_clear > 0.78:
        verdict = "OVERPOWERED"
    elif overall_clear < 0.15:
        verdict = "TOO_HARD"
    else:
        verdict = "BALANCED"

    scored_seeds.sort(key=lambda item: item[0])
    n = len(scored_seeds)
    boundary_seeds = {
        "p10_seed": scored_seeds[max(0, int(n * 0.10))][1] if n else seed,
        "p50_seed": scored_seeds[max(0, int(n * 0.50))][1] if n else seed,
        "p90_seed": scored_seeds[max(0, min(n - 1, int(n * 0.90)))][1] if n else seed,
    }

    return SimBatchResult(
        candidate_config_sha256=bundle.compute_sha256(),
        runs_count=runs,
        random_seed=seed,
        overall_clear_rate=overall_clear,
        infinite_loop_alerts_count=total_loop_alerts,
        overflow_rate=overflow_rate,
        gold_sink_faucet_ratio=sink_faucet,
        duration_ms=duration_ms,
        verdict=verdict,
        archetype_metrics=arch_metrics,
        sample_boundary_seeds=boundary_seeds,
    )


def run_crn_paired_ab(
    baseline_bundle: DataTableBundle,
    candidate_bundle: DataTableBundle,
    *,
    runs: int = 100,
    seed: int = 202604,
) -> dict[str, object]:
    """Run Common Random Numbers (CRN) paired A/B simulation to compress Monte Carlo variance.

    Both bundles are evaluated on the exact same (archetype, run_seed) pairs, yielding
    paired delta win-rate, paired standard error, and a 4-archetype Coverage Matrix.
    """
    t0 = time.perf_counter()
    archetypes = DEFAULT_ARCHETYPES
    per_arch = max(1, runs // len(archetypes))
    remainder = runs - per_arch * len(archetypes)

    paired_diffs: list[float] = []
    baseline_clears = 0
    candidate_clears = 0
    candidate_loops = 0
    candidate_overflows = 0
    coverage_matrix: list[dict[str, object]] = []
    seed_cursor = 0

    for idx, arch in enumerate(archetypes):
        count = per_arch + (1 if idx < remainder else 0)
        b_clear_cnt = 0
        c_clear_cnt = 0
        c_loop_cnt = 0
        for _ in range(count):
            run_seed = seed + seed_cursor * 9973
            seed_cursor += 1
            b_cleared, _, _, _, _, _, _, _ = _simulate_single_run(baseline_bundle, arch, run_seed)
            c_cleared, _, _, _, _, c_loop, c_overflow, _ = _simulate_single_run(
                candidate_bundle, arch, run_seed
            )
            b_val = 1.0 if b_cleared else 0.0
            c_val = 1.0 if c_cleared else 0.0
            paired_diffs.append(c_val - b_val)
            if b_cleared:
                b_clear_cnt += 1
                baseline_clears += 1
            if c_cleared:
                c_clear_cnt += 1
                candidate_clears += 1
            if c_loop:
                c_loop_cnt += 1
                candidate_loops += 1
            if c_overflow:
                candidate_overflows += 1

        b_rate = b_clear_cnt / max(count, 1)
        c_rate = c_clear_cnt / max(count, 1)
        coverage_matrix.append(
            {
                "archetype_code": arch.code,
                "display_name": arch.display_name,
                "paired_runs": count,
                "baseline_clear_rate": round(b_rate, 4),
                "candidate_clear_rate": round(c_rate, 4),
                "delta_clear_rate": round(c_rate - b_rate, 4),
                "candidate_infinite_loops": c_loop_cnt,
                "tested": count > 0,
            }
        )

    n = max(len(paired_diffs), 1)
    mean_delta = sum(paired_diffs) / n
    var_paired = sum((d - mean_delta) ** 2 for d in paired_diffs) / max(n - 1, 1)
    se_paired = (var_paired / n) ** 0.5
    baseline_rate = baseline_clears / n
    candidate_rate = candidate_clears / n
    duration_ms = int((time.perf_counter() - t0) * 1000)

    if candidate_loops > 0 or (candidate_overflows / n) > 0.05:
        verdict = "INFINITE_LOOP"
    elif candidate_rate > 0.78 or mean_delta > 0.25:
        verdict = "OVERPOWERED"
    elif candidate_rate < 0.15:
        verdict = "TOO_HARD"
    else:
        verdict = "BALANCED"

    return {
        "crn_seed": seed,
        "paired_runs": n,
        "baseline_sha256": baseline_bundle.compute_sha256(),
        "candidate_sha256": candidate_bundle.compute_sha256(),
        "baseline_clear_rate": round(baseline_rate, 4),
        "candidate_clear_rate": round(candidate_rate, 4),
        "delta_win_rate": round(mean_delta, 4),
        "paired_std_error": round(se_paired, 4),
        "infinite_loop_alerts_count": candidate_loops,
        "verdict": verdict,
        "duration_ms": duration_ms,
        "coverage_matrix": coverage_matrix,
    }
