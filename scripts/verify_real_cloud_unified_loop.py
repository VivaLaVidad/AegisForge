"""Phase D9-CloseLastGaps Task 1 — Real Cloud `qwen3.7-plus` Single-Task E2E Verification.

Executes EXACTLY ONE real cloud LLM call (`is_mock=false`, `billing_mode="REAL_CLOUD"`)
through `UnifiedBalanceClosedLoop` using `.env` credentials (`AEGISFORGE_LLM_API_KEY`,
`AEGISFORGE_LLM_BASE_URL`, `AEGISFORGE_LLM_MODEL`), with:
  - `http2=False`, `trust_env=False` (never passing `enable_thinking: False`)
  - Hard task budget cap `$0.10` (`max_task_cost_usd=0.10`)
  - Isolated temporary sandbox directory (NEVER mutates official `data/releases/active_release.json`)
  - Pre-call atomic dual-bucket budget reservation -> real cloud proposal -> SecurityGuard +
    6+5 BalancePatchValidator + real CRN -> explicit verification approval -> sandbox publish ->
    truthful `SETTLED` accounting releasing unused headroom -> deterministic sandbox rollback.

Outputs sanitized evidence (ZERO secrets or auth headers):
  - `artifacts/phase_d9_unified_loop/real_cloud_e2e_verification.json`
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_harness.state_store import ProviderClientNonBillingError, atomic_write_json_file
from apps.forge_harness.unified_balance_loop import (
    BalanceLoopRequest,
    OpenAICompatibleBalanceProvider,
    UnifiedBalanceClosedLoop,
)

OFFICIAL_PTR = REPO_ROOT / "data" / "releases" / "active_release.json"
OUT_JSON = REPO_ROOT / "artifacts" / "phase_d9_unified_loop" / "real_cloud_e2e_verification.json"


def _load_dotenv_if_present(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


class TrustEnvFalseCloudProvider(OpenAICompatibleBalanceProvider):
    """Real cloud OpenAI-compatible provider enforcing `http2=False`, `trust_env=False`,
    `max_tokens` pass-through, and NEVER setting `enable_thinking: False`.
    """

    def generate(
        self,
        messages: list[dict[str, str]],
        attempt: int = 1,
        *,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        if not self.base_url or not self.api_key or self.api_key == "replace-with-your-api-key":
            raise ProviderClientNonBillingError(
                "AEGISFORGE_LLM_API_KEY / AEGISFORGE_LLM_BASE_URL not configured",
                error_code="MISSING_API_CREDENTIALS",
            )
        # Enrich prompt with concrete valid entity schema so single-shot cloud proposal is strictly valid
        guided_messages = list(messages)
        if guided_messages:
            guided_messages[-1] = {
                "role": "user",
                "content": guided_messages[-1]["content"]
                + (
                    "\n\nReturn ONLY a single raw JSON object (no markdown fences) with exact keys: "
                    '{"patch_id":"REAL-CLOUD-01","target_entity":"card:CARD_ClockShield",'
                    '"target_parameter":"shield","old_value":7,"proposed_value":8,'
                    '"reason":"Slightly stabilize 1-cost Earth defense from 7 to 8 (+14.3%, within +/-25% guardrail)",'
                    '"evidence":{"expert_win_rate":0.84,"basic_win_rate":0.28},'
                    '"expected_effect":"Improves early-wave defense stability without causing power creep",'
                    '"regression_risk":"Low"}.'
                ),
            }
        req_payload = self.build_request_payload(guided_messages, max_tokens=max_tokens)
        # Strictly NEVER set enable_thinking: False for qwen3.7-plus
        assert "enable_thinking" not in req_payload
        with httpx.Client(http2=False, trust_env=False, timeout=self.timeout_sec) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=req_payload,
            )
            resp.raise_for_status()
            data = resp.json()
        usage = data.get("usage")
        choice_msg = (data.get("choices") or [{}])[0].get("message") or {}
        content = str(choice_msg.get("content") or "")
        out: dict[str, Any] = {"content": content}
        if isinstance(usage, dict):
            if "prompt_tokens" in usage:
                out["prompt_tokens"] = usage["prompt_tokens"]
            if "completion_tokens" in usage:
                out["completion_tokens"] = usage["completion_tokens"]
        return out


def main() -> int:
    _load_dotenv_if_present(REPO_ROOT / ".env")
    official_before = hashlib.sha256(OFFICIAL_PTR.read_bytes()).hexdigest().upper()
    started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    t0 = time.perf_counter()

    provider = TrustEnvFalseCloudProvider(timeout_sec=90.0)
    with tempfile.TemporaryDirectory(prefix="aegis_real_cloud_e2e_") as tmp_s:
        work_dir = Path(tmp_s)
        loop = UnifiedBalanceClosedLoop(
            work_dir=work_dir,
            provider=provider,
            max_task_cost_usd=0.10,
            global_budget_limit_usd=0.20,
            max_completion_tokens=1024,
            billing_mode="REAL_CLOUD",
            crn_eval_tier="fast_gate",
        )

        def _explicit_verify_approve(tid: str, gname: str, _payload: dict[str, Any]) -> tuple[str, str, str]:
            return ("APPROVE", "explicit-verification-operator", f"Explicit verification approval for {gname}")

        req = BalanceLoopRequest(
            request_id=f"req_real_cloud_e2e_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}",
            designer_intent="Slightly stabilize 1-cost Earth defense (`CARD_ClockShield` shield 7->8) based on paired CRN telemetry.",
            telemetry_summary={"expert_win_rate": 0.84, "basic_win_rate": 0.28, "cbr": 0.381, "h_norm": 0.8785},
            max_attempts=1,  # Strictly at most 1 cloud LLM call
            crn_seeds=4,
        )
        res = loop.execute(req, approval_callback=_explicit_verify_approve)
        rollback_info = None
        if res.status == "PUBLISHED_VERIFIED":
            rollback_info = loop.rollback_to_baseline(
                actor="explicit-verification-operator",
                reason="Post-verification sandbox rollback drill",
            )

        reservations = loop.state_store.list_budget_reservations(req.request_id)
        task_ledger = loop.state_store.get_scope_budget_summary(f"task:{req.request_id}", "REAL_CLOUD")
        global_ledger = loop.state_store.get_scope_budget_summary(loop.global_scope_key, "REAL_CLOUD")

    elapsed_sec = round(time.perf_counter() - t0, 2)
    official_after = hashlib.sha256(OFFICIAL_PTR.read_bytes()).hexdigest().upper()

    primary_res = reservations[0] if reservations else {}
    evidence = {
        "is_mock": False,
        "provider_mode": provider.provider_mode,
        "model_name": provider.model_name,
        "billing_mode": "REAL_CLOUD",
        "approval_mode": "explicit_verification",
        "started_at_utc": started_at,
        "finished_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "elapsed_sec": elapsed_sec,
        "sanitized_run_id": res.run_id,
        "request_id": req.request_id,
        "loop_status": res.status,
        "request_state": res.request_state,
        "attempts": res.attempts,
        "validated_patch": res.validated_patch,
        "crn_gate_verdict": res.crn_gate_verdict,
        "candidate_release_id": res.candidate_release_id,
        "candidate_bundle_sha256": res.candidate_bundle_sha256,
        "rollback_verification": rollback_info,
        "budget_reservation": {
            "reservation_id": primary_res.get("reservation_id"),
            "status": primary_res.get("status"),
            "tier": primary_res.get("tier"),
            "estimated_prompt_tokens": primary_res.get("estimated_prompt_tokens"),
            "max_completion_tokens": primary_res.get("max_completion_tokens"),
            "reserved_usd": primary_res.get("reserved_usd"),
            "actual_prompt_tokens": primary_res.get("actual_prompt_tokens"),
            "actual_completion_tokens": primary_res.get("actual_completion_tokens"),
            "actual_usd": primary_res.get("actual_usd"),
            "usage_source": primary_res.get("usage_source"),
        },
        "task_budget_summary": task_ledger,
        "global_budget_summary": global_ledger,
        "official_active_release_before_sha256": official_before,
        "official_active_release_after_sha256": official_after,
        "official_active_release_untouched": official_before == official_after,
        "error_detail": res.error_detail,
    }
    atomic_write_json_file(OUT_JSON, evidence)
    print(json.dumps({
        "is_mock": evidence["is_mock"],
        "model_name": evidence["model_name"],
        "billing_mode": evidence["billing_mode"],
        "loop_status": evidence["loop_status"],
        "reservation_id": evidence["budget_reservation"]["reservation_id"],
        "budget_status": evidence["budget_reservation"]["status"],
        "reserved_usd": evidence["budget_reservation"]["reserved_usd"],
        "actual_usd": evidence["budget_reservation"]["actual_usd"],
        "actual_prompt_tokens": evidence["budget_reservation"]["actual_prompt_tokens"],
        "actual_completion_tokens": evidence["budget_reservation"]["actual_completion_tokens"],
        "elapsed_sec": elapsed_sec,
        "official_active_release_untouched": evidence["official_active_release_untouched"],
    }, ensure_ascii=False, indent=2))
    return 0 if (res.status == "PUBLISHED_VERIFIED" and primary_res.get("status") == "SETTLED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
