"""Model-provider abstraction for Phase 1 Copilot (stub-only, zero real LLM calls)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class ProposalProvider(ABC):
    """Future LLM provider interface; orchestrator never binds directly to a model vendor."""

    execution_mode: str = "mock"

    @abstractmethod
    async def draft_change_proposal(
        self,
        *,
        target_card_id: str,
        proposed_note: str,
        project_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        """Return a deterministic or model-proposed structured change proposal."""


class DeterministicStubProvider(ProposalProvider):
    """Deterministic Phase 1 stub provider; explicitly tagged execution_mode='mock'."""

    execution_mode: str = "mock"

    async def draft_change_proposal(
        self,
        *,
        target_card_id: str,
        proposed_note: str,
        project_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "execution_mode": self.execution_mode,
            "provider": "deterministic_stub",
            "token_usage": None,
            "target_card_id": target_card_id,
            "proposed_action": "mock.apply_governed_change",
            "proposed_payload": {
                "target_card_id": target_card_id,
                "change_summary": f"Mock governed note update for {target_card_id}: {proposed_note}",
                "dry_run_only": True,
            },
            "snapshot_branch": project_snapshot.get("git_branch", "unknown"),
        }
