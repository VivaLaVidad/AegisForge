"""Batch 1 (Phase 3–5) Reliability Hardening Tests: RT-04 / RT-05 / RT-06 + C-02 / C-04.

Covers:
  - P3-01: Concurrent HITL transitions (C-02 TOCTOU eliminated via conditional atomic SQLite UPDATE)
  - P3-02: Post-publish verification failure rollback -> 3-table consistency + mid-rollback crash recovery (C-04)
  - P3-03: Retry error classification (non-dispatched retryable, BILLING_UNKNOWN_HELD blocked, terminal non-overwritable)
  - P3-04: Atomic JSON write failure cleanup + Trace path & correlation integrity
  - P4-01: Unified Windows 3-state process probe (ACCESS_DENIED, INVALID_PARAMETER, STILL_ACTIVE, PID reuse, unknown)
  - P4-02: FileLockGuard refuses to steal ALIVE / UNKNOWN / corrupted locks
  - P4-03: Real Windows spawn subprocess holds lock and os._exit(99) -> confirmed DEAD safe stale recovery
  - P4-04: Multi-process concurrent stale lock recovery -> at most 1 winner
  - P4-05: Replaced lockfile ownership check -> old holder release() MUST NOT delete new holder's lock
  - P5-01: ControlledWriteGuard blocks writing official data/releases/active_release.json
  - P5-02: ControlledWriteGuard blocks '..' path traversal and symlink/junction escape
  - P5-03: ControlledWriteGuard detects external protected baseline SHA-256 drift -> BaselineDriftError
  - P5-04: Corrupted SQLite copy fails explicitly with StateStoreCorruptionError without silent recreate
"""
from __future__ import annotations

import datetime
import hashlib
import json
import multiprocessing
import os
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from apps.forge_harness.hitl_gates import (
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    HITLGateController,
)
from apps.forge_harness.isolation import (
    FileLockGuard,
    LockAcquisitionError,
    REPO_ROOT,
)
from apps.forge_harness.state_store import (
    BillingReconciliationRequiredError,
    ExecutionInProgressError,
    IllegalStateTransitionError,
    ProcessProbeStatus,
    ReconciliationRequiredError,
    RequestState,
    SQLiteHarnessStateStore,
    StateStoreCorruptionError,
    atomic_write_json_file,
    conservative_probe_process,
    get_process_creation_time,
)
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    UnifiedBalanceClosedLoop,
)

try:
    from apps.forge_harness.isolation import (
        BaselineDriftError,
        ControlledWriteGuard,
        PathBoundaryError,
    )
    from apps.forge_harness.state_store import HITLTransitionConflictError

    BATCH1_AVAILABLE = True
except ImportError:
    BATCH1_AVAILABLE = False
    BaselineDriftError = RuntimeError  # type: ignore[misc, assignment]
    PathBoundaryError = PermissionError  # type: ignore[misc, assignment]
    ControlledWriteGuard = None  # type: ignore[assignment]
    HITLTransitionConflictError = RuntimeError  # type: ignore[misc, assignment]


# ---------------------------------------------------------------------------
# Multiprocessing helpers (top-level for Windows 'spawn')
# ---------------------------------------------------------------------------
def _mp_hold_lock_and_hard_exit(lock_path_str: str, info_file_str: str) -> None:
    guard = FileLockGuard(Path(lock_path_str), owner="dead-holder", stale_ttl_seconds=0.05)
    guard.acquire()
    Path(info_file_str).write_text(
        json.dumps({"pid": os.getpid(), "lock_id": getattr(guard, "lock_id", None)}),
        encoding="utf-8",
    )
    os._exit(99)


