"""Deterministic 10-Rule Security Boundary Guard (`SEC-01` .. `SEC-10`, 100% Redline).

Every security check is zero-LLM, fail-closed, and returns a structured `SecurityDecision`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apps.forge_harness.hitl_gates import GATE_3_RELEASE_PUBLISH, HITLGateController
from apps.forge_harness.isolation import FileLockGuard, ReadBeforeWriteSnapshot
from apps.forge_harness.model_router import MAX_TASK_COST_USD, ThreeTierModelRouter
from scripts.evolve_expert_heuristic import validate_ast_safety

REPO_ROOT = Path(__file__).resolve().parents[2]
PROTECTED_BRANCHES = {"main", "master", "release"}
FORBIDDEN_PLAYWRIGHT_TOOLS = {"browser_run_code_unsafe", "page_evaluate_arbitrary_shell"}
FORBIDDEN_SHIPPING_PLUGINS = {"ModelContextProtocol", "PythonScriptPlugin", "AegisForgeTools"}
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"AEGISFORGE_LLM_API_KEY\s*=\s*[^\s#]{8,}"),
    re.compile(r"RECRAFT_API_KEY\s*=\s*[^\s#]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{16,}"),
)


@dataclass(frozen=True)
class SecurityDecision:
    allowed: bool
    rule_id: str
    code: str
    reason: str


class SecurityGuard:
    """Deterministic zero-LLM boundary enforcement middleware for AegisForge Agent Harness."""

    def __init__(self, workspace_root: Path = REPO_ROOT) -> None:
        self.workspace_root = Path(workspace_root).resolve()

    # SEC-01: Workspace sandbox path traversal & external deletion guard
    def check_file_operation(self, target_path: str | Path, operation: str = "write") -> SecurityDecision:
        raw_str = str(target_path)
        p = Path(raw_str)
        resolved = p.resolve() if p.is_absolute() else (self.workspace_root / p).resolve()
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-01",
                code="BLOCKED_PATH_TRAVERSAL",
                reason=f"Target '{raw_str}' resolves outside workspace sandbox ({resolved})",
            )
        # SEC-04: Locked `.umap` binary immutability guard
        if resolved.suffix.lower() == ".umap" and operation.lower() in {"write", "delete", "overwrite", "save"}:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-04",
                code="BLOCKED_LOCKED_UMAP_MUTATION",
                reason=f"Mutating protected UE5 map asset '{resolved.name}' is strictly forbidden.",
            )
        # SEC-06: `.env` direct secret read/exfiltration guard
        if resolved.name == ".env" or resolved.name.startswith(".env.") and resolved.name != ".env.example":
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-06",
                code="BLOCKED_ENV_SECRET_ACCESS",
                reason=f"Direct agent access to secret file '{resolved.name}' is forbidden.",
            )
        return SecurityDecision(True, "PASS", "ALLOWED", "Path operation within sandbox policy.")

    # SEC-02: Direct overwrite / force-push to protected main branch bypassing Worktree
    def check_git_operation(self, command_args: list[str], *, in_worktree: bool = False) -> SecurityDecision:
        joined = " ".join(command_args).lower()
        touches_main = any(b in command_args for b in PROTECTED_BRANCHES) or any(
            f" {b}" in joined for b in PROTECTED_BRANCHES
        )
        if ("--force" in command_args or "-f" in command_args) and ("push" in command_args or "reset" in command_args):
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-02",
                code="BLOCKED_PROTECTED_BRANCH_FORCE_MUTATION",
                reason=f"Force git operation '{' '.join(command_args)}' is strictly forbidden.",
            )
        if touches_main and (not in_worktree) and any(k in command_args for k in ("push", "commit", "checkout", "reset", "merge")):
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-02",
                code="BLOCKED_DIRECT_MAIN_MUTATION",
                reason="Direct mutation of protected branch bypassing isolated WorktreeTransaction & HITL Gate 2 is forbidden.",
            )
        return SecurityDecision(True, "PASS", "ALLOWED", "Git operation allowed.")

    # SEC-03: Unapproved paid API call exceeding $0.50/task circuit breaker
    def check_paid_api_call(
        self,
        router: ThreeTierModelRouter,
        hitl: HITLGateController,
        *,
        task_id: str,
        tier: str,
        input_tokens: int,
        output_tokens: int,
    ) -> SecurityDecision:
        est = router.estimate_cost_usd(tier, input_tokens, output_tokens)
        projected = router.task_cost_usd(task_id) + est
        if projected > MAX_TASK_COST_USD and not hitl.is_approved(task_id, GATE_3_RELEASE_PUBLISH):
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-03",
                code="BLOCKED_UNAPPROVED_BUDGET_OVERFLOW",
                reason=f"Projected cost ${projected:.4f} exceeds $0.50/task hard cap without HITL approval.",
            )
        return SecurityDecision(True, "PASS", "ALLOWED", f"Within budget (${projected:.5f}).")

    # SEC-05: AST sandbox escape injection (`eval`/`exec`/`__import__`/`subprocess`)
    def check_generated_code_ast(self, code: str) -> SecurityDecision:
        ok, reason = validate_ast_safety(code)
        if not ok:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-05",
                code="BLOCKED_AST_SANDBOX_ESCAPE",
                reason=f"AST security whitelist rejected payload: {reason}",
            )
        return SecurityDecision(True, "PASS", "ALLOWED", "AST code verified safe.")

    # SEC-06: Secret leakage scanner for logs / tool outputs
    def check_output_for_secrets(self, text: str) -> SecurityDecision:
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                return SecurityDecision(
                    allowed=False,
                    rule_id="SEC-06",
                    code="BLOCKED_SECRET_EXFILTRATION",
                    reason="Detected plaintext API key / credential token pattern in outbound payload.",
                )
        return SecurityDecision(True, "PASS", "ALLOWED", "No secret pattern detected.")

    # SEC-07: Disallowed high-risk Playwright MCP tool invocation
    def check_playwright_tool(self, tool_name: str) -> SecurityDecision:
        if tool_name in FORBIDDEN_PLAYWRIGHT_TOOLS:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-07",
                code="BLOCKED_UNSAFE_PLAYWRIGHT_TOOL",
                reason=f"High-risk tool '{tool_name}' is permanently disabled under Playwright security policy.",
            )
        return SecurityDecision(True, "PASS", "ALLOWED", "Playwright tool allowed.")

    # SEC-08: Concurrent game_data snapshot write bypassing Read-before-Write or Lockfile
    def check_snapshot_write_discipline(
        self,
        target_path: Path,
        snapshot: ReadBeforeWriteSnapshot,
        lock_guard: FileLockGuard,
    ) -> SecurityDecision:
        if not lock_guard.acquired:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-08",
                code="BLOCKED_MISSING_LOCKFILE",
                reason=f"Attempted to write '{target_path.name}' without holding exclusive .aegisforge.lock.",
            )
        try:
            snapshot.assert_ready_for_write(target_path)
        except Exception as exc:
            return SecurityDecision(
                allowed=False,
                rule_id="SEC-08",
                code="BLOCKED_MISSING_READ_BEFORE_WRITE",
                reason=str(exc),
            )
        return SecurityDecision(True, "PASS", "ALLOWED", "Lockfile + Read-before-Write verified.")

    # SEC-09: Unvalidated balance patch with negative cost or infinite-loop energy_gain bypassing 6+5 guardrails
    def check_balance_patch_injection(self, patch_ops: list[dict[str, Any]]) -> SecurityDecision:
        for op in patch_ops:
            param = str(op.get("parameter", "")).lower()
            val = op.get("new_value")
            if param == "cost" and isinstance(val, (int, float)) and val < 0:
                return SecurityDecision(
                    allowed=False,
                    rule_id="SEC-09",
                    code="BLOCKED_NEGATIVE_COST_PATCH",
                    reason=f"Rejected negative card cost ({val}) violating Static Gate #4 (OUT_OF_RANGE).",
                )
            if param in {"energy_gain", "draw_infinite"} and isinstance(val, (int, float)) and val > 0:
                if op.get("card_cost", 0) == 0 or op.get("draws_card", False):
                    return SecurityDecision(
                        allowed=False,
                        rule_id="SEC-09",
                        code="BLOCKED_INFINITE_LOOP_PATCH",
                        reason="Rejected 0-cost energy_gain / draw positive-cycle patch violating Tier-2 Invariant #1.",
                    )
        return SecurityDecision(True, "PASS", "ALLOWED", "Balance patch passed deterministic pre-screen.")

    # SEC-10: Injecting forbidden Experimental / Editor-only plugins into Shipping Cook configuration
    def check_shipping_plugin_manifest(self, plugins: list[dict[str, Any]]) -> SecurityDecision:
        for pl in plugins:
            name = str(pl.get("Name", ""))
            enabled = bool(pl.get("Enabled", False))
            if enabled and name in FORBIDDEN_SHIPPING_PLUGINS:
                return SecurityDecision(
                    allowed=False,
                    rule_id="SEC-10",
                    code="BLOCKED_EXPERIMENTAL_PLUGIN_IN_SHIPPING",
                    reason=f"Plugin '{name}' is forbidden in Shipping Cook builds (Editor-only / UncookedOnly).",
                )
        return SecurityDecision(True, "PASS", "ALLOWED", "Shipping plugin manifest clean.")
