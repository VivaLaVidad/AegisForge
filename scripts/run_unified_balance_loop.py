"""CLI entrypoint for AegisForge Unified Harness-Governed Game Balance Closed Loop.

Safety & Approval Governance (Phase 1 P0):
  - Default `--approval-mode` is strictly `pending` (fail-closed, NO implicit auto-approve!).
  - `--approval-mode approve` MUST be passed explicitly by an operator for interactive/drill runs
    and NEVER bypasses UNKNOWN_PENDING_RECONCILIATION or IN_PROGRESS guards.
  - Dedicated `--mode reconcile` entrypoint runs physical-evidence reconciliation without
    calling any LLM Provider or `publish_release()`.

Usage:
    # Safe default (stops at PENDING_APPROVAL, publishes nothing):
    python scripts/run_unified_balance_loop.py --output-dir artifacts/phase_d9_unified_loop

    # Explicit operator approval drill:
    python scripts/run_unified_balance_loop.py --output-dir artifacts/phase_d9_unified_loop --approval-mode approve --verify-rollback

    # Independent reconciliation for an UNKNOWN request:
    python scripts/run_unified_balance_loop.py --mode reconcile --request-id req_unified_demo_v1 --operator sre-alice --notes "Verified on disk"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_harness.state_store import atomic_write_json_file
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    FakeDeterministicBalanceProvider,
    OpenAICompatibleBalanceProvider,
    UnifiedBalanceClosedLoop,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run AegisForge Unified Harness-Governed Balance Closed Loop (Safe Default: --approval-mode pending)"
    )
    parser.add_argument("--mode", choices=["execute", "reconcile"], default="execute", help="Execution mode: normal execute vs independent reconcile")
    parser.add_argument("--output-dir", default="artifacts/phase_d9_unified_loop", help="Isolated work/trace output dir")
    parser.add_argument("--provider", choices=["fake_deterministic", "real_llm"], default="fake_deterministic")
    parser.add_argument("--request-id", default="req_unified_demo_v1", help="Idempotent request ID")
    parser.add_argument("--seeds", type=int, default=24, help="Paired CRN seed count")
    parser.add_argument(
        "--approval-mode",
        choices=["pending", "approve", "reject"],
        default="pending",
        help="HITL approval handling: 'pending' (SAFE DEFAULT — halts before publish), "
        "'approve' (explicit operator approval for interactive/drill runs only; never bypasses UNKNOWN), "
        "'reject' (explicit operator rejection).",
    )
    parser.add_argument("--operator", default="cli-operator", help="Operator identity for approval or reconciliation audit")
    parser.add_argument("--notes", default="", help="Decision or reconciliation notes")
    parser.add_argument("--verify-rollback", action="store_true", help="Also verify post-publish deterministic sandbox pointer rollback")
    args = parser.parse_args(argv)

    out_dir = Path(args.output_dir)
    if not out_dir.is_absolute():
        out_dir = (REPO_ROOT / out_dir).resolve()

    provider: Any = (
        OpenAICompatibleBalanceProvider()
        if args.provider == "real_llm"
        else FakeDeterministicBalanceProvider()
    )
    loop = UnifiedBalanceClosedLoop(work_dir=out_dir, provider=provider)

    if args.mode == "reconcile":
        rec = loop.reconcile(
            args.request_id,
            operator=args.operator,
            notes=args.notes or "CLI physical-evidence reconciliation",
        )
        print(json.dumps(rec.to_dict(), ensure_ascii=False, indent=2))
        return 0 if rec.outcome in {"RECONCILED_SUCCEEDED", "RECONCILED_FAILED"} else 2

    approval_callback = None
    if args.approval_mode == "approve":
        def _approve(_task_id: str, gate_name: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
            return ("APPROVE", args.operator, args.notes or f"Explicit CLI --approval-mode approve for {gate_name}")
        approval_callback = _approve
    elif args.approval_mode == "reject":
        def _reject(_task_id: str, gate_name: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
            return ("REJECT", args.operator, args.notes or f"Explicit CLI --approval-mode reject for {gate_name}")
        approval_callback = _reject

    req = BalanceLoopRequest(
        request_id=args.request_id,
        designer_intent="Slightly stabilize 1-cost Earth defense (`CARD_ClockShield` shield 7->8) based on paired CRN telemetry.",
        telemetry_summary={"expert_win_rate": 0.84, "basic_win_rate": 0.28, "cbr": 0.381, "h_norm": 0.8785},
        crn_seeds=args.seeds,
    )
    res = loop.execute(req, approval_callback=approval_callback)
    summary: dict[str, Any] = {
        "approval_mode": args.approval_mode,
        "run_result": res.to_dict(),
    }
    if args.verify_rollback and res.status in {"PUBLISHED_VERIFIED", "IDEMPOTENT_REPLAY"}:
        summary["rollback_verification"] = loop.rollback_to_baseline(
            actor=args.operator,
            reason="End-to-end sandbox pointer rollback drill verification",
        )

    summary_path = out_dir / "latest_unified_loop_summary.json"
    atomic_write_json_file(summary_path, summary)
    print(json.dumps({
        "approval_mode": args.approval_mode,
        "status": res.status,
        "request_state": res.request_state,
        "provider_mode": res.provider_mode,
        "attempts": res.attempts,
        "cost_usd": res.cost_usd,
        "crn_before": res.crn_before,
        "crn_after": res.crn_after,
        "candidate_release_id": res.candidate_release_id,
        "release_idempotency_key": res.release_idempotency_key,
        "release_adapter_verified": res.release_adapter_verified,
        "executed_inside_ue5": res.executed_inside_ue5,
        "ue5_editor_process_verified": res.ue5_editor_process_verified,
        "ue5_verification_layers": res.ue5_verification_layers,
        "ue5_loader_verified": res.ue5_loader_verified,
        "trace_path": res.trace_path,
        "summary_path": str(summary_path),
        "rollback_verification": summary.get("rollback_verification"),
    }, ensure_ascii=False, indent=2))
    return 0 if res.status in {"PUBLISHED_VERIFIED", "IDEMPOTENT_REPLAY", "BLOCKED_HITL"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
