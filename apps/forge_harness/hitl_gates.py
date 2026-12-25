"""3 Hard Human-in-the-Loop (HITL) Approval Gates with Strict State Machine & Single-Source Persistence.

Implements the deterministic state machine for:
  1. `GATE_1_ASSET_SELECTION` — generated art/audio selection before UE5 import
  2. `GATE_2_BRANCH_MERGE`    — worktree branch merge into main workspace
  3. `GATE_3_RELEASE_PUBLISH` — immutable release snapshot promotion

Phase 1 P0 Reliability Hardening (RT-01):
  - Enforces explicit `ALLOWED_HITL_TRANSITIONS`: ordinary entrypoints (`request_gate`,
    `approve`, `require_approved`) NEVER overwrite `UNKNOWN_PENDING_RECONCILIATION` or
    active `IN_PROGRESS` states.
  - When bound to `SQLiteHarnessStateStore` (or when a sibling `unified_loop_state.sqlite3`
    exists next to `checkpoint_path`), SQLite is the SINGLE authoritative state source and
    `checkpoint_path` is strictly a read-only compatibility export (no dual-authority split).
  - Standalone JSON mode (used by isolated unit tests with no SQLite DB) persists atomically
    via sibling temp file + `flush` + `os.fsync` + `os.replace`.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

from apps.forge_harness.state_store import (
    ApprovalRequiredError,
    ExecutionInProgressError,
    IllegalStateTransitionError,
    ReconciliationRequiredError,
    SQLiteHarnessStateStore,
    atomic_write_json_file,
)

GATE_1_ASSET_SELECTION = "GATE_1_ASSET_SELECTION"
GATE_2_BRANCH_MERGE = "GATE_2_BRANCH_MERGE"
GATE_3_RELEASE_PUBLISH = "GATE_3_RELEASE_PUBLISH"

HARD_GATES: tuple[str, ...] = (
    GATE_1_ASSET_SELECTION,
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
)

UNKNOWN_PENDING_RECONCILIATION = "UNKNOWN_PENDING_RECONCILIATION"

ALLOWED_HITL_TRANSITIONS: dict[str | None, frozenset[str]] = {
    None: frozenset({"PENDING_APPROVAL"}),
    "PENDING_APPROVAL": frozenset({"APPROVED", "REJECTED_REWORK"}),
    "REJECTED_REWORK": frozenset({"PENDING_APPROVAL"}),
    "APPROVED": frozenset({"IN_PROGRESS", UNKNOWN_PENDING_RECONCILIATION}),
    "IN_PROGRESS": frozenset({"EXECUTED", UNKNOWN_PENDING_RECONCILIATION}),
    UNKNOWN_PENDING_RECONCILIATION: frozenset({
        "RECONCILED_SUCCEEDED",
        "RECONCILED_FAILED",
        "EXECUTED",
        "ROLLED_BACK_READY_FOR_RETRY",
    }),
    "ROLLED_BACK_READY_FOR_RETRY": frozenset({"PENDING_APPROVAL"}),
    "EXECUTED": frozenset(),
    "RECONCILED_SUCCEEDED": frozenset(),
    "RECONCILED_FAILED": frozenset(),
}

_PROTECTED_NON_OVERWRITABLE_STATES = frozenset({
    UNKNOWN_PENDING_RECONCILIATION,
    "IN_PROGRESS",
})


class HITLGateController:
    """Strict state-machine HITL controller backed by SQLite (single authority) or atomic standalone JSON."""

    def __init__(
        self,
        checkpoint_path: Path | None = None,
        *,
        state_store: SQLiteHarnessStateStore | None = None,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self._state_store = state_store

        # Eliminate dual-authority: if caller opens `hitl_checkpoint.json` inside a work_dir
        # managed by SQLiteHarnessStateStore, automatically attach to SQLite as sole authority.
        if self._state_store is None and self.checkpoint_path is not None:
            sibling_db = self.checkpoint_path.parent / "unified_loop_state.sqlite3"
            if sibling_db.is_file():
                self._state_store = SQLiteHarnessStateStore(sibling_db)

        self._state: dict[str, dict[str, Any]] = {}
        self._audit_log: list[dict[str, Any]] = []
        if self._state_store is not None:
            self._sync_from_store()
        elif self.checkpoint_path is not None and self.checkpoint_path.is_file():
            self._load_json()

    def _key(self, task_id: str, gate_name: str) -> str:
        if gate_name not in HARD_GATES:
            raise ValueError(f"Unknown HITL gate: {gate_name}")
        return f"{task_id}::{gate_name}"

    def _sync_from_store(self) -> None:
        assert self._state_store is not None
        self._state = self._state_store.list_hitl_gates()

    def _export_snapshot_json(self) -> None:
        if self.checkpoint_path is None:
            return
        atomic_write_json_file(
            self.checkpoint_path,
            {
                "authority": "sqlite" if self._state_store is not None else "standalone_json",
                "state": self._state,
                "audit_log": self._audit_log,
            },
        )

    def _load_json(self) -> None:
        assert self.checkpoint_path is not None
        raw = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        self._state = dict(raw.get("state") or {})
        self._audit_log = list(raw.get("audit_log") or [])

    def _current_record(self, task_id: str, gate_name: str) -> dict[str, Any] | None:
        if self._state_store is not None:
            rec = self._state_store.get_hitl_gate(task_id, gate_name)
            if rec is not None:
                self._state[self._key(task_id, gate_name)] = rec
            return rec
        return self._state.get(self._key(task_id, gate_name))

    def _validate_transition(self, current_status: str | None, target_status: str, *, task_id: str, gate_name: str) -> None:
        if current_status == UNKNOWN_PENDING_RECONCILIATION and target_status not in ALLOWED_HITL_TRANSITIONS[UNKNOWN_PENDING_RECONCILIATION]:
            raise ReconciliationRequiredError(
                f"HITL_UNKNOWN_BLOCKED: {gate_name} for '{task_id}' is in {UNKNOWN_PENDING_RECONCILIATION} "
                f"and cannot transition to {target_status} via ordinary entrypoints."
            )
        if current_status == "IN_PROGRESS" and target_status not in ALLOWED_HITL_TRANSITIONS["IN_PROGRESS"]:
            raise ExecutionInProgressError(
                f"HITL_IN_PROGRESS_BLOCKED: {gate_name} for '{task_id}' is actively IN_PROGRESS "
                f"and cannot transition to {target_status}."
            )
        allowed = ALLOWED_HITL_TRANSITIONS.get(current_status, frozenset())
        if target_status not in allowed:
            raise IllegalStateTransitionError(
                f"Illegal HITL transition for {task_id}::{gate_name}: {current_status} -> {target_status}. "
                f"Allowed: {sorted(allowed)}"
            )

    def _persist_record(
        self,
        *,
        task_id: str,
        gate_name: str,
        from_status: str | None,
        to_status: str,
        entry: dict[str, Any],
        actor: str,
        event: str,
        reason: str = "",
    ) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        self._state[k] = dict(entry)
        if self._state_store is not None:
            self._state_store.upsert_hitl_gate(
                task_id=task_id,
                gate_name=gate_name,
                from_status=from_status,
                to_status=to_status,
                entry=entry,
                actor=actor,
                event=event,
                reason=reason,
            )
        self._export_snapshot_json()
        return dict(entry)

    def request_gate(self, task_id: str, gate_name: str, summary: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(prev: dict[str, Any] | None) -> dict[str, Any]:
                reworks = int((prev or {}).get("rework_count", 0))
                return {
                    "task_id": task_id,
                    "gate": gate_name,
                    "status": "PENDING_APPROVAL",
                    "summary": summary,
                    "payload": payload or {},
                    "rework_count": reworks,
                    "requested_at_utc": now,
                    "reviewer": None,
                    "decision_notes": None,
                }
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({None, "REJECTED_REWORK", "ROLLED_BACK_READY_FOR_RETRY"}),
                to_status="PENDING_APPROVAL",
                entry_builder=_build,
                actor="harness",
                event="REQUESTED",
                reason=summary,
                idempotent_if_already="PENDING_APPROVAL",
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "REQUESTED", "task_id": task_id, "gate": gate_name, "at_utc": now, "summary": summary})
            self._export_snapshot_json()
            return dict(entry)

        prev = self._current_record(task_id, gate_name)
        prev_status = prev.get("status") if prev is not None else None

        # Hard guard: NEVER overwrite UNKNOWN, IN_PROGRESS, APPROVED, or terminal states!
        if prev_status == UNKNOWN_PENDING_RECONCILIATION:
            raise ReconciliationRequiredError(
                f"HITL_UNKNOWN_BLOCKED: cannot call request_gate() on {gate_name} for '{task_id}' "
                f"while in {UNKNOWN_PENDING_RECONCILIATION}."
            )
        if prev_status == "IN_PROGRESS":
            raise ExecutionInProgressError(
                f"HITL_IN_PROGRESS_BLOCKED: cannot call request_gate() on {gate_name} for '{task_id}' while IN_PROGRESS."
            )
        if prev_status == "PENDING_APPROVAL":
            return dict(prev)  # type: ignore[arg-type]

        self._validate_transition(prev_status, "PENDING_APPROVAL", task_id=task_id, gate_name=gate_name)

        reworks = int((prev or {}).get("rework_count", 0))
        entry = {
            "task_id": task_id,
            "gate": gate_name,
            "status": "PENDING_APPROVAL",
            "summary": summary,
            "payload": payload or {},
            "rework_count": reworks,
            "requested_at_utc": now,
            "reviewer": None,
            "decision_notes": None,
        }
        self._audit_log.append({"event": "REQUESTED", "task_id": task_id, "gate": gate_name, "at_utc": now, "summary": summary})
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=prev_status,
            to_status="PENDING_APPROVAL",
            entry=entry,
            actor="harness",
            event="REQUESTED",
            reason=summary,
        )

    def approve(self, task_id: str, gate_name: str, reviewer: str, notes: str = "LGTM") -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(rec: dict[str, Any] | None) -> dict[str, Any]:
                assert rec is not None
                updated = dict(rec)
                updated["status"] = "APPROVED"
                updated["reviewer"] = reviewer
                updated["decision_notes"] = notes
                updated["decided_at_utc"] = now
                return updated
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({"PENDING_APPROVAL"}),
                to_status="APPROVED",
                entry_builder=_build,
                actor=reviewer,
                event="APPROVED",
                reason=notes,
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "APPROVED", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "notes": notes, "at_utc": now})
            self._export_snapshot_json()
            return dict(entry)

        rec = self._current_record(task_id, gate_name)
        if rec is None:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        cur_status = rec.get("status")
        if cur_status == UNKNOWN_PENDING_RECONCILIATION:
            raise ReconciliationRequiredError(
                f"HITL_UNKNOWN_BLOCKED: cannot call approve() on {gate_name} for '{task_id}' "
                f"while in {UNKNOWN_PENDING_RECONCILIATION}."
            )
        if cur_status == "IN_PROGRESS":
            raise ExecutionInProgressError(
                f"HITL_IN_PROGRESS_BLOCKED: cannot call approve() on {gate_name} for '{task_id}' while IN_PROGRESS."
            )
        self._validate_transition(cur_status, "APPROVED", task_id=task_id, gate_name=gate_name)

        updated = dict(rec)
        updated["status"] = "APPROVED"
        updated["reviewer"] = reviewer
        updated["decision_notes"] = notes
        updated["decided_at_utc"] = now
        self._audit_log.append({"event": "APPROVED", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "notes": notes, "at_utc": now})
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=cur_status,
            to_status="APPROVED",
            entry=updated,
            actor=reviewer,
            event="APPROVED",
            reason=notes,
        )

    def reject_for_rework(self, task_id: str, gate_name: str, reviewer: str, reason: str) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(rec: dict[str, Any] | None) -> dict[str, Any]:
                assert rec is not None
                updated = dict(rec)
                updated["status"] = "REJECTED_REWORK"
                updated["rework_count"] = int(updated.get("rework_count", 0)) + 1
                updated["reviewer"] = reviewer
                updated["decision_notes"] = reason
                updated["decided_at_utc"] = now
                return updated
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({"PENDING_APPROVAL"}),
                to_status="REJECTED_REWORK",
                entry_builder=_build,
                actor=reviewer,
                event="REJECTED_REWORK",
                reason=reason,
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "REJECTED_REWORK", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "reason": reason, "at_utc": now})
            self._export_snapshot_json()
            return dict(entry)

        rec = self._current_record(task_id, gate_name)
        if rec is None:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        cur_status = rec.get("status")
        self._validate_transition(cur_status, "REJECTED_REWORK", task_id=task_id, gate_name=gate_name)

        updated = dict(rec)
        updated["status"] = "REJECTED_REWORK"
        updated["rework_count"] = int(updated.get("rework_count", 0)) + 1
        updated["reviewer"] = reviewer
        updated["decision_notes"] = reason
        updated["decided_at_utc"] = now
        self._audit_log.append({"event": "REJECTED_REWORK", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "reason": reason, "at_utc": now})
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=cur_status,
            to_status="REJECTED_REWORK",
            entry=updated,
            actor=reviewer,
            event="REJECTED_REWORK",
            reason=reason,
        )

    def is_approved(self, task_id: str, gate_name: str) -> bool:
        rec = self._current_record(task_id, gate_name)
        return (rec or {}).get("status") == "APPROVED"

    def require_approved(self, task_id: str, gate_name: str) -> dict[str, Any]:
        rec = self._current_record(task_id, gate_name)
        if rec and rec.get("status") == UNKNOWN_PENDING_RECONCILIATION:
            raise ReconciliationRequiredError(
                f"HITL_RECONCILIATION_REQUIRED: {gate_name} for {task_id} crashed mid-execution and is in "
                f"{UNKNOWN_PENDING_RECONCILIATION}; blind retry is blocked until explicitly reconciled."
            )
        if rec and rec.get("status") == "IN_PROGRESS":
            raise ExecutionInProgressError(
                f"HITL_IN_PROGRESS_BLOCKED: {gate_name} for {task_id} is currently IN_PROGRESS."
            )
        if not rec or rec.get("status") != "APPROVED":
            st = rec.get("status") if rec else "NOT_REQUESTED"
            raise ApprovalRequiredError(
                f"HITL_GATE_BLOCKED: {gate_name} for {task_id} requires APPROVED status (current={st})"
            )
        return dict(rec)

    def mark_execution_started(self, task_id: str, gate_name: str, execution_id: str) -> dict[str, Any]:
        """Atomically transition APPROVED -> IN_PROGRESS before side-effect execution."""
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(rec: dict[str, Any] | None) -> dict[str, Any]:
                assert rec is not None
                updated = dict(rec)
                updated["status"] = "IN_PROGRESS"
                updated["execution_status"] = "IN_PROGRESS"
                updated["execution_id"] = execution_id
                updated["execution_started_at_utc"] = now
                return updated
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({"APPROVED"}),
                to_status="IN_PROGRESS",
                entry_builder=_build,
                actor=f"exec:{execution_id}",
                event="EXECUTION_STARTED",
                reason=execution_id,
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "EXECUTION_STARTED", "task_id": task_id, "gate": gate_name, "execution_id": execution_id, "at_utc": now})
            self._export_snapshot_json()
            return dict(entry)

        rec = self.require_approved(task_id, gate_name)
        self._validate_transition("APPROVED", "IN_PROGRESS", task_id=task_id, gate_name=gate_name)
        updated = dict(rec)
        updated["status"] = "IN_PROGRESS"
        updated["execution_status"] = "IN_PROGRESS"
        updated["execution_id"] = execution_id
        updated["execution_started_at_utc"] = now
        self._audit_log.append({
            "event": "EXECUTION_STARTED",
            "task_id": task_id,
            "gate": gate_name,
            "execution_id": execution_id,
            "at_utc": now,
        })
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status="APPROVED",
            to_status="IN_PROGRESS",
            entry=updated,
            actor=f"exec:{execution_id}",
            event="EXECUTION_STARTED",
            reason=execution_id,
        )

    def mark_execution_completed(self, task_id: str, gate_name: str, artifact_ref: str) -> dict[str, Any]:
        """Seal post-approval execution as EXECUTED (terminal)."""
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(rec: dict[str, Any] | None) -> dict[str, Any]:
                assert rec is not None
                updated = dict(rec)
                updated["status"] = "EXECUTED"
                updated["execution_status"] = "COMPLETED"
                updated["artifact_ref"] = artifact_ref
                updated["execution_completed_at_utc"] = now
                return updated
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({"IN_PROGRESS"}),
                to_status="EXECUTED",
                entry_builder=_build,
                actor="harness",
                event="EXECUTION_COMPLETED",
                reason=artifact_ref,
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "EXECUTION_COMPLETED", "task_id": task_id, "gate": gate_name, "artifact_ref": artifact_ref, "at_utc": now})
            self._export_snapshot_json()
            return dict(entry)

        rec = self._current_record(task_id, gate_name)
        if rec is None:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        cur_status = rec.get("status")
        self._validate_transition(cur_status, "EXECUTED", task_id=task_id, gate_name=gate_name)
        updated = dict(rec)
        updated["status"] = "EXECUTED"
        updated["execution_status"] = "COMPLETED"
        updated["artifact_ref"] = artifact_ref
        updated["execution_completed_at_utc"] = now
        self._audit_log.append({
            "event": "EXECUTION_COMPLETED",
            "task_id": task_id,
            "gate": gate_name,
            "artifact_ref": artifact_ref,
            "at_utc": now,
        })
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=cur_status,
            to_status="EXECUTED",
            entry=updated,
            actor="harness",
            event="EXECUTION_COMPLETED",
            reason=artifact_ref,
        )

    def mark_unknown_crash(self, task_id: str, gate_name: str, error_detail: str) -> dict[str, Any]:
        """Transition APPROVED/IN_PROGRESS gate to UNKNOWN_PENDING_RECONCILIATION upon crash."""
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if self._state_store is not None:
            def _build(rec: dict[str, Any] | None) -> dict[str, Any]:
                assert rec is not None
                updated = dict(rec)
                updated["status"] = UNKNOWN_PENDING_RECONCILIATION
                updated["execution_status"] = "UNKNOWN"
                updated["crash_detail"] = error_detail
                updated["crashed_at_utc"] = now
                return updated
            entry = self._state_store.transition_hitl_gate_atomic(
                task_id=task_id,
                gate_name=gate_name,
                expected_from_states=frozenset({"APPROVED", "IN_PROGRESS", UNKNOWN_PENDING_RECONCILIATION}),
                to_status=UNKNOWN_PENDING_RECONCILIATION,
                entry_builder=_build,
                actor="harness",
                event="UNKNOWN_CRASH",
                reason=error_detail,
            )
            self._state[k] = dict(entry)
            self._audit_log.append({"event": "UNKNOWN_CRASH", "task_id": task_id, "gate": gate_name, "error_detail": error_detail, "at_utc": now})
            self._export_snapshot_json()
            return dict(entry)

        rec = self._current_record(task_id, gate_name)
        if rec is None:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        cur_status = rec.get("status")
        if cur_status != UNKNOWN_PENDING_RECONCILIATION:
            self._validate_transition(cur_status, UNKNOWN_PENDING_RECONCILIATION, task_id=task_id, gate_name=gate_name)
        updated = dict(rec)
        updated["status"] = UNKNOWN_PENDING_RECONCILIATION
        updated["execution_status"] = "UNKNOWN"
        updated["crash_detail"] = error_detail
        updated["crashed_at_utc"] = now
        self._audit_log.append({
            "event": "UNKNOWN_CRASH",
            "task_id": task_id,
            "gate": gate_name,
            "error_detail": error_detail,
            "at_utc": now,
        })
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=cur_status,
            to_status=UNKNOWN_PENDING_RECONCILIATION,
            entry=updated,
            actor="harness",
            event="UNKNOWN_CRASH",
            reason=error_detail,
        )

    def reconcile_unknown(
        self,
        task_id: str,
        gate_name: str,
        *,
        reviewer: str,
        outcome: str,
        notes: str = "",
    ) -> dict[str, Any]:
        """Explicitly reconcile a standalone UNKNOWN_PENDING_RECONCILIATION gate.

        NOTE (C-02 / RT-04): When backed by SQLite with an associated request in
        UNKNOWN_PENDING_RECONCILIATION, this legacy gate-only helper refuses to bypass
        physical-evidence reconciliation and directs callers to `loop.reconcile()`.
        """
        if self._state_store is not None:
            req_row = self._state_store.get_request(task_id)
            if req_row is not None and req_row.get("status") == UNKNOWN_PENDING_RECONCILIATION:
                raise ReconciliationRequiredError(
                    f"HITL_BYPASS_BLOCKED: request '{task_id}' is in {UNKNOWN_PENDING_RECONCILIATION} "
                    f"in SQLite; call loop.reconcile('{task_id}', operator=...) with physical evidence instead."
                )
        valid_outcomes = {
            "CONFIRMED_COMPLETED": ("EXECUTED", "COMPLETED_RECONCILED"),
            "CONFIRMED_ROLLED_BACK": ("ROLLED_BACK_READY_FOR_RETRY", "ROLLED_BACK"),
            "RECONCILED_SUCCEEDED": ("RECONCILED_SUCCEEDED", "RECONCILED_SUCCEEDED"),
            "RECONCILED_FAILED": ("RECONCILED_FAILED", "RECONCILED_FAILED"),
        }
        if outcome not in valid_outcomes:
            raise ValueError(f"Unsupported reconciliation outcome: {outcome}")
        rec = self._current_record(task_id, gate_name)
        if not rec or rec.get("status") != UNKNOWN_PENDING_RECONCILIATION:
            st = rec.get("status") if rec else "NOT_REQUESTED"
            raise ApprovalRequiredError(
                f"Cannot reconcile {gate_name} for {task_id}: expected {UNKNOWN_PENDING_RECONCILIATION}, got {st}"
            )
        target_status, exec_status = valid_outcomes[outcome]
        self._validate_transition(UNKNOWN_PENDING_RECONCILIATION, target_status, task_id=task_id, gate_name=gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        updated = dict(rec)
        updated["status"] = target_status
        updated["execution_status"] = exec_status
        updated["reconciled_by"] = reviewer
        updated["reconciliation_outcome"] = outcome
        updated["reconciliation_notes"] = notes
        updated["reconciled_at_utc"] = now
        self._audit_log.append({
            "event": "RECONCILED",
            "task_id": task_id,
            "gate": gate_name,
            "reviewer": reviewer,
            "outcome": outcome,
            "notes": notes,
            "at_utc": now,
        })
        return self._persist_record(
            task_id=task_id,
            gate_name=gate_name,
            from_status=UNKNOWN_PENDING_RECONCILIATION,
            to_status=target_status,
            entry=updated,
            actor=reviewer,
            event="RECONCILED",
            reason=f"{outcome}: {notes}",
        )

    def get_gate_record(self, task_id: str, gate_name: str) -> dict[str, Any] | None:
        rec = self._current_record(task_id, gate_name)
        return dict(rec) if rec is not None else None

    def get_audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit_log)

    def compute_metrics(self) -> dict[str, Any]:
        decisions = [e for e in self._audit_log if e["event"] in {"APPROVED", "REJECTED_REWORK"}]
        reworks = sum(1 for e in decisions if e["event"] == "REJECTED_REWORK")
        approved = sum(1 for e in decisions if e["event"] == "APPROVED")
        return {
            "total_gate_requests": len(self._state),
            "approved_decisions": approved,
            "rework_decisions": reworks,
            "rework_rate": round(reworks / max(1, len(decisions)), 4),
        }
