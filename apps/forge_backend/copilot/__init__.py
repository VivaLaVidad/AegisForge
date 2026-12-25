"""Phase 1 CopilotOrchestrator, L0-L4 Policy Engine, Approval Service, and Trace Ledger."""

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.orchestrator import CopilotOrchestrator
from apps.forge_backend.copilot.policy import PolicyDecision, PolicyEngine
from apps.forge_backend.copilot.provider import DeterministicStubProvider, ProposalProvider
from apps.forge_backend.copilot.state_machine import (
    ApprovalNotFoundError,
    ApprovalStatus,
    ApprovalValidationError,
    CopilotError,
    InvalidStateTransitionError,
    PermissionLevel,
    PolicyDeniedError,
    TaskNotFoundError,
    TaskStatus,
    ToolExecutionStatus,
    UnknownSideEffectError,
    UnknownToolOutcomeError,
    validate_approval_transition,
    validate_task_transition,
)
from apps.forge_backend.copilot.tools import CopilotToolRegistry, CopilotToolSpec
from apps.forge_backend.copilot.trace import CopilotTraceService, canonical_payload_hash, redact_sensitive

__all__ = [
    "ApprovalNotFoundError",
    "ApprovalStatus",
    "ApprovalValidationError",
    "CopilotApprovalService",
    "CopilotError",
    "CopilotToolRegistry",
    "CopilotToolSpec",
    "CopilotTraceService",
    "DeterministicStubProvider",
    "InvalidStateTransitionError",
    "PermissionLevel",
    "PolicyDecision",
    "PolicyDeniedError",
    "PolicyEngine",
    "ProposalProvider",
    "TaskNotFoundError",
    "TaskStatus",
    "ToolExecutionStatus",
    "UnknownSideEffectError",
    "UnknownToolOutcomeError",
    "canonical_payload_hash",
    "redact_sensitive",
    "validate_approval_transition",
    "validate_task_transition",
]
