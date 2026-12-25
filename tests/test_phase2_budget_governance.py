"""Phase 2 P1 Budget Governance & Coupled C-01/C-03/C-05 Hardening Test Suite (P2-01 .. P2-14).

Written BEFORE Phase 2 production edits to prove authentic red-phase failures
(post-call budget check, missing max_tokens, missing multi-process budget atomicity,
missing BILLING_UNKNOWN_HELD, C-01 trace/commit ordering, C-03 rolled-back audit,
C-05 lease preemption during slow LLM calls).

All tests run strictly offline in isolated `tmp_path` directories with ZERO real cloud API calls.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_harness.model_router import BudgetExceededError, ThreeTierModelRouter
from apps.forge_harness.state_store import (
    ExecutionBlockedUnverifiedError,
    ExecutionInProgressError,
    IllegalStateTransitionError,
    ProcessProbeStatus,
    RequestState,
    SQLiteHarnessStateStore,
)
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    OpenAICompatibleBalanceProvider,
    UnifiedBalanceClosedLoop,
)

# Graceful symbol resolution so red-phase tests execute behavioral checks against old code
try:
    from apps.forge_harness.state_store import (
        BillingMode,
        BillingReconciliationRequiredError,
        BudgetReservationState,
        ProviderClientNonBillingError,
    )
    PHASE2_BUDGET_AVAILABLE = True
except ImportError:  # pragma: no cover - red phase before Phase 2 implementation
    PHASE2_BUDGET_AVAILABLE = False
    BillingMode = None  # type: ignore[assignment]
    BillingReconciliationRequiredError = RuntimeError  # type: ignore[misc,assignment]
    BudgetReservationState = None  # type: ignore[assignment]
    ProviderClientNonBillingError = RuntimeError  # type: ignore[misc,assignment]


class SimulatedCrashError(RuntimeError):
    """Deterministic injected crash exception."""


class RecordingBalanceProvider(FakeDeterministicBalanceProvider):
    """Test provider recording received `max_tokens` and supporting custom usage/exceptions."""

    def __init__(
        self,
        *,
        scripted_responses: list[dict[str, Any] | Exception] | None = None,
        delay_sec: float = 0.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._custom_responses = list(scripted_responses) if scripted_responses is not None else None
        self.delay_sec = delay_sec
        self.received_max_tokens: list[int | None] = []

    def generate(self, messages: list[dict[str, str]], attempt: int, *, max_tokens: int | None = None) -> dict[str, Any]:
        self.received_max_tokens.append(max_tokens)
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        if self._custom_responses is not None:
            self.call_count += 1
            idx = min(self.call_count - 1, len(self._custom_responses) - 1)
            item = self._custom_responses[idx]
            if isinstance(item, Exception):
                raise item
            return dict(item)
        return super().generate(messages, attempt)


def _approve_all(_task_id: str, _gate: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
    return ("APPROVE", "phase2-reviewer", "Explicit test approval")


def _make_req(request_id: str, *, tier_override: str | None = None, max_attempts: int = 3) -> BalanceLoopRequest:
    return BalanceLoopRequest(
        request_id=request_id,
        designer_intent="Stabilize ClockShield 7->8",
        telemetry_summary={"basic_win_rate": 0.28, "expert_win_rate": 0.84},
        crn_seeds=6,
        tier_override=tier_override,
        max_attempts=max_attempts,
    )


# ---------------------------------------------------------------------------
# Multiprocessing workers (Windows spawn-compatible module top-level)
# ---------------------------------------------------------------------------
def _mp_global_budget_worker(
    work_dir_str: str,
    request_id: str,
    global_limit_usd: float,
    max_completion_tokens: int,
    result_queue: Any,
) -> None:
    work_dir = Path(work_dir_str)
    prov = RecordingBalanceProvider(delay_sec=0.15, prompt_tokens=400, completion_tokens=200)
    try:
        loop = UnifiedBalanceClosedLoop(
            work_dir=work_dir,
            provider=prov,
            max_task_cost_usd=0.50,
            global_budget_limit_usd=global_limit_usd,
            max_completion_tokens=max_completion_tokens,
        )
        res = loop.execute(_make_req(request_id, tier_override="L3_FLAGSHIP"), approval_callback=_approve_all)
        result_queue.put({
            "pid": os.getpid(),
            "request_id": request_id,
            "status": res.status,
            "provider_calls": prov.call_count,
            "cost_usd": res.cost_usd,
        })
    except Exception as exc:
        result_queue.put({
            "pid": os.getpid(),
            "request_id": request_id,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "provider_calls": prov.call_count,
        })


def _mp_reserve_then_hard_exit_worker(work_dir_str: str, request_id: str) -> None:
    """Acquire pre-call budget reservation and immediately hard-exit via os._exit(99)."""
    work_dir = Path(work_dir_str)
    loop = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        lease_ttl_seconds=0.01,
    )

    def _hard_crash(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_budget_reserve_before_provider_call":
            os._exit(99)

    loop.execute(_make_req(request_id), approval_callback=_approve_all, fault_injector=_hard_crash)


# ===========================================================================
# P2-01: Insufficient budget MUST reject BEFORE calling Provider (call_count == 0)
# ===========================================================================
def test_p2_01_insufficient_budget_blocks_before_provider_call(tmp_path: Path) -> None:
    prov = RecordingBalanceProvider(prompt_tokens=15_000, completion_tokens=8_000)
    kwargs: dict[str, Any] = {
        "work_dir": tmp_path / "p2_01",
        "provider": prov,
        "max_task_cost_usd": 0.10,
    }
    if PHASE2_BUDGET_AVAILABLE:
        kwargs["max_completion_tokens"] = 2048  # L3 worst-case ~ $0.159 > $0.10
    loop = UnifiedBalanceClosedLoop(**kwargs)
    res = loop.execute(_make_req("req_p2_01", tier_override="L3_FLAGSHIP"), approval_callback=_approve_all)

    assert res.status == "FAILED_BUDGET"
    assert "BUDGET_CIRCUIT_BREAKER" in res.rejection_codes
    assert prov.call_count == 0, f"Provider MUST NOT be called when budget is insufficient (got {prov.call_count})"
    assert PHASE2_BUDGET_AVAILABLE
    reservations = loop.state_store.list_budget_reservations("req_p2_01")
    assert all(r["status"] != "RESERVED" for r in reservations)
    audits = loop.state_store.get_audit_entries("req_p2_01")
    assert any("BUDGET_REJECTED" in a["to_status"] or "BUDGET_REJECTED" in a["reason"] for a in audits)


# ===========================================================================
# P2-02: Normal Reserve -> Settle lifecycle & unused headroom release
# ===========================================================================
def test_p2_02_normal_reserve_and_settle_releases_unused_headroom(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_02"
    prov = RecordingBalanceProvider(prompt_tokens=300, completion_tokens=100)
    observed_mid_status: list[str] = []

    loop = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov,
        max_task_cost_usd=0.50,
        max_completion_tokens=2048,
    )

    def _observe(point: str, ctx: dict[str, Any]) -> None:
        if point == "after_budget_reserve_before_provider_call":
            r = loop.state_store.get_budget_reservation(ctx["reservation_id"])
            assert r is not None
            observed_mid_status.append(r["status"])

    res = loop.execute(_make_req("req_p2_02"), approval_callback=_approve_all, fault_injector=_observe)
    assert res.status == "PUBLISHED_VERIFIED"
    assert observed_mid_status == ["RESERVED"]

    reservations = loop.state_store.list_budget_reservations("req_p2_02")
    assert len(reservations) == 1
    r0 = reservations[0]
    assert r0["status"] == "SETTLED"
    assert r0["billing_mode"] == "SIMULATED"
    assert r0["actual_usd"] is not None and r0["actual_usd"] < r0["reserved_usd"]

    summary = loop.state_store.get_scope_budget_summary("task:req_p2_02", "SIMULATED")
    assert summary["committed_usd"] == pytest.approx(r0["actual_usd"], abs=1e-7)
    assert summary["reserved_usd"] == 0.0

    trace = json.loads(Path(res.trace_path).read_text(encoding="utf-8"))
    assert trace["budget_reservations"][0]["reservation_id"] == r0["reservation_id"]
    assert trace["budget_reservations"][0]["billing_mode"] == "SIMULATED"


# ===========================================================================
# P2-03: Hard max_tokens passed through to Provider & OpenAI payload
# ===========================================================================
def test_p2_03_max_tokens_passed_to_provider_and_openai_payload(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    prov = RecordingBalanceProvider()
    loop = UnifiedBalanceClosedLoop(
        work_dir=tmp_path / "p2_03",
        provider=prov,
        max_completion_tokens=1536,
    )
    res = loop.execute(_make_req("req_p2_03"), approval_callback=_approve_all)
    assert res.status == "PUBLISHED_VERIFIED"
    assert prov.received_max_tokens == [1536]

    oai = OpenAICompatibleBalanceProvider(base_url="https://example.invalid/v1", api_key="test-key", model_name="qwen3.7-plus")
    payload = oai.build_request_payload([{"role": "user", "content": "hi"}], max_tokens=1536)
    assert payload["max_tokens"] == 1536
    assert payload["model"] == "qwen3.7-plus"


# ===========================================================================
# P2-04: Two OS Processes Competing for Tight Global Budget (Windows spawn)
# ===========================================================================
def test_p2_04_two_processes_global_budget_atomic_no_over_reservation(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_04_mp"
    UnifiedBalanceClosedLoop(work_dir=work_dir)  # seed baseline once

    # L3_FLAGSHIP with max_completion_tokens=1000 reserves ~ $0.078 -> global limit $0.10 allows ONLY 1!
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    p1 = ctx.Process(target=_mp_global_budget_worker, args=(str(work_dir), "req_mp_b1", 0.10, 1000, q))
    p2 = ctx.Process(target=_mp_global_budget_worker, args=(str(work_dir), "req_mp_b2", 0.10, 1000, q))
    p1.start()
    p2.start()
    p1.join(timeout=30)
    p2.join(timeout=30)
    assert p1.exitcode == 0 and p2.exitcode == 0

    results = [q.get(timeout=5), q.get(timeout=5)]
    total_provider_calls = sum(r["provider_calls"] for r in results)
    assert total_provider_calls == 1, f"Global budget over-reserved! results={results}"

    store = SQLiteHarnessStateStore(work_dir / "unified_loop_state.sqlite3")
    gsum = store.get_scope_budget_summary("global:default", "SIMULATED")
    assert gsum["committed_usd"] <= 0.10 + 1e-9


# ===========================================================================
# P2-05: Multi-threaded Same request_id Never Double-Reserves
# ===========================================================================
def test_p2_05_multithreaded_same_request_id_single_reservation(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_05_mt"
    UnifiedBalanceClosedLoop(work_dir=work_dir)
    prov1 = RecordingBalanceProvider(delay_sec=0.15)
    prov2 = RecordingBalanceProvider(delay_sec=0.15)
    outcomes: list[dict[str, Any]] = []
    lock = threading.Lock()

    def _run(p: RecordingBalanceProvider) -> None:
        loop = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=p)
        try:
            r = loop.execute(_make_req("req_mt_05"), approval_callback=_approve_all)
            with lock:
                outcomes.append({"ok": True, "status": r.status, "calls": p.call_count})
        except Exception as exc:
            with lock:
                outcomes.append({"ok": False, "error": type(exc).__name__, "calls": p.call_count})

    t1 = threading.Thread(target=_run, args=(prov1,))
    t2 = threading.Thread(target=_run, args=(prov2,))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert prov1.call_count + prov2.call_count == 1
    store = SQLiteHarnessStateStore(work_dir / "unified_loop_state.sqlite3")
    assert len(store.list_budget_reservations("req_mt_05")) == 1


# ===========================================================================
# P2-06: Deterministic Pre-Dispatch / HTTP 401 Client Rejection -> RELEASED
# ===========================================================================
def test_p2_06_deterministic_non_billing_client_error_releases_budget(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    req_obj = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    resp_401 = httpx.Response(401, request=req_obj)
    err_401 = httpx.HTTPStatusError("Unauthorized", request=req_obj, response=resp_401)
    prov = RecordingBalanceProvider(scripted_responses=[err_401])

    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p2_06", provider=prov)
    res = loop.execute(_make_req("req_p2_06"), approval_callback=_approve_all)

    assert res.status == "FAILED_LLM"
    reservations = loop.state_store.list_budget_reservations("req_p2_06")
    assert len(reservations) == 1
    assert reservations[0]["status"] == "RELEASED"
    assert reservations[0]["http_status"] == 401
    summary = loop.state_store.get_scope_budget_summary("task:req_p2_06", "SIMULATED")
    assert summary["committed_usd"] == 0.0


# ===========================================================================
# P2-07: Timeout / Connection Reset / HTTP 500 -> BILLING_UNKNOWN_HELD
# ===========================================================================
def test_p2_07_timeout_or_5xx_holds_budget_as_unknown_and_blocks_retry(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    prov = RecordingBalanceProvider(scripted_responses=[TimeoutError("Upstream socket read timed out")])
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p2_07", provider=prov, max_completion_tokens=1024)
    res = loop.execute(_make_req("req_p2_07", max_attempts=3), approval_callback=_approve_all)

    assert res.status == "FAILED_LLM"
    assert prov.call_count == 1  # MUST NOT auto-retry Reflexion!
    reservations = loop.state_store.list_budget_reservations("req_p2_07")
    assert len(reservations) == 1
    r0 = reservations[0]
    assert r0["status"] == "BILLING_UNKNOWN_HELD"

    summary = loop.state_store.get_scope_budget_summary("task:req_p2_07", "SIMULATED")
    assert summary["committed_usd"] == pytest.approx(r0["reserved_usd"], abs=1e-7)
    assert summary["held_unknown_usd"] == pytest.approx(r0["reserved_usd"], abs=1e-7)

    # Re-entering with same request_id MUST raise BillingReconciliationRequiredError
    prov2 = RecordingBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p2_07", provider=prov2)
    with pytest.raises(BillingReconciliationRequiredError):
        loop2.execute(_make_req("req_p2_07"), approval_callback=_approve_all, allow_retry_failed=True)
    assert prov2.call_count == 0


# ===========================================================================
# P2-08: 200 Response Missing `usage` -> BILLING_UNKNOWN_HELD (NEVER $0.00!)
# ===========================================================================
def test_p2_08_missing_provider_usage_held_unknown_never_zero_settled(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    prov = RecordingBalanceProvider(scripted_responses=[{"content": "{}"}])  # Missing prompt/completion_tokens
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "p2_08", provider=prov)
    res = loop.execute(_make_req("req_p2_08"), approval_callback=_approve_all)

    assert res.status == "FAILED_BUDGET_UNKNOWN"
    assert prov.call_count == 1
    reservations = loop.state_store.list_budget_reservations("req_p2_08")
    assert len(reservations) == 1
    assert reservations[0]["status"] == "BILLING_UNKNOWN_HELD"
    assert reservations[0]["error_code"] == "MISSING_PROVIDER_USAGE"
    assert reservations[0]["actual_usd"] is None
    summary = loop.state_store.get_scope_budget_summary("task:req_p2_08", "SIMULATED")
    assert summary["committed_usd"] == pytest.approx(reservations[0]["reserved_usd"], abs=1e-7)


# ===========================================================================
# P2-09: actual_usd > reserved_usd Overrun Recorded Truthfully & Blocks Attempt 2
# ===========================================================================
def test_p2_09_actual_overrun_recorded_truthfully_and_blocks_next_reflexion(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    # Attempt 1 returns invalid JSON with huge thinking tokens (15k in, 8k out on L3 -> $0.825 > $0.50 limit!)
    prov = RecordingBalanceProvider(
        scripted_responses=[
            {"content": "invalid json {{{", "prompt_tokens": 15_000, "completion_tokens": 8_000},
            {"content": "{}", "prompt_tokens": 100, "completion_tokens": 100},
        ]
    )
    loop = UnifiedBalanceClosedLoop(
        work_dir=tmp_path / "p2_09",
        provider=prov,
        max_task_cost_usd=0.50,
        max_completion_tokens=2048,  # L3 reserve ~ $0.16 <= $0.50, so attempt 1 executes and overruns!
    )
    res = loop.execute(_make_req("req_p2_09", tier_override="L3_FLAGSHIP", max_attempts=3), approval_callback=_approve_all)

    assert res.status == "FAILED_BUDGET"
    assert prov.call_count == 1, "Attempt 2 MUST be blocked after overrun exceeds task budget!"
    reservations = loop.state_store.list_budget_reservations("req_p2_09")
    assert len(reservations) == 1
    assert reservations[0]["status"] == "SETTLED"
    assert reservations[0]["actual_usd"] == pytest.approx(0.825, abs=1e-5)
    assert reservations[0]["actual_usd"] > reservations[0]["reserved_usd"]
    audits = loop.state_store.get_audit_entries("req_p2_09")
    assert any("BUDGET_OVERRUN_SETTLED" in a["reason"] or "BUDGET_OVERRUN_SETTLED" in a["to_status"] for a in audits)


# ===========================================================================
# P2-10: Real Process Hard Exit (os._exit) After Reserve -> Orphan Frozen to BILLING_UNKNOWN_HELD
# ===========================================================================
def test_p2_10_real_process_hard_exit_after_reserve_freezes_orphan_to_unknown_held(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_10_crash"
    UnifiedBalanceClosedLoop(work_dir=work_dir)

    ctx = multiprocessing.get_context("spawn")
    proc = ctx.Process(target=_mp_reserve_then_hard_exit_worker, args=(str(work_dir), "req_p2_10"))
    proc.start()
    proc.join(timeout=20)
    assert proc.exitcode == 99

    time.sleep(0.05)  # allow 0.01s lease to expire
    prov2 = RecordingBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=prov2)

    with pytest.raises(BillingReconciliationRequiredError):
        loop2.execute(_make_req("req_p2_10"), approval_callback=_approve_all)

    assert prov2.call_count == 0
    reservations = loop2.state_store.list_budget_reservations("req_p2_10")
    assert len(reservations) == 1
    assert reservations[0]["status"] == "BILLING_UNKNOWN_HELD"
    summary = loop2.state_store.get_scope_budget_summary("task:req_p2_10", "SIMULATED")
    assert summary["committed_usd"] == pytest.approx(reservations[0]["reserved_usd"], abs=1e-7)


# ===========================================================================
# P2-11: Crash After Response Before Settle -> BILLING_UNKNOWN_HELD -> Reconcile Settled
# ===========================================================================
def test_p2_11_crash_after_response_before_settle_reconciles_cleanly(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_11"
    prov1 = RecordingBalanceProvider(prompt_tokens=400, completion_tokens=150)
    loop1 = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=prov1, lease_ttl_seconds=0.01, max_completion_tokens=2048)

    def _crash_before_settle(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_provider_response_before_settle_commit":
            raise SimulatedCrashError("CRASH_BEFORE_SETTLE_COMMIT")

    with pytest.raises(SimulatedCrashError):
        loop1.execute(_make_req("req_p2_11"), approval_callback=_approve_all, fault_injector=_crash_before_settle)

    time.sleep(0.05)
    prov2 = RecordingBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.DEAD, "confirmed exited"),
    )
    with pytest.raises(BillingReconciliationRequiredError):
        loop2.execute(_make_req("req_p2_11"), approval_callback=_approve_all)
    assert prov2.call_count == 0

    r0 = loop2.state_store.list_budget_reservations("req_p2_11")[0]
    assert r0["status"] == "BILLING_UNKNOWN_HELD"

    reconciled = loop2.reconcile_billing(
        r0["reservation_id"],
        operator="finops-alice",
        decision="SETTLED",
        actual_usd=0.00012,
        notes="Confirmed via DashScope billing export",
        evidence_ref="dashscope_bill_20261225_001",
    )
    assert reconciled["status"] == "RECONCILED_SETTLED"
    assert reconciled["actual_usd"] == pytest.approx(0.00012, abs=1e-7)
    summary = loop2.state_store.get_scope_budget_summary("task:req_p2_11", "SIMULATED")
    assert summary["committed_usd"] == pytest.approx(0.00012, abs=1e-7)


# ===========================================================================
# P2-12: Independent reconcile_billing Legal & Illegal Boundaries
# ===========================================================================
def test_p2_12_reconcile_billing_boundaries_and_release(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_12"
    prov = RecordingBalanceProvider(scripted_responses=[TimeoutError("timeout")])
    loop = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=prov)
    loop.execute(_make_req("req_p2_12"), approval_callback=_approve_all)
    res_id = loop.state_store.list_budget_reservations("req_p2_12")[0]["reservation_id"]

    # Missing operator / evidence_ref -> ValueError
    with pytest.raises(ValueError):
        loop.reconcile_billing(res_id, operator="", decision="RELEASED", evidence_ref="ticket-1")
    with pytest.raises(ValueError):
        loop.reconcile_billing(res_id, operator="ops", decision="RELEASED", evidence_ref="")
    # SETTLED without actual_usd -> ValueError
    with pytest.raises(ValueError):
        loop.reconcile_billing(res_id, operator="ops", decision="SETTLED", actual_usd=None, evidence_ref="ticket-1")

    # Legal RECONCILED_RELEASED frees held budget
    out = loop.reconcile_billing(
        res_id,
        operator="finops-bob",
        decision="RELEASED",
        notes="Confirmed provider never received request",
        evidence_ref="provider_log_empty_002",
    )
    assert out["status"] == "RECONCILED_RELEASED"
    assert loop.state_store.get_scope_budget_summary("task:req_p2_12", "SIMULATED")["committed_usd"] == 0.0

    # Re-reconciling terminal reservation -> IllegalStateTransitionError
    with pytest.raises(IllegalStateTransitionError):
        loop.reconcile_billing(res_id, operator="finops-bob", decision="RELEASED", evidence_ref="dup")


# ===========================================================================
# P2-13: Finding C-05 — Expired Lease During Slow LLM Call Cannot Be Preempted
# ===========================================================================
def test_p2_13_c05_slow_llm_expired_lease_blocks_preemption(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"
    work_dir = tmp_path / "p2_13_c05"
    in_llm = threading.Event()
    allow_return = threading.Event()

    prov1 = RecordingBalanceProvider()
    loop1 = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=prov1, lease_ttl_seconds=0.02)

    def _hold_in_llm(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_budget_reserve_before_provider_call":
            # Force lease to look expired immediately while executor 1 is ALIVE inside LLM call
            with loop1.state_store.transaction() as conn:
                conn.execute(
                    "UPDATE execution_leases SET lease_expires_at = '2020-01-01T00:00:00Z' WHERE request_id = ?",
                    ("req_p2_13",),
                )
            in_llm.set()
            assert allow_return.wait(timeout=10.0)

    res1: list[Any] = []
    t1 = threading.Thread(target=lambda: res1.append(loop1.execute(_make_req("req_p2_13"), approval_callback=_approve_all, fault_injector=_hold_in_llm)))
    t1.start()
    assert in_llm.wait(timeout=10.0)

    # Contender arrives while lease expired, but owner is ALIVE -> MUST raise ExecutionInProgressError (0 calls)
    prov2 = RecordingBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.ALIVE, "still running"),
    )
    with pytest.raises(ExecutionInProgressError):
        loop2.execute(_make_req("req_p2_13"), approval_callback=_approve_all)
    assert prov2.call_count == 0

    allow_return.set()
    t1.join(timeout=10.0)
    assert len(res1) == 1 and res1[0].status == "PUBLISHED_VERIFIED"


# ===========================================================================
# P2-14: Finding C-01 (Trace-after-Commit Isolation) & C-03 (Unverified Lease Audit Persisted)
# ===========================================================================
def test_p2_14_c01_trace_io_isolation_and_c03_audit_not_rolled_back(tmp_path: Path) -> None:
    assert PHASE2_BUDGET_AVAILABLE, "Phase 2 budget governance not implemented yet"

    # Part A (C-01): OSError during trace write MUST NOT mask or roll back committed SQLite SUCCEEDED & SETTLED
    work_a = tmp_path / "p2_14_c01"
    loop_a = UnifiedBalanceClosedLoop(work_dir=work_a, provider=RecordingBalanceProvider())

    def _fail_trace(point: str, _ctx: dict[str, Any]) -> None:
        if point == "before_trace_write_io_error":
            raise OSError("Simulated disk full while writing trace JSON")

    res_a = loop_a.execute(_make_req("req_p2_14_c01"), approval_callback=_approve_all, fault_injector=_fail_trace)
    assert res_a.status == "PUBLISHED_VERIFIED"
    assert loop_a.state_store.get_request("req_p2_14_c01")["status"] == RequestState.SUCCEEDED
    assert loop_a.state_store.list_budget_reservations("req_p2_14_c01")[0]["status"] == "SETTLED"

    # Part B (C-03): Missing lease metadata raises ExecutionBlockedUnverifiedError AND preserves audit in SQLite
    work_b = tmp_path / "p2_14_c03"
    loop_b = UnifiedBalanceClosedLoop(work_dir=work_b, provider=RecordingBalanceProvider())
    with loop_b.state_store.transaction() as conn:
        conn.execute(
            """
            INSERT INTO requests (request_id, payload_sha256, status, created_at_utc, updated_at_utc)
            VALUES (?, ?, 'IN_PROGRESS', '2026-12-25T00:00:00Z', '2026-12-25T00:00:00Z')
            """,
            ("req_p2_14_c03", loop_b._compute_payload_sha(_make_req("req_p2_14_c03"))),
        )
    # No row in execution_leases -> triggers C-03 missing-lease branch
    with pytest.raises(ExecutionBlockedUnverifiedError):
        loop_b.execute(_make_req("req_p2_14_c03"), approval_callback=_approve_all)

    audits_b = loop_b.state_store.get_audit_entries("req_p2_14_c03")
    assert any(a["entity_type"] == "LEASE" and "missing" in a["reason"].lower() for a in audits_b), (
        f"C-03 audit record was rolled back and lost! audits={audits_b}"
    )
