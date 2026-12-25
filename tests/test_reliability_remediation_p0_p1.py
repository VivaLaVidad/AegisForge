"""Phase 1 P0 Reliability Remediation Test Matrix (P1-01 .. P1-20 + CLI Safety).

Tests UNKNOWN state-machine protection, execution lease concurrency safety,
deterministic Release idempotency (RT-08), physical-evidence reconciliation,
SQLite ACID crash/corruption safety, and real multi-process contention.

Written BEFORE Phase 1 production edits to demonstrate authentic red-phase failures
against the pre-remediation implementation, then verified 100% green post-fix.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager
from apps.forge_harness.hitl_gates import (
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    HITLGateController,
    ReconciliationRequiredError,
    UNKNOWN_PENDING_RECONCILIATION,
)
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    UnifiedBalanceClosedLoop,
)

# Optional Phase 1 symbols resolved gracefully so red-phase tests execute behavioral
# checks against the old code instead of aborting collection with ImportError.
try:
    from apps.forge_harness.state_store import (
        ExecutionBlockedUnverifiedError,
        ExecutionInProgressError,
        IdempotencyPayloadConflictError,
        IllegalStateTransitionError,
        ProcessProbeStatus,
        RequestState,
        SQLiteHarnessStateStore,
        StateStoreCorruptionError,
    )
    PHASE1_STORE_AVAILABLE = True
except ImportError:  # pragma: no cover - red phase before state_store.py exists
    PHASE1_STORE_AVAILABLE = False
    ExecutionBlockedUnverifiedError = RuntimeError  # type: ignore[misc,assignment]
    ExecutionInProgressError = RuntimeError  # type: ignore[misc,assignment]
    IdempotencyPayloadConflictError = RuntimeError  # type: ignore[misc,assignment]
    IllegalStateTransitionError = RuntimeError  # type: ignore[misc,assignment]
    StateStoreCorruptionError = RuntimeError  # type: ignore[misc,assignment]
    ProcessProbeStatus = None  # type: ignore[assignment]
    RequestState = None  # type: ignore[assignment]
    SQLiteHarnessStateStore = None  # type: ignore[assignment]


class SimulatedCrashError(RuntimeError):
    """Injected deterministic process-crash exception at a controlled fault point."""


class CountingReleaseManager(ContentReleaseManager):
    """Test wrapper around ContentReleaseManager that counts real publish_release() invocations."""

    def __init__(self, releases_root: Path, counter: dict[str, int], *, publish_delay_sec: float = 0.0) -> None:
        super().__init__(releases_root)
        self._counter = counter
        self._publish_delay_sec = publish_delay_sec

    def publish_release(self, release_id: str, **kwargs: Any) -> Any:
        # Exclude baseline seed from candidate publish counts
        if release_id != UnifiedBalanceClosedLoop.BASELINE_RELEASE_ID:
            self._counter["publish_calls"] = self._counter.get("publish_calls", 0) + 1
            if self._publish_delay_sec > 0:
                time.sleep(self._publish_delay_sec)
        return super().publish_release(release_id, **kwargs)


def _approve_all(_task_id: str, _gate: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
    return ("APPROVE", "phase1-reviewer", "Explicit test approval")


def _make_req(request_id: str, intent: str = "Stabilize ClockShield 7->8") -> BalanceLoopRequest:
    return BalanceLoopRequest(
        request_id=request_id,
        designer_intent=intent,
        telemetry_summary={"basic_win_rate": 0.28, "expert_win_rate": 0.84},
        crn_seeds=6,
    )


def _count_candidate_publishes_in_audit(work_dir: Path) -> list[dict[str, Any]]:
    audit_path = work_dir / "sandbox_releases" / "release_audit.jsonl"
    if not audit_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("action") == "PUBLISH" and obj.get("release_id") != UnifiedBalanceClosedLoop.BASELINE_RELEASE_ID:
            entries.append(obj)
    return entries


# ---------------------------------------------------------------------------
# Multiprocessing workers (module top-level for Windows spawn picklability)
# ---------------------------------------------------------------------------
def _mp_execute_worker(work_dir_str: str, request_id: str, delay_sec: float, result_queue: Any) -> None:
    work_dir = Path(work_dir_str)
    counter: dict[str, int] = {"publish_calls": 0}
    provider = FakeDeterministicBalanceProvider()

    def _factory(root: Path) -> ContentReleaseManager:
        return CountingReleaseManager(root, counter, publish_delay_sec=delay_sec)

    try:
        loop = UnifiedBalanceClosedLoop(
            work_dir=work_dir,
            provider=provider,
            release_manager_factory=_factory,
            lease_ttl_seconds=30.0,
        )
        res = loop.execute(_make_req(request_id), approval_callback=_approve_all)
        result_queue.put({
            "pid": os.getpid(),
            "ok": True,
            "status": res.status,
            "request_state": getattr(res, "request_state", None),
            "idempotent_replay": res.idempotent_replay,
            "provider_calls": provider.call_count,
            "publish_calls": counter["publish_calls"],
            "candidate_release_id": res.candidate_release_id,
            "release_idempotency_key": getattr(res, "release_idempotency_key", None),
        })
    except Exception as exc:
        result_queue.put({
            "pid": os.getpid(),
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "provider_calls": provider.call_count,
            "publish_calls": counter["publish_calls"],
        })


def _mp_abort_before_commit_worker(db_path_str: str, request_id: str) -> None:
    """Open an uncommitted BEGIN IMMEDIATE write transaction and hard-exit via os._exit."""
    conn = sqlite3.connect(db_path_str, timeout=5.0, isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        """
        INSERT INTO requests (
            request_id, payload_sha256, status, created_at_utc, updated_at_utc
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (request_id, "a" * 64, "RECEIVED", "2026-12-25T00:00:00Z", "2026-12-25T00:00:00Z"),
    )
    # Intentionally crash process BEFORE COMMIT
    os._exit(99)


