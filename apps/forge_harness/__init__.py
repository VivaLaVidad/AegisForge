"""AegisForge Deterministic Agent Harness Control Plane (Phase D7-PDFStrict-Master).

Provides:
- `isolation`: Git Worktree transactions, Lockfile concurrency guard, Read-before-Write snapshots,
  and UE 5.9 GameThread single-queue serial scheduler paired with parallel verify lanes.
- `hitl_gates`: 3 hard Human-in-the-Loop approval gates with JSON checkpoint persistence & rework metrics.
- `model_router`: 4 orthogonal role contracts, Balanced 70/25/5 3-tier model router & $0.50 hard circuit breaker.
- `security_guard`: 10-rule deterministic boundary guard (`SEC-01`..`SEC-10`, 100% hard interception).
"""
from apps.forge_harness.hitl_gates import (
    GATE_1_ASSET_SELECTION,
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    ApprovalRequiredError,
    HITLGateController,
)
from apps.forge_harness.isolation import (
    FileLockGuard,
    GameThreadSerialQueue,
    LockAcquisitionError,
    ParallelVerifyPool,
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

__all__ = [
    "AGENT_ROLES",
    "ApprovalRequiredError",
    "BudgetExceededError",
    "FileLockGuard",
    "GATE_1_ASSET_SELECTION",
    "GATE_2_BRANCH_MERGE",
    "GATE_3_RELEASE_PUBLISH",
    "GameThreadSerialQueue",
    "HITLGateController",
    "LockAcquisitionError",
    "MAX_TASK_COST_USD",
    "ParallelVerifyPool",
    "ReadBeforeWriteError",
    "ReadBeforeWriteSnapshot",
    "SecurityDecision",
    "SecurityGuard",
    "ThreeTierModelRouter",
    "WorktreeTransaction",
    "generate_routing_ablation_report",
]
