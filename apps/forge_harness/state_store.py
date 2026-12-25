"""Authoritative SQLite State Store, Request State Machine & Execution Lease Manager (Phase 1 P0).

Provides the single authoritative cross-process persistence layer for AegisForge Phase 1:
  - Canonical serialization & deterministic `payload_sha256` / `release_idempotency_key` /
    collision-free `candidate_release_id`
  - Strict `RequestState` finite state machine (`ALLOWED_REQUEST_TRANSITIONS`) preventing
    ordinary execution/approval paths from overwriting `UNKNOWN_PENDING_RECONCILIATION` or
    active `IN_PROGRESS` executions
  - Conservative execution lease (`execution_leases`) with cross-platform process liveness
    probe that NEVER treats Windows `ERROR_ACCESS_DENIED (5)` as dead
  - SQLite WAL + `BEGIN IMMEDIATE` ACID transactions across:
      `requests`, `execution_leases`, `release_operations`, `hitl_gates`, `state_transition_audit`
  - Explicit corruption fail-closed detection (`StateStoreCorruptionError`) — never silently
    recreates an empty DB over a corrupted file.

Note on transaction boundary:
  SQLite provides ACID transactions across its internal tables, NOT across external filesystem
  release snapshots (`sandbox_releases/`). External publish side effects and SQLite completion
  commits therefore have a documented crash window mitigated by deterministic
  `release_idempotency_key`, pre-publish `INTENT_COMMITTED` persistence, and physical-evidence
  reconciliation (`loop.reconcile()`).
"""
from __future__ import annotations

import ctypes
import datetime
import hashlib
import json
import math
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Iterator

_SAFE_RELEASE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")
_SQLITE_HEADER_MAGIC = b"SQLite format 3\x00"


# ---------------------------------------------------------------------------
# Typed Exceptions (shared with hitl_gates.py & unified_balance_loop.py)
# ---------------------------------------------------------------------------
class ApprovalRequiredError(PermissionError):
    """Raised when an operation attempts to cross a hard HITL gate without approval."""


class ReconciliationRequiredError(ApprovalRequiredError):
    """Raised when a request/gate is in UNKNOWN_PENDING_RECONCILIATION and blocks ordinary entry."""


class ExecutionBlockedUnverifiedError(ReconciliationRequiredError):
    """Raised when a lease expired but owner process death could not be reliably confirmed."""


class ExecutionInProgressError(RuntimeError):
    """Raised when a concurrent executor attempts to run an already active IN_PROGRESS request."""


class IllegalStateTransitionError(RuntimeError):
    """Raised when any state transition violates ALLOWED_REQUEST_TRANSITIONS or ALLOWED_HITL_TRANSITIONS."""


class HITLTransitionConflictError(IllegalStateTransitionError):
    """Raised when a concurrent HITL gate transition fails its atomic SQLite state precondition."""


class IdempotencyPayloadConflictError(ValueError):
    """Raised when the same request_id is submitted with a conflicting canonical payload_sha256."""


class StateStoreCorruptionError(RuntimeError):
    """Raised immediately when the SQLite state store file is corrupted or unreadable."""


class BudgetExceededError(RuntimeError):
    """Raised immediately when a task or global budget scope exceeds its hard USD cap."""


class BillingReconciliationRequiredError(ReconciliationRequiredError):
    """Raised when a request has an unresolved BILLING_UNKNOWN_HELD or orphaned RESERVED charge."""


class BudgetReservationConflictError(RuntimeError):
    """Raised when a duplicate or conflicting budget reservation is attempted."""


class ProviderClientNonBillingError(RuntimeError):
    """Deterministic pre-dispatch or client-rejected error proven not to have incurred provider billing."""

    def __init__(self, message: str, *, http_status: int | None = None, error_code: str = "CLIENT_NON_BILLING") -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code


class BillingMode(StrEnum):
    SIMULATED = "SIMULATED"
    REAL_CLOUD = "REAL_CLOUD"


class BudgetReservationState(StrEnum):
    RESERVED = "RESERVED"
    SETTLED = "SETTLED"
    RELEASED = "RELEASED"
    BILLING_UNKNOWN_HELD = "BILLING_UNKNOWN_HELD"
    RECONCILED_SETTLED = "RECONCILED_SETTLED"
    RECONCILED_RELEASED = "RECONCILED_RELEASED"


ALLOWED_BUDGET_TRANSITIONS: dict[BudgetReservationState, frozenset[BudgetReservationState]] = {
    BudgetReservationState.RESERVED: frozenset({
        BudgetReservationState.SETTLED,
        BudgetReservationState.RELEASED,
        BudgetReservationState.BILLING_UNKNOWN_HELD,
    }),
    BudgetReservationState.BILLING_UNKNOWN_HELD: frozenset({
        BudgetReservationState.RECONCILED_SETTLED,
        BudgetReservationState.RECONCILED_RELEASED,
    }),
    BudgetReservationState.SETTLED: frozenset(),
    BudgetReservationState.RELEASED: frozenset(),
    BudgetReservationState.RECONCILED_SETTLED: frozenset(),
    BudgetReservationState.RECONCILED_RELEASED: frozenset(),
}


def validate_budget_transition(current: BudgetReservationState | str, target: BudgetReservationState | str) -> None:
    cur_s = BudgetReservationState(str(current))
    tgt_s = BudgetReservationState(str(target))
    allowed = ALLOWED_BUDGET_TRANSITIONS.get(cur_s, frozenset())
    if tgt_s not in allowed:
        raise IllegalStateTransitionError(
            f"Illegal budget reservation transition {cur_s.value} -> {tgt_s.value}. "
            f"Allowed targets: {sorted(s.value for s in allowed)}."
        )


# ---------------------------------------------------------------------------
# Strict Request Main State Machine (Distinct from HITL Gate States)
# ---------------------------------------------------------------------------
class RequestState(StrEnum):
    RECEIVED = "RECEIVED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCEEDED = "SUCCEEDED"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    TERMINAL_FAILURE = "TERMINAL_FAILURE"
    UNKNOWN_PENDING_RECONCILIATION = "UNKNOWN_PENDING_RECONCILIATION"
    RECONCILED_SUCCEEDED = "RECONCILED_SUCCEEDED"
    RECONCILED_FAILED = "RECONCILED_FAILED"


TERMINAL_REQUEST_STATES: frozenset[RequestState] = frozenset({
    RequestState.SUCCEEDED,
    RequestState.TERMINAL_FAILURE,
    RequestState.RECONCILED_SUCCEEDED,
    RequestState.RECONCILED_FAILED,
})

ALLOWED_REQUEST_TRANSITIONS: dict[RequestState, frozenset[RequestState]] = {
    RequestState.RECEIVED: frozenset({
        RequestState.PENDING_APPROVAL,
        RequestState.RETRYABLE_FAILURE,
        RequestState.TERMINAL_FAILURE,
    }),
    RequestState.PENDING_APPROVAL: frozenset({
        RequestState.APPROVED,
        RequestState.RETRYABLE_FAILURE,
        RequestState.TERMINAL_FAILURE,
    }),
    RequestState.APPROVED: frozenset({
        RequestState.IN_PROGRESS,
        RequestState.RETRYABLE_FAILURE,
        RequestState.TERMINAL_FAILURE,
        RequestState.UNKNOWN_PENDING_RECONCILIATION,
    }),
    RequestState.IN_PROGRESS: frozenset({
        RequestState.SUCCEEDED,
        RequestState.RETRYABLE_FAILURE,
        RequestState.TERMINAL_FAILURE,
        RequestState.UNKNOWN_PENDING_RECONCILIATION,
    }),
    RequestState.RETRYABLE_FAILURE: frozenset({
        RequestState.RECEIVED,
    }),
    RequestState.UNKNOWN_PENDING_RECONCILIATION: frozenset({
        RequestState.RECONCILED_SUCCEEDED,
        RequestState.RECONCILED_FAILED,
    }),
    RequestState.SUCCEEDED: frozenset(),
    RequestState.TERMINAL_FAILURE: frozenset(),
    RequestState.RECONCILED_SUCCEEDED: frozenset(),
    RequestState.RECONCILED_FAILED: frozenset(),
}


def validate_request_transition(current: RequestState | str, target: RequestState | str) -> None:
    cur_s = RequestState(str(current))
    tgt_s = RequestState(str(target))
    allowed = ALLOWED_REQUEST_TRANSITIONS.get(cur_s, frozenset())
    if tgt_s not in allowed:
        raise IllegalStateTransitionError(
            f"Illegal request state transition {cur_s.value} -> {tgt_s.value}. "
            f"Allowed targets: {sorted(s.value for s in allowed)}."
        )


# ---------------------------------------------------------------------------
# Canonical Serialization & Deterministic Keys
# ---------------------------------------------------------------------------
def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def utc_after_seconds_iso(seconds: float) -> str:
    dt = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=float(seconds))
    return dt.isoformat().replace("+00:00", "Z")


