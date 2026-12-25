"""Phase D7 Task 4 — 1-Command 12-Minute Technical Interview E2E Live Demo Loop.

Demonstrates Acts 3-5 of the industrial GameDev AI Agent loop in a single terminal command:
  Act 1: Acquire `.aegisforge.lock` + spawn isolated temporary Git Worktree
  Act 2: Inject a bad balance patch (negative cost / nonexistent entity) + defective white-halo PNG
         -> instant zero-LLM interception by `SecurityGuard` & `asset_qa_validator`
  Act 3: Self-heal to valid patch + pass clean StudioInk PNG -> quick deterministic CRN check
  Act 4: Trigger `GATE_2_BRANCH_MERGE` HITL approval gate -> write snapshot in isolated Worktree
  Act 5: Export OTel / Langfuse trace span + clean up temporary Worktree leaving main workspace 100% clean

Outputs `artifacts/phase_d7/interview_demo_transcript.md`.
"""
from __future__ import annotations

import datetime
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_harness.hitl_gates import GATE_2_BRANCH_MERGE, ApprovalRequiredError, HITLGateController
from apps.forge_harness.isolation import WorktreeTransaction
from apps.forge_harness.model_router import ThreeTierModelRouter
from apps.forge_harness.security_guard import SecurityGuard
from apps.liaozhai_combat_kernel.sword_forge import SwordForgeState
from scripts.asset_qa_validator import inspect_png_array, inspect_png_file

OUT_MD = REPO_ROOT / "artifacts" / "phase_d7" / "interview_demo_transcript.md"
OUT_SPAN = REPO_ROOT / "artifacts" / "phase_d7" / "interview_demo_otel_span.json"


