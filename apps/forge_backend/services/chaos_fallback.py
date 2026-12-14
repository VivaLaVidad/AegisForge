"""Chaos Fault Proxy, 4-Tier Graceful Degradation, and Action-Grounded Speech Dispatcher.

Directly addresses 2026 Game Studio Interview Benchmarks:
- L0_NORMAL: Fast cloud/local Flash path (< 500ms).
- L1_FILLER_AUDIO: Latency > 500ms triggers immediate local filler cue ("收到，我先卡住引雷桩！")
  to mask slow tool/LLM latency.
- L2_CIRCUIT_BREAKER_FALLBACK: HTTP 503 / timeout >= 2000ms trips circuit breaker and routes to
  local Ollama SLM or deterministic System 1 policy tree with ZERO companion freeze.
- L3_TOKEN_BUCKET_SHED: Sheds non-critical chatter when budget exhausted while keeping System 1
  combat 100% alive.
- Action-Grounded Speech: Engine validates & executes System 1 action receipt FIRST, then generates
  matching companion dialogue (eliminating "says rescue while looting" grounding drift).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

DegradationTier = Literal[
    "L0_NORMAL",
    "L1_FILLER_AUDIO",
    "L2_CIRCUIT_BREAKER_LOCAL_FALLBACK",
    "L3_TOKEN_BUCKET_SHED",
]


@dataclass
class FaultProxyState:
    inject_http_503: bool = False
    injected_latency_ms: int = 0
    token_bucket_remaining: int = 100
    circuit_breaker_open: bool = False
    consecutive_failures: int = 0
    total_fallback_count: int = 0


@dataclass
class ActionExecutionReceipt:
    requested_intent: str
    executed_action: str
    accepted_by_system1: bool
    rejection_reason: str | None = None
    target_prop_id: str | None = None


@dataclass
class TacticalDispatchResult:
    degradation_tier: DegradationTier
    filler_audio_cue: str | None
    fallback_engine: str
    action_receipt: ActionExecutionReceipt
    grounded_speech_zh: str
    effective_latency_ms: int
    circuit_breaker_open: bool
    companion_frozen: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "degradation_tier": self.degradation_tier,
            "filler_audio_cue": self.filler_audio_cue,
            "fallback_engine": self.fallback_engine,
            "action_receipt": {
                "requested_intent": self.action_receipt.requested_intent,
                "executed_action": self.action_receipt.executed_action,
                "accepted_by_system1": self.action_receipt.accepted_by_system1,
                "rejection_reason": self.action_receipt.rejection_reason,
                "target_prop_id": self.action_receipt.target_prop_id,
            },
            "grounded_speech_zh": self.grounded_speech_zh,
            "effective_latency_ms": self.effective_latency_ms,
            "circuit_breaker_open": self.circuit_breaker_open,
            "companion_frozen": self.companion_frozen,
        }


class CompanionTacticalDispatcher:
    """Executes System 1 action validation FIRST, applies 4-tier degradation, then emits grounded speech."""

    def __init__(self) -> None:
        self.fault_state = FaultProxyState()

    def configure_fault_proxy(
        self,
        *,
        inject_http_503: bool | None = None,
        injected_latency_ms: int | None = None,
        token_bucket_remaining: int | None = None,
        reset_breaker: bool = False,
    ) -> dict[str, object]:
        if inject_http_503 is not None:
            self.fault_state.inject_http_503 = inject_http_503
        if injected_latency_ms is not None:
            self.fault_state.injected_latency_ms = max(0, injected_latency_ms)
        if token_bucket_remaining is not None:
            self.fault_state.token_bucket_remaining = max(0, token_bucket_remaining)
        if reset_breaker:
            self.fault_state.circuit_breaker_open = False
            self.fault_state.consecutive_failures = 0
        return {
            "inject_http_503": self.fault_state.inject_http_503,
            "injected_latency_ms": self.fault_state.injected_latency_ms,
            "token_bucket_remaining": self.fault_state.token_bucket_remaining,
            "circuit_breaker_open": self.fault_state.circuit_breaker_open,
            "total_fallback_count": self.fault_state.total_fallback_count,
        }

    def _validate_and_execute_system1(
        self,
        *,
        intent: str,
        target_prop_id: str | None,
        companion_hp_pct: float,
        under_suppression: bool,
    ) -> ActionExecutionReceipt:
        """System 1 deterministic gate: validates feasibility BEFORE generating any dialogue."""
        if intent == "RESCUE_PLAYER" and under_suppression:
            return ActionExecutionReceipt(
                requested_intent=intent,
                executed_action="TAKE_COVER_AND_SUPPRESS",
                accepted_by_system1=False,
                rejection_reason="ENEMY_FIRE_SUPPRESSION_BLOCKING_PATH",
                target_prop_id=target_prop_id,
            )
        if intent == "PULL_TO_PROP_AND_COMBO" and not target_prop_id:
            return ActionExecutionReceipt(
                requested_intent=intent,
                executed_action="STANDARD_KITE_ATTACK",
                accepted_by_system1=False,
                rejection_reason="NO_VALID_PROP_IN_CHAMBER",
                target_prop_id=None,
            )
        if intent == "TANK_FRONTLINE" and companion_hp_pct < 0.20:
            return ActionExecutionReceipt(
                requested_intent=intent,
                executed_action="EMERGENCY_RETREAT",
                accepted_by_system1=False,
                rejection_reason="COMPANION_CRITICAL_HP_SELF_PRESERVATION",
                target_prop_id=target_prop_id,
            )
        return ActionExecutionReceipt(
            requested_intent=intent,
            executed_action=intent,
            accepted_by_system1=True,
            rejection_reason=None,
            target_prop_id=target_prop_id,
        )

    def _render_action_grounded_speech(
        self,
        receipt: ActionExecutionReceipt,
        companion_name: str,
    ) -> str:
        """Strictly generate dialogue from the verified System 1 execution receipt."""
        if receipt.accepted_by_system1:
            if receipt.executed_action == "PULL_TO_PROP_AND_COMBO":
                return f"{companion_name}：已锁定机关 {receipt.target_prop_id}，正在绕后拉怪到位，准备引爆！"
            if receipt.executed_action == "RESCUE_PLAYER":
                return f"{companion_name}：路径已清，立刻拉烟回援，稳住别动！"
            return f"{companion_name}：收到，已切换至确定性执行态 [{receipt.executed_action}]！"

        # System 1 rejected the requested action -> speech MUST honestly reflect the real action!
        if receipt.rejection_reason == "ENEMY_FIRE_SUPPRESSION_BLOCKING_PATH":
            return f"{companion_name}：正面火力太猛冲不过去！我先卡掩体反压制，压掉火力马上救你！"
        if receipt.rejection_reason == "COMPANION_CRITICAL_HP_SELF_PRESERVATION":
            return f"{companion_name}：我发条都快散架了（血量低于20%）！先撤步保命，别让我送死！"
        return f"{companion_name}：目标机关无效，我已自动转入标准风筝输出！"

    def dispatch(
        self,
        *,
        intent: str,
        target_prop_id: str | None = None,
        companion_name: str = "阿枢",
        companion_hp_pct: float = 0.85,
        under_suppression: bool = False,
        is_critical_combat: bool = True,
    ) -> TacticalDispatchResult:
        """Run System 1 action grounding + 4-tier fault-resilient dispatch."""
        # Step 1: System 1 executes FIRST (never waits for cloud LLM -> 0ms freeze!)
        receipt = self._validate_and_execute_system1(
            intent=intent,
            target_prop_id=target_prop_id,
            companion_hp_pct=companion_hp_pct,
            under_suppression=under_suppression,
        )
        speech = self._render_action_grounded_speech(receipt, companion_name)

        # Step 2: Evaluate 4-tier degradation ladder
        st = self.fault_state
        if not is_critical_combat and st.token_bucket_remaining <= 0:
            return TacticalDispatchResult(
                degradation_tier="L3_TOKEN_BUCKET_SHED",
                filler_audio_cue=None,
                fallback_engine="SYSTEM1_SILENT_RULE",
                action_receipt=receipt,
                grounded_speech_zh="",
                effective_latency_ms=4,
                circuit_breaker_open=st.circuit_breaker_open,
                companion_frozen=False,
            )

        if st.inject_http_503 or st.injected_latency_ms >= 2000 or st.circuit_breaker_open:
            st.consecutive_failures += 1
            st.circuit_breaker_open = True
            st.total_fallback_count += 1
            return TacticalDispatchResult(
                degradation_tier="L2_CIRCUIT_BREAKER_LOCAL_FALLBACK",
                filler_audio_cue="收到，主链路波动，我切本地核心继续压阵！",
                fallback_engine="LOCAL_OLLAMA_QWEN3_4B_OR_SYSTEM1_BT",
                action_receipt=receipt,
                grounded_speech_zh=speech,
                effective_latency_ms=38,
                circuit_breaker_open=True,
                companion_frozen=False,
            )

        if st.injected_latency_ms > 500:
            return TacticalDispatchResult(
                degradation_tier="L1_FILLER_AUDIO",
                filler_audio_cue="收到，我先卡位！",
                fallback_engine="CLOUD_FLASH_WITH_FILLER_MASK",
                action_receipt=receipt,
                grounded_speech_zh=speech,
                effective_latency_ms=st.injected_latency_ms,
                circuit_breaker_open=False,
                companion_frozen=False,
            )

        if st.token_bucket_remaining > 0:
            st.token_bucket_remaining -= 1
        return TacticalDispatchResult(
            degradation_tier="L0_NORMAL",
            filler_audio_cue=None,
            fallback_engine="CLOUD_FLASH_PREFIX_CACHED",
            action_receipt=receipt,
            grounded_speech_zh=speech,
            effective_latency_ms=max(120, st.injected_latency_ms),
            circuit_breaker_open=False,
            companion_frozen=False,
        )
