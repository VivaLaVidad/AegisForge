"""Tests for headless 1000-run Roguelike SimCore balance & infinite-loop engine."""

from __future__ import annotations

from pathlib import Path

from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.roguelike_sim_core.engine import run_monte_carlo_balance_sim

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


def _load_seed() -> DataTableBundle:
    return DataTableBundle.load_from_file(SEED_PATH)


def test_1000_runs_completes_under_5_seconds_with_zero_infinite_loops() -> None:
    bundle = _load_seed()
    res = run_monte_carlo_balance_sim(bundle, runs=1000, seed=42)
    assert res.runs_count == 1000
    assert res.duration_ms < 5000, f"1000 runs took too long: {res.duration_ms}ms"
    assert res.infinite_loop_alerts_count == 0
    assert len(res.archetype_metrics) == 4
    assert sum(m.runs for m in res.archetype_metrics) == 1000
    assert 0.0 <= res.overall_clear_rate <= 1.0
    assert res.gold_sink_faucet_ratio >= 0.0
    assert set(res.sample_boundary_seeds.keys()) == {"p10_seed", "p50_seed", "p90_seed"}


def test_simulation_is_100_percent_reproducible_for_same_seed() -> None:
    bundle = _load_seed()
    r1 = run_monte_carlo_balance_sim(bundle, runs=200, seed=2026)
    r2 = run_monte_carlo_balance_sim(bundle, runs=200, seed=2026)
    assert r1.overall_clear_rate == r2.overall_clear_rate
    assert r1.gold_sink_faucet_ratio == r2.gold_sink_faucet_ratio
    assert r1.sample_boundary_seeds == r2.sample_boundary_seeds
    assert [m.clear_rate_floor10 for m in r1.archetype_metrics] == [
        m.clear_rate_floor10 for m in r2.archetype_metrics
    ]


def test_simulation_different_seed_changes_boundary_seeds() -> None:
    bundle = _load_seed()
    r1 = run_monte_carlo_balance_sim(bundle, runs=120, seed=11)
    r2 = run_monte_carlo_balance_sim(bundle, runs=120, seed=99)
    assert r1.sample_boundary_seeds != r2.sample_boundary_seeds


def test_simulation_detects_zero_icd_infinite_loop_relic() -> None:
    bundle = _load_seed()
    for relic in bundle.relics_and_synergies:
        relic.internal_cooldown_sec = 0.0
    res = run_monte_carlo_balance_sim(bundle, runs=120, seed=42)
    assert res.infinite_loop_alerts_count > 0
    assert res.verdict == "INFINITE_LOOP"


def test_simulation_flags_overpowered_damage_relic() -> None:
    bundle = _load_seed()
    for relic in bundle.relics_and_synergies:
        relic.effect_type = "APPLY_WET"
        relic.damage_bucket = "FLAT"
        relic.magnitude = 450.0
    res = run_monte_carlo_balance_sim(bundle, runs=120, seed=42)
    assert res.verdict in {"OVERPOWERED", "INFINITE_LOOP"}
    assert res.overall_clear_rate > 0.78 or res.overflow_rate > 0.05


def test_simulation_flags_too_hard_enemies() -> None:
    bundle = _load_seed()
    for enemy in bundle.enemies_and_affixes:
        if enemy.entity_kind == "BASE_ENEMY":
            enemy.max_hp = 12000.0
            enemy.attack_dps = 400.0
    res = run_monte_carlo_balance_sim(bundle, runs=120, seed=42)
    assert res.verdict == "TOO_HARD"
    assert res.overall_clear_rate < 0.15


def test_simulation_result_serializes_cleanly() -> None:
    bundle = _load_seed()
    res = run_monte_carlo_balance_sim(bundle, runs=80, seed=7)
    data = res.to_dict()
    assert data["candidate_config_sha256"] == bundle.compute_sha256()
    assert len(data["archetype_metrics"]) == 4


def test_default_seed_bundle_achieves_balanced_verdict() -> None:
    bundle = _load_seed()
    res = run_monte_carlo_balance_sim(bundle, runs=400, seed=42)
    assert res.verdict == "BALANCED", (
        f"Expected BALANCED default seed, got {res.verdict} (clear={res.overall_clear_rate:.3f})"
    )
    assert 0.20 <= res.overall_clear_rate <= 0.70
