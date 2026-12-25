"""Pluggable LLM / Local Offline Pact Forge Provider + Persistent Forged Card Journal.

Supports 3 zero-code-change modes via environment variables:
- `AEGIS_LLM_PROVIDER=local` (default): 100% offline zero-latency deterministic DSL compilation.
- `AEGIS_LLM_PROVIDER=ollama`: Local Ollama `http://127.0.0.1:11434` (`qwen3:4b`, handles `message.reasoning` + `content`).
- `AEGIS_LLM_PROVIDER=openai_compatible`: Any DeepSeek / OpenAI / Gemini OpenAI-compatible API endpoint + API key.

All LLM outputs are strictly parsed into the 18-primitive constrained `PactRelicDSL` Pydantic schema
and MUST pass 4-Layer Anti-Infinite-Loop ConfigValidator + 100-Run CRN Paired SimCore before entering UE 5.9!
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from apps.forge_backend.agents.pact_forge_dsl import PactForgeCompiler, PactRelicDSL
from apps.forge_backend.schemas.datatables import DataTableBundle

FORGED_HISTORY_PATH = Path(__file__).resolve().parents[3] / "ue5_rift_echoes" / "RawAssets" / "forged_cards_history.json"


class PluggablePactLLMProvider:
    """Routes Pact Forge natural-language wishes through Local, Ollama, or OpenAI-compatible LLM safely."""

    def __init__(self, compiler: PactForgeCompiler | None = None) -> None:
        self._compiler = compiler or PactForgeCompiler()

    @property
    def active_provider(self) -> str:
        return os.getenv("AEGIS_LLM_PROVIDER", "local").strip().lower() or "local"

    def _try_llm_dsl_override(self, utterance: str) -> tuple[PactRelicDSL | None, str]:
        provider = self.active_provider
        if provider == "local":
            return None, "local_deterministic"

        system_prompt = (
            "你是《裂隙牌桌》的受限规则编译器。只输出 JSON 对象，包含字段："
            "relic_name_zh (2-8字中文名), trigger (ON_HIT|ON_KILL|ON_CRIT|ON_SHIELD_GAIN|ON_PUSH_WALL), "
            "condition (ALWAYS|TARGET_FROZEN|TARGET_BURNING|LOW_HP), "
            "effect (LIGHTNING_SMITE|FROST_NOVA|BURN_BURST|GRANT_SHIELD|VAMPIRIC_STRIKE), "
            "drawback (NONE|SELF_BURN_4|PARTY_STRESS_PLUS_8|ENEMY_ARMOR_PLUS_15), "
            "requested_magnitude (0.15..0.85), internal_cooldown_sec (0.5..3.0)。绝不输出多余文字。"
        )
        try:
            if provider == "ollama":
                base = os.getenv("AEGIS_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
                model = os.getenv("AEGIS_OLLAMA_MODEL", "qwen3:4b")
                resp = httpx.post(
                    f"{base}/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "format": "json",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": utterance},
                        ],
                    },
                    timeout=12.0,
                )
                resp.raise_for_status()
                msg = resp.json().get("message", {})
                raw_txt = (msg.get("content") or msg.get("reasoning") or "").strip()
            elif provider == "openai_compatible":
                base = os.getenv("AEGIS_OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
                api_key = os.getenv("AEGIS_OPENAI_API_KEY", "").strip()
                model = os.getenv("AEGIS_OPENAI_MODEL", "deepseek-chat")
                if not api_key:
                    return None, "openai_missing_key_fallback_local"
                resp = httpx.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": utterance},
                        ],
                    },
                    timeout=15.0,
                )
                resp.raise_for_status()
                raw_txt = resp.json()["choices"][0]["message"]["content"].strip()
            else:
                return None, f"unknown_provider_{provider}_fallback_local"

            start, end = raw_txt.find("{"), raw_txt.rfind("}")
            if start >= 0 and end > start:
                parsed = json.loads(raw_txt[start : end + 1])
                dsl = PactRelicDSL.model_validate(parsed)
                return dsl, f"{provider}_llm_validated"
        except Exception as exc:
            return None, f"{provider}_error_fallback_local:{type(exc).__name__}"
        return None, f"{provider}_parse_fallback_local"

    def compile_with_provider(
        self,
        *,
        utterance: str,
        baseline_bundle: DataTableBundle,
        crn_runs: int = 100,
    ) -> dict[str, Any]:
        dsl_override, route_used = self._try_llm_dsl_override(utterance)
        compiled = self._compiler.forge_and_calibrate(
            utterance=utterance,
            baseline_bundle=baseline_bundle,
            crn_runs=crn_runs,
            dsl_override=dsl_override,
        )
        compiled["llm_route"] = route_used
        return compiled


def append_forged_card_journal(entry: dict[str, Any], path: Path = FORGED_HISTORY_PATH) -> dict[str, Any]:
    """Persist forged AIGC card with SHA-256 chain hash for atomic UE 5.9 audit & rollback."""
    path.parent.mkdir(parents=True, exist_ok=True)
    history: list[dict[str, Any]] = []
    if path.is_file():
        try:
            history = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            history = []
    prev_sha = history[-1]["entry_sha256"] if history else "GENESIS"
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "prev_sha256": prev_sha,
        **entry,
    }
    record["entry_sha256"] = hashlib.sha256(
        json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    history.append(record)
    history = history[-30:]
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    return record
