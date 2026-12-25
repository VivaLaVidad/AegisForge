"""Unified Harness-Governed Game Balance Closed Loop (Phase 1 P0 Reliability Hardened).

Phase 1 P0 Reliability Remediation (RT-01 + RT-08):
  - Single authoritative SQLite WAL state store (`SQLiteHarnessStateStore`) governing
    `requests`, `execution_leases`, `release_operations`, `hitl_gates`, `state_transition_audit`
  - Strict `RequestState` state machine separating active `IN_PROGRESS` executions
    (`ExecutionInProgressError`) from confirmed-dead crashed executions
    (`UNKNOWN_PENDING_RECONCILIATION` -> `ReconciliationRequiredError`) and unverified owners
    (`ExecutionBlockedUnverifiedError`)
  - Deterministic canonical `payload_sha256` (rejects conflicting payloads for same `request_id`
    with `IdempotencyPayloadConflictError`), deterministic `release_idempotency_key`, and
    collision-resistant `candidate_release_id`
  - Pre-publish atomic intent persistence (`commit_publish_intent`) BEFORE calling
    `ContentReleaseManager.publish_release()`
  - Controllable fault injection points (`before_publish_intent_commit`, `after_publish_intent_commit`,
    `before_publish_call`, `during_publish`, `after_publish_side_effect`,
    `before_success_state_commit`, `after_success_state_commit`)
  - Independent physical-evidence reconciliation entrypoint `loop.reconcile(request_id, operator, notes)`
    verifying on-disk `active_release.json`, `manifest.json`, SHA-256 digests, and `release_audit.jsonl`
    (never calling Provider or `publish_release()`, keeping `UNKNOWN` when evidence is insufficient/conflicting).
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import inspect
import json
import os
import random
import statistics
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

from apps.forge_backend.agents.phase14_balance_agent import (
    BalancePatchProposal,
    BalancePatchValidator,
    _extract_json_object,
)
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager
from apps.forge_backend.game_data.schemas.entities import CanonicalGameDataBundle
from apps.forge_harness.hitl_gates import (
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    HITLGateController,
)
from apps.forge_harness.isolation import ControlledWriteGuard, ReadBeforeWriteSnapshot
from apps.forge_harness.model_router import BudgetExceededError, ThreeTierModelRouter
from apps.forge_harness.security_guard import SecurityGuard
from apps.forge_harness.state_store import (
    ApprovalRequiredError,
    BillingMode,
    BillingReconciliationRequiredError,
    ExecutionBlockedUnverifiedError,
    ExecutionInProgressError,
    IdempotencyPayloadConflictError,
    IllegalStateTransitionError,
    ProcessProbeFn,
    ProviderClientNonBillingError,
    ReconciliationRequiredError,
    RequestState,
    SQLiteHarnessStateStore,
    atomic_write_json_file,
    compute_release_idempotency_key,
    compute_request_payload_sha256,
    conservative_probe_process,
    derive_candidate_release_id,
    get_process_creation_time,
    utc_now_iso,
)
from apps.liaozhai_combat_kernel.resolver import apply_damage_to_enemy, resolve_card_on_target
from apps.liaozhai_combat_kernel.sword_forge import SwordForgeState
from aegis_tools.runtime_release_adapter import (
    RuntimeContentRegistry,
    compute_canonical_bundle_sha256,
)

SOURCE_BASELINE_SNAPSHOT = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p15_product_quality_candidate_v1"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "artifacts" / "phase_d9_unified_loop"

FaultInjectorFn = Callable[[str, dict[str, Any]], None]
ReleaseManagerFactoryFn = Callable[[Path], ContentReleaseManager]


def _utc_iso() -> str:
    return utc_now_iso()


def _sha256_file_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BalanceLLMProvider(Protocol):
    """Explicitly tagged provider interface (never blurs fake_deterministic with real_llm)."""

    provider_mode: str  # "fake_deterministic" | "real_llm"
    model_name: str

    def generate(self, messages: list[dict[str, str]], attempt: int) -> dict[str, Any]:
        ...


class FakeDeterministicBalanceProvider:
    """Offline CI deterministic provider (explicitly tagged `fake_deterministic`, never claims real LLM)."""

    provider_mode = "fake_deterministic"

    def __init__(
        self,
        *,
        scripted_outputs: list[str | Exception] | None = None,
        model_name: str = "fake-deterministic-balance-v1",
        prompt_tokens: int = 850,
        completion_tokens: int = 320,
    ) -> None:
        self.model_name = model_name
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self._scripted = list(scripted_outputs) if scripted_outputs is not None else None
        self.call_count = 0

    def generate(self, messages: list[dict[str, str]], attempt: int, *, max_tokens: int | None = None) -> dict[str, Any]:
        self.call_count += 1
        if self._scripted is not None:
            idx = min(self.call_count - 1, len(self._scripted) - 1)
            item = self._scripted[idx]
            if isinstance(item, Exception):
                raise item
            return {
                "content": item,
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
            }

        default_patch = {
            "patch_id": f"UBL-PATCH-{attempt:02d}",
            "base_release_id": "rel_sandbox_baseline_v0",
            "target_entity": "card:CARD_ClockShield",
            "target_parameter": "shield",
            "old_value": 7,
            "proposed_value": 8,
            "reason": "Paired CRN telemetry indicates slightly elevated mid-wave damage; +1 shield stabilizes Earth survival without enabling passive stall.",
            "evidence": {"source": "paired_crn_baseline", "target_archetype": "EARTH_SHIELD"},
            "expected_effect": "Modest +1 shield mitigation on 1-cost Earth defense card.",
            "regression_risk": "Low; well inside ALLOWED_CARD_PARAMS and Tier-2 power budget drift bounds.",
        }
        return {
            "content": json.dumps(default_patch, ensure_ascii=False),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }


class OpenAICompatibleBalanceProvider:
    """Real cloud OpenAI-compatible provider reading credentials strictly from `.env` / environment."""

    provider_mode = "real_llm"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("AEGISFORGE_LLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key or os.getenv("AEGISFORGE_LLM_API_KEY", "")
        self.model_name = model_name or os.getenv("AEGISFORGE_LLM_MODEL", "qwen3.7-plus")
        self.timeout_sec = float(timeout_sec)

    def build_request_payload(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "temperature": 0.2,
        }
        if max_tokens is not None:
            payload["max_tokens"] = int(max_tokens)
        return payload

    def generate(self, messages: list[dict[str, str]], attempt: int, *, max_tokens: int | None = None) -> dict[str, Any]:
        if not self.base_url or not self.api_key or self.api_key == "replace-with-your-api-key":
            raise ProviderClientNonBillingError(
                "AEGISFORGE_LLM_API_KEY / AEGISFORGE_LLM_BASE_URL not configured",
                error_code="MISSING_API_CREDENTIALS",
            )
        req_payload = self.build_request_payload(messages, max_tokens=max_tokens)
        with httpx.Client(http2=False, timeout=self.timeout_sec) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=req_payload,
            )
            resp.raise_for_status()
            data = resp.json()
        usage = data.get("usage")
        content = str((data.get("choices") or [{}])[0].get("message", {}).get("content", ""))
        out: dict[str, Any] = {"content": content}
        if isinstance(usage, dict):
            if "prompt_tokens" in usage:
                out["prompt_tokens"] = usage["prompt_tokens"]
            if "completion_tokens" in usage:
                out["completion_tokens"] = usage["completion_tokens"]
        return out


def run_paired_crn_kernel_eval(
    cards: list[dict[str, Any]],
    waves: list[dict[str, Any]],
    *,
    num_seeds: int = 24,
    base_seed: int = 2026950,
) -> dict[str, Any]:
    """Run deterministic paired-CRN combat evaluation directly on the REAL shared combat kernel
    (`apps/liaozhai_combat_kernel/resolver.py` + `sword_forge.py`).
    """
    t0 = time.perf_counter()
    playable_cards = [c for c in cards if int(c.get("cost", 1)) <= 2 and (int(c.get("damage", 0)) > 0 or int(c.get("shield", 0)) > 0)]
    if not playable_cards:
        playable_cards = list(cards)

    wave0_enemies = (waves[0].get("enemies") if waves else None) or [{"name": "画皮恶鬼", "hp": 46, "atk": 11}]
    wave1_enemies = (waves[1].get("enemies") if len(waves) > 1 else wave0_enemies)

    wins = 0
    end_hp_ratios: list[float] = []
    turns_list: list[int] = []
    total_dmg_dealt = 0

    for s_idx in range(num_seeds):
        rng = random.Random(base_seed + s_idx)
        hero = {"hp": 80, "max_hp": 80, "shield": 0}
        sf = SwordForgeState(slots={"BLADE": "FIRE", "GUARD": "EARTH", "SPINE": "WOOD", "TASSEL": "WATER"})
        total_turns = 0
        alive = True

        for wave_spec in (wave0_enemies, wave1_enemies):
            enemies = [
                {
                    "name": str(e.get("name", "Enemy")),
                    "hp": int(e.get("hp", 50)),
                    "max_hp": int(e.get("hp", 50)),
                    "atk": int(e.get("atk", 12)),
                    "shield": int(e.get("shield", 0)),
                    "stagger": 3,
                    "max_stagger": 3,
                    "weakness": "FIRE",
                    "statuses": [],
                    "burn_stacks": 0,
                    "broken": False,
                }
                for e in wave_spec
            ]
            for _turn in range(18):
                if hero["hp"] <= 0 or all(e["hp"] <= 0 for e in enemies):
                    break
                total_turns += 1
                hero["shield"] = 0
                energy = 3
                hand = [rng.choice(playable_cards) for _ in range(5)]
                incoming = sum(e["atk"] for e in enemies if e["hp"] > 0)
                hand.sort(
                    key=lambda c: (
                        -(int(c.get("shield", 0)) * (1.3 if incoming >= 14 else 0.7) + int(c.get("damage", 0)))
                        / max(1, int(c.get("cost", 1)))
                    )
                )
                for card in hand:
                    c_cost = int(card.get("cost", 1))
                    if c_cost > energy:
                        continue
                    target = next((e for e in enemies if e["hp"] > 0), None)
                    if target is None:
                        break
                    energy -= c_cost
                    if int(card.get("shield", 0)) > 0:
                        hero["shield"] += int(card.get("shield", 0))
                    base_dmg = int(card.get("damage", 0))
                    if base_dmg > 0:
                        hp_before = target["hp"]

                        def _sink(dmg: int, *_args: Any, _t: dict[str, Any] = target) -> None:
                            apply_damage_to_enemy(_t, dmg)

                        res = resolve_card_on_target(
                            card,
                            target,
                            combo_mult=1.0,
                            temper_mult=1.0,
                            base_dmg=base_dmg,
                            weapon_level=0,
                            is_first_strike=(total_turns == 1),
                            shift_weak_next=False,
                            damage_sink=_sink,
                        )
                        total_dmg_dealt += max(0, hp_before - target["hp"])
                        rk = "SHENG" if res.get("reaction_type") == "SHENG" else None
                        sf.on_card_played(
                            card,
                            target,
                            [e for e in enemies if e["hp"] > 0],
                            hero,
                            reaction_kind=rk,
                            broke_enemy=bool(res.get("broke_now")),
                        )
                for e in enemies:
                    if e["hp"] <= 0:
                        continue
                    if e.get("burn_stacks", 0) > 0:
                        e["hp"] = max(0, e["hp"] - int(e["burn_stacks"]))
                        e["burn_stacks"] = max(0, int(e["burn_stacks"]) - 1)
                    if e["hp"] <= 0:
                        continue
                    raw_atk = int(e["atk"])
                    absorbed = min(hero["shield"], raw_atk)
                    hero["shield"] -= absorbed
                    hero["hp"] = max(0, hero["hp"] - (raw_atk - absorbed))
            if hero["hp"] <= 0:
                alive = False
                break

        if alive and hero["hp"] > 0:
            wins += 1
        end_hp_ratios.append(hero["hp"] / max(1, hero["max_hp"]))
        turns_list.append(total_turns)

    return {
        "eval_tier": "FAST_SANITY_EVAL",
        "authoritative_for_balance_approval": False,
        "seeds": num_seeds,
        "base_seed": base_seed,
        "win_rate": round(wins / max(1, num_seeds), 4),
        "avg_end_hp_ratio": round(statistics.mean(end_hp_ratios), 4),
        "avg_turns": round(statistics.mean(turns_list), 2),
        "total_damage_dealt": total_dmg_dealt,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


FAST_GATE_POLICIES: tuple[str, ...] = (
    "random_bot",
    "basic_bot",
    "defensive_bot",
    "expert_bot",
)


def _seed_temp_release_dir(
    root: Path,
    release_id: str,
    cards: list[dict[str, Any]],
    bestiary: dict[str, Any],
    events: dict[str, Any],
) -> str:
    src = root / "_src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "card_catalog.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (src / "liaozhai_bestiary.json").write_text(json.dumps(bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (src / "liaozhai_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mgr = ContentReleaseManager(root / "releases")
    mgr.create_draft_release(
        release_id=release_id,
        content_version="3.2.0-crn-eval",
        source_dir=src,
        source_version="multi-policy-crn-eval",
        change_summary="Temp isolated release for paired CRN evaluation",
        actor="multi-policy-crn",
    )
    mgr.validate_release(release_id, actor="multi-policy-crn")
    mgr.approve_release(release_id, approved_by="crn-eval", reason="Isolated temp CRN")
    _m, ptr = mgr.publish_release(release_id, actor="multi-policy-crn", reason="Isolated temp CRN")
    return ptr.bundle_sha256


def run_multi_policy_crn_eval(
    *,
    base_cards: list[dict[str, Any]],
    base_bestiary: dict[str, Any],
    base_events: dict[str, Any],
    cand_cards: list[dict[str, Any]],
    cand_bestiary: dict[str, Any],
    cand_events: dict[str, Any],
    eval_tier: str = "fast_gate",
    n_seeds: int = 8,
    base_seed: int = 2026100,
    work_dir: Path | None = None,
    baseline_release_id: str = "rel_crn_baseline_v0",
    candidate_release_id: str = "rel_crn_candidate_v1",
) -> dict[str, Any]:
    """Authoritative multi-policy Paired CRN evaluation reusing `phase14_eight_bot_benchmark.py`
    on REAL `RiftTableRuntime` with identical paired seeds and isolated temp `AEGISFORGE_RELEASES_ROOT`.
    """
    from apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark import (
        EIGHT_BOT_POLICIES,
        WUXING_ELEMENTS,
        compare_before_after_crn,
        run_single_eight_bot,
        summarize_policy_runs,
    )

    if eval_tier not in {"fast_gate", "full_crn"}:
        raise ValueError(f"Unsupported eval_tier={eval_tier!r}; expected 'fast_gate' or 'full_crn'.")

    policies = FAST_GATE_POLICIES if eval_tier == "fast_gate" else EIGHT_BOT_POLICIES
    seed_list = [int(base_seed) + i for i in range(int(n_seeds))]
    seed_set_hash = hashlib.sha256(
        json.dumps({"base_seed": base_seed, "n_seeds": n_seeds, "policies": list(policies)}, sort_keys=True).encode("utf-8")
    ).hexdigest()

    def _run_arm(releases_dir: Path, expected_rel_id: str) -> dict[str, Any]:
        os.environ["AEGISFORGE_RELEASES_ROOT"] = str(releases_dir)
        by_policy: dict[str, Any] = {}
        raw_outcomes: dict[str, list[dict[str, Any]]] = {}
        rel_seen = expected_rel_id
        for pol in policies:
            runs = []
            for i in range(int(n_seeds)):
                s = int(base_seed) + i
                arch_idx = i % 3
                focus_el = WUXING_ELEMENTS[i % 5] if pol == "element_specialist_bot" else None
                out = run_single_eight_bot(
                    policy=pol,
                    release_channel=None,
                    seed=s,
                    archetype_idx=arch_idx,
                    focus_element=focus_el,
                    record_log=False,
                    d2_balance=True,
                )
                rel_seen = out.release_id
                runs.append(out)
            by_policy[pol] = summarize_policy_runs(runs)
            raw_outcomes[pol] = [
                {
                    "seed": r.seed,
                    "arch": r.archetype_idx,
                    "focus_element": r.focus_element,
                    "victory": r.victory,
                    "final_layer": r.final_layer,
                    "hp": r.hero_hp_remaining,
                    "max_hp": r.hero_max_hp,
                    "turns": r.turns,
                    "shop_upgrades": r.shop_upgrades,
                }
                for r in runs
            ]
        return {
            "release_channel": None,
            "release_id": rel_seen,
            "runs_per_policy": int(n_seeds),
            "total_runs": int(n_seeds) * len(policies),
            "base_seed": int(base_seed),
            "seed_set_hash": seed_set_hash,
            "policies": by_policy,
            "raw_outcomes": raw_outcomes,
        }

    t0 = time.perf_counter()
    prev_env = os.environ.get("AEGISFORGE_RELEASES_ROOT")
    with tempfile.TemporaryDirectory(prefix="aegis_crn_eval_") as tmp_s:
        tmp_root = Path(tmp_s)
        base_dir = tmp_root / "baseline"
        cand_dir = tmp_root / "candidate"
        _seed_temp_release_dir(base_dir, baseline_release_id, base_cards, base_bestiary, base_events)
        _seed_temp_release_dir(cand_dir, candidate_release_id, cand_cards, cand_bestiary, cand_events)
        try:
            before = _run_arm(base_dir / "releases", baseline_release_id)
            after = _run_arm(cand_dir / "releases", candidate_release_id)
        finally:
            if prev_env is None:
                os.environ.pop("AEGISFORGE_RELEASES_ROOT", None)
            else:
                os.environ["AEGISFORGE_RELEASES_ROOT"] = prev_env

    before["seed_set_hash"] = seed_set_hash
    after["seed_set_hash"] = seed_set_hash
    cmp_res = compare_before_after_crn(before, after)
    elapsed_sec = round(time.perf_counter() - t0, 3)

    report = {
        "eval_tier": eval_tier,
        "authority_module": "apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark",
        "game_rule_version": "liaozhai-rift-table-10layer-v1",
        "bot_policy_version": "phase14-eight-bot-v1",
        "baseline_release_id": baseline_release_id,
        "candidate_release_id": candidate_release_id,
        "policies_evaluated": list(policies),
        "base_seed": int(base_seed),
        "n_seeds": int(n_seeds),
        "seed_list": seed_list,
        "seed_set_hash": seed_set_hash,
        "total_runs_per_arm": int(n_seeds) * len(policies),
        "total_runs": int(n_seeds) * len(policies) * 2,
        "elapsed_sec": elapsed_sec,
        "baseline": before,
        "candidate": after,
        "paired_deltas": cmp_res["policy_deltas"],
    }
    if work_dir is not None:
        out_p = Path(work_dir) / f"crn_{eval_tier}_{seed_set_hash[:10]}.json"
        atomic_write_json_file(out_p, report)
        report["log_path"] = str(out_p)
    return report


def evaluate_crn_regression_gate(crn_report: dict[str, Any]) -> dict[str, Any]:
    """Calibrated multi-policy Paired CRN regression gate (anchored to Phase 14 8-bot baseline).

    Does NOT impose arbitrary uncalibrated win-rate rankings; instead detects severe paired
    degradation relative to the identical-seed baseline arm:
      1. Expert clear-rate severe collapse: paired_delta <= -0.25 or battle_win_rate drop <= -0.20
      2. Mean paired clear-rate drop across evaluated policies <= -0.20
      3. Any evaluated policy battle_win_rate collapse <= -0.25
    """
    reasons: list[str] = []
    deltas = crn_report.get("paired_deltas") or {}
    base_pols = (crn_report.get("baseline") or {}).get("policies") or {}
    cand_pols = (crn_report.get("candidate") or {}).get("policies") or {}

    if not deltas:
        reasons.append("EMPTY_CRN_DELTAS")
    else:
        exp_d = deltas.get("expert_bot")
        if isinstance(exp_d, dict) and float(exp_d.get("paired_delta_clear_rate", 0.0)) <= -0.25:
            reasons.append(
                f"EXPERT_CLEAR_RATE_COLLAPSE: delta={exp_d['paired_delta_clear_rate']} "
                f"(before={exp_d['before_clear_rate']} -> after={exp_d['after_clear_rate']})"
            )
        mean_wr_delta = statistics.mean(float(d.get("paired_delta_clear_rate", 0.0)) for d in deltas.values())
        if mean_wr_delta <= -0.20:
            reasons.append(f"MEAN_POLICY_CLEAR_RATE_COLLAPSE: mean_delta={round(mean_wr_delta, 4)}")

        for pname in deltas:
            b_bwr = float((base_pols.get(pname) or {}).get("battle_win_rate", 0.0))
            c_bwr = float((cand_pols.get(pname) or {}).get("battle_win_rate", 0.0))
            if (c_bwr - b_bwr) <= -0.25:
                reasons.append(
                    f"BATTLE_WIN_RATE_COLLAPSE({pname}): {b_bwr:.4f} -> {c_bwr:.4f} (delta={c_bwr - b_bwr:.4f})"
                )

    passed = len(reasons) == 0
    return {
        "passed": passed,
        "status": "CRN_GATE_PASSED" if passed else "CRN_REGRESSION_BLOCKED",
        "reasons": reasons,
        "eval_tier": crn_report.get("eval_tier"),
        "seed_set_hash": crn_report.get("seed_set_hash"),
    }


@dataclass
class BalanceLoopRequest:
    request_id: str
    designer_intent: str
    telemetry_summary: dict[str, Any]
    candidate_release_id: str | None = None
    max_attempts: int = 3
    crn_seeds: int = 24
    tier_override: str | None = None

    def canonical_payload(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "designer_intent": self.designer_intent,
            "telemetry_summary": self.telemetry_summary,
            "candidate_release_id": self.candidate_release_id,
            "max_attempts": int(self.max_attempts),
            "crn_seeds": int(self.crn_seeds),
            "tier_override": self.tier_override,
        }


@dataclass
class BalanceLoopResult:
    run_id: str
    request_id: str
    status: str
    provider_mode: str
    model_name: str
    request_state: str = RequestState.RECEIVED.value
    payload_sha256: str | None = None
    release_idempotency_key: str | None = None
    idempotent_replay: bool = False
    recovered_stale_lock: bool = False
    attempts: int = 0
    cost_usd: float = 0.0
    validated_patch: dict[str, Any] | None = None
    rejection_codes: list[str] = field(default_factory=list)
    crn_before: dict[str, Any] | None = None
    crn_after: dict[str, Any] | None = None
    crn_multi_policy: dict[str, Any] | None = None
    crn_gate_verdict: dict[str, Any] | None = None
    candidate_release_id: str | None = None
    candidate_manifest_sha256: str | None = None
    candidate_bundle_sha256: str | None = None
    release_adapter_verified: bool = False
    executed_inside_ue5: bool = False
    ue5_editor_process_verified: bool = False
    ue5_verification_layers: dict[str, str] = field(
        default_factory=lambda: {
            "layer_a_python_read": "NOT_RUN",
            "layer_b_sha256_integrity": "NOT_RUN",
            "layer_c_ue5_python_plugin": "NOT_RUN",
            "layer_d_ue5_runtime_content": "NOT_RUN",
            "layer_e_gui_pie": "NOT_RUN",
            "layer_f_packaged_build": "NOT_RUN",
        }
    )
    ue5_loader_verified: bool = False  # DEPRECATED alias: maps strictly to offline release_adapter_verified (Layers A+B only)
    ue5_loader_error: str | None = None
    rollback_verified: bool = False
    trace_path: str | None = None
    trace_write_error: str | None = None
    billing_mode: str = BillingMode.SIMULATED.value
    error_detail: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReconciliationResult:
    request_id: str
    previous_status: str
    new_status: str
    outcome: str  # RECONCILED_SUCCEEDED | RECONCILED_FAILED | RECONCILIATION_INCONCLUSIVE
    operator: str
    notes: str
    evidence: dict[str, Any]
    reconciled_at_utc: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class UnifiedBalanceClosedLoop:
    """Single Harness-governed execution spine backed by authoritative SQLite WAL state store."""

    BASELINE_RELEASE_ID = "rel_sandbox_baseline_v0"

    def __init__(
        self,
        *,
        work_dir: Path = DEFAULT_OUTPUT_DIR,
        provider: BalanceLLMProvider | None = None,
        source_snapshot_dir: Path = SOURCE_BASELINE_SNAPSHOT,
        max_task_cost_usd: float = 0.50,
        global_budget_limit_usd: float = 5.0,
        global_scope_key: str = "global:default",
        max_completion_tokens: int = 2048,
        billing_mode: str | None = None,
        lock_stale_ttl_seconds: float = 300.0,
        lease_ttl_seconds: float = 180.0,
        workspace_root: Path = REPO_ROOT,
        release_manager_factory: ReleaseManagerFactoryFn | None = None,
        process_probe: ProcessProbeFn | None = None,
        crn_eval_tier: str = "fast_sanity",
    ) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.sandbox_releases_root = self.work_dir / "sandbox_releases"
        self.trace_dir = self.work_dir / "traces"
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.state_db_path = self.work_dir / "unified_loop_state.sqlite3"
        self.hitl_ckpt_path = self.work_dir / "hitl_checkpoint.json"

        self.source_snapshot_dir = Path(source_snapshot_dir).resolve()
        self.provider: BalanceLLMProvider = provider or FakeDeterministicBalanceProvider()
        self.billing_mode: str = (
            BillingMode(billing_mode).value
            if billing_mode is not None
            else (
                BillingMode.REAL_CLOUD.value
                if self.provider.provider_mode == "real_llm"
                else BillingMode.SIMULATED.value
            )
        )
        self.max_completion_tokens = int(max_completion_tokens)
        self.global_scope_key = str(global_scope_key)
        self.global_budget_limit_usd = float(global_budget_limit_usd)
        self.state_store = SQLiteHarnessStateStore(self.state_db_path)
        self.router = ThreeTierModelRouter(
            max_task_cost_usd=max_task_cost_usd,
            state_store=self.state_store,
            global_budget_limit_usd=self.global_budget_limit_usd,
            global_scope_key=self.global_scope_key,
            default_max_completion_tokens=self.max_completion_tokens,
        )
        self.security = SecurityGuard(workspace_root=workspace_root)
        self.hitl = HITLGateController(checkpoint_path=self.hitl_ckpt_path, state_store=self.state_store)
        official_ptr = REPO_ROOT / "data" / "releases" / "active_release.json"
        self.write_guard = ControlledWriteGuard(
            allowed_roots=[self.work_dir],
            forbidden_paths=[REPO_ROOT / "data" / "releases"],
            protected_files=[official_ptr] if official_ptr.is_file() else [],
        )
        self.lock_stale_ttl_seconds = float(lock_stale_ttl_seconds)
        self.lease_ttl_seconds = float(lease_ttl_seconds)
        self._release_manager_factory: ReleaseManagerFactoryFn = (
            release_manager_factory or (lambda root: ContentReleaseManager(root))
        )
        self._process_probe: ProcessProbeFn = process_probe or conservative_probe_process
        self.crn_eval_tier: str = str(crn_eval_tier)
        self._multi_policy_crn_override: Callable[..., dict[str, Any]] | None = None

        self._ensure_sandbox_baseline()

    @staticmethod
    def _compute_payload_sha(req: BalanceLoopRequest) -> str:
        return compute_request_payload_sha256(req.canonical_payload())

    def _invoke_provider(
        self,
        messages: list[dict[str, str]],
        attempt: int,
        *,
        max_tokens: int,
    ) -> dict[str, Any]:
        sig = inspect.signature(self.provider.generate)
        if "max_tokens" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            return self.provider.generate(messages, attempt, max_tokens=max_tokens)
        return self.provider.generate(messages, attempt)

    @staticmethod
    def _classify_provider_error(exc: Exception) -> tuple[bool, int | None, str]:
        """Classify provider error: returns (is_deterministic_non_billing, http_status, error_code)."""
        if isinstance(exc, ProviderClientNonBillingError):
            return (True, exc.http_status, exc.error_code)
        if isinstance(exc, httpx.HTTPStatusError):
            code = int(exc.response.status_code) if exc.response is not None else None
            if code in {401, 403, 429}:
                return (True, code, f"HTTP_{code}_NON_BILLING")
            return (False, code, f"HTTP_{code or 'ERR'}_BILLING_UNKNOWN")
        if isinstance(exc, RuntimeError) and "not configured" in str(exc).lower():
            return (True, None, "MISSING_API_CREDENTIALS")
        if isinstance(exc, TimeoutError):
            return (False, None, "PROVIDER_TIMEOUT")
        if isinstance(exc, (ConnectionError, httpx.TransportError)):
            return (False, None, "PROVIDER_TRANSPORT_ERROR")
        return (False, None, f"PROVIDER_UNKNOWN_ERROR:{type(exc).__name__}")

    @staticmethod
    def _extract_valid_usage(llm_resp: dict[str, Any]) -> tuple[int, int] | None:
        if not isinstance(llm_resp, dict):
            return None
        pt = llm_resp.get("prompt_tokens")
        ct = llm_resp.get("completion_tokens")
        if (
            pt is None
            or ct is None
            or isinstance(pt, bool)
            or isinstance(ct, bool)
            or not isinstance(pt, int)
            or not isinstance(ct, int)
            or pt < 0
            or ct < 0
        ):
            return None
        return (pt, ct)

    def _write_trace_safe(
        self,
        result: BalanceLoopResult,
        *,
        fault_injector: FaultInjectorFn | None = None,
    ) -> Path | None:
        """C-01 Fix: Write Trace AFTER SQLite authoritative commit; isolate non-fatal OSError."""
        tpath = self.trace_dir / f"unified_run_{result.run_id}.json"
        result.trace_path = str(tpath)
        payload = {
            "schema_version": "aegisforge-unified-trace-v1",
            "recorded_at_utc": _utc_iso(),
            "trace_path": str(tpath),
            "request_id": result.request_id,
            "run_id": result.run_id,
            "candidate_release_id": result.candidate_release_id,
            "release_idempotency_key": result.release_idempotency_key,
            "hitl_metrics": self.hitl.compute_metrics(),
            "hitl_audit_tail": self.hitl.get_audit_log()[-10:],
            "state_audit_tail": self.state_store.get_audit_entries(result.request_id)[-15:],
            "budget_reservations": self.state_store.list_budget_reservations(result.request_id),
            "budget_scope_summary": {
                "task": self.state_store.get_scope_budget_summary(f"task:{result.request_id}", self.billing_mode),
                "global": self.state_store.get_scope_budget_summary(self.global_scope_key, self.billing_mode),
            },
            "result": result.to_dict(),
        }
        try:
            self._fire_fault(fault_injector, "before_trace_write_io_error", {"trace_path": str(tpath), "request_id": result.request_id})
            self.write_guard.write_json_atomic(tpath, payload)
            return tpath
        except OSError as exc:
            result.trace_write_error = str(exc)
            result.trace_path = None
            return None

    def _new_release_manager(self) -> ContentReleaseManager:
        return self._release_manager_factory(self.sandbox_releases_root)

    def _ensure_sandbox_baseline(self) -> None:
        """Seed isolated sandbox releases root so we NEVER touch repo `data/releases/active_release.json`."""
        mgr = self._new_release_manager()
        if mgr.get_active_pointer() is not None:
            return
        mgr.create_draft_release(
            release_id=self.BASELINE_RELEASE_ID,
            content_version="3.1.0-sandbox-baseline",
            source_dir=self.source_snapshot_dir,
            source_version="unified-loop-baseline-seed",
            change_summary="Isolated sandbox baseline cloned from verified Phase 15 candidate.",
            actor="unified-balance-loop",
        )
        mgr.validate_release(self.BASELINE_RELEASE_ID, actor="unified-balance-loop")
        mgr.approve_release(self.BASELINE_RELEASE_ID, approved_by="sandbox-seed", reason="Initial baseline seed")
        mgr.publish_release(self.BASELINE_RELEASE_ID, actor="unified-balance-loop", reason="Seed isolated sandbox baseline")

    def _write_trace(self, result: BalanceLoopResult) -> Path:
        tpath = self.trace_dir / f"unified_run_{result.run_id}.json"
        # Set trace_path BEFORE serializing so JSON contains the true path
        result.trace_path = str(tpath)
        payload = {
            "schema_version": "aegisforge-unified-trace-v1",
            "recorded_at_utc": _utc_iso(),
            "hitl_metrics": self.hitl.compute_metrics(),
            "hitl_audit_tail": self.hitl.get_audit_log()[-10:],
            "state_audit_tail": self.state_store.get_audit_entries(result.request_id)[-15:],
            "result": result.to_dict(),
        }
        atomic_write_json_file(tpath, payload)
        return tpath

    @staticmethod
    def _fire_fault(fault_injector: FaultInjectorFn | None, point: str, context: dict[str, Any]) -> None:
        if fault_injector is not None:
            fault_injector(point, context)

    def _replay_from_row(self, row: dict[str, Any]) -> BalanceLoopResult:
        raw_res = row.get("result_json")
        if raw_res:
            data = json.loads(raw_res)
            replay = BalanceLoopResult(**data)
        else:
            replay = BalanceLoopResult(
                run_id=str(row.get("execution_id") or f"replay_{row['request_id']}"),
                request_id=row["request_id"],
                status="IDEMPOTENT_REPLAY",
                provider_mode=self.provider.provider_mode,
                model_name=self.provider.model_name,
                request_state=row["status"],
                payload_sha256=row.get("payload_sha256"),
                release_idempotency_key=row.get("release_idempotency_key"),
                candidate_release_id=row.get("candidate_release_id"),
            )
        replay.request_state = row["status"]
        replay.idempotent_replay = True
        replay.status = "IDEMPOTENT_REPLAY"
        return replay

    def _verify_published_release_on_disk(
        self,
        *,
        candidate_release_id: str,
        expected_bundle_sha256: str,
        release_idempotency_key: str,
    ) -> dict[str, Any]:
        """Verify physical release artifacts on disk (active pointer, manifest, bundle SHA-256, audit log)."""
        evidence: dict[str, Any] = {
            "candidate_release_id": candidate_release_id,
            "expected_bundle_sha256": expected_bundle_sha256,
            "release_idempotency_key": release_idempotency_key,
            "pointer_readable": False,
            "active_release_id": None,
            "pointer_matches_candidate": False,
            "snapshot_dir_exists": False,
            "manifest_readable": False,
            "manifest_status": None,
            "manifest_validation_status": None,
            "manifest_sha256_verified": False,
            "bundle_sha256_verified": False,
            "audit_log_readable": False,
            "audit_publish_verified": False,
            "audit_publish_entries_for_key": 0,
            "conflicts": [],
        }

        ptr_path = self.sandbox_releases_root / "active_release.json"
        ptr_data: dict[str, Any] | None = None
        if ptr_path.is_file():
            try:
                parsed = json.loads(ptr_path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    ptr_data = parsed
                    evidence["pointer_readable"] = True
                    evidence["active_release_id"] = parsed.get("active_release_id")
                    evidence["pointer_matches_candidate"] = parsed.get("active_release_id") == candidate_release_id
                else:
                    evidence["conflicts"].append("active_release.json is not a JSON object")
            except Exception as exc:
                evidence["conflicts"].append(f"Corrupted active_release.json: {exc}")
        else:
            evidence["conflicts"].append("Missing active_release.json")

        snap_dir = self.sandbox_releases_root / "snapshots" / candidate_release_id
        manifest_path = snap_dir / "manifest.json"
        if snap_dir.is_dir():
            evidence["snapshot_dir_exists"] = True
        if manifest_path.is_file():
            try:
                m_bytes = manifest_path.read_bytes()
                actual_manifest_sha = hashlib.sha256(m_bytes).hexdigest()
                m_data = json.loads(m_bytes.decode("utf-8"))
                evidence["manifest_readable"] = True
                evidence["manifest_status"] = m_data.get("release_status")
                evidence["manifest_validation_status"] = m_data.get("validation_status")
                evidence["actual_manifest_sha256"] = actual_manifest_sha
                if ptr_data is not None and evidence["pointer_matches_candidate"]:
                    if ptr_data.get("manifest_sha256") == actual_manifest_sha:
                        evidence["manifest_sha256_verified"] = True
                    else:
                        evidence["conflicts"].append("Pointer manifest_sha256 does not match manifest.json")
                    if ptr_data.get("bundle_sha256") != expected_bundle_sha256:
                        evidence["conflicts"].append("Pointer bundle_sha256 conflicts with expected_bundle_sha256")

                # Recompute canonical bundle SHA-256 directly from entity files on disk
                cards_f = snap_dir / "card_catalog.json"
                bestiary_f = snap_dir / "liaozhai_bestiary.json"
                events_f = snap_dir / "liaozhai_events.json"
                if cards_f.is_file() and bestiary_f.is_file() and events_f.is_file():
                    recomputed_bundle = compute_canonical_bundle_sha256(
                        cards=json.loads(cards_f.read_text(encoding="utf-8")),
                        bestiary=json.loads(bestiary_f.read_text(encoding="utf-8")),
                        events=json.loads(events_f.read_text(encoding="utf-8")),
                        schema_version=str(m_data.get("schema_version") or "liaozhai-game-data-v1"),
                    )
                    evidence["recomputed_bundle_sha256"] = recomputed_bundle
                    if (
                        recomputed_bundle == expected_bundle_sha256
                        and m_data.get("bundle_sha256") == expected_bundle_sha256
                        and (ptr_data is None or not evidence["pointer_matches_candidate"] or ptr_data.get("bundle_sha256") == expected_bundle_sha256)
                    ):
                        evidence["bundle_sha256_verified"] = True
                    else:
                        evidence["conflicts"].append("Bundle SHA-256 mismatch between files, manifest, pointer, or expected hash")
                else:
                    evidence["conflicts"].append("Snapshot directory missing required entity JSON files")
            except Exception as exc:
                evidence["conflicts"].append(f"Failed verifying manifest/snapshot: {exc}")

        audit_path = self.sandbox_releases_root / "release_audit.jsonl"
        if audit_path.is_file():
            try:
                lines = [ln for ln in audit_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
                parsed_entries = [json.loads(ln) for ln in lines]
                evidence["audit_log_readable"] = True
                matching_publishes = [
                    e for e in parsed_entries
                    if e.get("action") == "PUBLISH"
                    and e.get("status") == "PUBLISHED"
                    and e.get("release_id") == candidate_release_id
                    and isinstance(e.get("details"), dict)
                    and release_idempotency_key in str(e["details"].get("reason", ""))
                    and e["details"].get("bundle_sha256") == expected_bundle_sha256
                ]
                any_publish_for_cand = [
                    e for e in parsed_entries
                    if e.get("action") == "PUBLISH"
                    and e.get("status") == "PUBLISHED"
                    and e.get("release_id") == candidate_release_id
                ]
                evidence["audit_publish_entries_for_key"] = len(matching_publishes)
                evidence["audit_any_publish_for_candidate"] = len(any_publish_for_cand)
                if len(matching_publishes) >= 1:
                    evidence["audit_publish_verified"] = True
            except Exception as exc:
                evidence["conflicts"].append(f"Corrupted release_audit.jsonl: {exc}")
        else:
            evidence["conflicts"].append("Missing release_audit.jsonl")

        return evidence

    def execute(
        self,
        req: BalanceLoopRequest,
        *,
        approval_callback: Callable[[str, str, dict[str, Any]], tuple[str, str, str]] | None = None,
        inject_crash_after_approval: bool = False,
        inject_publish_hook: Callable[[Path], None] | None = None,
        fault_injector: FaultInjectorFn | None = None,
        allow_retry_failed: bool = False,
    ) -> BalanceLoopResult:
        """Execute the Phase 1 reliability-hardened balance closed loop.

        `approval_callback(task_id, gate_name, summary_payload)` returns `(decision, reviewer, notes)`
        where `decision` is `"APPROVE"`, `"REJECT"`, or `"DEFER"`. If omitted, gates remain
        `PENDING_APPROVAL` and execution fails closed (`BLOCKED_HITL`).
        """
        payload_sha = compute_request_payload_sha256(req.canonical_payload())
        run_id = f"ubl_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        owner_pid = os.getpid()
        owner_create_time = get_process_creation_time(owner_pid)

        # 1. Atomic SQLite admission, payload conflict check, active-lease guard & dead-owner detection
        admission = self.state_store.admit_or_raise(
            request_id=req.request_id,
            payload_sha256=payload_sha,
            execution_id=run_id,
            owner_pid=owner_pid,
            owner_create_time=owner_create_time,
            lease_ttl_seconds=self.lease_ttl_seconds,
            process_probe=self._process_probe,
            allow_retry_failed=allow_retry_failed,
        )
        if admission["action"] == "REPLAY":
            return self._replay_from_row(admission["row"])

        result = BalanceLoopResult(
            run_id=run_id,
            request_id=req.request_id,
            status="RUNNING",
            request_state=admission["status"],
            payload_sha256=payload_sha,
            provider_mode=self.provider.provider_mode,
            model_name=self.provider.model_name,
            billing_mode=self.billing_mode,
        )
        result.steps.append({
            "step": "state_store_admit",
            "ok": True,
            "request_state": admission["status"],
            "owner_pid": owner_pid,
        })

        # Track whether execution holds an unsettled budget reservation or entered publish IN_PROGRESS
        entered_publish_in_progress = False
        unsettled_budget_reservation = False
        try:
            # 2. Load current active baseline in sandbox
            mgr = self._new_release_manager()
            active_ptr = mgr.get_active_pointer()
            assert active_ptr is not None
            base_release_id = active_ptr.active_release_id
            base_dir = self.sandbox_releases_root / "snapshots" / base_release_id

            rbw = ReadBeforeWriteSnapshot()
            rbw.capture_before_write(base_dir / "card_catalog.json")
            rbw.capture_before_write(base_dir / "liaozhai_bestiary.json")
            rbw.capture_before_write(base_dir / "liaozhai_events.json")

            base_cards = json.loads((base_dir / "card_catalog.json").read_text(encoding="utf-8"))
            base_bestiary = json.loads((base_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
            base_events = json.loads((base_dir / "liaozhai_events.json").read_text(encoding="utf-8"))
            cards_by_id = {c["card_id"]: c for c in base_cards}
            waves = base_bestiary["waves"]
            validator = BalancePatchValidator(cards_by_id, waves)

            result.steps.append({
                "step": "read_before_write_snapshot",
                "ok": True,
                "base_release_id": base_release_id,
                "snapshots_captured": len(rbw.dump_manifest()),
            })

            # 3. Balance Agent Proposal + Router Budget + Security Guard + Bounded Reflexion
            messages: list[dict[str, str]] = [
                {
                    "role": "system",
                    "content": "Propose one bounded BalancePatchProposal JSON object for Liaozhai WuXing Sword Forge.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "request_id": req.request_id,
                            "designer_intent": req.designer_intent,
                            "telemetry_summary": req.telemetry_summary,
                            "base_release_id": base_release_id,
                        },
                        ensure_ascii=False,
                    ),
                },
            ]

            validated_proposal: BalancePatchProposal | None = None
            consecutive_failures = 0

            for attempt in range(1, req.max_attempts + 1):
                result.attempts = attempt
                tier_spec = (
                    self.router.route(
                        role="DesignBalanceAgent",
                        step_kind="balance_reasoning",
                        consecutive_failures=consecutive_failures,
                    )
                    if req.tier_override is None
                    else self.router.route(
                        role="DesignBalanceAgent",
                        step_kind="balance_reasoning",
                        manual_escalate=(req.tier_override == "L3_FLAGSHIP"),
                    )
                )
                chosen_tier = req.tier_override or tier_spec.tier
                estimated_in = self.router.estimate_prompt_tokens(messages)
                max_out = self.max_completion_tokens

                # C-05: Refresh execution lease before slow external call (when not in short-TTL test mode)
                if self.lease_ttl_seconds >= 1.0:
                    prov_timeout = float(getattr(self.provider, "timeout_sec", 60.0))
                    self.state_store.extend_lease(
                        req.request_id,
                        run_id,
                        max(self.lease_ttl_seconds, prov_timeout * 2.0 + 30.0),
                    )

                # Phase 2 (RT-03): ATOMIC PRE-CALL BUDGET RESERVATION BEFORE PROVIDER CALL!
                try:
                    reservation = self.router.reserve_before_call(
                        request_id=req.request_id,
                        execution_id=run_id,
                        attempt=attempt,
                        tier=chosen_tier,
                        provider=self.provider.provider_mode,
                        model=self.provider.model_name,
                        billing_mode=self.billing_mode,
                        estimated_prompt_tokens=estimated_in,
                        max_completion_tokens=max_out,
                    )
                    unsettled_budget_reservation = True
                except BudgetExceededError as exc:
                    result.status = "FAILED_BUDGET"
                    result.request_state = RequestState.TERMINAL_FAILURE.value
                    result.error_detail = str(exc)
                    result.rejection_codes.append("BUDGET_CIRCUIT_BREAKER")
                    result.steps.append({"step": f"budget_reserve_{attempt}", "ok": False, "error": str(exc)})
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.TERMINAL_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=str(exc),
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=str(exc),
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

                res_id = str(reservation["reservation_id"])
                self._fire_fault(
                    fault_injector,
                    "after_budget_reserve_before_provider_call",
                    {"request_id": req.request_id, "reservation_id": res_id, "attempt": attempt},
                )

                try:
                    self._fire_fault(
                        fault_injector,
                        "during_provider_call_timeout_or_reset",
                        {"request_id": req.request_id, "reservation_id": res_id, "attempt": attempt},
                    )
                    llm_resp = self._invoke_provider(messages, attempt, max_tokens=max_out)
                except Exception as exc:
                    is_non_billing, http_code, err_code = self._classify_provider_error(exc)
                    if is_non_billing:
                        self.router.release_call(
                            res_id,
                            error_code=err_code,
                            error_detail=str(exc),
                            http_status=http_code,
                            actor=f"exec:{run_id}",
                        )
                    else:
                        self.router.mark_call_billing_unknown(
                            res_id,
                            error_code=err_code,
                            error_detail=str(exc),
                            http_status=http_code,
                            usage_source="UNAVAILABLE",
                            actor=f"exec:{run_id}",
                        )
                    unsettled_budget_reservation = False
                    result.status = "FAILED_LLM"
                    result.request_state = RequestState.RETRYABLE_FAILURE.value
                    result.error_detail = f"Provider failed on attempt {attempt}: {exc}"
                    result.rejection_codes.append("LLM_PROVIDER_ERROR")
                    result.steps.append({
                        "step": f"llm_attempt_{attempt}",
                        "ok": False,
                        "error": str(exc),
                        "budget_action": "RELEASED" if is_non_billing else "BILLING_UNKNOWN_HELD",
                    })
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.RETRYABLE_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=result.error_detail,
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=result.error_detail,
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

                self._fire_fault(
                    fault_injector,
                    "after_provider_response_before_settle_commit",
                    {"request_id": req.request_id, "reservation_id": res_id, "attempt": attempt},
                )

                usage_pair = self._extract_valid_usage(llm_resp)
                if usage_pair is None:
                    self.router.mark_call_billing_unknown(
                        res_id,
                        error_code="MISSING_PROVIDER_USAGE",
                        error_detail="Provider response missing valid integer prompt_tokens/completion_tokens",
                        usage_source="UNAVAILABLE",
                        actor=f"exec:{run_id}",
                    )
                    unsettled_budget_reservation = False
                    result.status = "FAILED_BUDGET_UNKNOWN"
                    result.request_state = RequestState.RETRYABLE_FAILURE.value
                    result.error_detail = "Missing valid provider usage; reservation frozen as BILLING_UNKNOWN_HELD."
                    result.rejection_codes.append("MISSING_PROVIDER_USAGE")
                    result.steps.append({"step": f"budget_settle_{attempt}", "ok": False, "code": "MISSING_PROVIDER_USAGE"})
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.RETRYABLE_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=result.error_detail,
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=result.error_detail,
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

                p_tok, c_tok = usage_pair
                settled = self.router.settle_call(
                    res_id,
                    tier=chosen_tier,
                    actual_prompt_tokens=p_tok,
                    actual_completion_tokens=c_tok,
                    usage_source="PROVIDER_USAGE",
                    actor=f"exec:{run_id}",
                )
                unsettled_budget_reservation = False
                result.cost_usd = round(float(settled["task_committed_usd"]), 6)

                # If truthful actual_usd settlement caused task/global budget overrun, stop immediately!
                if (
                    float(settled["task_committed_usd"]) > self.router.max_task_cost_usd + 1e-12
                    or float(settled["global_committed_usd"]) > self.global_budget_limit_usd + 1e-12
                ):
                    result.status = "FAILED_BUDGET"
                    result.request_state = RequestState.TERMINAL_FAILURE.value
                    result.error_detail = (
                        f"BUDGET_OVERRUN_EXCEEDED_LIMIT: task_committed=${float(settled['task_committed_usd']):.6f} "
                        f"(limit=${self.router.max_task_cost_usd:.2f}), global_committed=${float(settled['global_committed_usd']):.6f}"
                    )
                    result.rejection_codes.append("BUDGET_CIRCUIT_BREAKER")
                    result.steps.append({"step": f"budget_overrun_{attempt}", "ok": False, "error": result.error_detail})
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.TERMINAL_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=result.error_detail,
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=result.error_detail,
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

                raw_text = str(llm_resp.get("content", ""))

                sec_out = self.security.check_output_for_secrets(raw_text)
                if not sec_out.allowed:
                    result.status = "FAILED_SECURITY"
                    result.request_state = RequestState.TERMINAL_FAILURE.value
                    result.error_detail = sec_out.reason
                    result.rejection_codes.append(sec_out.code)
                    result.steps.append({"step": f"security_scan_{attempt}", "ok": False, "code": sec_out.code})
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.TERMINAL_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=sec_out.reason,
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=sec_out.reason,
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

                parsed = _extract_json_object(raw_text)
                if parsed is None:
                    consecutive_failures += 1
                    result.rejection_codes.append("REJECTED_INVALID_JSON")
                    result.steps.append({"step": f"validate_attempt_{attempt}", "ok": False, "code": "REJECTED_INVALID_JSON"})
                    messages.append({"role": "assistant", "content": raw_text})
                    messages.append({"role": "user", "content": "[Reflexion] REJECTED_INVALID_JSON: return strictly one JSON object."})
                    continue

                prop = BalancePatchProposal(
                    patch_id=str(parsed.get("patch_id", f"UBL-{attempt}")),
                    base_release_id=base_release_id,
                    target_entity=str(parsed.get("target_entity", "")),
                    target_parameter=str(parsed.get("target_parameter", "")),
                    old_value=parsed.get("old_value"),
                    proposed_value=parsed.get("proposed_value"),
                    reason=str(parsed.get("reason", "")),
                    evidence=parsed.get("evidence") if isinstance(parsed.get("evidence"), dict) else {},
                    expected_effect=str(parsed.get("expected_effect", "")),
                    regression_risk=str(parsed.get("regression_risk", "")),
                )
                val_res = validator.validate(prop)
                if val_res.validation_status == "VALIDATED":
                    validated_proposal = val_res
                    result.validated_patch = asdict(val_res)
                    result.steps.append({
                        "step": f"validate_attempt_{attempt}",
                        "ok": True,
                        "patch_id": val_res.patch_id,
                        "target": f"{val_res.target_entity}.{val_res.target_parameter}={val_res.proposed_value}",
                    })
                    break

                consecutive_failures += 1
                result.rejection_codes.append(val_res.validation_status)
                result.steps.append({
                    "step": f"validate_attempt_{attempt}",
                    "ok": False,
                    "code": val_res.validation_status,
                    "detail": val_res.rejection_detail,
                })
                messages.append({"role": "assistant", "content": raw_text})
                messages.append({
                    "role": "user",
                    "content": f"[Reflexion] {val_res.validation_status}: {val_res.rejection_detail}",
                })

            if validated_proposal is None:
                result.status = "FAILED_VALIDATION"
                result.request_state = RequestState.TERMINAL_FAILURE.value
                result.error_detail = f"Failed validation after {req.max_attempts} attempts: {result.rejection_codes}"
                self.state_store.transition_request(
                    req.request_id,
                    RequestState.TERMINAL_FAILURE,
                    actor=f"exec:{run_id}",
                    reason=result.error_detail,
                    result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                    error_detail=result.error_detail,
                    release_lease=True,
                    execution_id=run_id,
                )
                self._write_trace_safe(result, fault_injector=fault_injector)
                return result

            # 4. Apply validated patch in-memory, compute canonical bundle SHA-256 & run CRN
            cand_cards = copy.deepcopy(base_cards)
            cand_bestiary = copy.deepcopy(base_bestiary)
            cand_events = copy.deepcopy(base_events)
            if validated_proposal.target_entity.startswith("card:"):
                cid = validated_proposal.target_entity.split(":", 1)[1]
                for c in cand_cards:
                    if c["card_id"] == cid:
                        c[validated_proposal.target_parameter] = validated_proposal.proposed_value
                        break
            elif validated_proposal.target_entity.startswith("enemy:"):
                _, w_str, ename = validated_proposal.target_entity.split(":", 2)
                w_idx = int(w_str.replace("wave", ""))
                for e in cand_bestiary["waves"][w_idx]["enemies"]:
                    if e["name"] == ename:
                        e[validated_proposal.target_parameter] = validated_proposal.proposed_value
                        break

            CanonicalGameDataBundle.model_validate(
                {"cards": cand_cards, "bestiary": cand_bestiary, "events": cand_events}
            )
            expected_bundle_sha = compute_canonical_bundle_sha256(
                cards=cand_cards,
                bestiary=cand_bestiary,
                events=cand_events,
                schema_version="liaozhai-game-data-v1",
            )

            # Deterministic release_idempotency_key & collision-free candidate_release_id (Section 5.1 & 5.2)
            canonical_patch_spec = {
                "target_entity": validated_proposal.target_entity,
                "target_parameter": validated_proposal.target_parameter,
                "old_value": validated_proposal.old_value,
                "proposed_value": validated_proposal.proposed_value,
            }
            release_idem_key = compute_release_idempotency_key(
                request_id=req.request_id,
                base_release_id=base_release_id,
                canonical_patch=canonical_patch_spec,
            )
            cand_release_id = req.candidate_release_id or derive_candidate_release_id(req.request_id, release_idem_key)
            result.release_idempotency_key = release_idem_key

            crn_before = run_paired_crn_kernel_eval(base_cards, base_bestiary["waves"], num_seeds=req.crn_seeds)
            crn_after = run_paired_crn_kernel_eval(cand_cards, cand_bestiary["waves"], num_seeds=req.crn_seeds)
            result.crn_before = crn_before
            result.crn_after = crn_after
            result.steps.append({
                "step": "paired_crn_kernel_eval",
                "eval_tier": "FAST_SANITY_EVAL",
                "ok": True,
                "win_rate_delta": round(crn_after["win_rate"] - crn_before["win_rate"], 4),
                "hp_ratio_delta": round(crn_after["avg_end_hp_ratio"] - crn_before["avg_end_hp_ratio"], 4),
            })

            # RT-07: Authoritative Multi-Policy Paired CRN Regression Gate (when enabled via fast_gate / full_crn)
            if self.crn_eval_tier in {"fast_gate", "full_crn"} or self._multi_policy_crn_override is not None:
                if self._multi_policy_crn_override is not None:
                    mp_crn = self._multi_policy_crn_override(
                        base_cards=base_cards,
                        base_bestiary=base_bestiary,
                        base_events=base_events,
                        cand_cards=cand_cards,
                        cand_bestiary=cand_bestiary,
                        cand_events=cand_events,
                    )
                else:
                    mp_crn = run_multi_policy_crn_eval(
                        base_cards=base_cards,
                        base_bestiary=base_bestiary,
                        base_events=base_events,
                        cand_cards=cand_cards,
                        cand_bestiary=cand_bestiary,
                        cand_events=cand_events,
                        eval_tier=self.crn_eval_tier,
                        n_seeds=req.crn_seeds,
                        work_dir=self.trace_dir,
                        baseline_release_id=base_release_id,
                        candidate_release_id=cand_release_id,
                    )
                verdict = evaluate_crn_regression_gate(mp_crn)
                result.crn_multi_policy = {
                    "eval_tier": mp_crn.get("eval_tier"),
                    "seed_set_hash": mp_crn.get("seed_set_hash"),
                    "n_seeds": mp_crn.get("n_seeds"),
                    "paired_deltas": mp_crn.get("paired_deltas"),
                }
                result.crn_gate_verdict = verdict
                result.steps.append({
                    "step": "multi_policy_crn_regression_gate",
                    "ok": bool(verdict["passed"]),
                    "status": verdict["status"],
                    "reasons": verdict["reasons"],
                })
                if not verdict["passed"]:
                    result.status = "CRN_REGRESSION_BLOCKED"
                    result.request_state = RequestState.TERMINAL_FAILURE.value
                    result.error_detail = f"CRN_REGRESSION_BLOCKED: {'; '.join(verdict['reasons'])}"
                    result.rejection_codes.append("CRN_REGRESSION_BLOCKED")
                    self.state_store.transition_request(
                        req.request_id,
                        RequestState.TERMINAL_FAILURE,
                        actor=f"exec:{run_id}",
                        reason=result.error_detail,
                        result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                        error_detail=result.error_detail,
                        release_lease=True,
                        execution_id=run_id,
                    )
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

            # 5. Advance Request -> PENDING_APPROVAL and run HITL Hard Gates (GATE_2 & GATE_3)
            cur_req_row = self.state_store.get_request(req.request_id)
            if cur_req_row and cur_req_row["status"] == RequestState.RECEIVED.value:
                self.state_store.transition_request(
                    req.request_id,
                    RequestState.PENDING_APPROVAL,
                    actor=f"exec:{run_id}",
                    reason="Patch validated and evaluated; awaiting HITL gates",
                )
            result.request_state = RequestState.PENDING_APPROVAL.value

            gate_payload = {
                "patch": asdict(validated_proposal),
                "crn_before": crn_before,
                "crn_after": crn_after,
                "candidate_release_id": cand_release_id,
                "release_idempotency_key": release_idem_key,
            }
            for gate_name in (GATE_2_BRANCH_MERGE, GATE_3_RELEASE_PUBLISH):
                existing_gate = self.hitl.get_gate_record(req.request_id, gate_name)
                if existing_gate is None or existing_gate.get("status") not in {"APPROVED"}:
                    self.hitl.request_gate(
                        req.request_id,
                        gate_name,
                        summary=f"Balance patch {validated_proposal.patch_id} ({validated_proposal.target_entity})",
                        payload=gate_payload,
                    )
                    if approval_callback is not None:
                        decision, reviewer, notes = approval_callback(req.request_id, gate_name, gate_payload)
                        if decision == "APPROVE":
                            self.hitl.approve(req.request_id, gate_name, reviewer=reviewer, notes=notes)
                        elif decision == "REJECT":
                            self.hitl.reject_for_rework(req.request_id, gate_name, reviewer=reviewer, reason=notes)
                            result.status = "REJECTED_HITL"
                            result.request_state = RequestState.TERMINAL_FAILURE.value
                            result.error_detail = f"Gate {gate_name} rejected by {reviewer}: {notes}"
                            result.steps.append({"step": f"hitl_{gate_name}", "ok": False, "decision": "REJECT", "reviewer": reviewer})
                            self.state_store.transition_request(
                                req.request_id,
                                RequestState.TERMINAL_FAILURE,
                                actor=reviewer,
                                reason=result.error_detail,
                                result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                                error_detail=result.error_detail,
                                release_lease=True,
                                execution_id=run_id,
                            )
                            self._write_trace_safe(result, fault_injector=fault_injector)
                            return result
                try:
                    self.hitl.require_approved(req.request_id, gate_name)
                    result.steps.append({"step": f"hitl_{gate_name}", "ok": True, "decision": "APPROVED"})
                except (ReconciliationRequiredError, ExecutionInProgressError):
                    raise
                except ApprovalRequiredError as exc:
                    result.status = "BLOCKED_HITL"
                    result.request_state = RequestState.PENDING_APPROVAL.value
                    result.error_detail = str(exc)
                    result.steps.append({"step": f"hitl_{gate_name}", "ok": False, "error": str(exc)})
                    self.state_store.release_lease(req.request_id, run_id)
                    self._write_trace_safe(result, fault_injector=fault_injector)
                    return result

            # Both HITL gates approved -> advance Request to APPROVED
            cur_req_row = self.state_store.get_request(req.request_id)
            if cur_req_row and cur_req_row["status"] == RequestState.PENDING_APPROVAL.value:
                self.state_store.transition_request(
                    req.request_id,
                    RequestState.APPROVED,
                    actor="hitl-gates",
                    reason="GATE_2_BRANCH_MERGE and GATE_3_RELEASE_PUBLISH approved",
                )
            result.request_state = RequestState.APPROVED.value

            # 6. Section 5.3: Pre-Publish Atomic Intent Persistence BEFORE publish_release()
            fault_ctx = {
                "request_id": req.request_id,
                "execution_id": run_id,
                "candidate_release_id": cand_release_id,
                "release_idempotency_key": release_idem_key,
                "expected_bundle_sha256": expected_bundle_sha,
            }
            self._fire_fault(fault_injector, "before_publish_intent_commit", fault_ctx)

            self.state_store.commit_publish_intent(
                request_id=req.request_id,
                execution_id=run_id,
                owner_pid=owner_pid,
                owner_create_time=owner_create_time,
                lease_ttl_seconds=self.lease_ttl_seconds,
                base_release_id=base_release_id,
                candidate_release_id=cand_release_id,
                release_idempotency_key=release_idem_key,
                expected_bundle_sha256=expected_bundle_sha,
            )
            entered_publish_in_progress = True
            result.request_state = RequestState.IN_PROGRESS.value
            # Sync read-only compatibility JSON snapshot
            self.hitl._sync_from_store()
            self.hitl._export_snapshot_json()

            self._fire_fault(fault_injector, "after_publish_intent_commit", fault_ctx)

            if inject_crash_after_approval:
                err_msg = "SIMULATED_CRASH_AFTER_APPROVAL_BEFORE_PUBLISH_ACK"
                result.status = "UNKNOWN_CRASH_PENDING_RECONCILIATION"
                result.request_state = RequestState.UNKNOWN_PENDING_RECONCILIATION.value
                result.error_detail = "Crash occurred post-approval; transitioned to UNKNOWN_PENDING_RECONCILIATION."
                result.steps.append({"step": "candidate_release_publish", "ok": False, "status": "UNKNOWN_PENDING_RECONCILIATION"})
                self.state_store.mark_request_unknown(
                    request_id=req.request_id,
                    actor=f"exec:{run_id}",
                    error_detail=err_msg,
                    result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                )
                self.hitl._sync_from_store()
                self.hitl._export_snapshot_json()
                self._write_trace_safe(result, fault_injector=fault_injector)
                return result

            # 7. Controlled Candidate Release Publication (sandbox only, with embedded idem key in audit reason)
            self._fire_fault(fault_injector, "before_publish_call", fault_ctx)

            def _combined_pre_replace_hook(tmp_p: Path) -> None:
                if inject_publish_hook is not None:
                    inject_publish_hook(tmp_p)
                self._fire_fault(fault_injector, "during_publish", {**fault_ctx, "tmp_path": str(tmp_p)})

            try:
                with tempfile.TemporaryDirectory(prefix="ubl_src_") as tmp_s:
                    src_tmp = Path(tmp_s)
                    (src_tmp / "card_catalog.json").write_text(json.dumps(cand_cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    (src_tmp / "liaozhai_bestiary.json").write_text(json.dumps(cand_bestiary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    (src_tmp / "liaozhai_events.json").write_text(json.dumps(cand_events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    mgr.create_draft_release(
                        release_id=cand_release_id,
                        content_version=f"3.2.0-{release_idem_key[:10]}",
                        source_dir=src_tmp,
                        source_version=f"unified-loop:{self.provider.provider_mode}",
                        change_summary=validated_proposal.reason,
                        parent_release_id=base_release_id,
                        actor="unified-balance-loop",
                    )
                mgr.validate_release(cand_release_id, actor="unified-balance-loop")
                mgr.approve_release(cand_release_id, approved_by="hitl-gate-3", reason="Approved via UnifiedBalanceClosedLoop")
                _pub_manifest, pub_ptr = mgr.publish_release(
                    cand_release_id,
                    actor="unified-balance-loop",
                    reason=f"Candidate publish req={req.request_id[:64]} idem={release_idem_key}",
                    pre_replace_hook=_combined_pre_replace_hook,
                )
            except Exception as exc:
                self.state_store.mark_request_unknown(
                    request_id=req.request_id,
                    actor=f"exec:{run_id}",
                    error_detail=f"Release publish failed mid-flight: {exc}",
                )
                self.hitl._sync_from_store()
                self.hitl._export_snapshot_json()
                raise

            self._fire_fault(fault_injector, "after_publish_side_effect", {**fault_ctx, "manifest_sha256": pub_ptr.manifest_sha256})

            # 8. Post-Publish Physical Evidence & Pure-Stdlib RuntimeContentRegistry Verification (Section 5.4)
            registry = RuntimeContentRegistry()
            load_res = registry.load_active_release(releases_root=self.sandbox_releases_root)
            disk_evidence = self._verify_published_release_on_disk(
                candidate_release_id=cand_release_id,
                expected_bundle_sha256=expected_bundle_sha,
                release_idempotency_key=release_idem_key,
            )

            result.candidate_release_id = cand_release_id
            result.candidate_manifest_sha256 = pub_ptr.manifest_sha256
            result.candidate_bundle_sha256 = pub_ptr.bundle_sha256
            layer_a_ok = bool(load_res.ok and load_res.active_release_id == cand_release_id)
            layer_b_ok = bool(
                load_res.manifest_sha256 == pub_ptr.manifest_sha256
                and disk_evidence["pointer_matches_candidate"]
                and disk_evidence["manifest_sha256_verified"]
                and disk_evidence["bundle_sha256_verified"]
                and disk_evidence["audit_publish_verified"]
            )
            result.release_adapter_verified = bool(layer_a_ok and layer_b_ok)
            result.executed_inside_ue5 = False
            result.ue5_editor_process_verified = False
            result.ue5_verification_layers = {
                "layer_a_python_read": "PASS" if layer_a_ok else "FAIL",
                "layer_b_sha256_integrity": "PASS" if layer_b_ok else "FAIL",
                "layer_c_ue5_python_plugin": "NOT_RUN",
                "layer_d_ue5_runtime_content": "NOT_RUN",
                "layer_e_gui_pie": "NOT_RUN",
                "layer_f_packaged_build": "NOT_RUN",
            }
            # Deprecated alias strictly reflects offline Layers A+B (NEVER claims UE5 Runtime!)
            result.ue5_loader_verified = result.release_adapter_verified

            if not result.ue5_loader_verified:
                result.ue5_loader_error = load_res.error_message or "; ".join(disk_evidence["conflicts"])
                # C-04: 1) Commit rollback intent -> 2) Physical rollback -> 3) Verify disk -> 4) 3-table SQLite commit
                self.state_store.commit_rollback_intent(
                    request_id=req.request_id,
                    execution_id=run_id,
                    base_release_id=base_release_id,
                    reason=result.ue5_loader_error,
                )
                self._fire_fault(fault_injector, "before_rollback_fs_call", fault_ctx)
                try:
                    mgr.rollback_to_release(base_release_id, actor="unified-balance-loop", reason="Post-publish verification failed")
                    rb_load = RuntimeContentRegistry().load_active_release(releases_root=self.sandbox_releases_root)
                    if not (rb_load.ok and rb_load.active_release_id == base_release_id):
                        raise RuntimeError(
                            f"Physical rollback verification failed: active={rb_load.active_release_id}, err={rb_load.error_message}"
                        )
                except Exception as rb_exc:
                    self.state_store.mark_request_unknown(
                        request_id=req.request_id,
                        actor=f"exec:{run_id}",
                        error_detail=f"Rollback failed mid-flight: {rb_exc}",
                    )
                    self.hitl._sync_from_store()
                    self.hitl._export_snapshot_json()
                    raise

                self._fire_fault(fault_injector, "after_rollback_fs_before_db_commit", fault_ctx)

                result.status = "ROLLED_BACK"
                result.request_state = RequestState.TERMINAL_FAILURE.value
                result.rollback_verified = True
                result.steps.append({"step": "post_publish_verify", "ok": False, "error": result.ue5_loader_error})
                self.state_store.commit_rollback_completed(
                    request_id=req.request_id,
                    execution_id=run_id,
                    base_release_id=base_release_id,
                    reason=f"Rolled back after verification failure: {result.ue5_loader_error}",
                    result_json=json.dumps(result.to_dict(), ensure_ascii=False),
                    error_detail=result.ue5_loader_error,
                )
                self.hitl._sync_from_store()
                self.hitl._export_snapshot_json()
                self._write_trace_safe(result, fault_injector=fault_injector)
                return result

            # 9. Commit SUCCEEDED state in SQLite FIRST, then write Trace safely (C-01 Fix!)
            self._fire_fault(fault_injector, "before_success_state_commit", {**fault_ctx, "manifest_sha256": pub_ptr.manifest_sha256})

            result.status = "PUBLISHED_VERIFIED"
            result.request_state = RequestState.SUCCEEDED.value
            result.trace_path = str(self.trace_dir / f"unified_run_{result.run_id}.json")
            result.steps.append({
                "step": "post_publish_adapter_and_disk_verify",
                "ok": True,
                "active_release_id": load_res.active_release_id,
                "card_count": load_res.card_count,
                "manifest_sha256": load_res.manifest_sha256,
                "load_total_ms": load_res.timing.total_ms,
                "executed_inside_ue5": False,
            })
            self.state_store.commit_publish_success(
                request_id=req.request_id,
                execution_id=run_id,
                candidate_release_id=cand_release_id,
                manifest_sha256=pub_ptr.manifest_sha256,
                bundle_sha256=pub_ptr.bundle_sha256,
                evidence=disk_evidence,
                result_json=json.dumps(result.to_dict(), ensure_ascii=False),
            )
            self.hitl._sync_from_store()
            self.hitl._export_snapshot_json()
            self._write_trace_safe(result, fault_injector=fault_injector)

            self._fire_fault(fault_injector, "after_success_state_commit", fault_ctx)
            return result
        except Exception:
            # If failure happened BEFORE unsettled budget reservation or publish IN_PROGRESS, release lease cleanly;
            # otherwise intentionally DO NOT release lease so restart triggers orphan freeze / UNKNOWN!
            if not entered_publish_in_progress and not unsettled_budget_reservation:
                self.state_store.release_lease(req.request_id, run_id)
            raise

    def reconcile_billing(
        self,
        reservation_id: str,
        *,
        operator: str,
        decision: str,
        actual_usd: float | None = None,
        notes: str = "",
        evidence_ref: str = "",
    ) -> dict[str, Any]:
        """Independent operator billing reconciliation for BILLING_UNKNOWN_HELD charges."""
        return self.state_store.reconcile_billing(
            reservation_id,
            operator=operator,
            decision=decision,
            actual_usd=actual_usd,
            notes=notes,
            evidence_ref=evidence_ref,
        )

    # ------------------------------------------------------------------
    # Section 6: Independent Physical-Evidence Reconciliation Entrypoint
    # ------------------------------------------------------------------
    def reconcile(
        self,
        request_id: str,
        *,
        operator: str,
        notes: str = "",
        fault_injector: FaultInjectorFn | None = None,
    ) -> ReconciliationResult:
        """Independent reconciliation for requests in UNKNOWN_PENDING_RECONCILIATION.

        Strictly read-only toward external release side effects:
          - NEVER invokes Provider
          - NEVER regenerates Patch
          - NEVER invokes publish_release() or creates Releases
          - NEVER auto-approves HITL Gates
          - Inspects actual physical files on disk and keeps UNKNOWN whenever evidence is
            insufficient or conflicting (`RECONCILIATION_INCONCLUSIVE`).
        """
        req_row = self.state_store.get_request(request_id)
        if req_row is None:
            raise IllegalStateTransitionError(f"Request '{request_id}' not found in state store.")
        if req_row["status"] != RequestState.UNKNOWN_PENDING_RECONCILIATION.value:
            raise IllegalStateTransitionError(
                f"reconcile() only accepts {RequestState.UNKNOWN_PENDING_RECONCILIATION.value}; "
                f"request '{request_id}' is in {req_row['status']}."
            )

        rel_op = self.state_store.get_release_operation(request_id)
        if rel_op is None:
            # Missing release intent record -> cannot verify side effects -> stay UNKNOWN
            evidence = {"conflicts": ["Missing release_operations intent record in SQLite"]}
            rec = self.state_store.commit_reconciliation(
                request_id=request_id,
                operator=operator,
                outcome="RECONCILIATION_INCONCLUSIVE",
                notes=notes or "Missing release intent record",
                evidence=evidence,
            )
            return ReconciliationResult(
                request_id=request_id,
                previous_status=rec["previous_status"],
                new_status=rec["new_status"],
                outcome=rec["outcome"],
                operator=operator,
                notes=notes,
                evidence=evidence,
                reconciled_at_utc=rec["reconciled_at_utc"],
            )

        cand_id = str(rel_op["candidate_release_id"])
        base_id = str(rel_op["base_release_id"])
        expected_bundle = str(rel_op["expected_bundle_sha256"])
        idem_key = str(rel_op["release_idempotency_key"])

        evidence = self._verify_published_release_on_disk(
            candidate_release_id=cand_id,
            expected_bundle_sha256=expected_bundle,
            release_idempotency_key=idem_key,
        )
        evidence["base_release_id"] = base_id

        self._fire_fault(fault_injector, "before_reconcile_commit", {"request_id": request_id, "evidence": evidence})

        # Strict 3-way verdict based exclusively on verified physical evidence:
        has_conflicts = bool(evidence["conflicts"])
        full_publish_proven = (
            not has_conflicts
            and evidence["pointer_readable"]
            and evidence["pointer_matches_candidate"]
            and evidence["manifest_readable"]
            and evidence["manifest_status"] == "PUBLISHED"
            and evidence["manifest_validation_status"] == "PASSED"
            and evidence["manifest_sha256_verified"]
            and evidence["bundle_sha256_verified"]
            and evidence["audit_log_readable"]
            and evidence["audit_publish_verified"]
        )
        full_unpublished_proven = (
            not has_conflicts
            and evidence["pointer_readable"]
            and evidence["active_release_id"] == base_id
            and evidence["audit_log_readable"]
            and evidence["audit_publish_entries_for_key"] == 0
            and evidence.get("audit_any_publish_for_candidate", 0) == 0
            and (not evidence["snapshot_dir_exists"] or evidence["manifest_status"] != "PUBLISHED")
        )
        rollback_proven = (
            not has_conflicts
            and evidence["pointer_readable"]
            and evidence["active_release_id"] == base_id
            and evidence["audit_log_readable"]
            and evidence["audit_publish_entries_for_key"] >= 1
            and str(rel_op.get("status") or "") in {"ROLLBACK_PENDING", "UNKNOWN"}
        )

        reconciled_res_json: str | None = None
        if full_publish_proven:
            outcome = "RECONCILED_SUCCEEDED"
            reconciled_res = BalanceLoopResult(
                run_id=str(req_row.get("execution_id") or f"reconciled_{request_id}"),
                request_id=request_id,
                status="PUBLISHED_VERIFIED",
                request_state=RequestState.RECONCILED_SUCCEEDED.value,
                payload_sha256=req_row.get("payload_sha256"),
                release_idempotency_key=idem_key,
                provider_mode=self.provider.provider_mode,
                model_name=self.provider.model_name,
                candidate_release_id=cand_id,
                candidate_manifest_sha256=evidence.get("actual_manifest_sha256"),
                candidate_bundle_sha256=expected_bundle,
                ue5_loader_verified=True,
                steps=[{"step": "reconcile_physical_evidence", "ok": True, "outcome": outcome, "operator": operator}],
            )
            reconciled_res_json = json.dumps(reconciled_res.to_dict(), ensure_ascii=False)
        elif full_unpublished_proven or rollback_proven:
            outcome = "RECONCILED_FAILED"
        else:
            outcome = "RECONCILIATION_INCONCLUSIVE"

        committed = self.state_store.commit_reconciliation(
            request_id=request_id,
            operator=operator,
            outcome=outcome,
            notes=notes,
            evidence=evidence,
            reconciled_result_json=reconciled_res_json,
        )
        self.hitl._sync_from_store()
        self.hitl._export_snapshot_json()
        return ReconciliationResult(
            request_id=request_id,
            previous_status=committed["previous_status"],
            new_status=committed["new_status"],
            outcome=committed["outcome"],
            operator=operator,
            notes=notes,
            evidence=evidence,
            reconciled_at_utc=committed["reconciled_at_utc"],
        )

    def rollback_to_baseline(self, *, actor: str = "release-operator", reason: str = "Post-publish rollback verification") -> dict[str, Any]:
        """Deterministically roll back the isolated sandbox release pointer to baseline and verify via stdlib adapter."""
        mgr = self._new_release_manager()
        ptr = mgr.rollback_to_release(self.BASELINE_RELEASE_ID, actor=actor, reason=reason)
        registry = RuntimeContentRegistry()
        load_res = registry.load_active_release(releases_root=self.sandbox_releases_root)
        return {
            "ok": bool(load_res.ok and load_res.active_release_id == self.BASELINE_RELEASE_ID),
            "active_release_id": load_res.active_release_id,
            "manifest_sha256": ptr.manifest_sha256,
            "previous_release_id": ptr.previous_release_id,
            "switch_type": ptr.switch_type,
        }