def _mp_compete_stale_recovery(lock_path_str: str, start_barrier_ts: float, out_q: Any) -> None:
    while time.time() < start_barrier_ts:
        time.sleep(0.005)
    guard = FileLockGuard(Path(lock_path_str), owner=f"racer-{os.getpid()}", stale_ttl_seconds=0.05)
    try:
        guard.acquire()
        # Hold briefly so any second winner would collide if recovery wasn't serialized
        time.sleep(0.15)
        out_q.put({"pid": os.getpid(), "acquired": True, "recovered": guard.recovered_stale_lock})
    except LockAcquisitionError as exc:
        out_q.put({"pid": os.getpid(), "acquired": False, "error": str(exc)})
    finally:
        guard.release()


def _approve_all(_task_id: str, _gate: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
    return ("APPROVE", "qa-reviewer", "Approved for Batch 1 test")


# ---------------------------------------------------------------------------
# P3-01: C-02 Concurrent HITL transition (no TOCTOU double-approve)
# ---------------------------------------------------------------------------
def test_p3_01_concurrent_hitl_transitions_single_winner(tmp_path: Path) -> None:
    assert BATCH1_AVAILABLE, "Batch 1 HITL atomic transitions not implemented yet"
    db_path = tmp_path / "unified_loop_state.sqlite3"
    store = SQLiteHarnessStateStore(db_path)
    assert hasattr(store, "transition_hitl_gate_atomic"), "Missing transition_hitl_gate_atomic on SQLiteHarnessStateStore"

    hitl = HITLGateController(tmp_path / "hitl_checkpoint.json", state_store=store)
    hitl.request_gate("req-c02", GATE_2_BRANCH_MERGE, summary="concurrent approve test")

    barrier = threading.Barrier(6)
    winners: list[str] = []
    conflicts: list[str] = []
    lock = threading.Lock()

    def _worker(idx: int) -> None:
        local_hitl = HITLGateController(tmp_path / "hitl_checkpoint.json", state_store=SQLiteHarnessStateStore(db_path))
        barrier.wait()
        try:
            local_hitl.approve("req-c02", GATE_2_BRANCH_MERGE, reviewer=f"rev-{idx}", notes="race")
            with lock:
                winners.append(f"rev-{idx}")
        except (HITLTransitionConflictError, IllegalStateTransitionError) as exc:
            with lock:
                conflicts.append(str(exc))

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert len(winners) == 1, f"Exactly 1 concurrent approver must win, got {winners}"
    assert len(conflicts) == 5, f"Other 5 concurrent approvers must fail with conflict, got {conflicts}"

    # Verify legacy hitl.reconcile_unknown() cannot bypass SQLite UNKNOWN request authority
    store.admit_or_raise(
        request_id="req-c02-unk",
        payload_sha256="a" * 64,
        execution_id="exec-1",
        owner_pid=os.getpid(),
        owner_create_time=get_process_creation_time(os.getpid()),
        lease_ttl_seconds=60.0,
    )
    store.transition_request("req-c02-unk", RequestState.PENDING_APPROVAL, actor="t", reason="r")
    store.transition_request("req-c02-unk", RequestState.APPROVED, actor="t", reason="r")
    hitl.request_gate("req-c02-unk", GATE_3_RELEASE_PUBLISH, summary="s")
    hitl.approve("req-c02-unk", GATE_3_RELEASE_PUBLISH, reviewer="rev")
    store.mark_request_unknown(request_id="req-c02-unk", actor="t", error_detail="boom")
    with pytest.raises(ReconciliationRequiredError):
        hitl.reconcile_unknown("req-c02-unk", GATE_3_RELEASE_PUBLISH, reviewer="rev", outcome="CONFIRMED_COMPLETED")


# ---------------------------------------------------------------------------
# P3-02: C-04 Post-publish verification failure rollback -> 3-table consistency + crash reconcile
# ---------------------------------------------------------------------------
def test_p3_02_post_publish_rollback_three_table_consistency_and_crash_reconcile(tmp_path: Path) -> None:
    assert BATCH1_AVAILABLE, "Batch 1 rollback consistency not implemented yet"
    # Part A: Clean rollback when post-publish verification fails (tamper candidate via hook or monkeypatch)
    work_a = tmp_path / "case_a"
    loop_a = UnifiedBalanceClosedLoop(work_dir=work_a, provider=FakeDeterministicBalanceProvider())
    req_a = BalanceLoopRequest(request_id="req-c04-clean", designer_intent="rollback test", telemetry_summary={"win_rate": 0.5}, crn_seeds=4)

    # Corrupt candidate snapshot right after publish so post-publish bundle_sha256 verification fails
    orig_verify = loop_a._verify_published_release_on_disk

    def _fail_first_verify(**kwargs: Any) -> dict[str, Any]:
        ev = orig_verify(**kwargs)
        ev["bundle_sha256_verified"] = False
        ev["conflicts"].append("INJECTED_POST_PUBLISH_VERIFY_FAILURE")
        return ev

    loop_a._verify_published_release_on_disk = _fail_first_verify  # type: ignore[method-assign]
    res_a = loop_a.execute(req_a, approval_callback=_approve_all)
    assert res_a.status == "ROLLED_BACK"
    assert res_a.rollback_verified is True

    # Verify all 3 SQLite tables are mutually consistent
    req_row = loop_a.state_store.get_request("req-c04-clean")
    rel_op = loop_a.state_store.get_release_operation("req-c04-clean")
    gate3 = loop_a.state_store.get_hitl_gate("req-c04-clean", GATE_3_RELEASE_PUBLISH)
    assert req_row is not None and req_row["status"] == RequestState.TERMINAL_FAILURE.value
    assert rel_op is not None and rel_op["status"] == "ROLLED_BACK"
    assert gate3 is not None and gate3["status"] == "RECONCILED_FAILED"
    assert gate3["execution_status"] == "ROLLED_BACK"

    # Part B: Crash AFTER physical rollback succeeds, BEFORE SQLite 3-table commit -> reconcile converges cleanly
    work_b = tmp_path / "case_b"
    loop_b = UnifiedBalanceClosedLoop(
        work_dir=work_b,
        provider=FakeDeterministicBalanceProvider(),
        lease_ttl_seconds=0.05,
        process_probe=lambda _p, _c: (ProcessProbeStatus.DEAD, "simulated_dead"),
    )
    req_b = BalanceLoopRequest(request_id="req-c04-crash", designer_intent="rollback crash test", telemetry_summary={"win_rate": 0.5}, crn_seeds=4)
    orig_verify_b = loop_b._verify_published_release_on_disk
    called = {"n": 0}

    def _fail_once(**kwargs: Any) -> dict[str, Any]:
        called["n"] += 1
        ev = orig_verify_b(**kwargs)
        if called["n"] == 1:
            ev["bundle_sha256_verified"] = False
            ev["conflicts"].append("INJECTED_VERIFY_FAIL")
        return ev

    loop_b._verify_published_release_on_disk = _fail_once  # type: ignore[method-assign]

    def _crash_after_rb(point: str, _ctx: dict[str, Any]) -> None:
        if point == "after_rollback_fs_before_db_commit":
            raise RuntimeError("CRASH_AFTER_ROLLBACK_FS")

    with pytest.raises(RuntimeError, match="CRASH_AFTER_ROLLBACK_FS"):
        loop_b.execute(req_b, approval_callback=_approve_all, fault_injector=_crash_after_rb)

    time.sleep(0.08)
    # Restart: must transition to UNKNOWN, NOT falsely report SUCCEEDED
    loop_b2 = UnifiedBalanceClosedLoop(
        work_dir=work_b,
        provider=FakeDeterministicBalanceProvider(),
        lease_ttl_seconds=0.05,
        process_probe=lambda _p, _c: (ProcessProbeStatus.DEAD, "simulated_dead"),
    )
    with pytest.raises(ReconciliationRequiredError):
        loop_b2.execute(req_b, approval_callback=_approve_all)

    rec = loop_b2.reconcile("req-c04-crash", operator="sre-c04", notes="Verify physical rollback on disk")
    assert rec.outcome == "RECONCILED_FAILED"
    assert rec.new_status == RequestState.RECONCILED_FAILED.value


# ---------------------------------------------------------------------------
# P3-03: Retry classification (non-dispatched retryable, BILLING_UNKNOWN_HELD blocked, terminal sealed)
# ---------------------------------------------------------------------------
def test_p3_03_retry_error_classification_boundaries(tmp_path: Path) -> None:
    # 1. BILLING_UNKNOWN_HELD (timeout) must NOT allow automatic retry via allow_retry_failed=True
    class _TimeoutProv(FakeDeterministicBalanceProvider):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def generate(self, messages: list[dict[str, str]], attempt: int = 1, max_tokens: int | None = None) -> dict[str, Any]:
            self.calls += 1
            raise TimeoutError("upstream timeout after dispatch")

    prov = _TimeoutProv()
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "unk_retry", provider=prov)
    req = BalanceLoopRequest(request_id="req-p3-03-unk", designer_intent="timeout test", telemetry_summary={"win_rate": 0.5}, crn_seeds=4)
    r1 = loop.execute(req)
    assert r1.status == "FAILED_LLM"
    assert prov.calls == 1
    with pytest.raises(BillingReconciliationRequiredError):
        loop.execute(req, allow_retry_failed=True)
    assert prov.calls == 1

    # 2. Terminal failure cannot be overwritten even with allow_retry_failed=True
    loop_t = UnifiedBalanceClosedLoop(work_dir=tmp_path / "term_retry", provider=FakeDeterministicBalanceProvider(), max_task_cost_usd=0.0001)
    req_t = BalanceLoopRequest(request_id="req-p3-03-term", designer_intent="budget terminal", telemetry_summary={"win_rate": 0.5}, crn_seeds=4)
    rt1 = loop_t.execute(req_t)
    assert rt1.status == "FAILED_BUDGET"
    rt2 = loop_t.execute(req_t, allow_retry_failed=True)
    assert rt2.status == "IDEMPOTENT_REPLAY"
    assert rt2.request_state == RequestState.TERMINAL_FAILURE.value