def parse_utc_iso(ts: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def canonicalize_value(value: Any) -> Any:
    """Deterministic canonical normalization:
    - Dict keys sorted after Unicode NFC normalization
    - Explicit None preserved
    - Arrays preserve exact element order
    - Integers & booleans preserved; finite integer-valued floats canonicalized to int; NaN/Inf rejected
    """
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Non-finite float is forbidden in canonical serialization.")
        if value == 0.0:
            return 0
        return int(value) if value.is_integer() else value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {
            unicodedata.normalize("NFC", str(k)): canonicalize_value(v)
            for k, v in sorted(value.items(), key=lambda kv: unicodedata.normalize("NFC", str(kv[0])))
        }
    if isinstance(value, (list, tuple)):
        return [canonicalize_value(item) for item in value]
    raise TypeError(f"Unsupported type for canonical serialization: {type(value).__name__}")


def canonical_json_bytes(obj: Any) -> bytes:
    raw = json.dumps(
        canonicalize_value(obj),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return raw.encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def compute_request_payload_sha256(payload: dict[str, Any]) -> str:
    return canonical_sha256(payload)


def compute_release_idempotency_key(
    *,
    request_id: str,
    base_release_id: str,
    canonical_patch: dict[str, Any],
) -> str:
    patch_sha = canonical_sha256(canonical_patch)
    envelope = {
        "schema": "aegisforge-release-idem-v1",
        "request_id": request_id,
        "base_release_id": base_release_id,
        "canonical_patch_sha256": patch_sha,
    }
    return canonical_sha256(envelope)


def derive_candidate_release_id(request_id: str, release_idempotency_key: str) -> str:
    """Derive a deterministic, ContentReleaseManager-compliant, collision-resistant candidate_release_id.

    Format: `rel_cand_<safe_slug[:12]>_<release_idempotency_key[:32]>`
    - Max length: 9 + 12 + 1 + 32 = 54 <= 64 chars
    - Carries 128-bit cryptographic hash suffix so distinct request_ids whose sanitized slugs
      collide (e.g. `req/1` vs `req_1`) NEVER collide.
    """
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "", str(request_id)).strip("._-")
    while ".." in cleaned:
        cleaned = cleaned.replace("..", "_")
    slug = (cleaned[:12] or "req").strip("._-") or "req"
    cand_id = f"rel_cand_{slug}_{release_idempotency_key[:32]}"
    if not _SAFE_RELEASE_ID_RE.match(cand_id) or ".." in cand_id:
        cand_id = f"rel_cand_{release_idempotency_key[:32]}"
    return cand_id


def atomic_write_json_file(target: Path, payload: Any) -> None:
    """Single-file atomic write (sibling temp + flush + os.fsync + os.replace).
    NOTE: guarantees single-file crash integrity on local storage, NOT cross-file ACID transactions.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    tmp_path = target.parent / f".{target.name}.tmp.{uuid.uuid4().hex}"
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


# ---------------------------------------------------------------------------
# Conservative Cross-Platform Process Probe (NEVER reuses buggy isolation._is_pid_alive)
# ---------------------------------------------------------------------------
class ProcessProbeStatus(StrEnum):
    ALIVE = "ALIVE"
    DEAD = "DEAD"
    UNKNOWN = "UNKNOWN"


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


def get_process_creation_time(pid: int) -> int | None:
    """Return 100ns Windows FILETIME creation timestamp for `pid`, or None if unavailable."""
    if os.name != "nt" or not isinstance(pid, int) or pid <= 0:
        return None
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        ct = _FILETIME()
        et = _FILETIME()
        kt = _FILETIME()
        ut = _FILETIME()
        ok = kernel32.GetProcessTimes(
            handle,
            ctypes.byref(ct),
            ctypes.byref(et),
            ctypes.byref(kt),
            ctypes.byref(ut),
        )
        if not ok:
            return None
        return (int(ct.dwHighDateTime) << 32) | int(ct.dwLowDateTime)
    finally:
        kernel32.CloseHandle(handle)


def conservative_probe_process(
    pid: int | None,
    expected_create_time: int | None = None,
) -> tuple[ProcessProbeStatus, str]:
    """Conservative tri-state process liveness probe (`ALIVE | DEAD | UNKNOWN`).

    - Windows: checks `GetLastError()` when `OpenProcess` fails. `ERROR_ACCESS_DENIED (5)`
      is treated conservatively as `ALIVE` (never falsely declared `DEAD`). Only
      `ERROR_INVALID_PARAMETER (87)`, non-STILL_ACTIVE exit code, or creation-time mismatch
      (PID reuse) returns `DEAD`.
    - POSIX: `ProcessLookupError` -> `DEAD`, `PermissionError` -> `ALIVE`, other -> `UNKNOWN`.
    """
    if not isinstance(pid, int) or pid <= 0:
        return (ProcessProbeStatus.UNKNOWN, f"Invalid or missing owner_pid={pid!r}")

    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        ERROR_ACCESS_DENIED = 5
        ERROR_INVALID_PARAMETER = 87
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            err = ctypes.get_last_error()
            if err == ERROR_INVALID_PARAMETER:
                return (ProcessProbeStatus.DEAD, "Windows OpenProcess ERROR_INVALID_PARAMETER (87)")
            if err == ERROR_ACCESS_DENIED:
                return (ProcessProbeStatus.ALIVE, "Windows OpenProcess ERROR_ACCESS_DENIED (5) - conservative ALIVE")
            return (ProcessProbeStatus.UNKNOWN, f"Windows OpenProcess unknown error={err}")
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                err = ctypes.get_last_error()
                return (ProcessProbeStatus.UNKNOWN, f"GetExitCodeProcess failed error={err}")
            if exit_code.value != STILL_ACTIVE:
                return (ProcessProbeStatus.DEAD, f"Process exited with code={exit_code.value}")
            if expected_create_time is not None:
                actual_ct = get_process_creation_time(pid)
                if actual_ct is not None and actual_ct != expected_create_time:
                    return (
                        ProcessProbeStatus.DEAD,
                        f"PID reuse detected (expected_ct={expected_create_time}, actual_ct={actual_ct})",
                    )
            return (ProcessProbeStatus.ALIVE, "Process STILL_ACTIVE")
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
        return (ProcessProbeStatus.ALIVE, "POSIX kill(pid, 0) succeeded")
    except ProcessLookupError:
        return (ProcessProbeStatus.DEAD, "POSIX ProcessLookupError")
    except PermissionError:
        return (ProcessProbeStatus.ALIVE, "POSIX PermissionError - conservative ALIVE")
    except OSError as exc:
        return (ProcessProbeStatus.UNKNOWN, f"POSIX probe error: {exc}")


ProcessProbeFn = Callable[[int | None, int | None], tuple[ProcessProbeStatus, str]]


# ---------------------------------------------------------------------------
# Authoritative SQLite State Store (`WAL` + `BEGIN IMMEDIATE` + 5 Tables)
# ---------------------------------------------------------------------------
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    payload_sha256 TEXT NOT NULL,
    status TEXT NOT NULL,
    execution_id TEXT,
    base_release_id TEXT,
    candidate_release_id TEXT,
    release_idempotency_key TEXT,
    expected_bundle_sha256 TEXT,
    result_json TEXT,
    error_detail TEXT DEFAULT '',
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS execution_leases (
    request_id TEXT PRIMARY KEY,
    execution_id TEXT NOT NULL,
    owner_pid INTEGER NOT NULL,
    owner_process_create_time INTEGER,
    lease_acquired_at TEXT NOT NULL,
    lease_expires_at TEXT NOT NULL,
    last_heartbeat_at TEXT NOT NULL,
    lease_status TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES requests(request_id)
);

CREATE TABLE IF NOT EXISTS release_operations (
    release_idempotency_key TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    base_release_id TEXT NOT NULL,
    candidate_release_id TEXT NOT NULL UNIQUE,
    expected_bundle_sha256 TEXT NOT NULL,
    status TEXT NOT NULL,
    manifest_sha256 TEXT,
    bundle_sha256 TEXT,
    evidence_json TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES requests(request_id)
);

CREATE TABLE IF NOT EXISTS hitl_gates (
    task_id TEXT NOT NULL,
    gate_name TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    rework_count INTEGER NOT NULL DEFAULT 0,
    reviewer TEXT,
    decision_notes TEXT,
    execution_id TEXT,
    execution_status TEXT,
    artifact_ref TEXT,
    crash_detail TEXT,
    reconciled_by TEXT,
    reconciliation_outcome TEXT,
    reconciliation_notes TEXT,
    requested_at_utc TEXT NOT NULL,
    decided_at_utc TEXT,
    updated_at_utc TEXT NOT NULL,
    PRIMARY KEY (task_id, gate_name)
);

CREATE TABLE IF NOT EXISTS state_transition_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS budget_ledgers (
    scope_key TEXT PRIMARY KEY,
    budget_limit_usd REAL NOT NULL,
    billing_mode TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS budget_reservations (
    reservation_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    task_scope_key TEXT NOT NULL,
    global_scope_key TEXT NOT NULL,
    billing_mode TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    tier TEXT NOT NULL,
    estimated_prompt_tokens INTEGER NOT NULL,
    max_completion_tokens INTEGER NOT NULL,
    reserved_usd REAL NOT NULL,
    actual_prompt_tokens INTEGER,
    actual_completion_tokens INTEGER,
    actual_usd REAL,
    usage_source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    http_status INTEGER,
    error_code TEXT NOT NULL DEFAULT '',
    error_detail TEXT NOT NULL DEFAULT '',
    reconciled_by TEXT NOT NULL DEFAULT '',
    reconciled_notes TEXT NOT NULL DEFAULT '',
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    UNIQUE(request_id, execution_id, attempt),
    FOREIGN KEY (request_id) REFERENCES requests(request_id)
);
"""


class SQLiteHarnessStateStore:
    """Single authoritative SQLite WAL state store for Phase 1 reliability remediation."""

    def __init__(self, db_path: Path, *, busy_timeout_ms: int = 5000) -> None:
        self.db_path = Path(db_path).resolve()
        self.busy_timeout_ms = int(busy_timeout_ms)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._verify_or_initialize()

    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(
                str(self.db_path),
                timeout=max(1.0, self.busy_timeout_ms / 1000.0),
                isolation_level=None,  # Explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK
            )
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms};")
            conn.execute("PRAGMA foreign_keys = ON;")
            return conn
        except sqlite3.DatabaseError as exc:
            raise StateStoreCorruptionError(f"Failed to open SQLite state store '{self.db_path}': {exc}") from exc

    def _verify_or_initialize(self) -> None:
        # Fail closed on non-empty corrupted file BEFORE SQLite tries anything destructive
        if self.db_path.exists() and self.db_path.stat().st_size > 0:
            try:
                with open(self.db_path, "rb") as f:
                    header = f.read(16)
            except OSError as exc:
                raise StateStoreCorruptionError(f"Cannot read SQLite file '{self.db_path}': {exc}") from exc
            if header != _SQLITE_HEADER_MAGIC:
                raise StateStoreCorruptionError(
                    f"Corrupted SQLite database header in '{self.db_path}' (refusing to silently recreate)."
                )

        conn = self._connect()
        try:
            if self.db_path.exists() and self.db_path.stat().st_size > 0:
                row = conn.execute("PRAGMA quick_check;").fetchone()
                if row is None or str(row[0]).lower() != "ok":
                    raise StateStoreCorruptionError(
                        f"SQLite PRAGMA quick_check failed for '{self.db_path}': {row[0] if row else None}"
                    )
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = FULL;")
            conn.execute("BEGIN IMMEDIATE;")
            try:
                for stmt in SCHEMA_SQL.strip().split(";"):
                    s = stmt.strip()
                    if s:
                        conn.execute(s + ";")
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        except StateStoreCorruptionError:
            raise
        except sqlite3.DatabaseError as exc:
            raise StateStoreCorruptionError(f"Corrupted SQLite state store '{self.db_path}': {exc}") from exc
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                yield conn
                conn.execute("COMMIT;")
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    pass
                raise
        except sqlite3.DatabaseError as exc:
            if "not a database" in str(exc).lower() or "malformed" in str(exc).lower():
                raise StateStoreCorruptionError(f"SQLite corruption detected: {exc}") from exc
            raise
        finally:
            conn.close()

    def _audit(
        self,
        conn: sqlite3.Connection,
        *,
        entity_type: str,
        entity_id: str,
        from_status: str | None,
        to_status: str,
        actor: str,
        reason: str = "",
        evidence: dict[str, Any] | None = None,
        at_utc: str | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO state_transition_audit
                (entity_type, entity_id, from_status, to_status, actor, reason, evidence_json, at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entity_type,
                entity_id,
                from_status,
                to_status,
                actor,
                reason,
                json.dumps(evidence or {}, ensure_ascii=False),
                at_utc or utc_now_iso(),
            ),
        )

    # ------------------------------------------------------------------
    # Read Helpers
    # ------------------------------------------------------------------
    def get_request(self, request_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get_lease(self, request_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM execution_leases WHERE request_id = ?", (request_id,)).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get_release_operation(self, request_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM release_operations WHERE request_id = ?", (request_id,)).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get_release_operation_by_key(self, release_idempotency_key: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM release_operations WHERE release_idempotency_key = ?",
                (release_idempotency_key,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def get_audit_entries(self, entity_id: str | None = None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if entity_id is not None:
                rows = conn.execute(
                    "SELECT * FROM state_transition_audit WHERE entity_id = ? ORDER BY audit_id ASC",
                    (entity_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM state_transition_audit ORDER BY audit_id ASC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Atomic Request Admission, Lease Check & Crash Detection
    # ------------------------------------------------------------------
    def admit_or_check_request(
        self,
        *,
        request_id: str,
        payload_sha256: str,
        execution_id: str,
        owner_pid: int,
        owner_create_time: int | None,
        lease_ttl_seconds: float,
        process_probe: ProcessProbeFn = conservative_probe_process,
        allow_retry_failed: bool = False,
    ) -> dict[str, Any]:
        """Atomically admit a new request, replay a terminal request, reject conflicting payload,
        reject concurrent active execution, or transition a confirmed-dead IN_PROGRESS execution
        to UNKNOWN_PENDING_RECONCILIATION.
        """
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat().replace("+00:00", "Z")
        expires_iso = (now_dt + datetime.timedelta(seconds=float(lease_ttl_seconds))).isoformat().replace("+00:00", "Z")

        with self.transaction() as conn:
            row_obj = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if row_obj is None:
                conn.execute(
                    """
                    INSERT INTO requests
                        (request_id, payload_sha256, status, execution_id, created_at_utc, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (request_id, payload_sha256, RequestState.RECEIVED.value, execution_id, now_iso, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO execution_leases
                        (request_id, execution_id, owner_pid, owner_process_create_time,
                         lease_acquired_at, lease_expires_at, last_heartbeat_at, lease_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
                    """,
                    (request_id, execution_id, int(owner_pid), owner_create_time, now_iso, expires_iso, now_iso),
                )
                self._audit(
                    conn,
                    entity_type="REQUEST",
                    entity_id=request_id,
                    from_status=None,
                    to_status=RequestState.RECEIVED.value,
                    actor=f"pid:{owner_pid}",
                    reason="Request admitted with active execution lease",
                    evidence={"execution_id": execution_id, "payload_sha256": payload_sha256},
                    at_utc=now_iso,
                )
                return {"action": "PROCEED", "status": RequestState.RECEIVED.value}

            row = dict(row_obj)
            # 1. Payload conflict check ALWAYS comes first
            if row["payload_sha256"] != payload_sha256:
                raise IdempotencyPayloadConflictError(
                    f"IDEMPOTENCY_PAYLOAD_CONFLICT: request_id='{request_id}' already registered with "
                    f"payload_sha256={row['payload_sha256'][:12]} != {payload_sha256[:12]}"
                )

            cur_status = RequestState(row["status"])

            # 2. UNKNOWN is strictly non-overwritable by ordinary execute()
            if cur_status == RequestState.UNKNOWN_PENDING_RECONCILIATION:
                raise ReconciliationRequiredError(
                    f"REQUEST_UNKNOWN_BLOCKED: request_id='{request_id}' is in "
                    f"{RequestState.UNKNOWN_PENDING_RECONCILIATION.value}; call loop.reconcile()."
                )

            # 3. Terminal states: replay idempotently without ever resetting state or re-running side effects
            if cur_status in TERMINAL_REQUEST_STATES:
                return {"action": "REPLAY", "status": cur_status.value, "row": row}

            # 4. Check lease for IN_PROGRESS or any other active non-terminal execution
            lease_obj = conn.execute("SELECT * FROM execution_leases WHERE request_id = ?", (request_id,)).fetchone()
            lease = dict(lease_obj) if lease_obj is not None else None
            rel_op_obj = conn.execute("SELECT * FROM release_operations WHERE request_id = ?", (request_id,)).fetchone()
            has_publish_intent = rel_op_obj is not None

            # C-05 / Phase 2 Guard: Check unresolved budget reservations BEFORE any lease takeover!
            held_billing = conn.execute(
                "SELECT reservation_id, status FROM budget_reservations WHERE request_id = ? AND status = 'BILLING_UNKNOWN_HELD'",
                (request_id,),
            ).fetchall()
            if held_billing:
                ids = [r["reservation_id"] for r in held_billing]
                self._audit(
                    conn,
                    entity_type="BUDGET_RESERVATION",
                    entity_id=request_id,
                    from_status="BILLING_UNKNOWN_HELD",
                    to_status="BILLING_UNKNOWN_HELD",
                    actor=f"pid:{owner_pid}",
                    reason=f"Blocked re-entry due to unresolved BILLING_UNKNOWN_HELD reservations: {ids}",
                    evidence={"reservation_ids": ids},
                    at_utc=now_iso,
                )
                return {
                    "action": "RAISE_BILLING_RECONCILIATION",
                    "detail": f"BILLING_RECONCILIATION_REQUIRED: request_id='{request_id}' has unresolved "
                    f"BILLING_UNKNOWN_HELD reservation(s) {ids}; reconcile via reconcile_billing() first.",
                }

            active_reserved = conn.execute(
                "SELECT reservation_id FROM budget_reservations WHERE request_id = ? AND status = 'RESERVED'",
                (request_id,),
            ).fetchall()
            has_active_reserved_budget = len(active_reserved) > 0

            if cur_status == RequestState.IN_PROGRESS or has_publish_intent or has_active_reserved_budget:
                if lease is None or lease.get("owner_pid") is None or not lease.get("lease_expires_at"):
                    # C-03 Fix: commit audit record BEFORE raising ExecutionBlockedUnverifiedError!
                    self._audit(
                        conn,
                        entity_type="LEASE",
                        entity_id=request_id,
                        from_status=cur_status.value,
                        to_status=cur_status.value,
                        actor=f"pid:{owner_pid}",
                        reason="Incomplete or missing execution lease metadata; conservative block",
                        at_utc=now_iso,
                    )
                    return {
                        "action": "RAISE_BLOCKED_UNVERIFIED",
                        "detail": f"LEASE_UNVERIFIED: request_id='{request_id}' has missing/incomplete lease metadata; "
                        "refusing to assume owner death or re-publish.",
                    }

                try:
                    exp_dt = parse_utc_iso(str(lease["lease_expires_at"]))
                except ValueError:
                    self._audit(
                        conn,
                        entity_type="LEASE",
                        entity_id=request_id,
                        from_status=cur_status.value,
                        to_status=cur_status.value,
                        actor=f"pid:{owner_pid}",
                        reason="Corrupted lease_expires_at timestamp; conservative block",
                        at_utc=now_iso,
                    )
                    return {
                        "action": "RAISE_BLOCKED_UNVERIFIED",
                        "detail": f"LEASE_CORRUPTED: request_id='{request_id}' has unparseable lease_expires_at.",
                    }

                if lease["lease_status"] == "ACTIVE" and exp_dt > now_dt:
                    raise ExecutionInProgressError(
                        f"EXECUTION_IN_PROGRESS: request_id='{request_id}' is actively held by "
                        f"execution_id='{lease['execution_id']}' (pid={lease['owner_pid']}, expires={lease['lease_expires_at']})."
                    )

                # Lease expired -> conservatively probe original owner process
                probe_status, probe_detail = process_probe(lease.get("owner_pid"), lease.get("owner_process_create_time"))
                if probe_status == ProcessProbeStatus.ALIVE:
                    raise ExecutionInProgressError(
                        f"EXECUTION_OWNER_STILL_ALIVE: request_id='{request_id}' lease expired but owner "
                        f"pid={lease['owner_pid']} is still ALIVE ({probe_detail}); keeping active state."
                    )

                if probe_status == ProcessProbeStatus.DEAD:
                    # Freeze any orphaned RESERVED budget reservations to BILLING_UNKNOWN_HELD (NEVER auto-release!)
                    if has_active_reserved_budget:
                        frozen_ids = [r["reservation_id"] for r in active_reserved]
                        for rid in frozen_ids:
                            conn.execute(
                                """
                                UPDATE budget_reservations
                                SET status = 'BILLING_UNKNOWN_HELD',
                                    usage_source = 'UNAVAILABLE',
                                    error_code = 'ORPHAN_RESERVED_FROZEN',
                                    error_detail = ?,
                                    updated_at_utc = ?
                                WHERE reservation_id = ? AND status = 'RESERVED'
                                """,
                                (
                                    f"Owner pid={lease['owner_pid']} confirmed DEAD with unsettled RESERVED charge: {probe_detail}",
                                    now_iso,
                                    rid,
                                ),
                            )
                            self._audit(
                                conn,
                                entity_type="BUDGET_RESERVATION",
                                entity_id=request_id,
                                from_status="RESERVED",
                                to_status="BILLING_UNKNOWN_HELD",
                                actor=f"pid:{owner_pid}",
                                reason=f"ORPHAN_RESERVED_FROZEN: reservation={rid} frozen after confirmed dead owner",
                                evidence={"reservation_id": rid, "probe_detail": probe_detail},
                                at_utc=now_iso,
                            )
                        conn.execute(
                            "UPDATE execution_leases SET lease_status = 'EXPIRED_DEAD', last_heartbeat_at = ? WHERE request_id = ?",
                            (now_iso, request_id),
                        )
                        if cur_status not in {RequestState.IN_PROGRESS, RequestState.APPROVED} and not has_publish_intent:
                            return {
                                "action": "RAISE_BILLING_RECONCILIATION",
                                "detail": f"ORPHAN_RESERVED_FROZEN: owner pid={lease['owner_pid']} confirmed DEAD "
                                f"({probe_detail}); froze {frozen_ids} to BILLING_UNKNOWN_HELD.",
                            }

                    # Confirmed dead while IN_PROGRESS / publish intent -> transition atomically to UNKNOWN_PENDING_RECONCILIATION
                    if cur_status == RequestState.IN_PROGRESS or has_publish_intent:
                        validate_request_transition(cur_status, RequestState.UNKNOWN_PENDING_RECONCILIATION)
                        conn.execute(
                            "UPDATE requests SET status = ?, error_detail = ?, updated_at_utc = ? WHERE request_id = ?",
                            (
                                RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                                f"Previous executor pid={lease['owner_pid']} confirmed DEAD while {cur_status.value}: {probe_detail}",
                                now_iso,
                                request_id,
                            ),
                        )
                        conn.execute(
                            "UPDATE execution_leases SET lease_status = 'EXPIRED_DEAD', last_heartbeat_at = ? WHERE request_id = ?",
                            (now_iso, request_id),
                        )
                        conn.execute(
                            """
                            UPDATE hitl_gates
                            SET status = ?, execution_status = 'UNKNOWN', crash_detail = ?, updated_at_utc = ?
                            WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                            """,
                            (
                                RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                                f"Confirmed dead executor pid={lease['owner_pid']}: {probe_detail}",
                                now_iso,
                                request_id,
                            ),
                        )
                        if has_publish_intent:
                            conn.execute(
                                "UPDATE release_operations SET status = 'UNKNOWN', updated_at_utc = ? WHERE request_id = ?",
                                (now_iso, request_id),
                            )
                        self._audit(
                            conn,
                            entity_type="REQUEST",
                            entity_id=request_id,
                            from_status=cur_status.value,
                            to_status=RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                            actor=f"pid:{owner_pid}",
                            reason=f"Confirmed dead owner pid={lease['owner_pid']} -> UNKNOWN_PENDING_RECONCILIATION",
                            evidence={"probe_detail": probe_detail, "previous_execution_id": lease["execution_id"]},
                            at_utc=now_iso,
                        )
                        return {
                            "action": "RAISE_UNKNOWN_AFTER_DEAD_TRANSITION",
                            "detail": f"Previous executor pid={lease['owner_pid']} confirmed DEAD ({probe_detail}); "
                            f"request_id='{request_id}' transitioned to UNKNOWN_PENDING_RECONCILIATION.",
                        }

                # ProcessProbeStatus.UNKNOWN -> conservative block; keep active state, mark EXPIRED_UNVERIFIED
                conn.execute(
                    "UPDATE execution_leases SET lease_status = 'EXPIRED_UNVERIFIED', last_heartbeat_at = ? WHERE request_id = ?",
                    (now_iso, request_id),
                )
                self._audit(
                    conn,
                    entity_type="LEASE",
                    entity_id=request_id,
                    from_status=cur_status.value,
                    to_status=cur_status.value,
                    actor=f"pid:{owner_pid}",
                    reason=f"Lease expired but owner status UNKNOWN ({probe_detail}); keeping blocked",
                    evidence={"probe_detail": probe_detail, "owner_pid": lease.get("owner_pid")},
                    at_utc=now_iso,
                )
                return {
                    "action": "RAISE_BLOCKED_UNVERIFIED",
                    "detail": f"Lease expired for request_id='{request_id}' but owner pid={lease.get('owner_pid')} "
                    f"status is UNKNOWN ({probe_detail}); refusing to assume death or re-publish.",
                }

            # 5. Non-terminal pre-publish states (`RECEIVED`, `PENDING_APPROVAL`, `APPROVED`, `RETRYABLE_FAILURE`)
            if lease is not None and lease["lease_status"] == "ACTIVE":
                try:
                    exp_dt = parse_utc_iso(str(lease["lease_expires_at"]))
                except ValueError:
                    exp_dt = now_dt
                if exp_dt > now_dt:
                    raise ExecutionInProgressError(
                        f"EXECUTION_IN_PROGRESS: request_id='{request_id}' is actively held in state {cur_status.value} "
                        f"by execution_id='{lease['execution_id']}' (pid={lease['owner_pid']})."
                    )

            if cur_status == RequestState.RETRYABLE_FAILURE and not allow_retry_failed:
                return {"action": "REPLAY", "status": cur_status.value, "row": row}

            if cur_status == RequestState.RETRYABLE_FAILURE:
                validate_request_transition(cur_status, RequestState.RECEIVED)
                conn.execute(
                    "UPDATE requests SET status = ?, execution_id = ?, updated_at_utc = ? WHERE request_id = ?",
                    (RequestState.RECEIVED.value, execution_id, now_iso, request_id),
                )
                cur_status = RequestState.RECEIVED

            # Re-acquire lease cleanly for resuming pre-publish PENDING_APPROVAL / APPROVED / RECEIVED
            conn.execute(
                """
                INSERT INTO execution_leases
                    (request_id, execution_id, owner_pid, owner_process_create_time,
                     lease_acquired_at, lease_expires_at, last_heartbeat_at, lease_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
                ON CONFLICT(request_id) DO UPDATE SET
                    execution_id = excluded.execution_id,
                    owner_pid = excluded.owner_pid,
                    owner_process_create_time = excluded.owner_process_create_time,
                    lease_acquired_at = excluded.lease_acquired_at,
                    lease_expires_at = excluded.lease_expires_at,
                    last_heartbeat_at = excluded.last_heartbeat_at,
                    lease_status = 'ACTIVE'
                """,
                (request_id, execution_id, int(owner_pid), owner_create_time, now_iso, expires_iso, now_iso),
            )
            conn.execute(
                "UPDATE requests SET execution_id = ?, updated_at_utc = ? WHERE request_id = ?",
                (execution_id, now_iso, request_id),
            )
            return {"action": "PROCEED", "status": cur_status.value}

    def admit_or_raise(
        self,
        *,
        request_id: str,
        payload_sha256: str,
        execution_id: str,
        owner_pid: int,
        owner_create_time: int | None,
        lease_ttl_seconds: float,
        process_probe: ProcessProbeFn = conservative_probe_process,
        allow_retry_failed: bool = False,
    ) -> dict[str, Any]:
        """Wrapper around `admit_or_check_request` that commits UNKNOWN/UNVERIFIED updates before raising."""
        outcome = self.admit_or_check_request(
            request_id=request_id,
            payload_sha256=payload_sha256,
            execution_id=execution_id,
            owner_pid=owner_pid,
            owner_create_time=owner_create_time,
            lease_ttl_seconds=lease_ttl_seconds,
            process_probe=process_probe,
            allow_retry_failed=allow_retry_failed,
        )
        if outcome["action"] == "RAISE_UNKNOWN_AFTER_DEAD_TRANSITION":
            raise ReconciliationRequiredError(outcome["detail"])
        if outcome["action"] == "RAISE_BILLING_RECONCILIATION":
            raise BillingReconciliationRequiredError(outcome["detail"])
        if outcome["action"] == "RAISE_BLOCKED_UNVERIFIED":
            raise ExecutionBlockedUnverifiedError(outcome["detail"])
        return outcome

    def extend_lease(self, request_id: str, execution_id: str, ttl_seconds: float) -> None:
        """Refresh active execution lease expiration before slow external calls (C-05 hardening)."""
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat().replace("+00:00", "Z")
        exp_iso = (now_dt + datetime.timedelta(seconds=float(ttl_seconds))).isoformat().replace("+00:00", "Z")
        with self.transaction() as conn:
            conn.execute(
                "UPDATE execution_leases SET lease_expires_at = ?, last_heartbeat_at = ? "
                "WHERE request_id = ? AND execution_id = ? AND lease_status = 'ACTIVE'",
                (exp_iso, now_iso, request_id, execution_id),
            )

    def transition_request(
        self,
        request_id: str,
        target_status: RequestState,
        *,
        actor: str,
        reason: str = "",
        result_json: str | None = None,
        error_detail: str | None = None,
        release_lease: bool = False,
        execution_id: str | None = None,
    ) -> None:
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if row_obj is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' not found in state store.")
            cur = RequestState(row_obj["status"])
            if cur != target_status:
                validate_request_transition(cur, target_status)
            conn.execute(
                """
                UPDATE requests
                SET status = ?,
                    result_json = COALESCE(?, result_json),
                    error_detail = COALESCE(?, error_detail),
                    updated_at_utc = ?
                WHERE request_id = ?
                """,
                (target_status.value, result_json, error_detail, now_iso, request_id),
            )
            if release_lease:
                if execution_id:
                    conn.execute(
                        "UPDATE execution_leases SET lease_status = 'RELEASED', last_heartbeat_at = ? "
                        "WHERE request_id = ? AND execution_id = ?",
                        (now_iso, request_id, execution_id),
                    )
                else:
                    conn.execute(
                        "UPDATE execution_leases SET lease_status = 'RELEASED', last_heartbeat_at = ? WHERE request_id = ?",
                        (now_iso, request_id),
                    )
            self._audit(
                conn,
                entity_type="REQUEST",
                entity_id=request_id,
                from_status=cur.value,
                to_status=target_status.value,
                actor=actor,
                reason=reason,
                at_utc=now_iso,
            )

    def release_lease(self, request_id: str, execution_id: str) -> None:
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                "UPDATE execution_leases SET lease_status = 'RELEASED', last_heartbeat_at = ? "
                "WHERE request_id = ? AND execution_id = ? AND lease_status = 'ACTIVE'",
                (now_iso, request_id, execution_id),
            )

    # ------------------------------------------------------------------
    # Section 5.3: Pre-Publish Atomic Intent Commit Transaction
    # ------------------------------------------------------------------
    def commit_publish_intent(
        self,
        *,
        request_id: str,
        execution_id: str,
        owner_pid: int,
        owner_create_time: int | None,
        lease_ttl_seconds: float,
        base_release_id: str,
        candidate_release_id: str,
        release_idempotency_key: str,
        expected_bundle_sha256: str,
    ) -> None:
        """Atomically persist publish intent + advance Request & Gate 3 to IN_PROGRESS BEFORE publish_release()."""
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now_iso = now_dt.isoformat().replace("+00:00", "Z")
        expires_iso = (now_dt + datetime.timedelta(seconds=float(lease_ttl_seconds))).isoformat().replace("+00:00", "Z")

        with self.transaction() as conn:
            req_row = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if req_row is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' not found.")
            cur_req = RequestState(req_row["status"])
            if cur_req != RequestState.APPROVED:
                raise IllegalStateTransitionError(
                    f"Cannot commit publish intent for '{request_id}': expected APPROVED, got {cur_req.value}"
                )

            gate_row = conn.execute(
                "SELECT status FROM hitl_gates WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'",
                (request_id,),
            ).fetchone()
            if gate_row is None or gate_row["status"] != "APPROVED":
                gst = gate_row["status"] if gate_row else "NOT_REQUESTED"
                raise ApprovalRequiredError(
                    f"GATE_3_RELEASE_PUBLISH for '{request_id}' must be APPROVED before publish intent (got {gst})"
                )

            existing_op = conn.execute(
                "SELECT * FROM release_operations WHERE release_idempotency_key = ?",
                (release_idempotency_key,),
            ).fetchone()
            if existing_op is not None:
                raise ExecutionInProgressError(
                    f"Duplicate release_idempotency_key='{release_idempotency_key}' already registered "
                    f"(status={existing_op['status']}, candidate={existing_op['candidate_release_id']})"
                )

            validate_request_transition(cur_req, RequestState.IN_PROGRESS)
            conn.execute(
                """
                INSERT INTO release_operations
                    (release_idempotency_key, request_id, base_release_id, candidate_release_id,
                     expected_bundle_sha256, status, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, 'INTENT_COMMITTED', ?, ?)
                """,
                (
                    release_idempotency_key,
                    request_id,
                    base_release_id,
                    candidate_release_id,
                    expected_bundle_sha256,
                    now_iso,
                    now_iso,
                ),
            )
            conn.execute(
                """
                UPDATE requests
                SET status = ?,
                    execution_id = ?,
                    base_release_id = ?,
                    candidate_release_id = ?,
                    release_idempotency_key = ?,
                    expected_bundle_sha256 = ?,
                    updated_at_utc = ?
                WHERE request_id = ?
                """,
                (
                    RequestState.IN_PROGRESS.value,
                    execution_id,
                    base_release_id,
                    candidate_release_id,
                    release_idempotency_key,
                    expected_bundle_sha256,
                    now_iso,
                    request_id,
                ),
            )
            conn.execute(
                """
                UPDATE hitl_gates
                SET status = 'IN_PROGRESS', execution_status = 'IN_PROGRESS', execution_id = ?, updated_at_utc = ?
                WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                """,
                (execution_id, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE execution_leases
                SET execution_id = ?, owner_pid = ?, owner_process_create_time = ?,
                    lease_expires_at = ?, last_heartbeat_at = ?, lease_status = 'ACTIVE'
                WHERE request_id = ?
                """,
                (execution_id, int(owner_pid), owner_create_time, expires_iso, now_iso, request_id),
            )
            self._audit(
                conn,
                entity_type="RELEASE_OP",
                entity_id=request_id,
                from_status=RequestState.APPROVED.value,
                to_status=RequestState.IN_PROGRESS.value,
                actor=f"pid:{owner_pid}",
                reason="Committed deterministic publish intent before publish_release()",
                evidence={
                    "candidate_release_id": candidate_release_id,
                    "release_idempotency_key": release_idempotency_key,
                    "expected_bundle_sha256": expected_bundle_sha256,
                },
                at_utc=now_iso,
            )

    def commit_publish_success(
        self,
        *,
        request_id: str,
        execution_id: str,
        candidate_release_id: str,
        manifest_sha256: str,
        bundle_sha256: str,
        evidence: dict[str, Any],
        result_json: str,
    ) -> None:
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            req_row = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if req_row is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' missing during success commit.")
            cur = RequestState(req_row["status"])
            validate_request_transition(cur, RequestState.SUCCEEDED)

            conn.execute(
                """
                UPDATE release_operations
                SET status = 'PUBLISHED_VERIFIED', manifest_sha256 = ?, bundle_sha256 = ?,
                    evidence_json = ?, updated_at_utc = ?
                WHERE request_id = ?
                """,
                (manifest_sha256, bundle_sha256, json.dumps(evidence, ensure_ascii=False), now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE hitl_gates
                SET status = 'EXECUTED', execution_status = 'COMPLETED', artifact_ref = ?, updated_at_utc = ?
                WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                """,
                (candidate_release_id, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE requests
                SET status = ?, result_json = ?, updated_at_utc = ?
                WHERE request_id = ?
                """,
                (RequestState.SUCCEEDED.value, result_json, now_iso, request_id),
            )
            conn.execute(
                "UPDATE execution_leases SET lease_status = 'RELEASED', last_heartbeat_at = ? "
                "WHERE request_id = ? AND execution_id = ?",
                (now_iso, request_id, execution_id),
            )
            self._audit(
                conn,
                entity_type="REQUEST",
                entity_id=request_id,
                from_status=cur.value,
                to_status=RequestState.SUCCEEDED.value,
                actor=f"exec:{execution_id}",
                reason="Verified candidate release on disk and committed SUCCEEDED",
                evidence=evidence,
                at_utc=now_iso,
            )

    def commit_rollback_intent(
        self,
        *,
        request_id: str,
        execution_id: str,
        base_release_id: str,
        reason: str,
    ) -> None:
        """Persist rollback intent BEFORE executing physical filesystem rollback (C-04)."""
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                "UPDATE release_operations SET status = 'ROLLBACK_PENDING', updated_at_utc = ? WHERE request_id = ?",
                (now_iso, request_id),
            )
            self._audit(
                conn,
                entity_type="RELEASE_OP",
                entity_id=request_id,
                from_status="INTENT_COMMITTED",
                to_status="ROLLBACK_PENDING",
                actor=f"exec:{execution_id}",
                reason=f"Committed rollback intent toward {base_release_id}: {reason}",
                at_utc=now_iso,
            )

    def commit_rollback_completed(
        self,
        *,
        request_id: str,
        execution_id: str,
        base_release_id: str,
        reason: str,
        result_json: str,
        error_detail: str,
    ) -> None:
        """Atomically update requests, release_operations, and hitl_gates(GATE_3) after verified physical rollback (C-04)."""
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            req_row = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if req_row is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' missing during rollback commit.")
            cur = RequestState(req_row["status"])
            if cur != RequestState.TERMINAL_FAILURE:
                validate_request_transition(cur, RequestState.TERMINAL_FAILURE)

            conn.execute(
                """
                UPDATE requests
                SET status = ?, result_json = ?, error_detail = ?, updated_at_utc = ?
                WHERE request_id = ?
                """,
                (RequestState.TERMINAL_FAILURE.value, result_json, error_detail, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE release_operations
                SET status = 'ROLLED_BACK', updated_at_utc = ?
                WHERE request_id = ?
                """,
                (now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE hitl_gates
                SET status = 'RECONCILED_FAILED',
                    execution_status = 'ROLLED_BACK',
                    decision_notes = COALESCE(?, decision_notes),
                    updated_at_utc = ?
                WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                """,
                (reason, now_iso, request_id),
            )
            conn.execute(
                "UPDATE execution_leases SET lease_status = 'RELEASED', last_heartbeat_at = ? "
                "WHERE request_id = ? AND execution_id = ?",
                (now_iso, request_id, execution_id),
            )
            self._audit(
                conn,
                entity_type="RELEASE_OP",
                entity_id=request_id,
                from_status="ROLLBACK_PENDING",
                to_status="ROLLED_BACK",
                actor=f"exec:{execution_id}",
                reason=f"Verified physical rollback to {base_release_id} and synchronized 3 SQLite tables: {reason}",
                at_utc=now_iso,
            )

    def transition_hitl_gate_atomic(
        self,
        *,
        task_id: str,
        gate_name: str,
        expected_from_states: frozenset[str | None],
        to_status: str,
        entry_builder: Callable[[dict[str, Any] | None], dict[str, Any]],
        actor: str,
        event: str,
        reason: str = "",
        idempotent_if_already: str | None = None,
    ) -> dict[str, Any]:
        """Single-transaction BEGIN IMMEDIATE conditional HITL gate transition (C-02 TOCTOU fix)."""
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute(
                "SELECT * FROM hitl_gates WHERE task_id = ? AND gate_name = ?",
                (task_id, gate_name),
            ).fetchone()
            cur_entry: dict[str, Any] | None = None
            cur_status: str | None = None
            if row_obj is not None:
                r = dict(row_obj)
                cur_status = str(r["status"])
                cur_entry = {
                    "task_id": r["task_id"],
                    "gate": r["gate_name"],
                    "status": r["status"],
                    "summary": r["summary"],
                    "payload": json.loads(r["payload_json"]) if r.get("payload_json") else {},
                    "rework_count": int(r.get("rework_count") or 0),
                    "requested_at_utc": r.get("requested_at_utc"),
                    "reviewer": r.get("reviewer"),
                    "decision_notes": r.get("decision_notes"),
                    "decided_at_utc": r.get("decided_at_utc"),
                    "execution_status": r.get("execution_status"),
                    "execution_id": r.get("execution_id"),
                    "artifact_ref": r.get("artifact_ref"),
                    "crash_detail": r.get("crash_detail"),
                }

            if idempotent_if_already is not None and cur_status == idempotent_if_already and cur_entry is not None:
                return cur_entry

            if cur_status == "UNKNOWN_PENDING_RECONCILIATION" and cur_status not in expected_from_states:
                raise ReconciliationRequiredError(
                    f"HITL_UNKNOWN_BLOCKED: {gate_name} for '{task_id}' is in UNKNOWN_PENDING_RECONCILIATION "
                    f"and cannot transition to {to_status}."
                )
            if cur_status == "IN_PROGRESS" and cur_status not in expected_from_states:
                raise ExecutionInProgressError(
                    f"HITL_IN_PROGRESS_BLOCKED: {gate_name} for '{task_id}' is actively IN_PROGRESS "
                    f"and cannot transition to {to_status}."
                )
            if cur_status not in expected_from_states:
                raise HITLTransitionConflictError(
                    f"HITL_CONCURRENT_CONFLICT: {task_id}::{gate_name} expected one of "
                    f"{sorted(str(s) for s in expected_from_states)} to reach {to_status}, "
                    f"but current DB status is {cur_status}."
                )

            new_entry = entry_builder(cur_entry)
            payload_str = json.dumps(new_entry.get("payload") or {}, ensure_ascii=False)
            if cur_status is None:
                conn.execute(
                    """
                    INSERT INTO hitl_gates
                        (task_id, gate_name, status, summary, payload_json, rework_count,
                         requested_at_utc, reviewer, decision_notes, decided_at_utc,
                         execution_status, execution_id, artifact_ref, crash_detail, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        gate_name,
                        to_status,
                        new_entry.get("summary") or "",
                        payload_str,
                        int(new_entry.get("rework_count") or 0),
                        new_entry.get("requested_at_utc") or now_iso,
                        new_entry.get("reviewer"),
                        new_entry.get("decision_notes"),
                        new_entry.get("decided_at_utc"),
                        new_entry.get("execution_status"),
                        new_entry.get("execution_id"),
                        new_entry.get("artifact_ref"),
                        new_entry.get("crash_detail"),
                        now_iso,
                    ),
                )
            else:
                cur_res = conn.execute(
                    """
                    UPDATE hitl_gates
                    SET status = ?, summary = ?, payload_json = ?, rework_count = ?,
                        reviewer = ?, decision_notes = ?, decided_at_utc = ?,
                        execution_status = ?, execution_id = ?, artifact_ref = ?,
                        crash_detail = ?, updated_at_utc = ?
                    WHERE task_id = ? AND gate_name = ? AND status = ?
                    """,
                    (
                        to_status,
                        new_entry.get("summary") or "",
                        payload_str,
                        int(new_entry.get("rework_count") or 0),
                        new_entry.get("reviewer"),
                        new_entry.get("decision_notes"),
                        new_entry.get("decided_at_utc"),
                        new_entry.get("execution_status"),
                        new_entry.get("execution_id"),
                        new_entry.get("artifact_ref"),
                        new_entry.get("crash_detail"),
                        now_iso,
                        task_id,
                        gate_name,
                        cur_status,
                    ),
                )
                if cur_res.rowcount != 1:
                    raise HITLTransitionConflictError(
                        f"HITL_CONDITIONAL_UPDATE_FAILED: {task_id}::{gate_name} rowcount={cur_res.rowcount}"
                    )

            self._audit(
                conn,
                entity_type="HITL_GATE",
                entity_id=f"{task_id}::{gate_name}",
                from_status=cur_status,
                to_status=to_status,
                actor=actor,
                reason=f"[{event}] {reason}".strip(),
                at_utc=now_iso,
            )
            return dict(new_entry)

    def mark_request_unknown(
        self,
        *,
        request_id: str,
        actor: str,
        error_detail: str,
        result_json: str | None = None,
    ) -> None:
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            req_row = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if req_row is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' not found.")
            cur = RequestState(req_row["status"])
            if cur != RequestState.UNKNOWN_PENDING_RECONCILIATION:
                validate_request_transition(cur, RequestState.UNKNOWN_PENDING_RECONCILIATION)
            conn.execute(
                """
                UPDATE requests
                SET status = ?, error_detail = ?, result_json = COALESCE(?, result_json), updated_at_utc = ?
                WHERE request_id = ?
                """,
                (RequestState.UNKNOWN_PENDING_RECONCILIATION.value, error_detail, result_json, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE hitl_gates
                SET status = ?, execution_status = 'UNKNOWN', crash_detail = ?, updated_at_utc = ?
                WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                """,
                (RequestState.UNKNOWN_PENDING_RECONCILIATION.value, error_detail, now_iso, request_id),
            )
            conn.execute(
                "UPDATE release_operations SET status = 'UNKNOWN', updated_at_utc = ? WHERE request_id = ?",
                (now_iso, request_id),
            )
            conn.execute(
                "UPDATE execution_leases SET lease_status = 'EXPIRED_DEAD', last_heartbeat_at = ? WHERE request_id = ?",
                (now_iso, request_id),
            )
            self._audit(
                conn,
                entity_type="REQUEST",
                entity_id=request_id,
                from_status=cur.value,
                to_status=RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                actor=actor,
                reason=error_detail,
                at_utc=now_iso,
            )

    def commit_reconciliation(
        self,
        *,
        request_id: str,
        operator: str,
        outcome: str,
        notes: str,
        evidence: dict[str, Any],
        reconciled_result_json: str | None = None,
    ) -> dict[str, Any]:
        """Persist evidence-based reconciliation result.

        `outcome` must be one of:
          - `RECONCILED_SUCCEEDED`
          - `RECONCILED_FAILED`
          - `RECONCILIATION_INCONCLUSIVE` (keeps `UNKNOWN_PENDING_RECONCILIATION`)
        """
        if outcome not in {"RECONCILED_SUCCEEDED", "RECONCILED_FAILED", "RECONCILIATION_INCONCLUSIVE"}:
            raise ValueError(f"Unsupported reconciliation outcome: {outcome}")

        now_iso = utc_now_iso()
        with self.transaction() as conn:
            req_row = conn.execute("SELECT status FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if req_row is None:
                raise IllegalStateTransitionError(f"Request '{request_id}' not found.")
            cur = RequestState(req_row["status"])
            if cur != RequestState.UNKNOWN_PENDING_RECONCILIATION:
                raise IllegalStateTransitionError(
                    f"Reconciliation only accepts {RequestState.UNKNOWN_PENDING_RECONCILIATION.value}; "
                    f"request '{request_id}' is in {cur.value}."
                )

            ev_str = json.dumps(evidence, ensure_ascii=False)
            if outcome == "RECONCILIATION_INCONCLUSIVE":
                self._audit(
                    conn,
                    entity_type="RECONCILE",
                    entity_id=request_id,
                    from_status=cur.value,
                    to_status=RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                    actor=operator,
                    reason=f"RECONCILIATION_INCONCLUSIVE: {notes}",
                    evidence=evidence,
                    at_utc=now_iso,
                )
                return {
                    "request_id": request_id,
                    "previous_status": cur.value,
                    "new_status": RequestState.UNKNOWN_PENDING_RECONCILIATION.value,
                    "outcome": outcome,
                    "reconciled_at_utc": now_iso,
                }

            target = RequestState(outcome)
            validate_request_transition(cur, target)
            conn.execute(
                """
                UPDATE requests
                SET status = ?, result_json = COALESCE(?, result_json), updated_at_utc = ?
                WHERE request_id = ?
                """,
                (target.value, reconciled_result_json, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE hitl_gates
                SET status = ?,
                    execution_status = ?,
                    reconciled_by = ?,
                    reconciliation_outcome = ?,
                    reconciliation_notes = ?,
                    updated_at_utc = ?
                WHERE task_id = ? AND gate_name = 'GATE_3_RELEASE_PUBLISH'
                """,
                (target.value, outcome, operator, outcome, notes, now_iso, request_id),
            )
            conn.execute(
                """
                UPDATE release_operations
                SET status = ?, evidence_json = ?, updated_at_utc = ?
                WHERE request_id = ?
                """,
                (outcome, ev_str, now_iso, request_id),
            )
            self._audit(
                conn,
                entity_type="RECONCILE",
                entity_id=request_id,
                from_status=cur.value,
                to_status=target.value,
                actor=operator,
                reason=notes,
                evidence=evidence,
                at_utc=now_iso,
            )
            return {
                "request_id": request_id,
                "previous_status": cur.value,
                "new_status": target.value,
                "outcome": outcome,
                "reconciled_at_utc": now_iso,
            }

    # ------------------------------------------------------------------
    # HITL Gate Persistence (Single Authoritative Source in SQLite)
    # ------------------------------------------------------------------
    def get_hitl_gate(self, task_id: str, gate_name: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM hitl_gates WHERE task_id = ? AND gate_name = ?",
                (task_id, gate_name),
            ).fetchone()
            if row is None:
                return None
            d = dict(row)
            d["gate"] = d["gate_name"]
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            return d
        finally:
            conn.close()

    def list_hitl_gates(self) -> dict[str, dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM hitl_gates").fetchall()
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                d = dict(r)
                d["gate"] = d["gate_name"]
                d["payload"] = json.loads(d.pop("payload_json") or "{}")
                out[f"{d['task_id']}::{d['gate_name']}"] = d
            return out
        finally:
            conn.close()

    def upsert_hitl_gate(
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
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO hitl_gates
                    (task_id, gate_name, status, summary, payload_json, rework_count,
                     reviewer, decision_notes, execution_id, execution_status, artifact_ref,
                     crash_detail, reconciled_by, reconciliation_outcome, reconciliation_notes,
                     requested_at_utc, decided_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, gate_name) DO UPDATE SET
                    status = excluded.status,
                    summary = excluded.summary,
                    payload_json = excluded.payload_json,
                    rework_count = excluded.rework_count,
                    reviewer = excluded.reviewer,
                    decision_notes = excluded.decision_notes,
                    execution_id = excluded.execution_id,
                    execution_status = excluded.execution_status,
                    artifact_ref = excluded.artifact_ref,
                    crash_detail = excluded.crash_detail,
                    reconciled_by = excluded.reconciled_by,
                    reconciliation_outcome = excluded.reconciliation_outcome,
                    reconciliation_notes = excluded.reconciliation_notes,
                    requested_at_utc = excluded.requested_at_utc,
                    decided_at_utc = excluded.decided_at_utc,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (
                    task_id,
                    gate_name,
                    to_status,
                    str(entry.get("summary") or ""),
                    json.dumps(entry.get("payload") or {}, ensure_ascii=False),
                    int(entry.get("rework_count", 0)),
                    entry.get("reviewer"),
                    entry.get("decision_notes"),
                    entry.get("execution_id"),
                    entry.get("execution_status"),
                    entry.get("artifact_ref"),
                    entry.get("crash_detail"),
                    entry.get("reconciled_by"),
                    entry.get("reconciliation_outcome"),
                    entry.get("reconciliation_notes"),
                    str(entry.get("requested_at_utc") or now_iso),
                    entry.get("decided_at_utc"),
                    now_iso,
                ),
            )
            self._audit(
                conn,
                entity_type="HITL_GATE",
                entity_id=f"{task_id}::{gate_name}",
                from_status=from_status,
                to_status=to_status,
                actor=actor,
                reason=f"{event}: {reason}" if reason else event,
                at_utc=now_iso,
            )
        return dict(entry)

    # ------------------------------------------------------------------
    # Phase 2 (RT-03): Authoritative Multi-Process SQLite Budget Ledger
    # ------------------------------------------------------------------
    @staticmethod
    def _compute_scope_committed_in_conn(
        conn: sqlite3.Connection,
        scope_key: str,
        billing_mode: str,
    ) -> dict[str, float]:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'RESERVED' THEN reserved_usd ELSE 0.0 END), 0.0) AS reserved_usd,
                COALESCE(SUM(CASE WHEN status = 'BILLING_UNKNOWN_HELD' THEN reserved_usd ELSE 0.0 END), 0.0) AS held_unknown_usd,
                COALESCE(SUM(CASE WHEN status IN ('SETTLED', 'RECONCILED_SETTLED') THEN COALESCE(actual_usd, 0.0) ELSE 0.0 END), 0.0) AS settled_usd
            FROM budget_reservations
            WHERE (task_scope_key = ? OR global_scope_key = ?)
              AND billing_mode = ?
            """,
            (scope_key, scope_key, billing_mode),
        ).fetchone()
        reserved = float(row["reserved_usd"]) if row else 0.0
        held = float(row["held_unknown_usd"]) if row else 0.0
        settled = float(row["settled_usd"]) if row else 0.0
        return {
            "reserved_usd": round(reserved, 8),
            "held_unknown_usd": round(held, 8),
            "settled_usd": round(settled, 8),
            "committed_usd": round(reserved + held + settled, 8),
        }

    def get_budget_reservation(self, reservation_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def list_budget_reservations(self, request_id: str | None = None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if request_id is not None:
                rows = conn.execute(
                    "SELECT * FROM budget_reservations WHERE request_id = ? ORDER BY created_at_utc ASC, attempt ASC",
                    (request_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM budget_reservations ORDER BY created_at_utc ASC, attempt ASC"
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_scope_budget_summary(self, scope_key: str, billing_mode: str = "SIMULATED") -> dict[str, Any]:
        conn = self._connect()
        try:
            ledger = conn.execute(
                "SELECT budget_limit_usd, billing_mode FROM budget_ledgers WHERE scope_key = ?",
                (scope_key,),
            ).fetchone()
            agg = self._compute_scope_committed_in_conn(conn, scope_key, billing_mode)
            limit_usd = float(ledger["budget_limit_usd"]) if ledger is not None else None
            remaining = round(max(0.0, limit_usd - agg["committed_usd"]), 8) if limit_usd is not None else None
            return {
                "scope_key": scope_key,
                "billing_mode": billing_mode,
                "budget_limit_usd": limit_usd,
                **agg,
                "remaining_usd": remaining,
            }
        finally:
            conn.close()

    def reserve_budget_before_call(
        self,
        *,
        request_id: str,
        execution_id: str,
        attempt: int,
        task_scope_key: str,
        global_scope_key: str,
        task_limit_usd: float,
        global_limit_usd: float,
        billing_mode: str,
        provider: str,
        model: str,
        tier: str,
        estimated_prompt_tokens: int,
        max_completion_tokens: int,
        reserved_usd: float,
    ) -> dict[str, Any]:
        """Atomically reserve worst-case call cost against BOTH task and global buckets BEFORE calling Provider."""
        bm = BillingMode(str(billing_mode)).value
        res_usd = round(float(reserved_usd), 8)
        now_iso = utc_now_iso()
        reservation_id = f"res_{uuid.uuid4().hex[:12]}"

        action_result: dict[str, Any] = {}
        with self.transaction() as conn:
            # 1. Ensure both scope ledgers exist (without weakening an existing lower global limit if already set)
            conn.execute(
                """
                INSERT INTO budget_ledgers (scope_key, budget_limit_usd, billing_mode, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scope_key) DO UPDATE SET
                    budget_limit_usd = excluded.budget_limit_usd,
                    billing_mode = excluded.billing_mode,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (task_scope_key, float(task_limit_usd), bm, now_iso),
            )
            conn.execute(
                """
                INSERT INTO budget_ledgers (scope_key, budget_limit_usd, billing_mode, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scope_key) DO UPDATE SET
                    budget_limit_usd = excluded.budget_limit_usd,
                    billing_mode = excluded.billing_mode,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (global_scope_key, float(global_limit_usd), bm, now_iso),
            )

            # 2. Block if request_id already has ANY unresolved RESERVED or BILLING_UNKNOWN_HELD reservation
            unresolved = conn.execute(
                "SELECT reservation_id, status FROM budget_reservations "
                "WHERE request_id = ? AND status IN ('RESERVED', 'BILLING_UNKNOWN_HELD')",
                (request_id,),
            ).fetchall()
            if unresolved:
                ids = [f"{r['reservation_id']}:{r['status']}" for r in unresolved]
                self._audit(
                    conn,
                    entity_type="BUDGET_RESERVATION",
                    entity_id=request_id,
                    from_status=unresolved[0]["status"],
                    to_status="BUDGET_RESERVATION_BLOCKED",
                    actor=f"exec:{execution_id}",
                    reason=f"Unresolved reservation(s) block new call: {ids}",
                    evidence={"unresolved": ids},
                    at_utc=now_iso,
                )
                action_result = {
                    "action": "RAISE_BILLING_RECONCILIATION",
                    "detail": f"BILLING_RECONCILIATION_REQUIRED: request '{request_id}' has unresolved reservations {ids}",
                }
            else:
                # 3. Atomically compute committed spend for BOTH task and global buckets
                task_agg = self._compute_scope_committed_in_conn(conn, task_scope_key, bm)
                global_agg = self._compute_scope_committed_in_conn(conn, global_scope_key, bm)
                task_proj = task_agg["committed_usd"] + res_usd
                global_proj = global_agg["committed_usd"] + res_usd

                if task_proj > float(task_limit_usd) + 1e-12:
                    msg = (
                        f"BUDGET_CIRCUIT_BREAKER: task_scope={task_scope_key} projected=${task_proj:.6f} "
                        f"> task_limit=${float(task_limit_usd):.4f} (reserved=${res_usd:.6f})"
                    )
                    self._audit(
                        conn,
                        entity_type="BUDGET_RESERVATION",
                        entity_id=request_id,
                        from_status=None,
                        to_status="BUDGET_REJECTED",
                        actor=f"exec:{execution_id}",
                        reason=f"BUDGET_REJECTED (task): {msg}",
                        evidence={"task_committed": task_agg["committed_usd"], "reserved_usd": res_usd, "limit": task_limit_usd},
                        at_utc=now_iso,
                    )
                    action_result = {"action": "RAISE_BUDGET_EXCEEDED", "detail": msg}
                elif global_proj > float(global_limit_usd) + 1e-12:
                    msg = (
                        f"BUDGET_CIRCUIT_BREAKER: global_scope={global_scope_key} projected=${global_proj:.6f} "
                        f"> global_limit=${float(global_limit_usd):.4f} (reserved=${res_usd:.6f})"
                    )
                    self._audit(
                        conn,
                        entity_type="BUDGET_RESERVATION",
                        entity_id=request_id,
                        from_status=None,
                        to_status="BUDGET_REJECTED",
                        actor=f"exec:{execution_id}",
                        reason=f"BUDGET_REJECTED (global): {msg}",
                        evidence={"global_committed": global_agg["committed_usd"], "reserved_usd": res_usd, "limit": global_limit_usd},
                        at_utc=now_iso,
                    )
                    action_result = {"action": "RAISE_BUDGET_EXCEEDED", "detail": msg}
                else:
                    conn.execute(
                        """
                        INSERT INTO budget_reservations
                            (reservation_id, request_id, execution_id, attempt,
                             task_scope_key, global_scope_key, billing_mode,
                             provider, model, tier,
                             estimated_prompt_tokens, max_completion_tokens, reserved_usd,
                             status, created_at_utc, updated_at_utc)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'RESERVED', ?, ?)
                        """,
                        (
                            reservation_id,
                            request_id,
                            execution_id,
                            int(attempt),
                            task_scope_key,
                            global_scope_key,
                            bm,
                            provider,
                            model,
                            tier,
                            int(estimated_prompt_tokens),
                            int(max_completion_tokens),
                            res_usd,
                            now_iso,
                            now_iso,
                        ),
                    )
                    self._audit(
                        conn,
                        entity_type="BUDGET_RESERVATION",
                        entity_id=request_id,
                        from_status=None,
                        to_status=BudgetReservationState.RESERVED.value,
                        actor=f"exec:{execution_id}",
                        reason=f"Pre-call atomic reservation {reservation_id} (${res_usd:.6f})",
                        evidence={
                            "reservation_id": reservation_id,
                            "tier": tier,
                            "estimated_prompt_tokens": int(estimated_prompt_tokens),
                            "max_completion_tokens": int(max_completion_tokens),
                            "reserved_usd": res_usd,
                        },
                        at_utc=now_iso,
                    )
                    row = conn.execute(
                        "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                        (reservation_id,),
                    ).fetchone()
                    action_result = {"action": "RESERVED", "record": dict(row)}

        # Raise AFTER transaction commits so rejection audits are persisted (C-03 compliant)
        if action_result.get("action") == "RAISE_BILLING_RECONCILIATION":
            raise BillingReconciliationRequiredError(action_result["detail"])
        if action_result.get("action") == "RAISE_BUDGET_EXCEEDED":
            raise BudgetExceededError(action_result["detail"])
        return dict(action_result["record"])

    def settle_budget_reservation(
        self,
        reservation_id: str,
        *,
        actual_prompt_tokens: int,
        actual_completion_tokens: int,
        actual_usd: float,
        usage_source: str = "PROVIDER_USAGE",
        actor: str = "harness",
    ) -> dict[str, Any]:
        """Settle a RESERVED charge with actual provider usage, recording any overrun truthfully."""
        act_usd = round(float(actual_usd), 8)
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row_obj is None:
                raise IllegalStateTransitionError(f"Budget reservation '{reservation_id}' not found.")
            row = dict(row_obj)
            validate_budget_transition(row["status"], BudgetReservationState.SETTLED)
            overrun = act_usd > float(row["reserved_usd"]) + 1e-12

            conn.execute(
                """
                UPDATE budget_reservations
                SET status = 'SETTLED',
                    actual_prompt_tokens = ?,
                    actual_completion_tokens = ?,
                    actual_usd = ?,
                    usage_source = ?,
                    updated_at_utc = ?
                WHERE reservation_id = ?
                """,
                (
                    int(actual_prompt_tokens),
                    int(actual_completion_tokens),
                    act_usd,
                    usage_source,
                    now_iso,
                    reservation_id,
                ),
            )
            audit_reason = (
                f"BUDGET_OVERRUN_SETTLED: actual=${act_usd:.6f} > reserved=${float(row['reserved_usd']):.6f}"
                if overrun
                else f"Settled actual=${act_usd:.6f} (released=${max(0.0, float(row['reserved_usd']) - act_usd):.6f})"
            )
            self._audit(
                conn,
                entity_type="BUDGET_RESERVATION",
                entity_id=row["request_id"],
                from_status=row["status"],
                to_status="BUDGET_OVERRUN_SETTLED" if overrun else BudgetReservationState.SETTLED.value,
                actor=actor,
                reason=audit_reason,
                evidence={
                    "reservation_id": reservation_id,
                    "reserved_usd": float(row["reserved_usd"]),
                    "actual_usd": act_usd,
                    "actual_prompt_tokens": int(actual_prompt_tokens),
                    "actual_completion_tokens": int(actual_completion_tokens),
                    "overrun": overrun,
                },
                at_utc=now_iso,
            )
            updated = dict(
                conn.execute(
                    "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                    (reservation_id,),
                ).fetchone()
            )
            task_summary = self._compute_scope_committed_in_conn(conn, row["task_scope_key"], row["billing_mode"])
            global_summary = self._compute_scope_committed_in_conn(conn, row["global_scope_key"], row["billing_mode"])
            updated["overrun"] = overrun
            updated["task_committed_usd"] = task_summary["committed_usd"]
            updated["global_committed_usd"] = global_summary["committed_usd"]
            return updated

    def release_budget_reservation(
        self,
        reservation_id: str,
        *,
        error_code: str,
        error_detail: str,
        http_status: int | None = None,
        actor: str = "harness",
    ) -> dict[str, Any]:
        """Release a RESERVED charge ONLY when proven no billable provider call occurred."""
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row_obj is None:
                raise IllegalStateTransitionError(f"Budget reservation '{reservation_id}' not found.")
            row = dict(row_obj)
            validate_budget_transition(row["status"], BudgetReservationState.RELEASED)
            conn.execute(
                """
                UPDATE budget_reservations
                SET status = 'RELEASED',
                    http_status = ?,
                    error_code = ?,
                    error_detail = ?,
                    updated_at_utc = ?
                WHERE reservation_id = ?
                """,
                (http_status, error_code, error_detail, now_iso, reservation_id),
            )
            self._audit(
                conn,
                entity_type="BUDGET_RESERVATION",
                entity_id=row["request_id"],
                from_status=row["status"],
                to_status=BudgetReservationState.RELEASED.value,
                actor=actor,
                reason=f"Released non-billable reservation ({error_code}): {error_detail}",
                evidence={"reservation_id": reservation_id, "http_status": http_status, "error_code": error_code},
                at_utc=now_iso,
            )
            return dict(
                conn.execute("SELECT * FROM budget_reservations WHERE reservation_id = ?", (reservation_id,)).fetchone()
            )

    def mark_budget_unknown_held(
        self,
        reservation_id: str,
        *,
        error_code: str,
        error_detail: str,
        http_status: int | None = None,
        usage_source: str = "UNAVAILABLE",
        actor: str = "harness",
    ) -> dict[str, Any]:
        """Freeze a RESERVED charge as BILLING_UNKNOWN_HELD when provider billing outcome is uncertain."""
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row_obj is None:
                raise IllegalStateTransitionError(f"Budget reservation '{reservation_id}' not found.")
            row = dict(row_obj)
            validate_budget_transition(row["status"], BudgetReservationState.BILLING_UNKNOWN_HELD)
            conn.execute(
                """
                UPDATE budget_reservations
                SET status = 'BILLING_UNKNOWN_HELD',
                    usage_source = ?,
                    http_status = ?,
                    error_code = ?,
                    error_detail = ?,
                    updated_at_utc = ?
                WHERE reservation_id = ?
                """,
                (usage_source, http_status, error_code, error_detail, now_iso, reservation_id),
            )
            self._audit(
                conn,
                entity_type="BUDGET_RESERVATION",
                entity_id=row["request_id"],
                from_status=row["status"],
                to_status=BudgetReservationState.BILLING_UNKNOWN_HELD.value,
                actor=actor,
                reason=f"Held uncertain charge ({error_code}): {error_detail}",
                evidence={
                    "reservation_id": reservation_id,
                    "reserved_usd": float(row["reserved_usd"]),
                    "http_status": http_status,
                    "error_code": error_code,
                },
                at_utc=now_iso,
            )
            return dict(
                conn.execute("SELECT * FROM budget_reservations WHERE reservation_id = ?", (reservation_id,)).fetchone()
            )

    def reconcile_billing(
        self,
        reservation_id: str,
        *,
        operator: str,
        decision: str,
        actual_usd: float | None = None,
        notes: str = "",
        evidence_ref: str = "",
    ) -> dict[str, Any]:
        """Independent operator billing reconciliation for BILLING_UNKNOWN_HELD reservations."""
        if not isinstance(operator, str) or not operator.strip():
            raise ValueError("reconcile_billing requires a non-empty operator identity.")
        if not isinstance(evidence_ref, str) or not evidence_ref.strip():
            raise ValueError("reconcile_billing requires a non-empty evidence_ref.")
        if decision not in {"SETTLED", "RELEASED"}:
            raise ValueError(f"Unsupported billing reconciliation decision: {decision!r} (expected 'SETTLED' or 'RELEASED').")
        if decision == "SETTLED":
            if (
                actual_usd is None
                or isinstance(actual_usd, bool)
                or not isinstance(actual_usd, (int, float))
                or math.isnan(float(actual_usd))
                or math.isinf(float(actual_usd))
                or float(actual_usd) < 0.0
            ):
                raise ValueError("decision='SETTLED' requires a valid non-negative numeric actual_usd.")

        target_state = (
            BudgetReservationState.RECONCILED_SETTLED
            if decision == "SETTLED"
            else BudgetReservationState.RECONCILED_RELEASED
        )
        now_iso = utc_now_iso()
        with self.transaction() as conn:
            row_obj = conn.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row_obj is None:
                raise IllegalStateTransitionError(f"Budget reservation '{reservation_id}' not found.")
            row = dict(row_obj)
            if row["status"] != BudgetReservationState.BILLING_UNKNOWN_HELD.value:
                raise IllegalStateTransitionError(
                    f"reconcile_billing only accepts BILLING_UNKNOWN_HELD; "
                    f"reservation '{reservation_id}' is in {row['status']}."
                )
            validate_budget_transition(row["status"], target_state)

            settled_val = round(float(actual_usd), 8) if decision == "SETTLED" else None
            conn.execute(
                """
                UPDATE budget_reservations
                SET status = ?,
                    actual_usd = ?,
                    usage_source = 'MANUAL_RECONCILIATION',
                    reconciled_by = ?,
                    reconciled_notes = ?,
                    updated_at_utc = ?
                WHERE reservation_id = ?
                """,
                (target_state.value, settled_val, operator.strip(), notes, now_iso, reservation_id),
            )
            self._audit(
                conn,
                entity_type="BUDGET_RECONCILE",
                entity_id=row["request_id"],
                from_status=row["status"],
                to_status=target_state.value,
                actor=operator.strip(),
                reason=notes or f"Manual billing reconciliation -> {target_state.value}",
                evidence={
                    "reservation_id": reservation_id,
                    "decision": decision,
                    "actual_usd": settled_val,
                    "evidence_ref": evidence_ref.strip(),
                },
                at_utc=now_iso,
            )
            return dict(
                conn.execute("SELECT * FROM budget_reservations WHERE reservation_id = ?", (reservation_id,)).fetchone()
            )