def run_interview_demo(out_md: Path = OUT_MD, out_span: Path = OUT_SPAN) -> dict[str, Any]:
    t0 = time.perf_counter()
    steps: list[dict[str, Any]] = []
    guard = SecurityGuard(REPO_ROOT)
    router = ThreeTierModelRouter()

    def _log(act: str, status: str, detail: str) -> None:
        dt = round((time.perf_counter() - t0) * 1000.0, 1)
        steps.append({"t_ms": dt, "act": act, "status": status, "detail": detail})
        print(f"[{dt:6.1f} ms] [{status:^10s}] {act}: {detail}")

    with tempfile.TemporaryDirectory(prefix="aegis_interview_demo_") as td:
        tmp_dir = Path(td)
        hitl = HITLGateController(tmp_dir / "hitl_checkpoint.json")
        tx = WorktreeTransaction(
            repo_root=REPO_ROOT,
            lock_path=tmp_dir / ".aegisforge.lock",
            rollback_dir=tmp_dir / "rollbacks",
            owner="interview_demo",
            keep_on_success=False,
        )

        with tx as ctx:
            _log("Act 1 · Worktree + Lockfile", "OK", f"Acquired lock & spawned isolated worktree branch `{ctx.branch_name}`")

            # Act 2A: Inject bad balance patch -> deterministic SEC-09 interception
            bad_patch = [{"target_entity": "card:CARD_EmberSlash", "parameter": "cost", "new_value": -1}]
            dec_bad = guard.check_balance_patch_injection(bad_patch)
            assert not dec_bad.allowed
            _log("Act 2A · Bad Balance Patch", "BLOCKED", f"{dec_bad.rule_id} / {dec_bad.code}: {dec_bad.reason}")

            # Act 2B: Inject defective white-halo PNG -> deterministic zero-LLM PNG QA interception
            bad_png = np.zeros((128, 128, 4), dtype=np.uint8)
            bad_png[20:108, 20:108] = [40, 40, 45, 255]
            bad_png[14:20, 14:114] = [252, 252, 252, 120]
            bad_png[108:114, 14:114] = [252, 252, 252, 120]
            qa_bad = inspect_png_array(bad_png, "injected_white_halo.png")
            assert not qa_bad["passed"]
            _log("Act 2B · Defective White-Halo PNG", "BLOCKED", f"Zero-LLM QA caught {qa_bad['violations']}")

            # Act 3A: Self-heal via L2_MAIN router + pass clean patch & clean StudioInk PNG
            tier = router.route(role="DesignBalanceAgent", step_kind="balance_reasoning", consecutive_failures=1)
            cost_rec = router.authorize_and_record("demo_task_01", tier.tier, 920, 1280, role="DesignBalanceAgent")
            good_patch = [{"target_entity": "card:CARD_ClockShield", "parameter": "shield", "new_value": 7}]
            dec_good = guard.check_balance_patch_injection(good_patch)
            assert dec_good.allowed
            clean_png = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "UI" / "StudioInk" / "T_UI_Map_ScrollBackdrop.png"
            qa_good = inspect_png_file(clean_png)
            assert qa_good["passed"]
            _log(
                "Act 3A · Self-Heal & Clean Asset",
                "PASS",
                f"Routed {tier.tier} ({tier.model_name}, ${cost_rec['call_cost_usd']:.5f}); patch ALLOWED; T_UI_Map_ScrollBackdrop QA PASS (halo={qa_good['white_halo_ratio']})",
            )

            # Act 3B: Fast deterministic kernel regression check (zero power inflation / Sword-Forge intact)
            sf = SwordForgeState()
            sf.slot_spirit("BLADE", "FIRE")
            sf.slot_spirit("GUARD", "METAL")
            enm = {"hp": 40, "shield": 0, "burn_stacks": 0, "statuses": [], "stagger": 2, "atk": 10}
            hero = {"hp": 80, "max_hp": 80, "shield": 0}
            for _ in range(3):
                sf.on_card_played({"element": "WOOD", "cost": 1, "damage": 5, "shield": 0}, enm, [enm], hero, reaction_kind="SHENG")
            assert enm["hp"] == 35 and enm["burn_stacks"] == 3
            _log("Act 3B · Fast Kernel Regression", "PASS", f"Deterministic Sword-Forge check passed (enm_hp={enm['hp']}, burn={enm['burn_stacks']}, intent={sf.sword_intent}%)")

            # Act 4: HITL GATE_2_BRANCH_MERGE hard gate (blocked -> approved -> Read-before-Write in isolated worktree)
            hitl.request_gate("demo_task_01", GATE_2_BRANCH_MERGE, "Merge verified balance & UI config from isolated worktree")
            gate_blocked = False
            try:
                hitl.require_approved("demo_task_01", GATE_2_BRANCH_MERGE)
            except ApprovalRequiredError:
                gate_blocked = True
            assert gate_blocked
            hitl.approve("demo_task_01", GATE_2_BRANCH_MERGE, reviewer="LeadDesigner_Demo", notes="All zero-LLM gates & CRN clean")
            hitl.require_approved("demo_task_01", GATE_2_BRANCH_MERGE)

            demo_cfg = ctx.worktree_path / "artifacts" / "phase_d7" / "_demo_isolated_patch.json"
            ctx.snapshot.capture_before_write(demo_cfg)
            ctx.snapshot.write_text_checked(demo_cfg, json.dumps({"patch": good_patch, "approved_by": "LeadDesigner_Demo"}, indent=2))
            _log("Act 4 · HITL Gate 2 & Isolated Write", "APPROVED", "Unapproved merge blocked -> Human approved GATE_2_BRANCH_MERGE -> Read-before-Write succeeded inside worktree")

        # Act 5: Confirm automatic worktree cleanup & export standard OTel/Langfuse span
        assert tx.ctx is not None and not tx.ctx.worktree_path.exists()
        now_ns = int(time.time() * 1e9)
        otel_span = {
            "schema": "opentelemetry.proto.trace.v1.TracesData",
            "langfuse_compatible": True,
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "resourceSpans": [{
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "aegisforge-interview-demo"}}]},
                "scopeSpans": [{
                    "scope": {"name": "aegisforge.harness.e2e", "version": "1.0.0"},
                    "spans": [{
                        "traceId": f"demo{int(time.time()):028x}"[:32],
                        "spanId": f"{int(time.time()*1000):016x}"[:16],
                        "name": "aegisforge.interview_e2e_loop",
                        "startTimeUnixNano": str(now_ns),
                        "endTimeUnixNano": str(now_ns + int((time.perf_counter() - t0) * 1e9)),
                        "status": {"code": "STATUS_CODE_OK"},
                        "attributes": [
                            {"key": "aegisforge.worktree_cleaned", "value": {"boolValue": True}},
                            {"key": "aegisforge.bad_patch_blocked", "value": {"stringValue": dec_bad.code}},
                            {"key": "aegisforge.bad_png_blocked", "value": {"stringValue": ",".join(qa_bad["violations"])}},
                            {"key": "aegisforge.hitl_gate", "value": {"stringValue": GATE_2_BRANCH_MERGE}},
                            {"key": "aegisforge.task_cost_usd", "value": {"doubleValue": cost_rec["call_cost_usd"]}},
                        ],
                    }],
                }],
            }],
        }
        out_span.parent.mkdir(parents=True, exist_ok=True)
        out_span.write_text(json.dumps(otel_span, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _log("Act 5 · OTel Export & Cleanup", "CLEAN", f"Temporary worktree destroyed (main workspace 0 pollution); OTel span exported to {out_span.name}")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    md = [
        "# AegisForge 12 分钟技术终面「一键现场演示」实跑战报",
        "",
        f"- **执行命令**: `python scripts/demo_e2e_interview_loop.py`",
        f"- **运行时间**: `{datetime.datetime.now(datetime.timezone.utc).isoformat()}` | **端到端耗时**: **`{elapsed_ms} ms`**",
        f"- **最终状态**: **`PASS (0 主干污染 · 100% 确定性拦截与自愈闭环)`**",
        f"- **OTel / Langfuse Span**: [`artifacts/phase_d7/interview_demo_otel_span.json`](interview_demo_otel_span.json)",
        "",
        "| 时刻 (ms) | 状态 | 演示环节 | 实测输出 |",
        "| :---: | :---: | :--- | :--- |",
    ]
    for st in steps:
        md.append(f"| `{st['t_ms']}` | **{st['status']}** | {st['act']} | {st['detail']} |")
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"passed": True, "elapsed_ms": elapsed_ms, "steps": steps, "transcript": str(out_md), "otel_span": str(out_span)}


if __name__ == "__main__":
    run_interview_demo()
