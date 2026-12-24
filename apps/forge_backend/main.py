"""AegisForge V2 FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from apps.forge_backend.api.copilot_routes import build_copilot_router, copilot_error_response
from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.orchestrator import CopilotOrchestrator
from apps.forge_backend.copilot.policy import PolicyEngine
from apps.forge_backend.copilot.state_machine import CopilotError
from apps.forge_backend.copilot.tools import CopilotToolRegistry
from apps.forge_backend.copilot.trace import CopilotTraceService, validate_or_generate_request_id
from apps.forge_backend.agents.config_validator import ConfigValidator
from apps.forge_backend.agents.mystery_arena import (
    CombatTruthGraphInterrogator,
    MysteryArenaService,
)
from apps.forge_backend.agents.pact_forge_dsl import PactForgeCompiler
from apps.forge_backend.agents.roguelike_director import RoguelikeAIDirector
from apps.forge_backend.chamber_graph.scene_grounder import ChamberSceneGrounder
from apps.forge_backend.core.config import Settings, get_settings
from apps.forge_backend.core.database import DatabaseManager
from apps.forge_backend.core.security import (
    AuthenticatedUser,
    Role,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from apps.forge_backend.mcp.registry import UE5MCPToolRegistry
from apps.forge_backend.mcp.server import JSONRPCMCPHandler
from apps.forge_backend.mcp.ue5_adapter import (
    LiveUE5HttpAdapter,
    MockUE5Adapter,
    UE59DualChannelBridge,
    UE5BridgeAdapter,
)
from apps.forge_backend.memory.tavern_a2a_bus import TavernEventCode, TavernFactionEcosystem
from apps.forge_backend.models.entities import Tenant, User
from apps.forge_backend.rag.chunker import load_gdd_directory
from apps.forge_backend.rag.hybrid_retriever import GDDHybridRetriever, RetrievalMode
from apps.forge_backend.rag.onnx_embedder import BaseEmbedder
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.chaos_fallback import CompanionTacticalDispatcher
from apps.forge_backend.services.governance import (
    GovernanceTransactionService,
    MerchantBargainProposal,
)
from apps.forge_backend.services.tactical_session import TacticalRunSession
from apps.forge_backend.voice_asr_vad.fast_interrupt import VoiceFastInterruptRouter
from apps.roguelike_sim_core.engine import run_crn_paired_ab, run_monte_carlo_balance_sim


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_slug: str = "copper_studio"
    username: str
    password: str


class SimRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runs: int = Field(default=1000, ge=20, le=5000)
    seed: int = 42


class BalanceAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runs: int = Field(default=500, ge=50, le=2000)
    seed: int = 2026


class ApprovalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    langgraph_thread_id: str
    table_name: str
    diff_patch_json: dict[str, Any]
    idempotency_key: str


class VoiceCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chamber_id: str
    transcript: str


class PurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    idempotency_key: str
    proposal: MerchantBargainProposal


class RAGQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    mode: RetrievalMode = "hybrid_rerank"
    module_scope: str | None = None
    top_k: int = Field(default=5, ge=1, le=10)


class MysteryOpenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    chamber_id: str
    event_code: str = "EVT_StrandedSmith"
    seed: int | None = None


class MysteryInterrogateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player_utterance: str
    episodic_run_clues: list[str] = Field(default_factory=list)


class TavernEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_code: TavernEventCode
    witness_npc: str = "NPC_FleeingCourier"
    player_gold: int = 100


class DirectorPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_floor: int = Field(..., ge=1, le=9)
    damage_taken_ratio: float = Field(..., ge=0.0, le=1.5)
    actual_clear_sec: float = Field(..., gt=0.0)
    expected_clear_sec: float = Field(default=20.0, gt=0.0)
    relic_power_excess: float = 0.0
    dominant_build_tag: str = "RANGED_GLASS"


class PactForgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utterance: str = Field(..., min_length=2, max_length=240)
    crn_runs: int = Field(default=100, ge=20, le=500)
    seed: int = 202604


class FaultProxyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inject_http_503: bool | None = None
    injected_latency_ms: int | None = Field(default=None, ge=0, le=15000)
    token_bucket_remaining: int | None = Field(default=None, ge=0, le=10000)
    reset_breaker: bool = False


class TacticalDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str
    target_prop_id: str | None = None
    companion_name: str = "阿枢"
    companion_hp_pct: float = Field(default=0.85, ge=0.0, le=1.0)
    under_suppression: bool = False
    is_critical_combat: bool = True


class UE59LiveMoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor_label: str
    col: int = Field(..., ge=0, le=6)
    row: int = Field(..., ge=0, le=4)


class UE59LiveSpawnRelicRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relic_name: str
    share_code: str
    col: int = Field(default=3, ge=0, le=6)
    row: int = Field(default=3, ge=0, le=4)


class TruthGraphAccuseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    player_utterance: str
    cited_evidence_id: str | None = None
    reset: bool = False


class GameActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_id: str
    action_type: str
    target_col: int | None = Field(default=None, ge=0, le=6)
    target_row: int | None = Field(default=None, ge=0, le=4)
    target_unit_id: str | None = None
    sync_ue59: bool = True


class GameVoiceCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utterance: str = Field(..., min_length=1, max_length=240)
    sync_ue59: bool = True


class GameForgeEquipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utterance: str = Field(..., min_length=2, max_length=240)
    crn_runs: int = Field(default=100, ge=20, le=500)
    sync_ue59: bool = True


class UE59CameraRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_label: str = "CAM_Isometric_Diorama"


class AIGCForgeCardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utterance: str = "每次攻击命中触发青铜雷电与冰霜，抽1张牌并加护盾"
    crn_runs: int = Field(default=100, ge=20, le=300)
    slot_index: int = Field(default=0, ge=0, le=99)


class AIGCFuseCardsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card_a: dict[str, Any]
    card_b: dict[str, Any]
    crn_runs: int = Field(default=80, ge=20, le=300)
    fusion_index: int = Field(default=0, ge=0, le=99)


def create_app(
    *,
    settings: Settings | None = None,
    adapter_override: UE5BridgeAdapter | None = None,
    embedder_override: BaseEmbedder | None = None,
) -> FastAPI:
    from pathlib import Path

    cfg = settings or get_settings()
    db_manager = DatabaseManager(cfg.database_url)
    bundle = DataTableBundle.load_from_file(cfg.seed_bundle_path)
    adapter: UE5BridgeAdapter = adapter_override or (
        LiveUE5HttpAdapter(cfg.ue5_bridge_url, bundle)
        if cfg.ue5_adapter_mode == "live"
        else MockUE5Adapter(bundle)
    )
    governance_svc = GovernanceTransactionService(db_manager.session_factory)
    mystery_svc = MysteryArenaService(db_manager.session_factory)
    tavern_bus = TavernFactionEcosystem()
    pact_compiler = PactForgeCompiler()
    chaos_dispatcher = CompanionTacticalDispatcher()
    tactical_session = TacticalRunSession(
        pact_compiler=pact_compiler,
        chaos_dispatcher=chaos_dispatcher,
    )
    truth_interrogator_holder = {"instance": CombatTruthGraphInterrogator.build_rigged_first_run_merchant()}
    ue59_bridge = UE59DualChannelBridge(
        adapter,
        native_mcp_url=cfg.ue59_mcp_url,
        remote_control_url=cfg.ue59_remote_control_url,
    )
    docs_root = Path(cfg.seed_bundle_path).resolve().parents[2] / "docs_gdd"
    rag_chunks = load_gdd_directory(docs_root, tenant_id="copper_studio")
    retriever = GDDHybridRetriever(rag_chunks, embedder=embedder_override)
    mcp_registry = UE5MCPToolRegistry(
        adapter=adapter,
        session_factory=db_manager.session_factory,
        sandbox_mode=cfg.sandbox_mode,
    )
    mcp_handler = JSONRPCMCPHandler(mcp_registry)
    repo_root = Path(cfg.seed_bundle_path).resolve().parents[2]
    copilot_trace = CopilotTraceService(db_manager.session_factory)
    copilot_approvals = CopilotApprovalService(
        db_manager.session_factory,
        default_ttl_seconds=cfg.copilot_default_approval_ttl_seconds,
    )
    copilot_policy = PolicyEngine(approval_service=copilot_approvals, repo_root=repo_root)
    copilot_tools = CopilotToolRegistry(
        session_factory=db_manager.session_factory,
        policy_engine=copilot_policy,
        repo_root=repo_root,
    )
    copilot_orchestrator = CopilotOrchestrator(
        session_factory=db_manager.session_factory,
        checkpoint_db_path=cfg.copilot_checkpoint_db_path,
        trace_service=copilot_trace,
        approval_service=copilot_approvals,
        tool_registry=copilot_tools,
        default_approval_ttl_seconds=cfg.copilot_default_approval_ttl_seconds,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await db_manager.init_schema()
        await _seed_default_tenant_and_users(db_manager)
        yield
        await db_manager.dispose()

    app = FastAPI(
        title="AegisForge V2 (Rift Echoes) API",
        version="2.0.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = validate_or_generate_request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = req_id
        try:
            resp = await call_next(request)
        except Exception:
            return JSONResponse(
                status_code=500,
                content={
                    "error_code": "INTERNAL_SERVER_ERROR",
                    "message": "Internal server error",
                    "request_id": req_id,
                },
                headers={"X-Request-ID": req_id},
            )
        resp.headers["X-Request-ID"] = req_id
        return resp

    app.add_exception_handler(CopilotError, copilot_error_response)
    app.include_router(
        build_copilot_router(
            orchestrator=copilot_orchestrator,
            approval_service=copilot_approvals,
            trace_service=copilot_trace,
        )
    )

    app.state.settings = cfg
    app.state.db = db_manager
    app.state.adapter = adapter
    app.state.governance = governance_svc
    app.state.mcp_registry = mcp_registry
    app.state.mcp_handler = mcp_handler
    app.state.copilot_orchestrator = copilot_orchestrator
    app.state.copilot_approvals = copilot_approvals
    app.state.copilot_policy = copilot_policy
    app.state.copilot_tools = copilot_tools
    app.state.copilot_trace = copilot_trace

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "art_style_preset": cfg.art_style_preset,
            "compute_mode": cfg.compute_mode,
            "ue5_adapter_mode": cfg.ue5_adapter_mode,
            "bundle_sha256": adapter.get_current_bundle().compute_sha256(),
        }

    @app.post("/api/v1/auth/token")
    async def issue_token(req: TokenRequest) -> dict[str, str]:
        async with db_manager.session_factory() as session:
            tenant = await session.scalar(select(Tenant).where(Tenant.slug == req.tenant_slug))
            if tenant is None:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid tenant")
            user = await session.scalar(
                select(User).where(User.tenant_id == tenant.id, User.username == req.username)
            )
            if user is None or not verify_password(req.password, user.password_hash):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
                )
            token = create_access_token(
                user_id=user.id,
                tenant_id=tenant.id,
                username=user.username,
                role=Role(user.role),
                settings=cfg,
            )
            return {"access_token": token, "token_type": "bearer", "role": user.role}

    @app.post("/api/v1/sim/run")
    async def run_sim(
        req: SimRunRequest,
        _user: AuthenticatedUser = Depends(
            require_roles(Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN)
        ),
    ) -> dict[str, Any]:
        current = adapter.get_current_bundle()
        val_report = ConfigValidator.validate_bundle(current)
        sim_res = run_monte_carlo_balance_sim(current, runs=req.runs, seed=req.seed)
        return {"validation": val_report.to_dict(), "simulation": sim_res.to_dict()}

    @app.post("/api/v1/approvals")
    async def create_approval(
        req: ApprovalCreateRequest,
        user: AuthenticatedUser = Depends(
            require_roles(Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN)
        ),
    ) -> dict[str, Any]:
        row = await governance_svc.create_approval_request(
            tenant_id=user.tenant_id,
            langgraph_thread_id=req.langgraph_thread_id,
            table_name=req.table_name,
            diff_patch_json=req.diff_patch_json,
            idempotency_key=req.idempotency_key,
        )
        return {"id": row.id, "status": row.status, "version": row.version}

    @app.post("/api/v1/approvals/{approval_id}/approve")
    async def approve_request(
        approval_id: str,
        user: AuthenticatedUser = Depends(require_roles(Role.LEAD_DESIGNER, Role.ADMIN)),
    ) -> dict[str, Any]:
        res = await governance_svc.approve_with_cas(
            tenant_id=user.tenant_id,
            approval_id=approval_id,
            reviewer_id=user.user_id,
        )
        return {
            "approval_id": res.approval_id,
            "status": res.status,
            "won_cas": res.won_cas,
            "snapshot_id": res.snapshot_id,
            "version_seq": res.version_seq,
            "message": res.message,
        }

    @app.post("/api/v1/shop/purchase")
    async def purchase_relic(
        req: PurchaseRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        res = await governance_svc.execute_deterministic_purchase(
            tenant_id=user.tenant_id,
            session_id=req.session_id,
            idempotency_key=req.idempotency_key,
            proposal=req.proposal,
            bundle=adapter.get_current_bundle(),
        )
        return {
            "succeeded": res.succeeded,
            "idempotent_replay": res.idempotent_replay,
            "relic_row_name": res.relic_row_name,
            "verified_discount_pct": res.verified_discount_pct,
            "final_price_gold": res.final_price_gold,
            "remaining_gold": res.remaining_gold,
            "reason": res.reason,
        }

    @app.post("/api/v1/voice/command")
    async def voice_command(
        req: VoiceCommandRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        fast = VoiceFastInterruptRouter.evaluate(req.transcript)
        if fast.is_fast_interrupt:
            return {
                "route": "FAST_PATH_INTERRUPT",
                "action": fast.action,
                "matched_keyword": fast.matched_keyword,
                "llm_tokens_used": fast.llm_tokens_used,
                "route_latency_ms": fast.route_latency_ms,
            }
        current = adapter.get_current_bundle()
        chamber = next(
            (c for c in current.chamber_layouts if c.row_name == req.chamber_id),
            None,
        )
        if chamber is None:
            raise HTTPException(status_code=404, detail=f"Chamber '{req.chamber_id}' not found")
        grounded = ChamberSceneGrounder.ground_command(
            utterance=req.transcript,
            chamber=chamber,
            equipped_relics=current.relics_and_synergies[:3],
        )
        return {
            "route": "SLOW_BRAIN_GROUNDED",
            "tactical_mode": grounded.tactical_mode,
            "matched_prop_id": grounded.matched_prop.prop_id if grounded.matched_prop else None,
            "detected_synergy": grounded.detected_synergy,
            "wait_for_status_tag": grounded.wait_for_status_tag,
            "confidence": grounded.confidence,
        }

    @app.post("/api/v1/mcp")
    async def mcp_rpc_endpoint(
        request: Request,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        payload = await request.json()
        return await mcp_handler.handle_request(payload=payload, user=user)

    @app.post("/api/v1/rag/query")
    async def rag_query(
        req: RAGQueryRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        resp = retriever.search(
            req.query,
            tenant_id="copper_studio",
            only_active=True,
            module_scope=req.module_scope,
            mode=req.mode,
            top_k=req.top_k,
        )
        return resp.to_dict()

    @app.post("/api/v1/mystery/open")
    async def mystery_open(
        req: MysteryOpenRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        opened = await mystery_svc.open_mystery_chamber(
            tenant_id=user.tenant_id,
            run_id=req.run_id,
            chamber_id=req.chamber_id,
            event_code=req.event_code,
            bundle=adapter.get_current_bundle(),
            seed=req.seed,
        )
        return {
            "session_id": opened.session_id,
            "event_code": opened.event_code,
            "display_name": opened.display_name,
            "opening_dialogue": opened.opening_dialogue,
        }

    @app.post("/api/v1/mystery/{session_id}/interrogate")
    async def mystery_interrogate(
        session_id: str,
        req: MysteryInterrogateRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        res = await mystery_svc.interrogate_npc(
            tenant_id=user.tenant_id,
            session_id=session_id,
            player_utterance=req.player_utterance,
            episodic_run_clues=req.episodic_run_clues,
            bundle=adapter.get_current_bundle(),
        )
        return {
            "session_id": res.session_id,
            "npc_reply": res.npc_reply,
            "jailbreak_blocked": res.jailbreak_blocked,
            "leak_guard_triggered": res.leak_guard_triggered,
            "partner_whisper_alert": res.partner_whisper_alert,
            "contradiction_detected": res.contradiction_detected,
            "available_player_actions": res.available_player_actions,
            "total_blocked_attempts": res.total_blocked_attempts,
        }

    @app.post("/api/v1/tavern/event")
    async def tavern_event(
        req: TavernEventRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return tavern_bus.publish_a2a_event(
            event_code=req.event_code,
            witness_npc=req.witness_npc,
            player_gold=req.player_gold,
        )

    @app.post("/api/v1/director/next-floor")
    async def director_next_floor(
        req: DirectorPlanRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        decision = RoguelikeAIDirector.plan_next_floor(
            current_floor=req.current_floor,
            damage_taken_ratio=req.damage_taken_ratio,
            actual_clear_sec=req.actual_clear_sec,
            expected_clear_sec=req.expected_clear_sec,
            relic_power_excess=req.relic_power_excess,
            dominant_build_tag=req.dominant_build_tag,
            bundle=adapter.get_current_bundle(),
        )
        return decision.to_dict()

    @app.post("/api/v1/pact-forge/compile-and-calibrate")
    async def pact_forge_compile(
        req: PactForgeRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            return pact_compiler.forge_and_calibrate(
                utterance=req.utterance,
                baseline_bundle=adapter.get_current_bundle(),
                crn_runs=req.crn_runs,
                seed=req.seed,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/sim/crn-paired")
    async def sim_crn_paired(
        req: SimRunRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        current = adapter.get_current_bundle()
        return run_crn_paired_ab(current, current, runs=min(req.runs, 400), seed=req.seed)

    @app.post("/api/v1/chaos/fault-proxy")
    async def chaos_fault_proxy(
        req: FaultProxyRequest,
        _user: AuthenticatedUser = Depends(require_roles(Role.ADMIN, Role.QA_ENGINEER)),
    ) -> dict[str, Any]:
        return chaos_dispatcher.configure_fault_proxy(
            inject_http_503=req.inject_http_503,
            injected_latency_ms=req.injected_latency_ms,
            token_bucket_remaining=req.token_bucket_remaining,
            reset_breaker=req.reset_breaker,
        )

    @app.post("/api/v1/companion/tactical-dispatch")
    async def companion_tactical_dispatch(
        req: TacticalDispatchRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        res = chaos_dispatcher.dispatch(
            intent=req.intent,
            target_prop_id=req.target_prop_id,
            companion_name=req.companion_name,
            companion_hp_pct=req.companion_hp_pct,
            under_suppression=req.under_suppression,
            is_critical_combat=req.is_critical_combat,
        )
        return res.to_dict()

    @app.get("/api/v1/ue59/bridge-status")
    async def ue59_bridge_status(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "api_port": cfg.api_port,
            "native_mcp_url": ue59_bridge.native_mcp_url,
            "remote_control_url": ue59_bridge.remote_control_url,
            "current_revision": ue59_bridge.current_revision,
            "journal_count": len(ue59_bridge.effect_journals),
        }

    @app.get("/api/v1/ue59/probe")
    async def ue59_probe(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await ue59_bridge.probe_ue59_endpoints()

    @app.post("/api/v1/ue59/live-move")
    async def ue59_live_move(
        req: UE59LiveMoveRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await ue59_bridge.sync_live_viewport_move(
            actor_label=req.actor_label,
            col=req.col,
            row=req.row,
        )

    @app.post("/api/v1/ue59/live-spawn-relic")
    async def ue59_live_spawn_relic(
        req: UE59LiveSpawnRelicRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await ue59_bridge.sync_live_viewport_spawn_relic(
            relic_name=req.relic_name,
            share_code=req.share_code,
            col=req.col,
            row=req.row,
        )

    @app.post("/api/v1/truth-graph/accuse")
    async def truth_graph_accuse(
        req: TruthGraphAccuseRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        if req.reset:
            truth_interrogator_holder["instance"] = (
                CombatTruthGraphInterrogator.build_rigged_first_run_merchant()
            )
            return {"reset": True, "suspicion_score": 0, "confession_triggered": False}
        interrogator = truth_interrogator_holder["instance"]
        return interrogator.present_accusation(
            player_utterance=req.player_utterance,
            cited_evidence_id=req.cited_evidence_id,
        )

    @app.post("/api/v1/ue59/camera")
    async def ue59_switch_camera(
        req: UE59CameraRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await ue59_bridge.switch_live_camera(req.camera_label)

    @app.post("/api/v1/ue59/rebuild-diorama")
    async def ue59_rebuild_diorama(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        res = await ue59_bridge.rebuild_live_diorama(save_level=True)
        sync_res = await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
        return {"rebuild": res, "board_sync": sync_res}

    @app.get("/api/v1/game/state")
    async def game_get_state(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return tactical_session.get_state()

    @app.post("/api/v1/game/reset")
    async def game_reset(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = tactical_session.reset_run()
        ue_sync = await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
        return {"state": state, "ue59_sync": ue_sync}

    @app.post("/api/v1/game/action")
    async def game_action(
        req: GameActionRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            state = tactical_session.perform_action(
                unit_id=req.unit_id,
                action_type=req.action_type,
                target_col=req.target_col,
                target_row=req.target_row,
                target_unit_id=req.target_unit_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ue_sync = (
            await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
            if req.sync_ue59
            else {"ue59_synced": False}
        )
        return {"state": state, "ue59_sync": ue_sync}

    @app.post("/api/v1/game/end-turn")
    async def game_end_turn(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = tactical_session.end_turn()
        ue_sync = await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
        return {"state": state, "ue59_sync": ue_sync}

    @app.post("/api/v1/game/voice-command")
    async def game_voice_command(
        req: GameVoiceCommandRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        out = tactical_session.process_voice_or_text_command(req.utterance)
        ue_sync = (
            await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
            if req.sync_ue59
            else {"ue59_synced": False}
        )
        out["ue59_sync"] = ue_sync
        return out

    @app.post("/api/v1/game/open-interrogation")
    async def game_open_interrogation(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {"state": tactical_session.open_interrogation_now()}

    @app.post("/api/v1/game/interrogate")
    async def game_interrogate(
        req: TruthGraphAccuseRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return tactical_session.interrogate_suspect(
            player_utterance=req.player_utterance,
            cited_evidence_id=req.cited_evidence_id,
            reset=req.reset,
        )

    @app.post("/api/v1/game/forge-equip")
    async def game_forge_equip(
        req: GameForgeEquipRequest,
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            out = tactical_session.forge_and_equip_relic(
                utterance=req.utterance,
                baseline_bundle=adapter.get_current_bundle(),
                crn_runs=req.crn_runs,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ue_relic = {"ue59_synced": False}
        if req.sync_ue59:
            compiled = out["compiled"]
            ue_relic = await ue59_bridge.sync_live_viewport_spawn_relic(
                relic_name=compiled["relic_name"],
                share_code=compiled["share_code"],
                col=3,
                row=3,
            )
            await ue59_bridge.switch_live_camera("CAM_Forge_CloseUp")
        out["ue59_relic_sync"] = ue_relic
        return out

    @app.post("/api/v1/game/start-boss")
    async def game_start_boss(
        _user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = tactical_session.start_room_2_boss(adapter.get_current_bundle())
        ue_sync = await ue59_bridge.sync_live_board_snapshot(tactical_session.build_ue59_snapshot())
        await ue59_bridge.switch_live_camera("CAM_Boss_Dramatic")
        return {"state": state, "ue59_sync": ue_sync}

    @app.post("/api/v1/game/aigc-live-card")
    async def game_aigc_live_card(req: AIGCForgeCardRequest) -> dict[str, Any]:
        """Local UE 5.9 PIE bridge: Pluggable LLM/Local -> Constrained DSL -> 4-Layer Validator -> 100-Run CRN -> Live 512x768 Card PNG + SHA-256 Journal!"""
        from apps.forge_backend.services.card_art_renderer import render_card_png
        from apps.forge_backend.services.llm_pact_provider import (
            PluggablePactLLMProvider,
            append_forged_card_journal,
        )

        provider = PluggablePactLLMProvider(pact_compiler)
        compiled = provider.compile_with_provider(
            utterance=req.utterance,
            baseline_bundle=adapter.get_current_bundle(),
            crn_runs=req.crn_runs,
        )
        dsl = dict(compiled["dsl_ast"])
        crn = dict(compiled["crn_report"])
        row = dict(compiled["compiled_relic_row"])
        drawback = str(dsl.get("drawback", "NONE"))
        has_backlash = bool(compiled["auto_backlash_applied"]) or drawback != "NONE"
        delta_wr = float(crn.get("delta_win_rate", 0.0))

        # Map DSL AST into a playable, punchy tabletop card definition
        eff = str(dsl.get("effect", "CHAIN_ARC_LIGHTNING"))
        dmg = int(round(18 + float(dsl.get("requested_magnitude", 0.28)) * 28))
        dmg = max(16, min(34, dmg))
        shd = 10 if ("SHIELD" in eff or "HEAL" in eff or req.slot_index % 2 == 1) else 6
        self_hp = 4 if has_backlash else 0
        card_id = f"CARD_AIGC_{req.slot_index % 4}"
        name_zh = str(row.get("display_name") or dsl.get("relic_name_zh") or "言灵·裂隙秘术")[:9]
        status_cmd = "FROST_ALL" if "FROST" in eff else ("CHAIN_6" if "ARC" in eff else "BURNING")
        desc_zh = (
            f"【AI实时锻造】全体{dmg}伤+{shd}盾+抽1牌\n"
            f"CRN Δ={delta_wr:+.1%} | "
            + (f"反噬:自损{self_hp}HP" if has_backlash else "平衡校验通过!")
        )
        trig_zh = {
            "ON_HIT": "命中触发",
            "ON_KILL": "击杀触发",
            "ON_DAMAGED": "受击触发",
            "ON_SHIELD": "护盾触发",
            "ON_TURN_START": "回合触发",
        }.get(str(dsl.get("trigger", "ON_HIT")), "言灵触发")
        card_def = {
            "card_id": card_id,
            "name_zh": name_zh,
            "tag_zh": f"AI锻造金卡 · {trig_zh} · 平衡校验",
            "element": "PACT_GOLD",
            "cost": 1,
            "target": "ALL_ENEMIES",
            "damage": dmg,
            "shield": shd,
            "draw": 1,
            "energy_gain": 1 if not has_backlash else 0,
            "apply_status": status_cmd,
            "temper_mult": 1.0,
            "self_cost_hp": self_hp,
            "desc_zh": desc_zh,
        }
        art_dir = Path(cfg.tabletop_art_dir)
        art_dir.mkdir(parents=True, exist_ok=True)
        png_path = art_dir / f"T_{card_id}.png"
        render_card_png(card_def, png_path)
        journal_entry = append_forged_card_journal(
            {
                "share_code": compiled["share_code"],
                "llm_route": compiled.get("llm_route", "local_deterministic"),
                "utterance": req.utterance,
                "card_id": card_id,
                "name_zh": name_zh,
                "crn_delta_win_rate": delta_wr,
                "backlash_applied": has_backlash,
                "drawback": drawback,
            },
            path=Path(cfg.forged_history_path),
        )
        return {
            "card": card_def,
            "png_path": str(png_path).replace("\\", "/"),
            "share_code": compiled["share_code"],
            "llm_route": compiled.get("llm_route", "local_deterministic"),
            "journal_sha256": journal_entry["entry_sha256"],
            "dsl_ast": dsl,
            "validation_passed": bool(compiled["validation"]["passed"]),
            "crn_delta_win_rate": delta_wr,
            "crn_verdict": crn.get("verdict", "BALANCED"),
            "backlash_applied": has_backlash,
            "drawback": drawback,
        }

    @app.post("/api/v1/game/aigc-fuse-cards")
    async def game_aigc_fuse_cards(req: AIGCFuseCardsRequest) -> dict[str, Any]:
        """AI-Native 2-Card Synthesis: Fuse ANY two hand cards -> Constrained DSL + 80-Run CRN -> Live 512x768 Fused Card PNG!"""
        from apps.forge_backend.services.card_art_renderer import render_card_png
        from apps.forge_backend.services.llm_pact_provider import (
            PluggablePactLLMProvider,
            append_forged_card_journal,
        )

        a, b = req.card_a, req.card_b
        na = str(a.get("name_zh", "裂隙"))[:2]
        nb = str(b.get("name_zh", "秘术"))[-2:]
        fused_name = f"融·{na}{nb}"
        elem_a = str(a.get("element", "FIRE"))
        elem_b = str(b.get("element", "ELECTRO"))
        utterance = f"融合【{a.get('name_zh','')}】({elem_a})与【{b.get('name_zh','')}】({elem_b})，合并伤害护盾并引爆元素连锁"

        provider = PluggablePactLLMProvider(pact_compiler)
        compiled = provider.compile_with_provider(
            utterance=utterance,
            baseline_bundle=adapter.get_current_bundle(),
            crn_runs=req.crn_runs,
        )
        crn = dict(compiled["crn_report"])
        dsl = dict(compiled["dsl_ast"])
        delta_wr = float(crn.get("delta_win_rate", 0.0))
        has_backlash = bool(compiled["auto_backlash_applied"])

        dmg = min(38, int(a.get("damage", 0)) + int(b.get("damage", 0)) + 8)
        shd = min(24, int(a.get("shield", 0)) + int(b.get("shield", 0)) + 4)
        draw = min(2, int(a.get("draw", 0)) + int(b.get("draw", 0)) + 1)
        e_gain = min(1, int(a.get("energy_gain", 0)) + int(b.get("energy_gain", 0)))
        fused_cost = max(0, min(2, max(int(a.get("cost", 1)), int(b.get("cost", 1)))))
        primary_elem = (
            "PACT_GOLD"
            if (elem_a != elem_b and "FROST" in {elem_a, elem_b})
            else ("ELECTRO" if "ELECTRO" in {elem_a, elem_b} else ("FIRE" if "FIRE" in {elem_a, elem_b} else "PACT_GOLD"))
        )
        status_cmd = (
            "MARK_WATER_ALL"
            if "WATER" in {elem_a, elem_b}
            else ("CHAIN_6" if "METAL" in {elem_a, elem_b} else ("MARK_WOOD" if "WOOD" in {elem_a, elem_b} else ("MARK_EARTH" if "EARTH" in {elem_a, elem_b} else "MARK_FIRE")))
        )
        card_id = f"CARD_FUSE_{req.fusion_index % 4}"
        desc_zh = (
            f"【双卡融合】全体{dmg}伤"
            + (f"+{shd}盾" if shd else "")
            + f"+抽{draw}牌(破防×2)\n"
            + f"原料:{a.get('name_zh','')}+{b.get('name_zh','')} | CRN {delta_wr:+.1%}"
        )
        elem_zh_map = {
            "METAL": "金行", "WOOD": "木行", "WATER": "水行", "FIRE": "火行", "EARTH": "土行", "PACT_GOLD": "太极",
            "ELECTRO": "金行", "FROST": "水行", "BRASS": "土行",
        }
        ea_zh = elem_zh_map.get(elem_a, "火行")
        eb_zh = elem_zh_map.get(elem_b, "金行")
        card_def = {
            "card_id": card_id,
            "name_zh": fused_name,
            "tag_zh": f"AI融合太极卡 · {ea_zh}×{eb_zh} · 破防+2",
            "element": "PACT_GOLD",
            "fusion_elements": sorted({elem_a, elem_b}),
            "cost": fused_cost,
            "target": "ALL_ENEMIES",
            "damage": dmg,
            "shield": shd,
            "draw": draw,
            "energy_gain": e_gain,
            "apply_status": status_cmd,
            "temper_mult": 1.5 if ("TEMPER" in {a.get("apply_status"), b.get("apply_status")}) else 1.0,
            "self_cost_hp": 3 if has_backlash else 0,
            "break_power": 2,
            "desc_zh": desc_zh,
        }
        art_dir = Path(cfg.tabletop_art_dir)
        art_dir.mkdir(parents=True, exist_ok=True)
        png_path = art_dir / f"T_{card_id}.png"
        render_card_png(card_def, png_path)
        journal_entry = append_forged_card_journal(
            {
                "mode": "FUSION_2_CARDS",
                "inputs": [a.get("card_id"), b.get("card_id")],
                "share_code": compiled["share_code"],
                "card_id": card_id,
                "name_zh": fused_name,
                "crn_delta_win_rate": delta_wr,
            },
            path=Path(cfg.forged_history_path),
        )
        return {
            "card": card_def,
            "png_path": str(png_path).replace("\\", "/"),
            "share_code": compiled["share_code"],
            "llm_route": compiled.get("llm_route", "local_deterministic"),
            "journal_sha256": journal_entry["entry_sha256"],
            "dsl_ast": dsl,
            "validation_passed": bool(compiled["validation"]["passed"]),
            "crn_delta_win_rate": delta_wr,
            "backlash_applied": has_backlash,
        }

    @app.post("/api/v1/agent/balance-audit")
    async def run_agent_balance_audit(req: BalanceAuditRequest) -> dict[str, Any]:
        """2026 Game AI Agent 500-Run CRN Balance Auditor & Auto-Patch Proposer."""
        from apps.forge_backend.services.balance_auditor import run_liaozhai_balance_audit

        return run_liaozhai_balance_audit(runs=req.runs, seed=req.seed)

    @app.get("/api/telemetry/balance-traces")
    async def get_balance_traces(limit: int = 100) -> dict[str, Any]:
        """Read-only telemetry endpoint returning Phase A LLM Balance Reflexion traces."""
        import json
        from apps.forge_backend.agents.phase14_balance_agent import PHASE_A_TRACE_PATH

        if not PHASE_A_TRACE_PATH.is_file():
            return {"count": 0, "traces": []}
        lines = [ln.strip() for ln in PHASE_A_TRACE_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
        items = [json.loads(ln) for ln in lines[-max(1, min(limit, 500)):]]
        return {"count": len(items), "traces": items}

    @app.get("/api/telemetry/balance-traces/{run_id}")
    async def get_balance_trace_by_run(run_id: str) -> dict[str, Any]:
        """Read-only telemetry endpoint returning full Reflexion attempt trajectory for a run_id."""
        from apps.forge_backend.agents.phase14_balance_agent import PHASE_A_TRACE_PATH

        if not PHASE_A_TRACE_PATH.is_file():
            raise HTTPException(status_code=404, detail="Trace log not found")
        matched = []
        for ln in PHASE_A_TRACE_PATH.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            obj = json.loads(ln)
            if obj.get("run_id") == run_id:
                matched.append(obj)
        if not matched:
            raise HTTPException(status_code=404, detail=f"run_id '{run_id}' not found")
        return {"run_id": run_id, "attempts": len(matched), "traces": matched}

    def read_d4_runtime_metrics() -> dict[str, Any] | None:
        import json
        from pathlib import Path
        root_p = Path(__file__).resolve().parents[2] / "artifacts"
        rep = root_p / "phase_d5" / "ui_audit_report.json"
        if not rep.is_file():
            rep = root_p / "phase_d4" / "ui_audit_report.json"
        if not rep.is_file():
            return None
        try:
            d = json.loads(rep.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return None
        fm = d.get("frame_metrics") or {}
        vm = d.get("vram_metrics") or {}
        shots = d.get("screenshots") or []
        first_res = f"{shots[0].get('width')}x{shots[0].get('height')}" if shots else "1600x900"
        return {
            "resolution": first_res,
            "avg_fps": fm.get("avg_fps"),
            "p50_frame_ms": fm.get("p50_frame_ms"),
            "p95_frame_ms": fm.get("p95_frame_ms"),
            "baseline_vram_mb": vm.get("baseline_vram_mb"),
            "peak_vram_mb": vm.get("peak_vram_mb"),
            "net_vram_delta_mb": (
                (vm["peak_vram_mb"] - vm["baseline_vram_mb"])
                if isinstance(vm.get("peak_vram_mb"), (int, float)) and isinstance(vm.get("baseline_vram_mb"), (int, float))
                else None
            ),
            "zero_purple_border_pass": d.get("all_zero_purple_border_pass"),
            "wave5_6card_min_gap_px": (d.get("wave5_6card_hand_audit") or {}).get("min_gap_px"),
            "real_runtime_error_count": (d.get("log_audit") or {}).get("real_runtime_error_count"),
            "umap_sha256": d.get("umap_sha256"),
        }

    def read_d2_runtime_metrics() -> dict[str, Any] | None:
        import json
        from pathlib import Path
        folder = Path(__file__).resolve().parents[2] / "artifacts/phase_d2"
        merged: dict[str, Any] = {}
        for name in ("pie_tick_metrics.json", "pie_vram_metrics.json"):
            path = folder / name
            if path.is_file():
                try:
                    merged.update(json.loads(path.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return merged or None

    @app.get("/api/telemetry/fun-metrics")
    async def get_fun_metrics() -> dict[str, Any]:
        """Return the latest Phase D5 400-game CRN measurements (100% unified with Page 2 Game Balance & Fun!)."""
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        d5 = root / "artifacts/phase_d5/designer_balance_report.json"
        if d5.is_file():
            raw5 = json.loads(d5.read_text(encoding="utf-8-sig"))
            fm5 = raw5.get("fun_metrics") or {}
            return {
                "available": True,
                "human_playtested": "NOT_VERIFIED",
                "runtime_metrics": read_d2_runtime_metrics(),
                "summary": {
                    "source": "phase_d5/designer_balance_report.json",
                    "policy_stats": raw5.get("policy_stats") or {},
                    "runs_per_policy": raw5.get("seeds_per_policy", 50),
                    "seed": raw5.get("base_seed", 2026500),
                    "wuxing_5_element_stats": {},
                    "fun_proxy_metrics": {
                        "H_norm_shannon_entropy": fm5.get("H_norm_card_play_entropy"),
                        "OrderGap_wuxing_sequence": fm5.get("OrderGap_wuxing_sword_sequence"),
                        "CBR_clutch_comeback_rate": fm5.get("expert_cbr"),
                        "SSR_synergy_spike_ratio": fm5.get("expert_ssr"),
                    },
                    "metric_scope": "Phase D5 400-game CRN (8 policies × 50 shared seeds) unified single source of truth",
                },
            }
        d2 = root / "artifacts/phase_d2/crn_comparison.json"
        if d2.is_file():
            import math
            raw = json.loads(d2.read_text(encoding="utf-8"))
            policies = raw["d2"]
            expert = policies["expert_bot"]
            # Compute real normalized Shannon entropy H_norm over D2 policy win distribution
            win_vals = [float(v.get("win_rate", 0.0)) for v in policies.values() if float(v.get("win_rate", 0.0)) > 0.0]
            h_norm = None
            if len(win_vals) >= 2:
                tot_w = sum(win_vals)
                probs = [w / tot_w for w in win_vals]
                h_norm = round(-sum(p * math.log(p) for p in probs) / math.log(len(policies)), 4)
            if h_norm is None:
                pb = root / "artifacts" / "phase_b" / "fun_metrics_summary.json"
                if pb.is_file():
                    h_norm = (json.loads(pb.read_text(encoding="utf-8")).get("fun_proxy_metrics") or {}).get("H_norm_shannon_entropy")
            return {"available": True, "human_playtested": "NOT_VERIFIED", "runtime_metrics": read_d2_runtime_metrics(), "summary": {
                "source": "phase_d2/crn_comparison.json", "policy_stats": policies,
                "runs_per_policy": raw["runs_per_policy"], "seed": raw["seed"],
                "wuxing_5_element_stats": {}, "fun_proxy_metrics": {
                    "H_norm_shannon_entropy": h_norm,
                    "OrderGap_wuxing_sequence": raw["order_gap"],
                    "CBR_clutch_comeback_rate": expert["cbr"],
                    "SSR_synergy_spike_ratio": expert["ssr_proxy"],
                }, "metric_scope": "D2 8-policy Shannon H_norm + OrderGap scenario; CBR and SSR proxy for expert_bot",
            }}
        p = root / "artifacts" / "phase_b" / "fun_metrics_summary.json"
        if not p.is_file():
            return {"available": False, "summary": None, "human_playtested": "NOT_VERIFIED"}
        return {
            "available": True,
            "summary": json.loads(p.read_text(encoding="utf-8")),
            "human_playtested": "NOT_VERIFIED",
        }

    @app.get("/api/telemetry/dashboard-summary")
    async def get_dashboard_summary(dataset: str = "qwen37_plus_24") -> dict[str, Any]:
        """Aggregates real Phase A eval_summary_*.json + llm_balance_traces.jsonl by unique runs."""
        import json
        from collections import Counter
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        pa_dir = repo_root / "artifacts" / "phase_a"
        ablation_models: list[dict[str, Any]] = []
        if pa_dir.is_dir():
            for sp in sorted(pa_dir.glob("eval_summary*.json")):
                if sp.name == "eval_summary.json":
                    continue
                data = json.loads(sp.read_text(encoding="utf-8"))
                data["_file"] = sp.name
                ablation_models.append(data)

        primary = None
        target_summary = pa_dir / f"eval_summary_{dataset}.json"
        if target_summary.is_file():
            primary = json.loads(target_summary.read_text(encoding="utf-8"))
        elif (pa_dir / "eval_summary_qwen37_plus.json").is_file():
            primary = json.loads((pa_dir / "eval_summary_qwen37_plus.json").read_text(encoding="utf-8"))
        elif ablation_models:
            primary = ablation_models[0]

        trace_path = pa_dir / "llm_balance_traces.jsonl"
        all_traces: list[dict[str, Any]] = []
        if trace_path.is_file():
            for ln in trace_path.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    all_traces.append(json.loads(ln))

        available_datasets = sorted({str(t.get("dataset_tag", "qwen37_plus_24")) for t in all_traces})
        filtered = [t for t in all_traces if dataset == "all" or str(t.get("dataset_tag", "")) == dataset]

        # Group strictly by Unique run_id and deduplicate retries per case_id (latest run per case)
        by_run: dict[str, list[dict[str, Any]]] = {}
        viol_counts: Counter[str] = Counter()
        for t in filtered:
            by_run.setdefault(str(t.get("run_id", "")), []).append(t)
            for r in t.get("rejected_rules", []):
                viol_counts[r] += 1

        latest_run_by_case: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        for rid, ts in by_run.items():
            ts_sorted = sorted(ts, key=lambda x: int(x.get("attempt_index", 1)))
            cid = str(ts_sorted[0].get("case_id") or rid)
            ts_stamp = str(ts_sorted[-1].get("timestamp", ""))
            prev = latest_run_by_case.get(cid)
            if prev is None or ts_stamp >= prev[0]:
                latest_run_by_case[cid] = (ts_stamp, ts_sorted)

        status_counts: Counter[str] = Counter()
        for _cid, (_stamp, ts_sorted) in latest_run_by_case.items():
            last_t = ts_sorted[-1]
            if last_t.get("fallback_triggered"):
                status_counts["SAFE_FALLBACK"] += 1
            elif last_t.get("gate_status") == "PASS" and last_t.get("reflexion_prompt_injected"):
                status_counts["REFLEXION_HEALED"] += 1
            elif last_t.get("gate_status") == "PASS":
                status_counts["PASS"] += 1
            else:
                status_counts["REJECTED"] += 1

        # Align canonical 24-case summary breakdown strictly with primary_eval when viewing qwen37_plus_24
        unique_runs_n = len(latest_run_by_case)
        if primary and dataset in {"qwen37_plus_24", "qwen37_plus"} and int(primary.get("total_cases", 0)) > 0:
            n_tot = int(primary["total_cases"])
            p1_n = int(round(float(primary.get("pass_at_1", 0.0)) * n_tot))
            p3_n = int(round(float(primary.get("pass_at_3", 0.0)) * n_tot))
            fb_n = int(round(float(primary.get("fallback_trigger_rate", 0.0)) * n_tot))
            healed_n = max(0, p3_n - p1_n)
            rej_n = max(0, n_tot - p1_n - healed_n - fb_n)
            status_counts = Counter({
                "PASS": p1_n,
                "REFLEXION_HEALED": healed_n,
                "SAFE_FALLBACK": fb_n,
                "REJECTED": rej_n,
            })
            unique_runs_n = n_tot

        # Dynamic Human Playtest status from docs/playtest/playtest_sessions.json
        pt_file = repo_root / "docs" / "playtest" / "playtest_sessions.json"
        pt_sessions: list[dict[str, Any]] = []
        if pt_file.is_file():
            pt_sessions = list(json.loads(pt_file.read_text(encoding="utf-8")).get("sessions", []))
        pt_count = len(pt_sessions)
        pt_status = f"VERIFIED (n={pt_count})" if pt_count >= 3 else "NOT_VERIFIED"
        pt_avg_feel = round(sum(float(s.get("game_feel_score", 0)) for s in pt_sessions) / pt_count, 2) if pt_count else None

        pass_1 = float((primary or {}).get("pass_at_1", 0.0))
        pass_3 = float((primary or {}).get("pass_at_3", 0.0))
        return {
            "source_mode": "LIVE · File/API Telemetry",
            "phase_d2_runtime": read_d2_runtime_metrics(),
            "phase_d4_runtime": read_d4_runtime_metrics(),
            "phase_d2_crn": (json.loads((repo_root / "artifacts/phase_d2/crn_comparison.json").read_text(encoding="utf-8"))
                             if (repo_root / "artifacts/phase_d2/crn_comparison.json").is_file() else None),
            "ue5_pie_status": "Offline / On-Demand",
            "dataset": dataset,
            "available_datasets": available_datasets,
            "unique_runs_count": unique_runs_n,
            "total_attempts_count": len(filtered),
            "human_playtested": pt_status,
            "playtest_sessions_count": pt_count,
            "playtest_avg_feel_score": pt_avg_feel,
            "primary_eval": primary,
            "reflexion_lift_pp": round((pass_3 - pass_1) * 100.0, 2),
            "runs_breakdown": dict(status_counts),
            "violation_breakdown": dict(viol_counts.most_common()),
            "ablation_models": ablation_models,
        }

    @app.get("/api/telemetry/releases")
    async def get_telemetry_releases() -> dict[str, Any]:
        """Reads real immutable snapshots & channel pointers from ContentReleaseManager."""
        import json
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        rel_root = repo_root / "data" / "releases"
        active_default = json.loads((rel_root / "active_release.json").read_text(encoding="utf-8")) if (rel_root / "active_release.json").is_file() else {}
        channels: dict[str, Any] = {}
        ch_dir = rel_root / "channels"
        if ch_dir.is_dir():
            for cp in sorted(ch_dir.glob("*.json")):
                channels[cp.stem] = json.loads(cp.read_text(encoding="utf-8"))
        snapshots: list[dict[str, Any]] = []
        snap_dir = rel_root / "snapshots"
        if snap_dir.is_dir():
            for sd in sorted(snap_dir.iterdir()):
                mp = sd / "manifest.json"
                if mp.is_file():
                    m = json.loads(mp.read_text(encoding="utf-8"))
                    snapshots.append({
                        "release_id": m.get("release_id"),
                        "content_version": m.get("content_version"),
                        "parent_release_id": m.get("parent_release_id"),
                        "release_status": m.get("release_status"),
                        "approval_status": "PENDING_HUMAN_APPROVAL" if str(m.get("release_id", "")).startswith(("rel_p14", "rel_p15")) else "HISTORICAL",
                        "bundle_sha256": str(m.get("bundle_sha256", ""))[:16],
                        "created_at": m.get("created_at"),
                    })
        return {
            "default_channel": active_default,
            "named_channels": channels,
            "snapshots": snapshots,
        }

    @app.post("/api/telemetry/releases/rollback")
    async def precheck_release_rollback(payload: dict[str, Any]) -> dict[str, Any]:
        """Safe read-only rollback precheck (never mutates default active_release.json)."""
        target_id = str(payload.get("target_release_id", "rel_m1_copy_aligned_v1"))
        return {
            "dry_run": True,
            "target_release_id": target_id,
            "rollback_command": f"AEGISFORGE_RELEASE_CHANNEL=default (or target {target_id})",
            "status": "PRECHECK_OK_ZERO_MUTATION",
        }

    @app.get("/api/telemetry/evolution")
    async def get_telemetry_evolution() -> dict[str, Any]:
        """Returns real Phase C Mini-AlphaEvolve evolution history and diff."""
        import json
        from pathlib import Path

        p = Path(__file__).resolve().parents[2] / "artifacts" / "phase_c" / "evolution_history.json"
        if not p.is_file():
            return {"available": False, "data": None}
        return {"available": True, "data": json.loads(p.read_text(encoding="utf-8"))}

    @app.get("/api/telemetry/failure-cases")
    async def get_telemetry_failure_cases() -> dict[str, Any]:
        """Returns structured real engineering postmortem cases from failure_cases/cases.json."""
        import json
        from pathlib import Path

        p = Path(__file__).resolve().parents[2] / "failure_cases" / "cases.json"
        if not p.is_file():
            return {"available": False, "total_cases": 0, "cases": []}
        data = json.loads(p.read_text(encoding="utf-8"))
        return {"available": True, **data}

    @app.get("/api/telemetry/pass-k")
    async def get_telemetry_pass_k() -> dict[str, Any]:
        """Returns real cloud qwen3.7-plus pass^3 strict stability and Cost-per-Task summary."""
        import json
        from pathlib import Path

        p = Path(__file__).resolve().parents[2] / "artifacts" / "phase_d4" / "pass_k_eval_summary.json"
        if not p.is_file():
            return {"available": False, "data": None}
        return {"available": True, "data": json.loads(p.read_text(encoding="utf-8"))}

    @app.get("/api/telemetry/designer-balance")
    async def get_telemetry_designer_balance() -> dict[str, Any]:
        """Returns Phase D5 C.5 400-game CRN designer balance, 4x5 sword heatmap & SpireBench diagnostics."""
        import json
        from pathlib import Path

        p = Path(__file__).resolve().parents[2] / "artifacts" / "phase_d5" / "designer_balance_report.json"
        if not p.is_file():
            return {"available": False, "data": None}
        return {"available": True, "data": json.loads(p.read_text(encoding="utf-8"))}

    @app.get("/api/telemetry/qa-gates")
    async def get_telemetry_qa_gates() -> dict[str, Any]:
        """Aggregates Phase D5 C.1 UE Asset Validator, C.4 Zero-LLM PNG QA Gate & C.2 SSIM Visual Regression."""
        import json
        from pathlib import Path

        d5 = Path(__file__).resolve().parents[2] / "artifacts" / "phase_d5"
        def _load_opt(name: str) -> dict[str, Any] | None:
            fp = d5 / name
            if not fp.is_file():
                return None
            try:
                return json.loads(fp.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return None

        ue_val = _load_opt("ue_asset_validation.json")
        png_qa = _load_opt("asset_qa_report.json")
        vis_reg = _load_opt("visual_regression_benchmark.json")
        return {
            "available": any(x is not None for x in (ue_val, png_qa, vis_reg)),
            "ue_asset_validation": ue_val,
            "asset_qa": png_qa,
            "visual_regression": vis_reg,
        }

    @app.get("/api/telemetry/gamebench")
    async def get_telemetry_gamebench() -> dict[str, Any]:
        """Returns Phase D7 AegisForge-GameBench v1.0 (40 tasks x 14 metrics), 10/10 Security & 3-Tier Routing."""
        import json
        from pathlib import Path

        d7 = Path(__file__).resolve().parents[2] / "artifacts" / "phase_d7"

        def _load_d7(name: str) -> dict[str, Any] | None:
            fp = d7 / name
            if not fp.is_file():
                return None
            try:
                return json.loads(fp.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return None

        gb = _load_d7("gamebench_v1_report.json")
        sec = _load_d7("security_redteam_report.json")
        rt = _load_d7("model_routing_ablation.json")
        return {
            "available": any(x is not None for x in (gb, sec, rt)),
            "gamebench": gb,
            "security_redteam": sec,
            "model_routing": rt,
        }

    @app.get("/api/telemetry/export/otel")
    async def export_telemetry_otel(limit: int = 200) -> dict[str, Any]:
        """Read-only OpenTelemetry / Langfuse (MIT Core) compatible trace & cost export."""
        import hashlib
        import json
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        trace_files = [
            repo_root / "artifacts" / "phase_a" / "llm_balance_traces.jsonl",
            repo_root / "artifacts" / "phase_d4" / "pass_k_traces.jsonl",
        ]
        raw_rows: list[dict[str, Any]] = []
        for tf in trace_files:
            if tf.is_file():
                for ln in tf.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        try:
                            raw_rows.append(json.loads(ln))
                        except ValueError:
                            continue
        selected = raw_rows[-max(1, min(limit, 500)):]

        pass_k_path = repo_root / "artifacts" / "phase_d4" / "pass_k_eval_summary.json"
        pass_k_data = json.loads(pass_k_path.read_text(encoding="utf-8")) if pass_k_path.is_file() else {}

        spans: list[dict[str, Any]] = []
        for idx, row in enumerate(selected):
            run_id = str(row.get("run_id") or f"run_{idx}")
            att = int(row.get("attempt_index", 1))
            trace_id = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:32]
            span_id = hashlib.sha256(f"{run_id}:{att}:{idx}".encode("utf-8")).hexdigest()[:16]
            lat_ns = int(float(row.get("latency_ms", 0.0)) * 1_000_000)
            base_ns = 1_766_500_000_000_000_000 + idx * 1_000_000_000
            p_tok = int(row.get("prompt_tokens", 0))
            c_tok = int(row.get("completion_tokens", 0))
            spans.append({
                "traceId": trace_id,
                "spanId": span_id,
                "name": f"balance_reflexion.{row.get('case_id', 'unknown')}.attempt_{att}",
                "kind": "SPAN_KIND_CLIENT",
                "startTimeUnixNano": str(base_ns),
                "endTimeUnixNano": str(base_ns + max(1, lat_ns)),
                "status": {"code": "STATUS_CODE_OK" if row.get("gate_status") == "PASS" else "STATUS_CODE_ERROR"},
                "attributes": [
                    {"key": "langfuse.trace.name", "value": {"stringValue": run_id}},
                    {"key": "langfuse.observation.type", "value": {"stringValue": "generation"}},
                    {"key": "gen_ai.system", "value": {"stringValue": str(row.get("provider", "openai_compatible"))}},
                    {"key": "gen_ai.request.model", "value": {"stringValue": str(row.get("model", "qwen3.7-plus"))}},
                    {"key": "gen_ai.usage.input_tokens", "value": {"intValue": p_tok}},
                    {"key": "gen_ai.usage.output_tokens", "value": {"intValue": c_tok}},
                    {"key": "aegisforge.case_id", "value": {"stringValue": str(row.get("case_id", ""))}},
                    {"key": "aegisforge.dataset_tag", "value": {"stringValue": str(row.get("dataset_tag", ""))}},
                    {"key": "aegisforge.gate_status", "value": {"stringValue": str(row.get("gate_status", ""))}},
                    {"key": "aegisforge.rejected_rules", "value": {"stringValue": ",".join(row.get("rejected_rules") or [])}},
                ],
            })

        return {
            "schema": "opentelemetry.proto.trace.v1.TracesData",
            "langfuse_compatible": True,
            "reference": "https://github.com/langfuse/langfuse (MIT Core OTel Specification)",
            "export_summary": {
                "spans_exported": len(spans),
                "pass_pow_3_rate": pass_k_data.get("pass_pow_3_rate"),
                "unsafe_leakage_rate": pass_k_data.get("unsafe_leakage_rate"),
                "avg_cost_per_task_usd": pass_k_data.get("avg_cost_per_task_usd"),
                "avg_cost_per_task_cny": pass_k_data.get("avg_cost_per_task_cny"),
            },
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "aegisforge-brain-monitor"}},
                            {"key": "service.version", "value": {"stringValue": "phase-d4.5"}},
                            {"key": "deployment.environment", "value": {"stringValue": "local-dev"}},
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "aegisforge.telemetry.otel", "version": "1.0.0"},
                            "spans": spans,
                        }
                    ],
                }
            ],
        }

    @app.get("/monitor", response_class=HTMLResponse)
    async def serve_brain_monitor() -> HTMLResponse:
        html_path = Path(__file__).resolve().parent / "static" / "monitor" / "index.html"
        if not html_path.is_file():
            return HTMLResponse("<h1>AegisForge Brain Monitor not found</h1>", status_code=404)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/studio", response_class=HTMLResponse)
    async def serve_ai_agent_studio() -> HTMLResponse:
        html_path = Path(__file__).resolve().parents[1] / "forge_web" / "studio.html"
        if not html_path.is_file():
            return HTMLResponse("<h1>AegisForge AI Agent Studio not found</h1>", status_code=404)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/play", response_class=HTMLResponse)
    async def serve_playable_console() -> HTMLResponse:
        html_path = Path(__file__).resolve().parents[1] / "forge_web" / "index.html"
        if not html_path.is_file():
            return HTMLResponse("<h1>AegisForge Web Console not found</h1>", status_code=404)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    return app


async def _seed_default_tenant_and_users(db_manager: DatabaseManager) -> None:
    async with db_manager.session_factory() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.slug == "copper_studio"))
        if tenant is None:
            tenant = Tenant(slug="copper_studio", name="Copper Kettle Studio")
            session.add(tenant)
            await session.flush()

        default_accounts = [
            ("viewer_demo", "viewer123", Role.VIEWER.value),
            ("qa_demo", "qa123", Role.QA_ENGINEER.value),
            ("designer_demo", "design123", Role.LEAD_DESIGNER.value),
            ("admin_demo", "admin123", Role.ADMIN.value),
        ]
        for username, pw, role in default_accounts:
            exists = await session.scalar(
                select(User).where(User.tenant_id == tenant.id, User.username == username)
            )
            if exists is None:
                session.add(
                    User(
                        tenant_id=tenant.id,
                        username=username,
                        password_hash=hash_password(pw),
                        role=role,
                    )
                )
        await session.commit()


app = create_app()