# ===========================================================================
# P1-01 .. P1-03: UNKNOWN protection across execute(), request_gate(), approve()
# ===========================================================================
def test_p1_01_unknown_blocks_execute_without_calling_provider_or_publish(tmp_path: Path) -> None:
    work_dir = tmp_path / "p1_01"
    counter: dict[str, int] = {"publish_calls": 0}
    provider1 = FakeDeterministicBalanceProvider()
    loop1 = UnifiedBalanceClosedLoop(work_dir=work_dir, provider=provider1)
    req = _make_req("req_p1_01")

    crashed = loop1.execute(req, approval_callback=_approve_all, inject_crash_after_approval=True)
    assert crashed.status == UNKNOWN_PENDING_RECONCILIATION or crashed.status == "UNKNOWN_CRASH_PENDING_RECONCILIATION"

    # Simulate fresh process restart and re-invoke full loop.execute(req)
    provider2 = FakeDeterministicBalanceProvider()
    kwargs: dict[str, Any] = {"work_dir": work_dir, "provider": provider2}
    if PHASE1_STORE_AVAILABLE:
        kwargs["release_manager_factory"] = lambda root: CountingReleaseManager(root, counter)
    loop2 = UnifiedBalanceClosedLoop(**kwargs)

    with pytest.raises(ReconciliationRequiredError):
        loop2.execute(req, approval_callback=_approve_all)

    assert provider2.call_count == 0, "Provider MUST NOT be called when request is in UNKNOWN"
    assert counter["publish_calls"] == 0, "publish_release() MUST NOT be called when request is in UNKNOWN"
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 0
    if PHASE1_STORE_AVAILABLE:
        rec = loop2.state_store.get_request("req_p1_01")
        assert rec is not None and rec["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION
        gate_rec = loop2.hitl.get_gate_record("req_p1_01", GATE_3_RELEASE_PUBLISH)
        assert gate_rec is not None and gate_rec["status"] == UNKNOWN_PENDING_RECONCILIATION


def test_p1_02_unknown_blocks_request_gate_overwrite(tmp_path: Path) -> None:
    ckpt = tmp_path / "hitl.json"
    ctrl = HITLGateController(checkpoint_path=ckpt)
    ctrl.request_gate("req_p1_02", GATE_3_RELEASE_PUBLISH, summary="Patch")
    ctrl.approve("req_p1_02", GATE_3_RELEASE_PUBLISH, reviewer="lead", notes="OK")
    ctrl.mark_execution_started("req_p1_02", GATE_3_RELEASE_PUBLISH, execution_id="exec_1")
    ctrl.mark_unknown_crash("req_p1_02", GATE_3_RELEASE_PUBLISH, error_detail="crashed")

    with pytest.raises(ReconciliationRequiredError):
        ctrl.request_gate("req_p1_02", GATE_3_RELEASE_PUBLISH, summary="Overwrite attempt")

    reloaded = HITLGateController(checkpoint_path=ckpt)
    rec = reloaded.get_gate_record("req_p1_02", GATE_3_RELEASE_PUBLISH)
    assert rec is not None and rec["status"] == UNKNOWN_PENDING_RECONCILIATION


def test_p1_03_unknown_blocks_approve_overwrite(tmp_path: Path) -> None:
    ckpt = tmp_path / "hitl.json"
    ctrl = HITLGateController(checkpoint_path=ckpt)
    ctrl.request_gate("req_p1_03", GATE_3_RELEASE_PUBLISH, summary="Patch")
    ctrl.approve("req_p1_03", GATE_3_RELEASE_PUBLISH, reviewer="lead", notes="OK")
    ctrl.mark_execution_started("req_p1_03", GATE_3_RELEASE_PUBLISH, execution_id="exec_1")
    ctrl.mark_unknown_crash("req_p1_03", GATE_3_RELEASE_PUBLISH, error_detail="crashed")

    with pytest.raises(ReconciliationRequiredError):
        ctrl.approve("req_p1_03", GATE_3_RELEASE_PUBLISH, reviewer="lead2", notes="Try re-approve")

    reloaded = HITLGateController(checkpoint_path=ckpt)
    rec = reloaded.get_gate_record("req_p1_03", GATE_3_RELEASE_PUBLISH)
    assert rec is not None and rec["status"] == UNKNOWN_PENDING_RECONCILIATION


# ===========================================================================
# P1-04 .. P1-06: Active IN_PROGRESS vs Confirmed Dead vs Unverified Owner
# ===========================================================================
def test_p1_04_active_execution_rejects_concurrent_duplicate_without_polluting_to_unknown(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_04"
    req = _make_req("req_p1_04")
    in_publish = threading.Event()
    allow_finish = threading.Event()
    counter1: dict[str, int] = {"publish_calls": 0}
    counter2: dict[str, int] = {"publish_calls": 0}
    prov1 = FakeDeterministicBalanceProvider()
    prov2 = FakeDeterministicBalanceProvider()

    def _fault_hold(point: str, _ctx: dict[str, Any]) -> None:
        if point == "before_publish_call":
            in_publish.set()
            assert allow_finish.wait(timeout=10.0)

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov1,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter1),
        lease_ttl_seconds=60.0,
    )
    res1_holder: list[Any] = []
    err1_holder: list[Exception] = []

    def _run1() -> None:
        try:
            res1_holder.append(loop1.execute(req, approval_callback=_approve_all, fault_injector=_fault_hold))
        except Exception as exc:  # pragma: no cover
            err1_holder.append(exc)

    t1 = threading.Thread(target=_run1)
    t1.start()
    assert in_publish.wait(timeout=10.0), "Executor 1 never reached IN_PROGRESS"

    # Second executor arrives while Executor 1 holds an ACTIVE lease
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter2),
        lease_ttl_seconds=60.0,
    )
    with pytest.raises(ExecutionInProgressError):
        loop2.execute(req, approval_callback=_approve_all)

    # Confirm Executor 1's state was NOT polluted to UNKNOWN and Executor 2 caused 0 side effects
    mid_rec = loop1.state_store.get_request("req_p1_04")
    assert mid_rec is not None and mid_rec["status"] == RequestState.IN_PROGRESS
    assert prov2.call_count == 0
    assert counter2["publish_calls"] == 0

    allow_finish.set()
    t1.join(timeout=10.0)
    assert not err1_holder
    assert len(res1_holder) == 1 and res1_holder[0].request_state == RequestState.SUCCEEDED
    assert loop1.state_store.get_request("req_p1_04")["status"] == RequestState.SUCCEEDED
    assert counter1["publish_calls"] == 1
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 1


