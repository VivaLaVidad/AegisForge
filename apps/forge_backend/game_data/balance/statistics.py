"""Statistical Validation & Confidence Interval Engine for Paired CRN Simulations.

Pure Python standard-library implementation (`math` only, zero external statistical dependencies):
- Exact Wilson score binomial 95% CI (safe at boundary proportions p=0 and p=1).
- Exact two-tailed 95% Student-t critical values (exact table df=1..30 + 4-term Cornish-Fisher for df>30).
- Paired difference Student-t 95% CI + empirical CRN variance-reduction ratio vs unpaired sampling.
- Worst-case binomial sample size planner (`recommended_sample_size`).
- Explicit scope boundary disclaimers preventing simulation telemetry from being misrepresented as human UX proof.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.forge_backend.game_data.balance.crn_simulator import (
    ARCHETYPE_IDS,
    ArchetypeId,
    PairedCRNExperimentResult,
)

Z_95: float = 1.959963984540054

BOUNDARY_DISCLAIMER: str = (
    "SIMULATION BOUNDARY DISCLAIMER: These statistics measure win rates, turns, HP, and energy "
    "under a fixed deterministic heuristic bot policy (`heuristic-greedy-explore22-v1`) on a "
    "5-wave combat abstraction using shared `liaozhai_combat_kernel`. They are reproducible "
    "engineering balance indicators for comparing archetypes and patches under Common Random Numbers "
    "(CRN); they do NOT represent real human player win rates, fun, fairness, or retention."
)

# Exact two-tailed 95% Student-t critical values t_{0.975, df} for df = 1..30
_T_CRIT_95_TABLE: dict[int, float] = {
    1: 12.706205,
    2: 4.302653,
    3: 3.182446,
    4: 2.776445,
    5: 2.570582,
    6: 2.446912,
    7: 2.364624,
    8: 2.306004,
    9: 2.262157,
    10: 2.228139,
    11: 2.200985,
    12: 2.178813,
    13: 2.160369,
    14: 2.144787,
    15: 2.131450,
    16: 2.119905,
    17: 2.109816,
    18: 2.100922,
    19: 2.093024,
    20: 2.085963,
    21: 2.079614,
    22: 2.073873,
    23: 2.068658,
    24: 2.063899,
    25: 2.059539,
    26: 2.055529,
    27: 2.051831,
    28: 2.048407,
    29: 2.045230,
    30: 2.042272,
}


def t_critical_95(df: int) -> float:
    """Return two-tailed 95% Student-t critical value t_{0.975, df} with < 1e-6 precision."""
    if df < 1:
        raise ValueError(f"Degrees of freedom must be >= 1, got {df}")
    if df in _T_CRIT_95_TABLE:
        return _T_CRIT_95_TABLE[df]
    z = Z_95
    v = float(df)
    g1 = (z**3 + z) / 4.0
    g2 = (5.0 * (z**5) + 16.0 * (z**3) + 3.0 * z) / 96.0
    g3 = (3.0 * (z**7) + 19.0 * (z**5) + 17.0 * (z**3) - 15.0 * z) / 384.0
    g4 = (79.0 * (z**9) + 776.0 * (z**7) + 1482.0 * (z**5) - 1920.0 * (z**3) - 945.0 * z) / 92160.0
    return z + g1 / v + g2 / (v**2) + g3 / (v**3) + g4 / (v**4)


def recommended_sample_size(
    target_half_width: float = 0.05,
    worst_case_p: float = 0.5,
    z: float = Z_95,
) -> int:
    """Minimum n per group for binomial 95% CI half-width <= target_half_width."""
    if not (0.0 < target_half_width < 0.5):
        raise ValueError(f"target_half_width must be in (0, 0.5), got {target_half_width}")
    if not (0.0 < worst_case_p < 1.0):
        raise ValueError(f"worst_case_p must be in (0, 1), got {worst_case_p}")
    return math.ceil((z**2) * worst_case_p * (1.0 - worst_case_p) / (target_half_width**2))


class BinomialCI(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["wilson_95"] = "wilson_95"
    successes: int = Field(..., ge=0)
    n: int = Field(..., ge=1)
    rate: float
    ci_95_low: float
    ci_95_high: float
    half_width: float
    small_sample_warning: bool


class ContinuousSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n: int = Field(..., ge=1)
    mean: float
    std_dev: float
    se: float
    ci_95_low: float
    ci_95_high: float
    small_sample_warning: bool


class PairedDiffCI(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comparison: str
    metric: str
    n_pairs: int = Field(..., ge=2)
    mean_x: float
    mean_y: float
    mean_diff: float
    std_diff: float
    paired_se: float
    unpaired_se: float
    t_crit_95: float
    ci_95_low: float
    ci_95_high: float
    variance_reduction_ratio: float | None = None
    significant_at_95: bool
    small_sample_warning: bool


class ArchetypeStatSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archetype: ArchetypeId
    win_rate: BinomialCI
    waves_cleared: ContinuousSummary
    turns_total: ContinuousSummary
    hp_remaining: ContinuousSummary
    energy_spent: ContinuousSummary
    cards_played_total: ContinuousSummary


class StatisticalValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simulator_version: str
    policy_version: str
    release_source: str
    bundle_sha256: str
    master_seed: int
    calamity_tier: int
    calamity_name_zh: str
    patch_label: str
    n_pairs: int
    total_runs: int
    recommended_min_n_for_5pct_ci: int
    overall_win_rate: BinomialCI
    archetype_summaries: dict[ArchetypeId, ArchetypeStatSummary]
    pairwise_archetype_diffs: list[PairedDiffCI]
    boundary_disclaimer: str = Field(default=BOUNDARY_DISCLAIMER)


class ABComparisonReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_label: str
    treatment_label: str
    master_seed: int
    calamity_tier: int
    n_pairs: int
    baseline_release_source: str
    treatment_release_source: str
    overall_diffs: list[PairedDiffCI]
    per_archetype_win_diffs: list[PairedDiffCI]
    per_archetype_turn_diffs: list[PairedDiffCI]
    boundary_disclaimer: str = Field(default=BOUNDARY_DISCLAIMER)


def wilson_ci(successes: int, n: int, z: float = Z_95) -> BinomialCI:
    """Exact Wilson score 95% confidence interval for a binomial proportion."""
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    if successes < 0 or successes > n:
        raise ValueError(f"successes must be in [0, {n}], got {successes}")
    if z <= 0.0:
        raise ValueError(f"z must be > 0, got {z}")

    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p)) / n + z2 / (4.0 * n * n))
    low = max(0.0, center - margin)
    high = min(1.0, center + margin)
    return BinomialCI(
        successes=successes,
        n=n,
        rate=round(p, 6),
        ci_95_low=round(low, 6),
        ci_95_high=round(high, 6),
        half_width=round((high - low) / 2.0, 6),
        small_sample_warning=(n < 30),
    )


def _sample_mean_and_var(values: Sequence[float]) -> tuple[float, float]:
    n = len(values)
    if n < 1:
        raise ValueError("values must be non-empty")
    mean = sum(values) / n
    if n == 1:
        return mean, 0.0
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    return mean, var


def summarize_continuous(values: Sequence[float]) -> ContinuousSummary:
    """Compute sample mean, Bessel std dev, SE, and two-tailed 95% Student-t CI."""
    n = len(values)
    if n < 1:
        raise ValueError("values must be non-empty")
    mean, var = _sample_mean_and_var(values)
    std_dev = math.sqrt(var)
    se = std_dev / math.sqrt(n)
    if n >= 2:
        margin = t_critical_95(n - 1) * se
    else:
        margin = 0.0
    return ContinuousSummary(
        n=n,
        mean=round(mean, 6),
        std_dev=round(std_dev, 6),
        se=round(se, 6),
        ci_95_low=round(mean - margin, 6),
        ci_95_high=round(mean + margin, 6),
        small_sample_warning=(n < 30),
    )


def paired_difference_ci(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    comparison: str = "X - Y",
    metric: str = "metric",
) -> PairedDiffCI:
    """Compute paired Student-t 95% CI on d_i = x_i - y_i and CRN variance reduction ratio."""
    if len(xs) != len(ys):
        raise ValueError(f"Paired series lengths must match: len(xs)={len(xs)}, len(ys)={len(ys)}")
    n = len(xs)
    if n < 2:
        raise ValueError(f"Paired difference CI requires at least 2 pairs, got {n}")

    mean_x, var_x = _sample_mean_and_var(xs)
    mean_y, var_y = _sample_mean_and_var(ys)
    diffs = [x - y for x, y in zip(xs, ys)]
    mean_d, var_d = _sample_mean_and_var(diffs)

    std_d = math.sqrt(var_d)
    paired_se = std_d / math.sqrt(n)
    unpaired_var_mean = (var_x + var_y) / n
    unpaired_se = math.sqrt(unpaired_var_mean)

    t_crit = t_critical_95(n - 1)
    margin = t_crit * paired_se
    ci_low = mean_d - margin
    ci_high = mean_d + margin

    if unpaired_var_mean > 0.0:
        vr_ratio: float | None = round(1.0 - ((paired_se * paired_se) / unpaired_var_mean), 6)
    else:
        vr_ratio = None

    return PairedDiffCI(
        comparison=comparison,
        metric=metric,
        n_pairs=n,
        mean_x=round(mean_x, 6),
        mean_y=round(mean_y, 6),
        mean_diff=round(mean_d, 6),
        std_diff=round(std_d, 6),
        paired_se=round(paired_se, 6),
        unpaired_se=round(unpaired_se, 6),
        t_crit_95=round(t_crit, 6),
        ci_95_low=round(ci_low, 6),
        ci_95_high=round(ci_high, 6),
        variance_reduction_ratio=vr_ratio,
        significant_at_95=(ci_low > 0.0 or ci_high < 0.0),
        small_sample_warning=(n < 30),
    )


def analyze_paired_crn_experiment(result: PairedCRNExperimentResult) -> StatisticalValidationReport:
    """Produce complete three-archetype statistical summary with 95% CIs and pairwise paired diffs."""
    summaries: dict[ArchetypeId, ArchetypeStatSummary] = {}
    all_wins = 0
    for arch in ARCHETYPE_IDS:
        records = [t.runs[arch] for t in result.triplets]
        wins = sum(1 for r in records if r.victory)
        all_wins += wins
        summaries[arch] = ArchetypeStatSummary(
            archetype=arch,
            win_rate=wilson_ci(wins, len(records)),
            waves_cleared=summarize_continuous([float(r.waves_cleared) for r in records]),
            turns_total=summarize_continuous([float(r.turns_total) for r in records]),
            hp_remaining=summarize_continuous([float(r.hp_remaining) for r in records]),
            energy_spent=summarize_continuous([float(r.energy_spent) for r in records]),
            cards_played_total=summarize_continuous([float(r.cards_played_total) for r in records]),
        )

    pairwise_diffs: list[PairedDiffCI] = []
    if result.n_pairs >= 2:
        pairs_to_compare: list[tuple[ArchetypeId, ArchetypeId]] = [
            ("SWORD", "TALISMAN"),
            ("SWORD", "GHOST"),
            ("TALISMAN", "GHOST"),
        ]
        for a, b in pairs_to_compare:
            label = f"{a} - {b}"
            pairwise_diffs.append(
                paired_difference_ci(
                    [1.0 if t.runs[a].victory else 0.0 for t in result.triplets],
                    [1.0 if t.runs[b].victory else 0.0 for t in result.triplets],
                    comparison=label,
                    metric="win_rate",
                )
            )
            pairwise_diffs.append(
                paired_difference_ci(
                    [float(t.runs[a].turns_total) for t in result.triplets],
                    [float(t.runs[b].turns_total) for t in result.triplets],
                    comparison=label,
                    metric="turns_total",
                )
            )
            pairwise_diffs.append(
                paired_difference_ci(
                    [float(t.runs[a].hp_remaining) for t in result.triplets],
                    [float(t.runs[b].hp_remaining) for t in result.triplets],
                    comparison=label,
                    metric="hp_remaining",
                )
            )

    return StatisticalValidationReport(
        simulator_version=result.simulator_version,
        policy_version=result.policy_version,
        release_source=result.release_source,
        bundle_sha256=result.bundle_sha256,
        master_seed=result.master_seed,
        calamity_tier=result.calamity_tier,
        calamity_name_zh=result.calamity_name_zh,
        patch_label=result.patch_config.label,
        n_pairs=result.n_pairs,
        total_runs=result.total_runs,
        recommended_min_n_for_5pct_ci=recommended_sample_size(0.05),
        overall_win_rate=wilson_ci(all_wins, result.total_runs),
        archetype_summaries=summaries,
        pairwise_archetype_diffs=pairwise_diffs,
        boundary_disclaimer=BOUNDARY_DISCLAIMER,
    )


def compare_paired_experiments(
    baseline: PairedCRNExperimentResult,
    treatment: PairedCRNExperimentResult,
) -> ABComparisonReport:
    """Compare a treatment run against a baseline run sharing identical CRN (master_seed, pair_index) streams."""
    if baseline.master_seed != treatment.master_seed:
        raise ValueError(
            f"Paired CRN comparison requires identical master_seed "
            f"(baseline={baseline.master_seed}, treatment={treatment.master_seed})."
        )
    if baseline.n_pairs != treatment.n_pairs:
        raise ValueError(
            f"Paired CRN comparison requires identical n_pairs "
            f"(baseline={baseline.n_pairs}, treatment={treatment.n_pairs})."
        )
    if baseline.calamity_tier != treatment.calamity_tier:
        raise ValueError(
            f"Paired CRN comparison requires identical calamity_tier "
            f"(baseline={baseline.calamity_tier}, treatment={treatment.calamity_tier})."
        )
    if baseline.n_pairs < 2:
        raise ValueError("Paired A/B comparison requires n_pairs >= 2.")

    cmp_label = f"{treatment.patch_config.label} - {baseline.patch_config.label}"
    base_all_v: list[float] = []
    treat_all_v: list[float] = []
    base_all_t: list[float] = []
    treat_all_t: list[float] = []
    base_all_hp: list[float] = []
    treat_all_hp: list[float] = []
    base_all_w: list[float] = []
    treat_all_w: list[float] = []

    per_arch_win: list[PairedDiffCI] = []
    per_arch_turns: list[PairedDiffCI] = []

    for arch in ARCHETYPE_IDS:
        bx_v = [1.0 if t.runs[arch].victory else 0.0 for t in baseline.triplets]
        tx_v = [1.0 if t.runs[arch].victory else 0.0 for t in treatment.triplets]
        bx_t = [float(t.runs[arch].turns_total) for t in baseline.triplets]
        tx_t = [float(t.runs[arch].turns_total) for t in treatment.triplets]
        bx_hp = [float(t.runs[arch].hp_remaining) for t in baseline.triplets]
        tx_hp = [float(t.runs[arch].hp_remaining) for t in treatment.triplets]
        bx_w = [float(t.runs[arch].waves_cleared) for t in baseline.triplets]
        tx_w = [float(t.runs[arch].waves_cleared) for t in treatment.triplets]

        base_all_v.extend(bx_v)
        treat_all_v.extend(tx_v)
        base_all_t.extend(bx_t)
        treat_all_t.extend(tx_t)
        base_all_hp.extend(bx_hp)
        treat_all_hp.extend(tx_hp)
        base_all_w.extend(bx_w)
        treat_all_w.extend(tx_w)

        per_arch_win.append(
            paired_difference_ci(tx_v, bx_v, comparison=f"{arch}: {cmp_label}", metric="win_rate")
        )
        per_arch_turns.append(
            paired_difference_ci(tx_t, bx_t, comparison=f"{arch}: {cmp_label}", metric="turns_total")
        )

    overall_diffs = [
        paired_difference_ci(treat_all_v, base_all_v, comparison=f"ALL: {cmp_label}", metric="win_rate"),
        paired_difference_ci(treat_all_w, base_all_w, comparison=f"ALL: {cmp_label}", metric="waves_cleared"),
        paired_difference_ci(treat_all_t, base_all_t, comparison=f"ALL: {cmp_label}", metric="turns_total"),
        paired_difference_ci(treat_all_hp, base_all_hp, comparison=f"ALL: {cmp_label}", metric="hp_remaining"),
    ]

    return ABComparisonReport(
        baseline_label=baseline.patch_config.label,
        treatment_label=treatment.patch_config.label,
        master_seed=baseline.master_seed,
        calamity_tier=baseline.calamity_tier,
        n_pairs=baseline.n_pairs,
        baseline_release_source=baseline.release_source,
        treatment_release_source=treatment.release_source,
        overall_diffs=overall_diffs,
        per_archetype_win_diffs=per_arch_win,
        per_archetype_turn_diffs=per_arch_turns,
        boundary_disclaimer=BOUNDARY_DISCLAIMER,
    )