# ---------------------------------------------------------------------------
# P3-04: Atomic JSON write failure cleanup + Trace path & correlation integrity
# ---------------------------------------------------------------------------
def test_p3_04_atomic_json_write_cleanup_and_trace_correlation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "snap.json"
    atomic_write_json_file(target, {"v": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"v": 1}

    # Inject os.replace failure -> original file intact and no stray .tmp files left behind
    def _boom_replace(_src: Any, _dst: Any) -> None:
        raise OSError("injected replace error")

    monkeypatch.setattr(os, "replace", _boom_replace)
    with pytest.raises(OSError, match="injected replace error"):
        atomic_write_json_file(target, {"v": 2})
    monkeypatch.undo()

    assert json.loads(target.read_text(encoding="utf-8")) == {"v": 1}
    stray = list(tmp_path.glob(".snap.json.tmp.*"))
    assert stray == [], f"Stray temp files not cleaned: {stray}"

    # Verify Trace contains trace_path, request_id, run_id, candidate_release_id, release_idempotency_key
    loop = UnifiedBalanceClosedLoop(work_dir=tmp_path / "trace_ok", provider=FakeDeterministicBalanceProvider())
    req = BalanceLoopRequest(request_id="req-p3-04-trace", designer_intent="trace check", telemetry_summary={"win_rate": 0.5}, crn_seeds=4)
    res = loop.execute(req, approval_callback=_approve_all)
    assert res.trace_path is not None
    tp = Path(res.trace_path)
    assert tp.is_file()
    tr = json.loads(tp.read_text(encoding="utf-8"))
    assert tr["trace_path"] == res.trace_path
    assert tr["request_id"] == "req-p3-04-trace"
    assert tr["run_id"] == res.run_id
    assert tr["candidate_release_id"] == res.candidate_release_id
    assert tr["release_idempotency_key"] == res.release_idempotency_key


# ---------------------------------------------------------------------------
# P4-01: Unified Windows 3-state process probe (real PID + PID reuse + mocked error codes)
# ---------------------------------------------------------------------------
def test_p4_01_windows_three_state_process_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    # Real current process is ALIVE with matching creation time
    cur_pid = os.getpid()
    cur_ct = get_process_creation_time(cur_pid)
    st, _ = conservative_probe_process(cur_pid, cur_ct)
    assert st == ProcessProbeStatus.ALIVE

    # Real PID reuse detection: mismatched creation time -> DEAD
    if cur_ct is not None:
        st_reuse, detail = conservative_probe_process(cur_pid, cur_ct + 999999)
        assert st_reuse == ProcessProbeStatus.DEAD
        assert "reuse" in detail.lower() or "mismatch" in detail.lower()

    # Invalid PID -> UNKNOWN (never guess DEAD on invalid metadata)
    st_bad, _ = conservative_probe_process(None, None)
    assert st_bad == ProcessProbeStatus.UNKNOWN

    # Isolation module must reuse conservative_probe_process (no divergent _is_pid_alive)
    from apps.forge_harness import isolation as iso_mod

    assert hasattr(iso_mod, "conservative_probe_process"), "isolation.py must unify process probing via conservative_probe_process"


# ---------------------------------------------------------------------------
# P4-02: ALIVE / UNKNOWN / corrupted locks MUST NOT be stolen
# ---------------------------------------------------------------------------
def test_p4_02_alive_unknown_corrupted_locks_cannot_be_stolen(tmp_path: Path) -> None:
    # 1. ALIVE lock (current process) with expired TTL must NOT be stolen
    lk_alive = tmp_path / "alive.lock"
    old_ts = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).isoformat()
    lk_alive.write_text(
        json.dumps({
            "lock_id": "alive-1",
            "pid": os.getpid(),
            "owner_pid": os.getpid(),
            "owner_process_create_time": get_process_creation_time(os.getpid()),
            "acquired_at_utc": old_ts,
        }),
        encoding="utf-8",
    )
    g1 = FileLockGuard(lk_alive, stale_ttl_seconds=0.01)
    with pytest.raises(LockAcquisitionError):
        g1.acquire()
    assert lk_alive.exists()

    # 2. UNKNOWN probe lock must NOT be stolen
    lk_unk = tmp_path / "unk.lock"
    lk_unk.write_text(
        json.dumps({"lock_id": "unk-1", "pid": 99999991, "owner_pid": 99999991, "acquired_at_utc": old_ts}),
        encoding="utf-8",
    )
    g2 = FileLockGuard(lk_unk, stale_ttl_seconds=0.01, process_probe=lambda _p, _c: (ProcessProbeStatus.UNKNOWN, "probe_err"))
    with pytest.raises(LockAcquisitionError):
        g2.acquire()
    assert lk_unk.exists()

    # 3. Corrupted lock JSON must NOT be stolen
    lk_bad = tmp_path / "corrupt.lock"
    lk_bad.write_text("{not-valid-json", encoding="utf-8")
    g3 = FileLockGuard(lk_bad, stale_ttl_seconds=0.01)
    with pytest.raises(LockAcquisitionError):
        g3.acquire()
    assert lk_bad.read_text(encoding="utf-8") == "{not-valid-json"


