"""3 Hard Human-in-the-Loop (HITL) Approval Gates with Checkpoint Persistence.

Implements the deterministic state machine for:
  1. `GATE_1_ASSET_SELECTION` — generated art/audio selection before UE5 import
  2. `GATE_2_BRANCH_MERGE`    — worktree branch merge into main workspace
  3. `GATE_3_RELEASE_PUBLISH` — immutable release snapshot promotion
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

GATE_1_ASSET_SELECTION = "GATE_1_ASSET_SELECTION"
GATE_2_BRANCH_MERGE = "GATE_2_BRANCH_MERGE"
GATE_3_RELEASE_PUBLISH = "GATE_3_RELEASE_PUBLISH"

HARD_GATES: tuple[str, ...] = (
    GATE_1_ASSET_SELECTION,
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
)


class ApprovalRequiredError(PermissionError):
    """Raised when an operation attempts to cross a hard HITL gate without approval."""


class HITLGateController:
    """Checkpoint-backed HITL approval state machine with rework telemetry."""

    def __init__(self, checkpoint_path: Path | None = None) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self._state: dict[str, dict[str, Any]] = {}
        self._audit_log: list[dict[str, Any]] = []
        if self.checkpoint_path is not None and self.checkpoint_path.is_file():
            self._load()

    def _key(self, task_id: str, gate_name: str) -> str:
        if gate_name not in HARD_GATES:
            raise ValueError(f"Unknown HITL gate: {gate_name}")
        return f"{task_id}::{gate_name}"

    def _save(self) -> None:
        if self.checkpoint_path is None:
            return
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path.write_text(
            json.dumps({"state": self._state, "audit_log": self._audit_log}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def _load(self) -> None:
        raw = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        self._state = dict(raw.get("state") or {})
        self._audit_log = list(raw.get("audit_log") or [])

    def request_gate(self, task_id: str, gate_name: str, summary: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        prev = self._state.get(k) or {}
        reworks = int(prev.get("rework_count", 0))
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
        self._state[k] = entry
        self._audit_log.append({"event": "REQUESTED", "task_id": task_id, "gate": gate_name, "at_utc": now, "summary": summary})
        self._save()
        return dict(entry)

    def approve(self, task_id: str, gate_name: str, reviewer: str, notes: str = "LGTM") -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        if k not in self._state:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._state[k]["status"] = "APPROVED"
        self._state[k]["reviewer"] = reviewer
        self._state[k]["decision_notes"] = notes
        self._state[k]["decided_at_utc"] = now
        self._audit_log.append({"event": "APPROVED", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "notes": notes, "at_utc": now})
        self._save()
        return dict(self._state[k])

    def reject_for_rework(self, task_id: str, gate_name: str, reviewer: str, reason: str) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        if k not in self._state:
            raise ApprovalRequiredError(f"Gate {gate_name} for {task_id} was never requested.")
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._state[k]["status"] = "REJECTED_REWORK"
        self._state[k]["rework_count"] = int(self._state[k].get("rework_count", 0)) + 1
        self._state[k]["reviewer"] = reviewer
        self._state[k]["decision_notes"] = reason
        self._state[k]["decided_at_utc"] = now
        self._audit_log.append({"event": "REJECTED_REWORK", "task_id": task_id, "gate": gate_name, "reviewer": reviewer, "reason": reason, "at_utc": now})
        self._save()
        return dict(self._state[k])

    def is_approved(self, task_id: str, gate_name: str) -> bool:
        k = self._key(task_id, gate_name)
        return (self._state.get(k) or {}).get("status") == "APPROVED"

    def require_approved(self, task_id: str, gate_name: str) -> dict[str, Any]:
        k = self._key(task_id, gate_name)
        rec = self._state.get(k)
        if not rec or rec.get("status") != "APPROVED":
            st = rec.get("status") if rec else "NOT_REQUESTED"
            raise ApprovalRequiredError(
                f"HITL_GATE_BLOCKED: {gate_name} for {task_id} requires APPROVED status (current={st})"
            )
        return dict(rec)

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