def test_p1_05_confirmed_dead_executor_transitions_in_progress_to_unknown(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_05"
    req = _make_req("req_p1_05")
    counter: dict[str, int] = {"publish_calls": 0}
    prov1 = FakeDeterministicBalanceProvider()

    def _crash_before_publish(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_publish_intent_commit":
            raise SimulatedCrashError("CRASH_AFTER_INTENT_COMMIT")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov1,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop1.execute(req, approval_callback=_approve_all, fault_injector=_crash_before_publish)

    # Leave persisted status as IN_PROGRESS and wait for lease expiration
    assert loop1.state_store.get_request("req_p1_05")["status"] == RequestState.IN_PROGRESS
    time.sleep(0.05)

    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.DEAD, "Confirmed exited"),
    )
    with pytest.raises(ReconciliationRequiredError):
        loop2.execute(req, approval_callback=_approve_all)

    assert prov2.call_count == 0
    assert counter["publish_calls"] == 0
    assert loop2.state_store.get_request("req_p1_05")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION
    assert loop2.hitl.get_gate_record("req_p1_05", GATE_3_RELEASE_PUBLISH)["status"] == UNKNOWN_PENDING_RECONCILIATION
    audits = loop2.state_store.get_audit_entries("req_p1_05")
    assert any(a["to_status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION for a in audits)


def test_p1_06_unverified_executor_stays_blocked_without_republish_or_false_death(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_06"
    req = _make_req("req_p1_06")
    counter: dict[str, int] = {"publish_calls": 0}

    def _crash_after_intent(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_publish_intent_commit":
            raise SimulatedCrashError("CRASH_AFTER_INTENT")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop1.execute(req, approval_callback=_approve_all, fault_injector=_crash_after_intent)
    time.sleep(0.05)

    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.UNKNOWN, "Insufficient OS permission to verify owner"),
    )
    with pytest.raises(ExecutionBlockedUnverifiedError):
        loop2.execute(req, approval_callback=_approve_all)

    assert prov2.call_count == 0
    assert counter["publish_calls"] == 0
    # Must remain IN_PROGRESS (conservative block; NOT falsely declared dead / NOT released)
    assert loop2.state_store.get_request("req_p1_06")["status"] == RequestState.IN_PROGRESS
    lease = loop2.state_store.get_lease("req_p1_06")
    assert lease is not None and lease["lease_status"] == "EXPIRED_UNVERIFIED"


# ===========================================================================
# P1-07 .. P1-08: Idempotent Replay vs Conflicting Payload Rejection
# ===========================================================================
def test_p1_07_same_request_id_same_payload_idempotent_replay(tmp_path: Path) -> None:
    work_dir = tmp_path / "p1_07"
    counter: dict[str, int] = {"publish_calls": 0}
    prov = FakeDeterministicBalanceProvider()
    kwargs: dict[str, Any] = {"work_dir": work_dir, "provider": prov}
    if PHASE1_STORE_AVAILABLE:
        kwargs["release_manager_factory"] = lambda r: CountingReleaseManager(r, counter)
    loop = UnifiedBalanceClosedLoop(**kwargs)
    req = _make_req("req_p1_07")

    r1 = loop.execute(req, approval_callback=_approve_all)
    r2 = loop.execute(req, approval_callback=_approve_all)

    assert r1.status in {"SUCCEEDED", "PUBLISHED_VERIFIED"}
    assert r2.status == "IDEMPOTENT_REPLAY"
    assert r2.idempotent_replay is True
    assert r2.candidate_release_id == r1.candidate_release_id
    assert prov.call_count == 1
    if PHASE1_STORE_AVAILABLE:
        assert counter["publish_calls"] == 1
        assert getattr(r1, "release_idempotency_key", None) is not None
        assert getattr(r2, "release_idempotency_key", None) == getattr(r1, "release_idempotency_key", None)


def test_p1_08_same_request_id_different_payload_raises_conflict(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_08"
    counter: dict[str, int] = {"publish_calls": 0}
    prov = FakeDeterministicBalanceProvider()
    loop = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
    )

    req_a = _make_req("req_p1_08", intent="Stabilize ClockShield 7->8")
    req_b = _make_req("req_p1_08", intent="COMPLETELY DIFFERENT INTENT: nerf Boss HP")

    r1 = loop.execute(req_a, approval_callback=_approve_all)
    assert r1.request_state == RequestState.SUCCEEDED
    assert loop.state_store.get_request("req_p1_08")["status"] == RequestState.SUCCEEDED
    with pytest.raises(IdempotencyPayloadConflictError):
        loop.execute(req_b, approval_callback=_approve_all)

    assert prov.call_count == 1
    assert counter["publish_calls"] == 1


# ===========================================================================
# P1-09 .. P1-11: Crash Injection at Before/During/After publish_release (RT-08)
# ===========================================================================
def test_p1_09_crash_before_publish_call_no_duplicate_on_restart(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_09"
    req = _make_req("req_p1_09")
    counter: dict[str, int] = {"publish_calls": 0}

    def _crash(point: str, _ctx: dict[str, Any]) -> None:
        if point == "before_publish_call":
            raise SimulatedCrashError("CRASH_BEFORE_PUBLISH_CALL")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop1.execute(req, approval_callback=_approve_all, fault_injector=_crash)

    assert counter["publish_calls"] == 0
    assert loop1.state_store.get_request("req_p1_09")["status"] == RequestState.IN_PROGRESS
    time.sleep(0.05)

    # Restart: dead owner transitions IN_PROGRESS -> UNKNOWN and blocks ordinary execute()
    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.DEAD, "dead"),
    )
    with pytest.raises(ReconciliationRequiredError):
        loop2.execute(req, approval_callback=_approve_all)
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 0
    assert loop2.state_store.get_request("req_p1_09")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION


def test_p1_10_crash_during_publish_no_blind_republish_on_restart(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_10"
    req = _make_req("req_p1_10")
    counter: dict[str, int] = {"publish_calls": 0}

    def _crash(point: str, _ctx: dict[str, Any]) -> None:
        if point == "during_publish":
            raise SimulatedCrashError("CRASH_DURING_ATOMIC_POINTER_SWAP")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop1.execute(req, approval_callback=_approve_all, fault_injector=_crash)

    assert counter["publish_calls"] == 1
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 0
    assert loop1.state_store.get_request("req_p1_10")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION

    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
    )
    with pytest.raises(ReconciliationRequiredError):
        loop2.execute(req, approval_callback=_approve_all)
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 1


def test_p1_11_rt08_crash_after_publish_before_sqlite_commit_reconciles_without_republish(tmp_path: Path) -> None:
    """RT-08 flagship scenario: publish_release() SUCCEEDED on disk, then process crashes BEFORE
    SQLite commits SUCCEEDED. On restart: execute() transitions to UNKNOWN (0 duplicate publish);
    independent reconcile() verifies physical SHA-256 + audit evidence -> RECONCILED_SUCCEEDED;
    subsequent execute() replays without calling publish_release() a second time.
    """
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_11_rt08"
    req = _make_req("req_p1_11_rt08")
    counter: dict[str, int] = {"publish_calls": 0}

    def _crash_after_publish(point: str, _ctx: dict[str, Any]) -> None:
        if point == "before_success_state_commit":
            raise SimulatedCrashError("CRASH_AFTER_PUBLISH_BEFORE_SQLITE_SUCCEEDED")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop1.execute(req, approval_callback=_approve_all, fault_injector=_crash_after_publish)

    # Disk publish happened ONCE, but SQLite still says IN_PROGRESS!
    assert counter["publish_calls"] == 1
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 1
    req_row = loop1.state_store.get_request("req_p1_11_rt08")
    assert req_row is not None and req_row["status"] == RequestState.IN_PROGRESS
    expected_cand_id = req_row["candidate_release_id"]
    expected_idem_key = req_row["release_idempotency_key"]
    time.sleep(0.05)

    # Restart: ordinary execute() sees expired dead owner -> transitions to UNKNOWN, NEVER republishes
    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.DEAD, "confirmed exited"),
    )
    with pytest.raises(ReconciliationRequiredError):
        loop2.execute(req, approval_callback=_approve_all)
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 1
    assert loop2.state_store.get_request("req_p1_11_rt08")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION

    # Independent reconcile() inspects physical files -> RECONCILED_SUCCEEDED
    rec = loop2.reconcile("req_p1_11_rt08", operator="sre-alice", notes="Verified post-crash publish on disk")
    assert rec.outcome == "RECONCILED_SUCCEEDED"
    assert rec.new_status == RequestState.RECONCILED_SUCCEEDED
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 1
    assert loop2.state_store.get_request("req_p1_11_rt08")["status"] == RequestState.RECONCILED_SUCCEEDED
    assert loop2.hitl.get_gate_record("req_p1_11_rt08", GATE_3_RELEASE_PUBLISH)["status"] == "RECONCILED_SUCCEEDED"

    # Subsequent execute() with same request_id + same payload -> idempotent replay, ZERO duplicate publish
    r_after = loop2.execute(req, approval_callback=_approve_all)
    assert r_after.status == "IDEMPOTENT_REPLAY"
    assert r_after.candidate_release_id == expected_cand_id
    assert r_after.release_idempotency_key == expected_idem_key
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 1