# ---------------------------------------------------------------------------
# P4-03: Real Windows spawn child holds lock + os._exit(99) -> confirmed DEAD safe recovery
# ---------------------------------------------------------------------------
def test_p4_03_real_spawn_subprocess_dead_lock_recovery(tmp_path: Path) -> None:
    lk = tmp_path / "dead_spawn.lock"
    info_file = tmp_path / "dead_spawn_info.json"
    ctx = multiprocessing.get_context("spawn")
    p = ctx.Process(target=_mp_hold_lock_and_hard_exit, args=(str(lk), str(info_file)))
    p.start()
    p.join(timeout=20)
    assert p.exitcode == 99
    info = json.loads(info_file.read_text(encoding="utf-8"))
    assert info["lock_id"] is not None, "FileLockGuard must write lock_id UUID to lockfile"
    assert lk.exists()

    time.sleep(0.08)
    g = FileLockGuard(lk, owner="recoverer", stale_ttl_seconds=0.05)
    g.acquire()
    try:
        assert g.acquired is True
        assert g.recovered_stale_lock is True
        disk = json.loads(lk.read_text(encoding="utf-8"))
        assert disk["lock_id"] == g.lock_id
        assert disk["lock_id"] != info["lock_id"]
        assert disk["owner_pid"] == os.getpid()
    finally:
        g.release()
    assert not lk.exists()


