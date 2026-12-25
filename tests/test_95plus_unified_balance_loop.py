"""95+ Engineering Upgrade Integration & Failure-Mode Test Suite (11 Required Scenarios).

Verifies the unified Harness-governed game balance closed loop end-to-end plus all critical
fault-injection and isolation boundaries:
  1. Happy-path full closed loop (Intake -> Proposal -> Validate -> Real Kernel Paired CRN -> HITL -> Release -> UE5 Loader -> Trace)
  2. LLM timeout / provider error fail-closed
  3. Invalid JSON output -> Reflexion self-healing retry AND fail-closed when exhausted
  4. Invalid entity / out-of-range / 0-cost infinite loop parameter -> deterministic rejection
  5. Duplicate `request_id` idempotency -> replay without duplicate release or extra LLM call
  6. HITL rejection (`REJECTED_REWORK`) -> candidate release NOT published
  7. Crash-after-approval -> explicit `UNKNOWN_PENDING_RECONCILIATION` blocks blind retry until reconciled
  8. `$0.50` budget circuit breaker (`BudgetExceededError`) -> hard stop before publish
  9. `FileLockGuard` stale dead-PID TTL recovery vs live-PID strict exclusion
  10. Post-publish deterministic rollback -> UE 5.9 `RuntimeContentRegistry` cleanly reloads baseline
  11. Isolation guarantee -> official `data/releases/active_release.json` & locked `.umap` hashes untouched
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from apps.forge_harness.hitl_gates import (
    GATE_3_RELEASE_PUBLISH,
    HITLGateController,
    ReconciliationRequiredError,
    UNKNOWN_PENDING_RECONCILIATION,
)
from apps.forge_harness.isolation import FileLockGuard, LockAcquisitionError
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    UnifiedBalanceClosedLoop,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_ACTIVE_PTR = REPO_ROOT / "data" / "releases" / "active_release.json"
UMAP_COURTYARD = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"
UMAP_MAIN = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Maps" / "L_RiftTable_Main.umap"


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _approve_all(_task_id: str, _gate: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
    return ("APPROVE", "qa-reviewer", "Verified in integration test")


def test_95p_01_happy_path_full_closed_loop_and_trace(tmp_path: Path) -> None:
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_ok", provider=FakeDeterministicBalanceProvider())
    req = BalanceLoopRequest(
        request_id="req_happy_01",
        designer_intent="Stabilize ClockShield 7->8",
        telemetry_summary={"basic_win_rate": 0.28},
        crn_seeds=12,
    )
    res = loop.execute(req, approval_callback=_approve_all)

    assert res.status == "PUBLISHED_VERIFIED"
    assert res.provider_mode == "fake_deterministic"
    assert res.attempts == 1
    assert res.ue5_loader_verified is True
    assert res.candidate_release_id is not None
    assert res.candidate_manifest_sha256 is not None and len(res.candidate_manifest_sha256) == 64
    assert res.crn_before is not None and res.crn_after is not None
    assert res.crn_before["seeds"] == 12 and res.crn_after["seeds"] == 12
    assert res.trace_path is not None and Path(res.trace_path).is_file()

    trace = json.loads(Path(res.trace_path).read_text(encoding="utf-8"))
    assert trace["schema_version"] == "aegisforge-unified-trace-v1"
    assert trace["result"]["ue5_loader_verified"] is True


def test_95p_02_llm_timeout_fail_closed(tmp_path: Path) -> None:
    provider = FakeDeterministicBalanceProvider(scripted_outputs=[TimeoutError("Upstream LLM socket timed out")])
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_timeout", provider=provider)
    res = loop.execute(
        BalanceLoopRequest(request_id="req_timeout_02", designer_intent="Tune shield", telemetry_summary={"x": 1}, crn_seeds=6),
        approval_callback=_approve_all,
    )
    assert res.status == "FAILED_LLM"
    assert "LLM_PROVIDER_ERROR" in res.rejection_codes
    assert res.candidate_release_id is None
    assert res.ue5_loader_verified is False


def test_95p_03_invalid_json_reflexion_heal_and_fail_closed(tmp_path: Path) -> None:
    valid_json = json.dumps({
        "patch_id": "UBL-HEALED",
        "target_entity": "card:CARD_ClockShield",
        "target_parameter": "shield",
        "old_value": 7,
        "proposed_value": 8,
        "reason": "Reflexion repaired malformed JSON into bounded shield adjustment.",
        "evidence": {"crn": 1},
        "expected_effect": "Stable defense",
        "regression_risk": "Low",
    })
    healer = FakeDeterministicBalanceProvider(scripted_outputs=["not valid json {{{", valid_json])
    loop_heal = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_heal", provider=healer)
    res_heal = loop_heal.execute(
        BalanceLoopRequest(request_id="req_heal_03a", designer_intent="Tune shield", telemetry_summary={"x": 1}, crn_seeds=6),
        approval_callback=_approve_all,
    )
    assert res_heal.status == "PUBLISHED_VERIFIED"
    assert res_heal.attempts == 2
    assert "REJECTED_INVALID_JSON" in res_heal.rejection_codes

    broken = FakeDeterministicBalanceProvider(scripted_outputs=["broken1", "broken2", "broken3"])
    loop_fail = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_failjson", provider=broken)
    res_fail = loop_fail.execute(
        BalanceLoopRequest(request_id="req_heal_03b", designer_intent="Tune shield", telemetry_summary={"x": 1}, crn_seeds=6, max_attempts=3),
        approval_callback=_approve_all,
    )
    assert res_fail.status == "FAILED_VALIDATION"
    assert res_fail.attempts == 3
    assert res_fail.candidate_release_id is None


def test_95p_04_invalid_parameter_and_infinite_loop_rejected(tmp_path: Path) -> None:
    bad_loop_card = json.dumps({
        "patch_id": "UBL-INF",
        "target_entity": "card:CARD_SwiftBlade",
        "target_parameter": "energy_gain",
        "old_value": 0,
        "proposed_value": 1,
        "reason": "0-cost draw-1 card gaining +1 energy with 0 HP cost creates infinite loop.",
        "evidence": {"probe": True},
        "expected_effect": "Infinite loop exploit",
        "regression_risk": "Critical",
    })
    bad_range = json.dumps({
        "patch_id": "UBL-RANGE",
        "target_entity": "enemy:wave4:黑山老妖 [BOSS]",
        "target_parameter": "hp",
        "old_value": 430,
        "proposed_value": 99999,
        "reason": "Out of range HP mutation test for Boss.",
        "evidence": {"probe": True},
        "expected_effect": "Unwinnable",
        "regression_risk": "Critical",
    })
    provider = FakeDeterministicBalanceProvider(scripted_outputs=[bad_loop_card, bad_range])
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_badparam", provider=provider)
    res = loop.execute(
        BalanceLoopRequest(request_id="req_badparam_04", designer_intent="Adversarial", telemetry_summary={"x": 1}, max_attempts=2, crn_seeds=6),
        approval_callback=_approve_all,
    )
    assert res.status == "FAILED_VALIDATION"
    assert "REJECTED_INFINITE_LOOP_RISK" in res.rejection_codes
    assert "REJECTED_OUT_OF_RANGE" in res.rejection_codes
    assert res.candidate_release_id is None


def test_95p_05_duplicate_request_id_idempotent_replay(tmp_path: Path) -> None:
    provider = FakeDeterministicBalanceProvider()
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_idem", provider=provider)
    req = BalanceLoopRequest(request_id="req_idem_05", designer_intent="Idempotency check", telemetry_summary={"x": 1}, crn_seeds=6)

    first = loop.execute(req, approval_callback=_approve_all)
    second = loop.execute(req, approval_callback=_approve_all)

    assert first.status == "PUBLISHED_VERIFIED"
    assert second.status == "IDEMPOTENT_REPLAY"
    assert second.idempotent_replay is True
    assert second.run_id == first.run_id
    assert second.candidate_release_id == first.candidate_release_id
    assert provider.call_count == 1  # Zero duplicate LLM invocations or duplicate releases


def test_95p_06_hitl_rejection_blocks_candidate_publish(tmp_path: Path) -> None:
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_rej", provider=FakeDeterministicBalanceProvider())

    def _reject_gate3(_tid: str, gate_name: str, _p: dict[str, Any]) -> tuple[str, str, str]:
        if gate_name == GATE_3_RELEASE_PUBLISH:
            return ("REJECT", "lead-designer", "Needs stronger Boss P2 counterplay first")
        return ("APPROVE", "lead-designer", "Merge OK")

    res = loop.execute(
        BalanceLoopRequest(request_id="req_rej_06", designer_intent="Tune shield", telemetry_summary={"x": 1}, crn_seeds=6),
        approval_callback=_reject_gate3,
    )
    assert res.status == "REJECTED_HITL"
    assert res.candidate_release_id is None
    assert res.ue5_loader_verified is False
    assert loop.hitl.compute_metrics()["rework_decisions"] == 1


def test_95p_07_crash_after_approval_unknown_reconciliation(tmp_path: Path) -> None:
    work_dir = tmp_path / "loop_crash"
    loop = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=FakeDeterministicBalanceProvider())
    req = BalanceLoopRequest(request_id="req_crash_07", designer_intent="Crash test", telemetry_summary={"x": 1}, crn_seeds=6)

    crashed = loop.execute(req, approval_callback=_approve_all, inject_crash_after_approval=True)
    assert crashed.status == "UNKNOWN_CRASH_PENDING_RECONCILIATION"

    # Reload checkpoint in a fresh controller (simulating process restart)
    reloaded_hitl = HITLGateController(checkpoint_path=work_dir / "hitl_checkpoint.json")
    rec = reloaded_hitl.get_gate_record("req_crash_07", GATE_3_RELEASE_PUBLISH)
    assert rec is not None and rec["status"] == UNKNOWN_PENDING_RECONCILIATION

    # Blind retry MUST be blocked with ReconciliationRequiredError at both gate AND full execute() entry
    with pytest.raises(ReconciliationRequiredError):
        reloaded_hitl.require_approved("req_crash_07", GATE_3_RELEASE_PUBLISH)
    restarted_loop = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=FakeDeterministicBalanceProvider())
    with pytest.raises(ReconciliationRequiredError):
        restarted_loop.execute(req, approval_callback=_approve_all)

    # Legacy gate-only reconcile_unknown MUST NOT bypass SQLite UNKNOWN physical-evidence authority (RT-04 / C-02)
    with pytest.raises(ReconciliationRequiredError):
        reloaded_hitl.reconcile_unknown(
            "req_crash_07",
            GATE_3_RELEASE_PUBLISH,
            reviewer="release-sre",
            outcome="CONFIRMED_ROLLED_BACK",
            notes="Must not bypass physical evidence",
        )

    # Explicit physical-evidence reconciliation via loop.reconcile() transitions cleanly out of UNKNOWN
    reconciled = restarted_loop.reconcile(
        "req_crash_07",
        operator="release-sre",
        notes="Verified sandbox pointer stayed at baseline",
    )
    assert reconciled.outcome == "RECONCILED_FAILED"
    assert reconciled.new_status == "RECONCILED_FAILED"


def test_95p_08_budget_circuit_breaker_hard_stop(tmp_path: Path) -> None:
    expensive_provider = FakeDeterministicBalanceProvider(prompt_tokens=15_000, completion_tokens=8_000)
    loop = UnifiedBalanceClosedLoop(
        work_dir=tmp_path / "loop_budget",
        provider=expensive_provider,
        max_task_cost_usd=0.50,
    )
    res = loop.execute(
        BalanceLoopRequest(
            request_id="req_budget_08",
            designer_intent="Expensive escalation",
            telemetry_summary={"x": 1},
            tier_override="L3_FLAGSHIP",
            crn_seeds=6,
        ),
        approval_callback=_approve_all,
    )
    assert res.status == "FAILED_BUDGET"
    assert "BUDGET_CIRCUIT_BREAKER" in res.rejection_codes
    assert res.candidate_release_id is None


def test_95p_09_stale_lock_recovery_vs_live_pid_exclusion(tmp_path: Path) -> None:
    lock_file = tmp_path / ".aegisforge.lock"
    # 1. Dead PID + expired timestamp -> automatically recovered
    old_ts = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=15)).isoformat()
    lock_file.write_text(
        json.dumps({"pid": 99999999, "owner": "crashed-worker", "acquired_at_utc": old_ts}),
        encoding="utf-8",
    )
    guard = FileLockGuard(lock_file, owner="recovery-worker", stale_ttl_seconds=60.0, recover_stale=True)
    with guard:
        assert guard.acquired is True
        assert guard.recovered_stale_lock is True
        assert guard.recovered_stale_info is not None
        assert guard.recovered_stale_info["previous_pid"] == 99999999
        # 2. While held by live current PID, another contender MUST be blocked even with stale_ttl=0
        with pytest.raises(LockAcquisitionError):
            with FileLockGuard(lock_file, owner="contender", stale_ttl_seconds=0.0, recover_stale=True):
                pass
    assert not lock_file.exists()


def test_95p_10_post_publish_deterministic_rollback_and_ue5_loader_verify(tmp_path: Path) -> None:
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_rb", provider=FakeDeterministicBalanceProvider())
    res = loop.execute(
        BalanceLoopRequest(request_id="req_rb_10", designer_intent="Publish then rollback", telemetry_summary={"x": 1}, crn_seeds=6),
        approval_callback=_approve_all,
    )
    assert res.status == "PUBLISHED_VERIFIED"
    assert res.candidate_release_id is not None

    rb = loop.rollback_to_baseline(actor="release-sre", reason="Verify rollback restores baseline")
    assert rb["ok"] is True
    assert rb["active_release_id"] == UnifiedBalanceClosedLoop.BASELINE_RELEASE_ID
    assert rb["previous_release_id"] == res.candidate_release_id
    assert rb["switch_type"] == "ROLLBACK"


def test_95p_11_official_release_and_locked_umaps_untouched(tmp_path: Path) -> None:
    before_ptr = _sha256(OFFICIAL_ACTIVE_PTR)
    before_u1 = _sha256(UMAP_COURTYARD)
    before_u2 = _sha256(UMAP_MAIN)

    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "loop_iso", provider=FakeDeterministicBalanceProvider())
    res = loop.execute(
        BalanceLoopRequest(request_id="req_iso_11", designer_intent="Verify isolation", telemetry_summary={"x": 1}, crn_seeds=6),
        approval_callback=_approve_all,
    )
    assert res.status == "PUBLISHED_VERIFIED"

    assert _sha256(OFFICIAL_ACTIVE_PTR) == before_ptr
    assert _sha256(UMAP_COURTYARD) == before_u1
    assert _sha256(UMAP_MAIN) == before_u2
    assert json.loads(OFFICIAL_ACTIVE_PTR.read_text(encoding="utf-8"))["active_release_id"] == "rel_m1_copy_aligned_v1"
