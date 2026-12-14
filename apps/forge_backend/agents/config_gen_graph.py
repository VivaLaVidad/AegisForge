"""Bounded LangGraph ConfigGen Workflow with 3-Round Self-Correction & Cross-Restart HITL Resume."""

from __future__ import annotations

import copy
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from apps.forge_backend.agents.config_validator import ConfigValidator
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.mcp.registry import UE5MCPToolRegistry
from apps.forge_backend.mcp.ue5_adapter import UE5BridgeAdapter
from apps.forge_backend.rag.hybrid_retriever import GDDHybridRetriever
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.governance import GovernanceTransactionService
from apps.roguelike_sim_core.engine import run_monte_carlo_balance_sim


class ConfigGenState(TypedDict, total=False):
    tenant_id: str
    thread_id: str
    requirement: str
    max_attempts: int
    attempt: int
    gdd_context: list[str]
    candidate_table_name: str
    candidate_patch_rows: list[dict[str, Any]]
    validation_errors: list[dict[str, Any]]
    sim_verdict: str
    sim_summary: dict[str, Any]
    approval_request_id: str
    hitl_decision: dict[str, Any]
    final_status: str
    applied_result: dict[str, Any]


class CandidatePatchGenerator(ABC):
    """Pluggable patch generator (live LLM API or deterministic test/demo generator)."""

    @abstractmethod
    async def generate_patch(
        self,
        *,
        requirement: str,
        gdd_context: list[str],
        current_bundle: DataTableBundle,
        attempt: int,
        previous_errors: list[dict[str, Any]],
        previous_sim_verdict: str | None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Return (table_name, list_of_row_dicts_to_patch)."""


class DeterministicSelfHealingGenerator(CandidatePatchGenerator):
    """Demonstrates & tests real 3-round self-correction against ConfigValidator & SimCore."""

    def __init__(self, *, inject_initial_defect: str | None = None) -> None:
        # inject_initial_defect: None | "zero_icd_loop" | "resell_arbitrage" | "always_broken"
        self.inject_initial_defect = inject_initial_defect

    async def generate_patch(
        self,
        *,
        requirement: str,
        gdd_context: list[str],
        current_bundle: DataTableBundle,
        attempt: int,
        previous_errors: list[dict[str, Any]],
        previous_sim_verdict: str | None,
    ) -> tuple[str, list[dict[str, Any]]]:
        base_row: dict[str, Any] = {
            "row_name": "RLC_OverheatNova_T2",
            "display_name": "铜炉过热新星",
            "rarity": "RARE",
            "trigger_event": "ON_TAKE_DAMAGE",
            "effect_type": "SELF_DAMAGE_CRIT",
            "emitted_trigger_events": ["ON_HIT"],
            "damage_bucket": "ADDITIVE",
            "magnitude": 0.32,
            "internal_cooldown_sec": 0.45,
            "mutex_tags": ["SELF_DAMAGE_LOOP_GUARD"],
            "buy_price_gold": 140,
            "sell_price_gold": 65,
        }

        if self.inject_initial_defect == "always_broken":
            base_row["internal_cooldown_sec"] = 0.0
            return "DT_RelicsAndSynergies", [base_row]

        if attempt == 1 and self.inject_initial_defect == "zero_icd_loop":
            # Round 1 intentionally proposes an unsafe 0.0s ICD cycle -> caught by ConfigValidator!
            base_row["internal_cooldown_sec"] = 0.0
            base_row["mutex_tags"] = ["UNSAFE_TAG"]
            return "DT_RelicsAndSynergies", [base_row]

        if attempt == 1 and self.inject_initial_defect == "resell_arbitrage":
            # Round 1 intentionally sets sell_price >= discounted buy -> caught by ConfigValidator!
            base_row["sell_price_gold"] = 135
            return "DT_RelicsAndSynergies", [base_row]

        # Round 2+ self-corrects based on error feedback from ConfigValidator / SimCore
        if previous_errors:
            base_row["internal_cooldown_sec"] = 0.45
            base_row["mutex_tags"] = ["SELF_DAMAGE_LOOP_GUARD"]
            base_row["sell_price_gold"] = 65
        if previous_sim_verdict in {"OVERPOWERED", "INFINITE_LOOP"}:
            base_row["magnitude"] = 0.22
            base_row["internal_cooldown_sec"] = 0.55

        return "DT_RelicsAndSynergies", [base_row]


def _merge_patch_into_bundle(
    current_bundle: DataTableBundle,
    table_name: str,
    patch_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    from apps.forge_backend.schemas.datatables import TABLE_NAME_MAP

    attr = TABLE_NAME_MAP[table_name]
    raw = current_bundle.model_dump(mode="json")
    existing: list[dict[str, Any]] = copy.deepcopy(raw[attr])
    idx_map = {r["row_name"]: idx for idx, r in enumerate(existing)}
    for patch in patch_rows:
        rname = patch.get("row_name")
        if rname in idx_map:
            existing[idx_map[rname]] = patch
        else:
            existing.append(patch)
            if isinstance(rname, str):
                idx_map[rname] = len(existing) - 1
    raw[attr] = existing
    return raw


class ConfigGenOrchestrator:
    """Compiles and runs bounded ConfigGen LangGraph backed by persistent AsyncSqliteSaver."""

    def __init__(
        self,
        *,
        checkpoint_db_path: str | Path,
        retriever: GDDHybridRetriever,
        adapter: UE5BridgeAdapter,
        governance: GovernanceTransactionService,
        mcp_registry: UE5MCPToolRegistry,
        generator: CandidatePatchGenerator | None = None,
        sim_runs: int = 200,
    ) -> None:
        self.checkpoint_db_path = str(checkpoint_db_path)
        self._retriever = retriever
        self._adapter = adapter
        self._governance = governance
        self._mcp_registry = mcp_registry
        self._generator = generator or DeterministicSelfHealingGenerator()
        self._sim_runs = sim_runs

    def _build_graph(self) -> StateGraph:
        graph = StateGraph(ConfigGenState)

        async def retrieve_gdd_rules(state: ConfigGenState) -> dict[str, Any]:
            resp = self._retriever.search(
                state["requirement"],
                tenant_id=state["tenant_id"],
                only_active=True,
                mode="hybrid_rerank",
                top_k=4,
            )
            return {"gdd_context": [h.chunk.text for h in resp.hits]}

        async def draft_candidate_patch(state: ConfigGenState) -> dict[str, Any]:
            next_attempt = int(state.get("attempt", 0)) + 1
            table_name, patch_rows = await self._generator.generate_patch(
                requirement=state["requirement"],
                gdd_context=state.get("gdd_context", []),
                current_bundle=self._adapter.get_current_bundle(),
                attempt=next_attempt,
                previous_errors=state.get("validation_errors", []),
                previous_sim_verdict=state.get("sim_verdict"),
            )
            return {
                "attempt": next_attempt,
                "candidate_table_name": table_name,
                "candidate_patch_rows": patch_rows,
            }

        async def validate_static_4layers(state: ConfigGenState) -> dict[str, Any]:
            merged_raw = _merge_patch_into_bundle(
                self._adapter.get_current_bundle(),
                state["candidate_table_name"],
                state["candidate_patch_rows"],
            )
            report = ConfigValidator.validate_raw(merged_raw)
            if report.is_valid:
                return {"validation_errors": []}
            return {"validation_errors": report.to_dict()["issues"]}

        async def run_balance_sim(state: ConfigGenState) -> dict[str, Any]:
            merged_raw = _merge_patch_into_bundle(
                self._adapter.get_current_bundle(),
                state["candidate_table_name"],
                state["candidate_patch_rows"],
            )
            candidate_bundle = DataTableBundle.model_validate(merged_raw)
            sim_res = run_monte_carlo_balance_sim(candidate_bundle, runs=self._sim_runs, seed=42)
            return {
                "sim_verdict": sim_res.verdict,
                "sim_summary": sim_res.to_dict(),
            }

        async def hitl_approval_gate(state: ConfigGenState) -> dict[str, Any]:
            # Create or fetch idempotent PENDING approval record in DB before interrupt()
            req = await self._governance.create_approval_request(
                tenant_id=state["tenant_id"],
                langgraph_thread_id=state["thread_id"],
                table_name=state["candidate_table_name"],
                diff_patch_json={"rows": state["candidate_patch_rows"]},
                idempotency_key=f"hitl-{state['thread_id']}",
            )
            decision = interrupt(
                {
                    "approval_request_id": req.id,
                    "table_name": state["candidate_table_name"],
                    "patch_rows": state["candidate_patch_rows"],
                    "sim_verdict": state.get("sim_verdict"),
                    "attempt": state.get("attempt"),
                }
            )
            return {
                "approval_request_id": req.id,
                "hitl_decision": dict(decision),
            }

        async def apply_l2_mcp_patch(state: ConfigGenState) -> dict[str, Any]:
            decision = state.get("hitl_decision") or {}
            if not decision.get("approved"):
                return {
                    "final_status": "REJECTED",
                    "applied_result": {"reason": decision.get("comment", "Rejected by reviewer")},
                }

            reviewer_id = str(decision.get("reviewer_id", "lead-designer"))
            approval_id = str(state["approval_request_id"])
            # Ensure CAS approval state is marked APPROVED before invoking L2 MCP tool
            await self._governance.approve_with_cas(
                tenant_id=state["tenant_id"],
                approval_id=approval_id,
                reviewer_id=reviewer_id,
                review_comment=str(decision.get("comment", "Approved via HITL")),
            )

            reviewer_user = AuthenticatedUser(
                user_id=reviewer_id,
                tenant_id=state["tenant_id"],
                username=reviewer_id,
                role=Role.LEAD_DESIGNER,
            )
            mcp_out = await self._mcp_registry.call_tool(
                user=reviewer_user,
                tool_name="ue5.patch_datatable_rows",
                arguments={
                    "table_name": state["candidate_table_name"],
                    "patch_rows": state["candidate_patch_rows"],
                    "approval_request_id": approval_id,
                    "idempotency_key": f"mcp-apply-{state['thread_id']}",
                },
            )
            return {"final_status": "APPLIED", "applied_result": mcp_out}

        async def fail_closed(state: ConfigGenState) -> dict[str, Any]:
            return {
                "final_status": "FAILED_CLOSED",
                "applied_result": {
                    "attempts_used": state.get("attempt", 0),
                    "last_errors": state.get("validation_errors", []),
                    "last_sim_verdict": state.get("sim_verdict"),
                },
            }

        def route_after_validation(state: ConfigGenState) -> str:
            if not state.get("validation_errors"):
                return "run_balance_sim"
            if int(state.get("attempt", 0)) < int(state.get("max_attempts", 3)):
                return "draft_candidate_patch"
            return "fail_closed"

        def route_after_sim(state: ConfigGenState) -> str:
            verdict = state.get("sim_verdict")
            if verdict in {"BALANCED", "TOO_HARD"}:
                return "hitl_approval_gate"
            if int(state.get("attempt", 0)) < int(state.get("max_attempts", 3)):
                return "draft_candidate_patch"
            return "fail_closed"

        graph.add_node("retrieve_gdd_rules", retrieve_gdd_rules)
        graph.add_node("draft_candidate_patch", draft_candidate_patch)
        graph.add_node("validate_static_4layers", validate_static_4layers)
        graph.add_node("run_balance_sim", run_balance_sim)
        graph.add_node("hitl_approval_gate", hitl_approval_gate)
        graph.add_node("apply_l2_mcp_patch", apply_l2_mcp_patch)
        graph.add_node("fail_closed", fail_closed)

        graph.add_edge(START, "retrieve_gdd_rules")
        graph.add_edge("retrieve_gdd_rules", "draft_candidate_patch")
        graph.add_edge("draft_candidate_patch", "validate_static_4layers")
        graph.add_conditional_edges(
            "validate_static_4layers",
            route_after_validation,
            {
                "run_balance_sim": "run_balance_sim",
                "draft_candidate_patch": "draft_candidate_patch",
                "fail_closed": "fail_closed",
            },
        )
        graph.add_conditional_edges(
            "run_balance_sim",
            route_after_sim,
            {
                "hitl_approval_gate": "hitl_approval_gate",
                "draft_candidate_patch": "draft_candidate_patch",
                "fail_closed": "fail_closed",
            },
        )
        graph.add_edge("hitl_approval_gate", "apply_l2_mcp_patch")
        graph.add_edge("apply_l2_mcp_patch", END)
        graph.add_edge("fail_closed", END)
        return graph

    async def start_run(
        self,
        *,
        tenant_id: str,
        requirement: str,
        thread_id: str | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        tid = thread_id or f"cfg-{uuid.uuid4().hex[:12]}"
        async with AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path) as saver:
            compiled = self._build_graph().compile(checkpointer=saver)
            result = await compiled.ainvoke(
                {
                    "tenant_id": tenant_id,
                    "thread_id": tid,
                    "requirement": requirement,
                    "max_attempts": max_attempts,
                    "attempt": 0,
                    "validation_errors": [],
                },
                config={"configurable": {"thread_id": tid}, "recursion_limit": 20},
            )
        is_paused = "__interrupt__" in result
        interrupt_payload = result["__interrupt__"][0].value if is_paused else None
        return {
            "thread_id": tid,
            "paused_for_hitl": is_paused,
            "interrupt_payload": interrupt_payload,
            "attempt": result.get("attempt"),
            "final_status": "WAITING_APPROVAL" if is_paused else result.get("final_status"),
            "applied_result": result.get("applied_result"),
        }

    async def resume_after_hitl(
        self,
        *,
        thread_id: str,
        approved: bool,
        reviewer_id: str,
        comment: str = "",
    ) -> dict[str, Any]:
        """Resume from persistent SQLite checkpoint even after full backend process restart."""
        async with AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path) as saver:
            compiled = self._build_graph().compile(checkpointer=saver)
            result = await compiled.ainvoke(
                Command(
                    resume={
                        "approved": approved,
                        "reviewer_id": reviewer_id,
                        "comment": comment,
                    }
                ),
                config={"configurable": {"thread_id": thread_id}, "recursion_limit": 20},
            )
        return {
            "thread_id": thread_id,
            "final_status": result.get("final_status"),
            "approval_request_id": result.get("approval_request_id"),
            "applied_result": result.get("applied_result"),
        }