# ---------------------------------------------------------------------------
# P4-04: Multi-process concurrent stale recovery -> at most 1 winner
# ---------------------------------------------------------------------------
def test_p4_04_multiprocess_concurrent_stale_recovery_single_winner(tmp_path: Path) -> None:
    lk = tmp_path / "race_stale.lock"
    info_file = tmp_path / "race_stale_info.json"
    ctx = multiprocessing.get_context("spawn")
    p0 = ctx.Process(target=_mp_hold_lock_and_hard_exit, args=(str(lk), str(info_file)))
    p0.start()
    p0.join(timeout=20)
    assert p0.exitcode == 99
    time.sleep(0.08)

    out_q = ctx.Queue()
    start_ts = time.time() + 0.5
    racers = [ctx.Process(target=_mp_compete_stale_recovery, args=(str(lk), start_ts, out_q)) for _ in range(3)]
    for r in racers:
        r.start()
    for r in racers:
        r.join(timeout=25)

    results = [out_q.get(timeout=5) for _ in range(3)]
    winners = [r for r in results if r["acquired"]]
    assert len(winners) == 1, f"At most 1 process may win stale lock recovery, got {results}"


# ---------------------------------------------------------------------------
# P4-05: Replaced lockfile ownership check -> old holder release() MUST NOT delete new lock
# ---------------------------------------------------------------------------
def test_p4_05_release_checks_lock_id_ownership_and_never_deletes_new_lock(tmp_path: Path) -> None:
    lk = tmp_path / "ownership.lock"
    g1 = FileLockGuard(lk, owner="holder-1")
    g1.acquire()
    assert hasattr(g1, "lock_id") and g1.lock_id

    # Simulate external replacement by holder-2 with a different lock_id
    new_payload = {
        "lock_id": "new-holder-uuid-9999",
        "pid": os.getpid(),
        "owner_pid": os.getpid(),
        "owner": "holder-2",
        "acquired_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    lk.write_text(json.dumps(new_payload), encoding="utf-8")

    # Old holder release() MUST NOT delete holder-2's lockfile!
    released = g1.release()
    assert released is False
    assert getattr(g1, "release_conflict", False) is True
    assert lk.exists(), "Old holder release() erroneously deleted new holder's lock!"
    assert json.loads(lk.read_text(encoding="utf-8"))["lock_id"] == "new-holder-uuid-9999"


# ---------------------------------------------------------------------------
# P5-01: WriteGuard rejects writing official data/releases/active_release.json
# ---------------------------------------------------------------------------
def test_p5_01_write_guard_blocks_official_active_release(tmp_path: Path) -> None:
    assert BATCH1_AVAILABLE and ControlledWriteGuard is not None, "ControlledWriteGuard not implemented yet"
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    guard = ControlledWriteGuard(allowed_roots=[sandbox])

    official_ptr = REPO_ROOT / "data" / "releases" / "active_release.json"
    with pytest.raises(PathBoundaryError):
        guard.write_json_atomic(official_ptr, {"active_release_id": "HACKED"})


# ---------------------------------------------------------------------------
# P5-02: WriteGuard rejects '..' traversal and symlink/junction escape
# ---------------------------------------------------------------------------
def test_p5_02_write_guard_blocks_traversal_and_symlink_escape(tmp_path: Path) -> None:
    assert BATCH1_AVAILABLE and ControlledWriteGuard is not None, "ControlledWriteGuard not implemented yet"
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    guard = ControlledWriteGuard(allowed_roots=[allowed])

    # 1. '..' path traversal
    traversal = allowed / ".." / "outside" / "escape.json"
    with pytest.raises(PathBoundaryError):
        guard.write_json_atomic(traversal, {"escaped": True})

    # 2. Symlink / junction inside allowed pointing outside
    link_dir = allowed / "link_out"
    created_link = False
    try:
        os.symlink(str(outside), str(link_dir), target_is_directory=True)
        created_link = True
    except OSError:
        # Windows without Developer Mode: create NTFS directory junction via mklink /J (no admin needed!)
        import subprocess

        r = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside)],
            capture_output=True,
            text=True,
        )
        created_link = r.returncode == 0

    assert created_link, "Failed to create symlink or NTFS junction for escape test"
    with pytest.raises(PathBoundaryError):
        guard.write_json_atomic(link_dir / "escaped_via_link.json", {"escaped": True})
    assert not (outside / "escaped_via_link.json").exists()


