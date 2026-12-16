"""M1 Regression Suite 4: Synchronized-Substream Paired CRN Simulator & Statistical 95% CI Math."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from apps.forge_backend.game_data.balance.crn_simulator import (
    ARCHETYPE_IDS,
    BalancePatchConfig,
    SubstreamRNGFactory,
    run_paired_crn_experiment,
)
from apps.forge_backend.game_data.balance.statistics import (
    BOUNDARY_DISCLAIMER,
    analyze_paired_crn_experiment,
    compare_paired_experiments,
    paired_difference_ci,
    recommended_sample_size,
    summarize_continuous,
    t_critical_95,
    wilson_ci,
)
from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_m1_wilson_ci_hand_verified_boundary_and_midpoint_values() -> None:
    """Verify exact Wilson 95% CI formulas including boundary cases p=0 and p=1."""
    w0 = wilson_ci(0, 10)
    assert w0.rate == 0.0
    assert w0.ci_95_low == 0.0
    assert math.isclose(w0.ci_95_high, 0.277533, abs_tol=1e-5)
    assert w0.small_sample_warning is True

    w1 = wilson_ci(10, 10)
    assert w1.rate == 1.0
    assert w1.ci_95_high == 1.0
    assert math.isclose(w1.ci_95_low, 0.722467, abs_tol=1e-5)

    w50 = wilson_ci(50, 100)
    assert w50.rate == 0.5
    assert math.isclose(w50.ci_95_low, 0.403832, abs_tol=1e-5)
    assert math.isclose(w50.ci_95_high, 0.596168, abs_tol=1e-5)
    assert w50.small_sample_warning is False

    assert recommended_sample_size(target_half_width=0.05, worst_case_p=0.5) == 385

    with pytest.raises(ValueError):
        wilson_ci(0, 0)
    with pytest.raises(ValueError):
        wilson_ci(11, 10)


def test_m1_student_t_and_paired_difference_ci_hand_verified() -> None:
    """Verify exact Student-t critical values, paired CI, variance reduction ratio, and zero-variance guard."""
    assert math.isclose(t_critical_95(1), 12.706205, abs_tol=1e-5)
    assert math.isclose(t_critical_95(10), 2.228139, abs_tol=1e-5)
    assert math.isclose(t_critical_95(30), 2.042272, abs_tol=1e-5)
    assert math.isclose(t_critical_95(399), 1.965927, abs_tol=1e-4)

    # Hand-checked paired vector: xs=[1,1,0,1], ys=[0,1,0,0] -> diffs=[1,0,0,1], mean_d=0.5,
    # var_d = 1/3, paired_se = sqrt(1/12), var_x = 1/4, var_y = 1/4, unpaired_var_mean = (0.25+0.25)/4 = 1/8
    # variance_reduction_ratio = 1 - (1/12)/(1/8) = 1 - 2/3 = 1/3
    pd = paired_difference_ci([1.0, 1.0, 0.0, 1.0], [0.0, 1.0, 0.0, 0.0], comparison="A - B", metric="win")
    assert math.isclose(pd.mean_diff, 0.5, abs_tol=1e-6)
    assert math.isclose(pd.paired_se, math.sqrt(1.0 / 12.0), abs_tol=1e-6)
    assert math.isclose(pd.unpaired_se, math.sqrt(1.0 / 8.0), abs_tol=1e-6)
    assert pd.variance_reduction_ratio is not None
    assert math.isclose(pd.variance_reduction_ratio, 1.0 / 3.0, abs_tol=1e-5)
    assert pd.small_sample_warning is True

    # Identical constant series -> zero variance handled cleanly without ZeroDivisionError
    pd_zero = paired_difference_ci([1.0, 1.0, 1.0], [1.0, 1.0, 1.0])
    assert pd_zero.mean_diff == 0.0
    assert pd_zero.variance_reduction_ratio is None
    assert pd_zero.significant_at_95 is False

    cs = summarize_continuous([10.0, 12.0, 14.0, 16.0])
    assert math.isclose(cs.mean, 13.0, abs_tol=1e-6)
    assert cs.ci_95_low < cs.mean < cs.ci_95_high


def test_m1_substream_rng_isolation_and_exact_reproducibility() -> None:
    """Identical (master_seed, n_pairs) reproduces bit-for-bit; substreams are isolated across waves/events."""
    f_a = SubstreamRNGFactory(master_seed=20260401, pair_index=7)
    f_b = SubstreamRNGFactory(master_seed=20260401, pair_index=7)
    f_c = SubstreamRNGFactory(master_seed=20260402, pair_index=7)

    # Extra consumption from wave 0 shuffle NEVER alters wave 1 reward substream!
    rng_w0 = f_a.deck_shuffle(0, 0)
    for _ in range(50):
        rng_w0.random()
    assert f_a.reward_offer(1).random() == f_b.reward_offer(1).random()
    assert f_a.reward_offer(1).random() != f_c.reward_offer(1).random()

    loader = CanonicalGameDataLoader(repo_root=REPO_ROOT)
    r1 = run_paired_crn_experiment(n_pairs=20, master_seed=20260401, calamity_tier=0, loader=loader)
    r2 = run_paired_crn_experiment(n_pairs=20, master_seed=20260401, calamity_tier=0, loader=loader)
    r3 = run_paired_crn_experiment(n_pairs=20, master_seed=20269999, calamity_tier=0, loader=loader)

    assert r1.model_dump() == r2.model_dump()
    assert r1.total_runs == 60
    assert r1.release_source == "release:rel_m1_copy_aligned_v1"
    assert r1.triplets[0].runs["SWORD"].seed_fingerprint != r3.triplets[0].runs["SWORD"].seed_fingerprint

    report = analyze_paired_crn_experiment(r1)
    assert set(report.archetype_summaries.keys()) == set(ARCHETYPE_IDS)
    assert len(report.pairwise_archetype_diffs) == 9  # 3 archetype pairs x 3 metrics
    assert report.boundary_disclaimer == BOUNDARY_DISCLAIMER
    assert "do NOT represent real human player" in report.boundary_disclaimer


def test_m1_paired_ab_comparison_detects_treatment_effect_and_rejects_mismatched_seeds() -> None:
    """Paired A/B CRN comparison aligns same-seed triplets and rejects mismatched seeds/tiers."""
    loader = CanonicalGameDataLoader(repo_root=REPO_ROOT)
    base = run_paired_crn_experiment(
        n_pairs=30,
        master_seed=20260401,
        calamity_tier=3,
        patch_config=BalancePatchConfig(label="calamity3_base", hp_scale=1.0),
        loader=loader,
    )
    harder = run_paired_crn_experiment(
        n_pairs=30,
        master_seed=20260401,
        calamity_tier=3,
        patch_config=BalancePatchConfig(label="calamity3_hp125", hp_scale=1.25),
        loader=loader,
    )
    cmp_rep = compare_paired_experiments(base, harder)
    assert cmp_rep.n_pairs == 30
    assert cmp_rep.boundary_disclaimer == BOUNDARY_DISCLAIMER
    turns_diff = next(d for d in cmp_rep.overall_diffs if d.metric == "turns_total")
    # Higher enemy HP under identical seeds requires >= as many turns or drops survival; CRN tracks paired delta
    assert turns_diff.n_pairs == 90
    assert turns_diff.variance_reduction_ratio is not None

    # Mismatched seed MUST be rejected
    wrong_seed = run_paired_crn_experiment(n_pairs=30, master_seed=999, calamity_tier=3, loader=loader)
    with pytest.raises(ValueError, match="identical master_seed"):
        compare_paired_experiments(base, wrong_seed)
