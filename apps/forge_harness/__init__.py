"""AegisForge Deterministic Agent Harness Control Plane (Phase 1 P0 Reliability Hardened).

Provides:
- `state_store`: Authoritative SQLite WAL state store, strict `RequestState` machine,
  conservative execution leases, canonical serialization & deterministic release idempotency keys.
- `isolation`: Git Worktree transactions, Lockfile concurrency guard, Read-before-Write snapshots,
  and UE 5.9 GameThread single-queue serial scheduler paired with parallel verify lanes.
- `hitl_gates`: 3 hard Human-in-the-Loop approval gates with strict state machine & SQLite single authority.
- `model_router`: 4 orthogonal role contracts, Balanced 70/25/5 3-tier model router & $0.50 hard circuit breaker.
- `security_guard`: 10-rule deterministic boundary guard (`SEC-01`..`SEC-10`, 100% hard interception).
- `unified_balance_loop`: Unified Harness-governed balance loop with physical-evidence reconciliation.
"""
from apps.forge_harness.hitl_gates import (
    ALLOWED_HITL_TRANSITIONS,
    GATE_1_ASSET_SELECTION,
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    UNKNOWN_PENDING_RECONCILIATION,
    ApprovalRequiredError,
    HITLGateController,
    ReconciliationRequiredError,
)
from apps.forge_harness.isolation import (
    BaselineDriftError,
    ControlledWriteGuard,
    FileLockGuard,
    GameThreadSerialQueue,
    LockAcquisitionError,
    ParallelVerifyPool,
    PathBoundaryError,
    ReadBeforeWriteError,
    ReadBeforeWriteSnapshot,
    WorktreeTransaction,
)
from apps.forge_harness.model_router import (
    AGENT_ROLES,
    MAX_TASK_COST_USD,
    BudgetExceededError,
    ThreeTierModelRouter,
    generate_routing_ablation_report,
)
from apps.forge_harness.security_guard import SecurityDecision, SecurityGuard
from apps.forge_harness.state_store import (
    ALLOWED_BUDGET_TRANSITIONS,
    ALLOWED_REQUEST_TRANSITIONS,
    BillingMode,
    BillingReconciliationRequiredError,
    BudgetReservationConflictError,
    BudgetReservationState,
    ExecutionBlockedUnverifiedError,
    ExecutionInProgressError,
    HITLTransitionConflictError,
    IdempotencyPayloadConflictError,
    IllegalStateTransitionError,
    ProcessProbeStatus,
    ProviderClientNonBillingError,
    RequestState,
    SQLiteHarnessStateStore,
    StateStoreCorruptionError,
    compute_release_idempotency_key,
    compute_request_payload_sha256,
    derive_candidate_release_id,
)
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    BalanceLoopResult,
    FakeDeterministicBalanceProvider,
    OpenAICompatibleBalanceProvider,
    ReconciliationResult,
    UnifiedBalanceClosedLoop,
)

__all__ = [
    "AGENT_ROLES",
    "ALLOWED_BUDGET_TRANSITIONS",
    "ALLOWED_HITL_TRANSITIONS",
    "ALLOWED_REQUEST_TRANSITIONS",
    "ApprovalRequiredError",
    "BalanceLoopRequest",
    "BalanceLoopResult",
    "BaselineDriftError",
    "BillingMode",
    "BillingReconciliationRequiredError",
    "BudgetExceededError",
    "BudgetReservationConflictError",
    "BudgetReservationState",
    "ControlledWriteGuard",
    "ExecutionBlockedUnverifiedError",
    "ExecutionInProgressError",
    "FakeDeterministicBalanceProvider",
    "FileLockGuard",
    "GATE_1_ASSET_SELECTION",
    "GATE_2_BRANCH_MERGE",
    "GATE_3_RELEASE_PUBLISH",
    "GameThreadSerialQueue",
    "HITLGateController",
    "HITLTransitionConflictError",
    "IdempotencyPayloadConflictError",
    "IllegalStateTransitionError",
    "LockAcquisitionError",
    "MAX_TASK_COST_USD",
    "OpenAICompatibleBalanceProvider",
    "ParallelVerifyPool",
    "PathBoundaryError",
    "ProcessProbeStatus",
    "ProviderClientNonBillingError",
    "ReadBeforeWriteError",
    "ReadBeforeWriteSnapshot",
    "ReconciliationRequiredError",
    "ReconciliationResult",
    "RequestState",
    "SQLiteHarnessStateStore",
    "SecurityDecision",
    "SecurityGuard",
    "StateStoreCorruptionError",
    "ThreeTierModelRouter",
    "UNKNOWN_PENDING_RECONCILIATION",
    "UnifiedBalanceClosedLoop",
    "WorktreeTransaction",
    "compute_release_idempotency_key",
    "compute_request_payload_sha256",
    "derive_candidate_release_id",
    "generate_routing_ablation_report",
]