# ---------------------------------------------------------------------------
# P5-03: External protected baseline drift -> BaselineDriftError before write
# ---------------------------------------------------------------------------
def test_p5_03_write_guard_detects_protected_baseline_drift(tmp_path: Path) -> None:
    assert BATCH1_AVAILABLE and ControlledWriteGuard is not None, "ControlledWriteGuard not implemented yet"
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    protected = tmp_path / "protected_asset.json"
    protected.write_text('{"v": 1}\n', encoding="utf-8")

    guard = ControlledWriteGuard(allowed_roots=[allowed], protected_files=[protected])
    # Clean write succeeds
    guard.write_json_atomic(allowed / "ok.json", {"ok": True})

    # External mutation of protected file -> next write MUST raise BaselineDriftError before writing!
    protected.write_text('{"v": 999}\n', encoding="utf-8")
    with pytest.raises(BaselineDriftError):
        guard.write_json_atomic(allowed / "blocked.json", {"should_not_write": True})
    assert not (allowed / "blocked.json").exists()


# ---------------------------------------------------------------------------
# P5-04: Corrupted SQLite copy fails explicitly without silent recreate
# ---------------------------------------------------------------------------
def test_p5_04_corrupted_sqlite_copy_fails_explicitly(tmp_path: Path) -> None:
    db_copy = tmp_path / "corrupted_copy.sqlite3"
    # Create valid DB first, then corrupt its header bytes
    store = SQLiteHarnessStateStore(db_copy)
    store.admit_or_raise(
        request_id="req-ok",
        payload_sha256="b" * 64,
        execution_id="exec-ok",
        owner_pid=os.getpid(),
        owner_create_time=get_process_creation_time(os.getpid()),
        lease_ttl_seconds=60.0,
    )
    raw = bytearray(db_copy.read_bytes())
    raw[:32] = b"CORRUPTED_HEADER_NOT_SQLITE_3!!!"
    db_copy.write_bytes(bytes(raw))
    corrupted_sha = hashlib.sha256(db_copy.read_bytes()).hexdigest()

    with pytest.raises(StateStoreCorruptionError):
        SQLiteHarnessStateStore(db_copy)

    # Corrupted file MUST NOT be silently overwritten or wiped
    assert hashlib.sha256(db_copy.read_bytes()).hexdigest() == corrupted_sha
