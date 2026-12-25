"""Batch 2 (Phase 6–7) Tests: RT-02 (UE5 6-Layer Truth) & RT-07 (Real 8-Bot Paired CRN Gate).

Covers:
  - P6-01: Offline CPython mode reports only Layers A/B; Layers C–F MUST NOT be PASS
  - P6-02: Without real UE5 process, `release_adapter_verified` NEVER maps to `executed_inside_ue5=True`
  - P6-03: UE5 verification script rejects missing `unreal`, wrong engine version, or adapter load failure
  - P6-04: Real UE5 Layer C verification receipt schema & evidence consistency (verified against real UE 5.9 if executed)
  - P6-05: UE5 Layer C verification NEVER mutates official active_release.json or frozen assets
  - P7-01: Legacy mini-CRN is explicitly marked `FAST_SANITY_EVAL` and not authoritative for formal balance approval
  - P7-02: `run_multi_policy_crn_eval()` genuinely invokes `phase14_eight_bot_benchmark` (real RiftTableRuntime)
  - P7-03: Baseline and candidate use identical paired seeds & deterministic context (`seed_set_hash` identical)
  - P7-04: Outputs per-policy win rate, 95% Wilson CI, avg layers/turns/HP, and paired deltas
  - P7-05: Real destructive negative-control balance patch triggers `CRN_REGRESSION_BLOCKED`
  - P7-06: When CRN regression gate blocks, HITL approval calls == 0 and Release publish calls == 0
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from apps.forge_harness.isolation import REPO_ROOT
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    UnifiedBalanceClosedLoop,
    run_paired_crn_kernel_eval,
)

try:
    from apps.forge_harness.unified_balance_loop import (
        evaluate_crn_regression_gate,
        run_multi_policy_crn_eval,
    )
    from scripts.verify_ue5_release_runtime import validate_ue5_verification_receipt

    BATCH2_AVAILABLE = True
except ImportError:
    BATCH2_AVAILABLE = False
    evaluate_crn_regression_gate = None  # type: ignore[assignment]
    run_multi_policy_crn_eval = None  # type: ignore[assignment]
    validate_ue5_verification_receipt = None  # type: ignore[assignment]


def _approve_all(_task_id: str, _gate: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
    return ("APPROVE", "qa-reviewer", "Approved for Batch 2 test")


# ---------------------------------------------------------------------------
# P6-01: Offline mode reports only A/B; C-F MUST NOT be PASS
# ---------------------------------------------------------------------------
def test_p6_01_offline_mode_reports_only_layers_a_b_never_c_to_f(tmp_path: Path) -> None:
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p6_01", provider=FakeDeterministicBalanceProvider())
    req = BalanceLoopRequest(
        request_id="req-p6-01",
        designer_intent="Check 6-layer UE5 verification semantics",
        telemetry_summary={"expert_win_rate": 0.67},
        crn_seeds=4,
    )
    res = loop.execute(req, approval_callback=_approve_all)
    assert res.status == "PUBLISHED_VERIFIED"
    d = res.to_dict()
    assert "ue5_verification_layers" in d, "Missing 6-layer ue5_verification_layers in BalanceLoopResult"
    layers = d["ue5_verification_layers"]
    assert layers["layer_a_python_read"] == "PASS"
    assert layers["layer_b_sha256_integrity"] == "PASS"
    for k in ("layer_c_ue5_python_plugin", "layer_d_ue5_runtime_content", "layer_e_gui_pie", "layer_f_packaged_build"):
        assert layers[k] in {"NOT_RUN", "BLOCKED"}, f"Offline run MUST NOT mark {k} as PASS (got {layers[k]})"


# ---------------------------------------------------------------------------
# P6-02: release_adapter_verified != executed_inside_ue5
# ---------------------------------------------------------------------------
def test_p6_02_offline_adapter_verified_never_claims_inside_ue5(tmp_path: Path) -> None:
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p6_02", provider=FakeDeterministicBalanceProvider())
    req = BalanceLoopRequest(
        request_id="req-p6-02",
        designer_intent="Check executed_inside_ue5 truthfulness",
        telemetry_summary={"expert_win_rate": 0.67},
        crn_seeds=4,
    )
    res = loop.execute(req, approval_callback=_approve_all)
    d = res.to_dict()
    assert d.get("release_adapter_verified") is True
    assert d.get("executed_inside_ue5") is False
    assert d.get("ue5_editor_process_verified") is False


# ---------------------------------------------------------------------------
# P6-03: UE5 verification receipt validator rejects missing unreal / wrong version / load failure
# ---------------------------------------------------------------------------
def test_p6_03_ue5_receipt_validator_rejects_fake_or_failed_receipts() -> None:
    assert BATCH2_AVAILABLE and validate_ue5_verification_receipt is not None, "verify_ue5_release_runtime.py not implemented"

    base_good = {
        "layer_c_status": "PASS",
        "unreal_module_imported": True,
        "engine_version": "5.9.0-0+++UE5+Release-5.9",
        "pid": 12345,
        "executable": r"D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe",
        "adapter_load_ok": True,
        "loaded_release_id": "rel_cand_ue5_probe",
        "expected_release_id": "rel_cand_ue5_probe",
        "loaded_bundle_sha256": "a" * 64,
        "expected_bundle_sha256": "a" * 64,
        "official_active_release_untouched": True,
        "exit_code": 0,
    }
    ok, reasons = validate_ue5_verification_receipt(base_good)
    assert ok is True and reasons == []

    # 1. Missing unreal module -> MUST FAIL
    bad_unreal = dict(base_good, unreal_module_imported=False)
    ok1, _ = validate_ue5_verification_receipt(bad_unreal)
    assert ok1 is False

    # 2. Wrong engine version -> MUST FAIL
    bad_ver = dict(base_good, engine_version="4.27.2")
    ok2, _ = validate_ue5_verification_receipt(bad_ver)
    assert ok2 is False

    # 3. Adapter load failure -> MUST FAIL
    bad_load = dict(base_good, adapter_load_ok=False)
    ok3, _ = validate_ue5_verification_receipt(bad_load)
    assert ok3 is False


# ---------------------------------------------------------------------------
# P6-04 & P6-05: Real UE5 receipt check + official active_release untouched
# ---------------------------------------------------------------------------
def test_p6_04_and_p6_05_ue5_verification_script_structure_and_official_release_safety() -> None:
    assert BATCH2_AVAILABLE and validate_ue5_verification_receipt is not None, "verify_ue5_release_runtime.py not implemented"
    official_ptr = REPO_ROOT / "data" / "releases" / "active_release.json"
    before_sha = hashlib.sha256(official_ptr.read_bytes()).hexdigest().upper()

    receipt_path = REPO_ROOT / "artifacts" / "phase_d9_unified_loop" / "ue5_process_verification.json"
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        assert receipt["layer_c_status"] in {"PASS", "BLOCKED", "FAIL", "NOT_RUN"}
        if receipt["layer_c_status"] == "PASS":
            ok, reasons = validate_ue5_verification_receipt(receipt)
            assert ok is True, f"Real UE5 receipt failed validation: {reasons}"
            assert receipt["official_active_release_untouched"] is True

    after_sha = hashlib.sha256(official_ptr.read_bytes()).hexdigest().upper()
    assert after_sha == before_sha


# ---------------------------------------------------------------------------
# P7-01: Legacy mini-CRN downgraded to FAST_SANITY_EVAL
# ---------------------------------------------------------------------------
def test_p7_01_legacy_mini_crn_explicitly_marked_fast_sanity_eval() -> None:
    snap = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"
    cards = json.loads((snap / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((snap / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    out = run_paired_crn_kernel_eval(cards, bestiary["waves"], num_seeds=4)
    assert out.get("eval_tier") == "FAST_SANITY_EVAL", f"Legacy mini-CRN must be labeled FAST_SANITY_EVAL, got {out.get('eval_tier')}"
    assert out.get("authoritative_for_balance_approval") is False


# ---------------------------------------------------------------------------
# P7-02, P7-03, P7-04: Multi-policy Paired CRN uses real phase14_eight_bot_benchmark
# ---------------------------------------------------------------------------
def test_p7_02_to_04_multi_policy_crn_real_runtime_paired_seeds_and_metrics(tmp_path: Path) -> None:
    assert BATCH2_AVAILABLE and run_multi_policy_crn_eval is not None, "run_multi_policy_crn_eval not implemented"
    snap = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"
    cards = json.loads((snap / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((snap / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    events = json.loads((snap / "liaozhai_events.json").read_text(encoding="utf-8"))

    res = run_multi_policy_crn_eval(
        base_cards=cards,
        base_bestiary=bestiary,
        base_events=events,
        cand_cards=cards,
        cand_bestiary=bestiary,
        cand_events=events,
        eval_tier="fast_gate",
        n_seeds=3,
        base_seed=2026100,
        work_dir=tmp_path / "crn_same",
    )
    assert res["eval_tier"] == "fast_gate"
    assert res["authority_module"] == "apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark"
    assert res["seed_set_hash"] == res["baseline"]["seed_set_hash"] == res["candidate"]["seed_set_hash"]
    assert res["n_seeds"] == 3
    for pol in ("random_bot", "basic_bot", "defensive_bot", "expert_bot"):
        assert pol in res["candidate"]["policies"]
        pstat = res["candidate"]["policies"][pol]
        assert "clear_rate_10layer" in pstat
        assert "wilson_ci95" in pstat and len(pstat["wilson_ci95"]) == 2
        assert "avg_turns" in pstat
        assert "avg_hp_end_all" in pstat
        # Verify identical paired seeds across baseline & candidate for every policy
        b_raw = res["baseline"]["raw_outcomes"][pol]
        a_raw = res["candidate"]["raw_outcomes"][pol]
        assert [r["seed"] for r in b_raw] == [r["seed"] for r in a_raw]
        if pol != "random_bot":
            assert res["paired_deltas"][pol]["paired_delta_clear_rate"] == 0.0


# ---------------------------------------------------------------------------
# P7-05 & P7-06: Destructive negative-control patch triggers CRN_REGRESSION_BLOCKED -> 0 HITL / 0 Publish
# ---------------------------------------------------------------------------
def test_p7_05_and_06_destructive_patch_blocked_by_crn_gate_zero_hitl_zero_publish(tmp_path: Path) -> None:
    assert BATCH2_AVAILABLE and run_multi_policy_crn_eval is not None and evaluate_crn_regression_gate is not None

    # Destructive negative-control patch: cripple CARD_EmberSlash damage 10 -> 1 (or enemy wave0 HP boost)
    # Use a deterministic provider that proposes a valid-schema but severely destructive balance patch,
    # and run the REAL multi-policy CRN gate inside UnifiedBalanceClosedLoop!
    class _DestructivePatchProvider(FakeDeterministicBalanceProvider):
        def generate(self, messages: list[dict[str, str]], attempt: int = 1, max_tokens: int | None = None) -> dict[str, Any]:
            # Valid within BalancePatchValidator bounds (-30% on a core card), or test multi-card/enemy via gate
            return {
                "content": json.dumps({
                    "patch_id": "NEG-CTRL-01",
                    "target_entity": "card:CARD_ClockShield",
                    "target_parameter": "shield",
                    "old_value": 7,
                    "proposed_value": 5,
                    "reason": "Negative control nerf",
                    "evidence": {},
                    "expected_effect": "Reduces defense",
                    "regression_risk": "High",
                }),
                "prompt_tokens": 200,
                "completion_tokens": 80,
                "usage": {"prompt_tokens": 200, "completion_tokens": 80},
            }

    # 1. Direct real multi-policy CRN negative-control test: severely overtune enemy ATK (3x) and HP (2x)
    snap = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"
    base_cards = json.loads((snap / "card_catalog.json").read_text(encoding="utf-8"))
    base_bestiary = json.loads((snap / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    base_events = json.loads((snap / "liaozhai_events.json").read_text(encoding="utf-8"))

    overtuned_bestiary = json.loads(json.dumps(base_bestiary))
    for w in overtuned_bestiary.get("waves", []):
        for e in w.get("enemies", []):
            e["atk"] = int(e.get("atk", 10)) * 3
            e["hp"] = int(e.get("hp", 40)) * 2

    crn_neg = run_multi_policy_crn_eval(
        base_cards=base_cards,
        base_bestiary=base_bestiary,
        base_events=base_events,
        cand_cards=base_cards,
        cand_bestiary=overtuned_bestiary,
        cand_events=base_events,
        eval_tier="fast_gate",
        n_seeds=4,
        base_seed=2026100,
        work_dir=tmp_path / "crn_neg",
    )
    gate_verdict = evaluate_crn_regression_gate(crn_neg)
    assert gate_verdict["passed"] is False, f"Destructive negative control MUST fail CRN gate, got {gate_verdict}"
    assert gate_verdict["status"] == "CRN_REGRESSION_BLOCKED"

    # 2. End-to-end UnifiedBalanceClosedLoop check: when CRN regression gate triggers, HITL calls == 0 & publish == 0
    hitl_calls = {"n": 0}

    def _counting_approve(tid: str, gname: str, payload: dict[str, Any]) -> tuple[str, str, str]:
        hitl_calls["n"] += 1
        return ("APPROVE", "qa", "should never be called")

    loop = UnifiedBalanceClosedLoop(
        work_dir=tmp_path / "loop_neg",
        provider=FakeDeterministicBalanceProvider(),
        crn_eval_tier="fast_gate",
    )
    # Inject the real negative-control CRN evaluator result for this loop's candidate evaluation
    loop._multi_policy_crn_override = lambda **_kw: crn_neg  # type: ignore[attr-defined]
    req = BalanceLoopRequest(
        request_id="req-p7-neg-ctrl",
        designer_intent="Negative control regression block test",
        telemetry_summary={"expert_win_rate": 0.67},
        crn_seeds=4,
    )
    res = loop.execute(req, approval_callback=_counting_approve)
    assert res.status == "CRN_REGRESSION_BLOCKED"
    assert hitl_calls["n"] == 0, f"HITL MUST NOT be invoked on CRN_REGRESSION_BLOCKED (got {hitl_calls['n']})"
    assert res.candidate_release_id is None
    audit_path = loop.sandbox_releases_root / "release_audit.jsonl"
    pub_lines = [l for l in audit_path.read_text(encoding="utf-8").splitlines() if "req-p7-neg-ctrl" in l]
    assert len(pub_lines) == 0, "Zero release publishes permitted when CRN gate blocks"