# ===========================================================================
# P1-12 .. P1-15: Independent Reconciliation (Success / Insufficient / Conflict / Un-published)
# ===========================================================================
def _setup_unknown_after_publish(tmp_path: Path, req_id: str, *, crash_point: str) -> tuple[Path, UnifiedBalanceClosedLoop, dict[str, int]]:
    work_dir = tmp_path / req_id
    counter: dict[str, int] = {"publish_calls": 0}
    loop = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        lease_ttl_seconds=0.01,
    )
    with pytest.raises(SimulatedCrashError):
        loop.execute(
            _make_req(req_id),
            approval_callback=_approve_all,
            fault_injector=lambda p, _c: (_ for _ in ()).throw(SimulatedCrashError(p)) if p == crash_point else None,
        )
    time.sleep(0.05)
    loop_restarted = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
        process_probe=lambda _pid, _ct: (ProcessProbeStatus.DEAD, "dead"),
    )
    if loop_restarted.state_store.get_request(req_id)["status"] != RequestState.UNKNOWN_PENDING_RECONCILIATION:
        with pytest.raises(ReconciliationRequiredError):
            loop_restarted.execute(_make_req(req_id), approval_callback=_approve_all)
    return work_dir, loop_restarted, counter


def test_p1_12_reconcile_complete_evidence_succeeds(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    _wd, loop, counter = _setup_unknown_after_publish(tmp_path, "req_p1_12", crash_point="after_publish_side_effect")
    assert counter["publish_calls"] == 1

    rec = loop.reconcile("req_p1_12", operator="ops-bob", notes="Full evidence check")
    assert rec.outcome == "RECONCILED_SUCCEEDED"
    assert rec.new_status == RequestState.RECONCILED_SUCCEEDED
    assert rec.evidence["pointer_matches_candidate"] is True
    assert rec.evidence["manifest_sha256_verified"] is True
    assert rec.evidence["bundle_sha256_verified"] is True
    assert rec.evidence["audit_publish_verified"] is True
    assert counter["publish_calls"] == 1


def test_p1_13_reconcile_insufficient_evidence_stays_unknown(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir, loop, counter = _setup_unknown_after_publish(tmp_path, "req_p1_13", crash_point="after_publish_side_effect")
    # Delete release_audit.jsonl -> evidence is incomplete!
    (work_dir / "sandbox_releases" / "release_audit.jsonl").unlink()

    rec = loop.reconcile("req_p1_13", operator="ops-bob", notes="Missing audit log")
    assert rec.outcome == "RECONCILIATION_INCONCLUSIVE"
    assert rec.new_status == RequestState.UNKNOWN_PENDING_RECONCILIATION
    assert loop.state_store.get_request("req_p1_13")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION
    assert counter["publish_calls"] == 1


def test_p1_14_reconcile_conflicting_evidence_stays_unknown(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir, loop, counter = _setup_unknown_after_publish(tmp_path, "req_p1_14", crash_point="after_publish_side_effect")
    # Tamper active_release.json bundle_sha256 so pointer conflicts with snapshot
    ptr_path = work_dir / "sandbox_releases" / "active_release.json"
    ptr = json.loads(ptr_path.read_text(encoding="utf-8"))
    ptr["bundle_sha256"] = "0" * 64
    ptr_path.write_text(json.dumps(ptr, indent=2) + "\n", encoding="utf-8")

    rec = loop.reconcile("req_p1_14", operator="ops-bob", notes="Conflicting bundle hash")
    assert rec.outcome == "RECONCILIATION_INCONCLUSIVE"
    assert rec.new_status == RequestState.UNKNOWN_PENDING_RECONCILIATION
    assert loop.state_store.get_request("req_p1_14")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION
    assert counter["publish_calls"] == 1


def test_p1_15_reconcile_confirmed_unpublished_transitions_to_reconciled_failed(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    _wd, loop, counter = _setup_unknown_after_publish(tmp_path, "req_p1_15", crash_point="before_publish_call")
    assert counter["publish_calls"] == 0

    rec = loop.reconcile("req_p1_15", operator="ops-bob", notes="Confirmed crashed before publish")
    assert rec.outcome == "RECONCILED_FAILED"
    assert rec.new_status == RequestState.RECONCILED_FAILED
    assert loop.state_store.get_request("req_p1_15")["status"] == RequestState.RECONCILED_FAILED
    assert loop.hitl.get_gate_record("req_p1_15", GATE_3_RELEASE_PUBLISH)["status"] == "RECONCILED_FAILED"
    assert counter["publish_calls"] == 0


# ===========================================================================
# P1-16 .. P1-17: Real Multi-Process Contention (Windows spawn)
# ===========================================================================
def test_p1_16_two_processes_same_request_id_single_executor_wins(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_16_mp"
    # Pre-seed baseline once before spawning contenders
    UnifiedBalanceClosedLoop(work_dir=work_dir)

    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    p1 = ctx.Process(target=_mp_execute_worker, args=(str(work_dir), "req_mp_16", 0.35, q))
    p2 = ctx.Process(target=_mp_execute_worker, args=(str(work_dir), "req_mp_16", 0.35, q))
    p1.start()
    p2.start()
    p1.join(timeout=30)
    p2.join(timeout=30)
    assert p1.exitcode == 0 and p2.exitcode == 0

    results = [q.get(timeout=5), q.get(timeout=5)]
    succeeded = [r for r in results if r["ok"] and r.get("request_state") == RequestState.SUCCEEDED and not r["idempotent_replay"]]
    blocked_or_replayed = [
        r for r in results
        if (not r["ok"] and r["error_type"] in {"ExecutionInProgressError", "LockAcquisitionError"})
        or (r["ok"] and r["status"] == "IDEMPOTENT_REPLAY")
    ]
    assert len(succeeded) == 1, f"Expected exactly 1 winning executor, got: {results}"
    assert len(blocked_or_replayed) == 1, f"Expected second process blocked or replayed, got: {results}"
    assert sum(r["publish_calls"] for r in results) == 1
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 1


def test_p1_17_two_processes_same_idempotency_key_at_most_one_publish(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_17_mp"
    UnifiedBalanceClosedLoop(work_dir=work_dir)

    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    p1 = ctx.Process(target=_mp_execute_worker, args=(str(work_dir), "req_mp_17_idem", 0.25, q))
    p2 = ctx.Process(target=_mp_execute_worker, args=(str(work_dir), "req_mp_17_idem", 0.25, q))
    p1.start()
    time.sleep(0.05)
    p2.start()
    p1.join(timeout=30)
    p2.join(timeout=30)
    assert p1.exitcode == 0 and p2.exitcode == 0

    results = [q.get(timeout=5), q.get(timeout=5)]
    publishes = _count_candidate_publishes_in_audit(work_dir)
    assert len(publishes) == 1, f"Duplicate publish detected! audit={publishes}, results={results}"
    assert sum(r["publish_calls"] for r in results) == 1


# ===========================================================================
# P1-18 .. P1-20: Uncommitted Exit, Corrupted SQLite, Restart Idempotency
# ===========================================================================
def test_p1_18_process_exit_before_db_commit_leaves_no_partial_state(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    db_path = tmp_path / "p1_18.sqlite3"
    store = SQLiteHarnessStateStore(db_path)
    assert store.get_request("req_aborted_18") is None

    ctx = multiprocessing.get_context("spawn")
    proc = ctx.Process(target=_mp_abort_before_commit_worker, args=(str(db_path), "req_aborted_18"))
    proc.start()
    proc.join(timeout=15)
    assert proc.exitcode == 99

    reopened = SQLiteHarnessStateStore(db_path)
    assert reopened.get_request("req_aborted_18") is None


def test_p1_19_corrupted_sqlite_database_fails_explicitly_without_silent_recreate(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    db_path = tmp_path / "corrupt.sqlite3"
    db_path.write_bytes(b"NOT_A_VALID_SQLITE_DATABASE_HEADER_CORRUPTED_BYTES" * 16)
    size_before = db_path.stat().st_size

    with pytest.raises(StateStoreCorruptionError):
        SQLiteHarnessStateStore(db_path)

    # Must NOT have silently overwritten or deleted the corrupted DB file
    assert db_path.is_file() and db_path.stat().st_size == size_before


def test_p1_20_restart_after_publish_execute_does_not_republish(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    work_dir = tmp_path / "p1_20"
    counter: dict[str, int] = {"publish_calls": 0}
    req = _make_req("req_p1_20")

    loop1 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=FakeDeterministicBalanceProvider(),
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
    )
    r1 = loop1.execute(req, approval_callback=_approve_all)
    assert r1.request_state == RequestState.SUCCEEDED
    assert loop1.state_store.get_request("req_p1_20")["status"] == RequestState.SUCCEEDED
    assert counter["publish_calls"] == 1

    # Fresh instance simulating process restart
    prov2 = FakeDeterministicBalanceProvider()
    loop2 = UnifiedBalanceClosedLoop(
        work_dir=work_dir,
        provider=prov2,
        release_manager_factory=lambda r: CountingReleaseManager(r, counter),
    )
    r2 = loop2.execute(req, approval_callback=_approve_all)
    assert r2.status == "IDEMPOTENT_REPLAY"
    assert r2.candidate_release_id == r1.candidate_release_id
    assert r2.release_idempotency_key == r1.release_idempotency_key
    assert prov2.call_count == 0
    assert counter["publish_calls"] == 1
    assert len(_count_candidate_publishes_in_audit(work_dir)) == 1


# ===========================================================================
# P1-21: CLI Default Approval Mode MUST BE `pending` (No Implicit Auto-Approve)
# ===========================================================================
def test_p1_21_cli_defaults_to_pending_approval_mode(tmp_path: Path) -> None:
    out_dir = tmp_path / "cli_pending"
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "run_unified_balance_loop.py"),
            "--output-dir",
            str(out_dir),
            "--request-id",
            "req_cli_pending_21",
            "--seeds",
            "6",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.stdout.strip(), f"Empty stdout; stderr={proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload.get("approval_mode") == "pending"
    assert payload.get("status") in {"PENDING_APPROVAL", "BLOCKED_HITL"}
    assert payload.get("request_state") == "PENDING_APPROVAL"
    assert payload.get("candidate_release_id") is None
    assert len(_count_candidate_publishes_in_audit(out_dir)) == 0


# ===========================================================================
# P1-22 .. P1-23: Explicit State Machine Transition Guards & Reconcile Crash Safety
# ===========================================================================
def test_p1_22_state_machine_legal_and_illegal_transitions(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    from apps.forge_harness.state_store import validate_request_transition

    # Legal chain
    validate_request_transition(RequestState.RECEIVED, RequestState.PENDING_APPROVAL)
    validate_request_transition(RequestState.PENDING_APPROVAL, RequestState.APPROVED)
    validate_request_transition(RequestState.APPROVED, RequestState.IN_PROGRESS)
    validate_request_transition(RequestState.IN_PROGRESS, RequestState.SUCCEEDED)
    validate_request_transition(RequestState.IN_PROGRESS, RequestState.UNKNOWN_PENDING_RECONCILIATION)
    validate_request_transition(RequestState.UNKNOWN_PENDING_RECONCILIATION, RequestState.RECONCILED_SUCCEEDED)
    validate_request_transition(RequestState.UNKNOWN_PENDING_RECONCILIATION, RequestState.RECONCILED_FAILED)

    # Illegal transitions MUST raise IllegalStateTransitionError
    illegal_pairs = [
        (RequestState.RECEIVED, RequestState.IN_PROGRESS),
        (RequestState.RECEIVED, RequestState.SUCCEEDED),
        (RequestState.PENDING_APPROVAL, RequestState.IN_PROGRESS),
        (RequestState.UNKNOWN_PENDING_RECONCILIATION, RequestState.PENDING_APPROVAL),
        (RequestState.UNKNOWN_PENDING_RECONCILIATION, RequestState.APPROVED),
        (RequestState.UNKNOWN_PENDING_RECONCILIATION, RequestState.IN_PROGRESS),
        (RequestState.SUCCEEDED, RequestState.PENDING_APPROVAL),
        (RequestState.RECONCILED_SUCCEEDED, RequestState.RECEIVED),
        (RequestState.RECONCILED_FAILED, RequestState.APPROVED),
    ]
    for src, dst in illegal_pairs:
        with pytest.raises(IllegalStateTransitionError):
            validate_request_transition(src, dst)


def test_p1_23_crash_during_reconcile_preserves_unknown_for_safe_retry(tmp_path: Path) -> None:
    assert PHASE1_STORE_AVAILABLE, "Phase 1 state_store not implemented yet"
    _wd, loop, counter = _setup_unknown_after_publish(tmp_path, "req_p1_23", crash_point="after_publish_side_effect")
    assert counter["publish_calls"] == 1

    # Crash mid-reconciliation before commit -> state MUST remain UNKNOWN
    with pytest.raises(SimulatedCrashError):
        loop.reconcile(
            "req_p1_23",
            operator="sre-carol",
            notes="Crash mid-reconcile",
            fault_injector=lambda p, _c: (_ for _ in ()).throw(SimulatedCrashError(p)) if p == "before_reconcile_commit" else None,
        )
    assert loop.state_store.get_request("req_p1_23")["status"] == RequestState.UNKNOWN_PENDING_RECONCILIATION

    # Subsequent clean reconcile converges safely with 0 extra publish calls
    rec = loop.reconcile("req_p1_23", operator="sre-carol", notes="Retry reconcile cleanly")
    assert rec.outcome == "RECONCILED_SUCCEEDED"
    assert rec.new_status == RequestState.RECONCILED_SUCCEEDED
    assert counter["publish_calls"] == 1

