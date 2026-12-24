"""Phase A — Offline Mock Unit Tests for LLM Balance Reflexion Loop & Telemetry API."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.agents.phase14_balance_agent import (
    CANDIDATE_RELEASE_ID,
    LLMBalanceReflexionRunner,
    PARENT_RELEASE_ID,
    RELEASES_ROOT,
)
from apps.forge_backend.main import app


def _load_parent_data():
    pdir = RELEASES_ROOT / "snapshots" / PARENT_RELEASE_ID
    cards = json.loads((pdir / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((pdir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    return {c["card_id"]: c for c in cards}, bestiary["waves"]


def test_phase_a_attempt1_pass_and_trace_fields(tmp_path: Path):
    cards_by_id, waves = _load_parent_data()
    trace_file = tmp_path / "traces.jsonl"

    def mock_llm(messages):
        return {
            "content": json.dumps({
                "patch_id": "LLM-PASS-01",
                "base_release_id": PARENT_RELEASE_ID,
                "target_entity": "card:CARD_ClockShield",
                "target_parameter": "shield",
                "old_value": 8,
                "proposed_value": 7,
                "reason": "Trimming ClockShield 8->7 prevents passive stall.",
                "evidence": {"defensive_clear": 0.9},
                "expected_effect": "Balanced defense.",
                "regression_risk": "Low",
            }),
            "prompt_tokens": 120,
            "completion_tokens": 65,
        }

    runner = LLMBalanceReflexionRunner(cards_by_id, waves, provider="openai_compatible", trace_path=trace_file, llm_callable=mock_llm)
    res = runner.run_single_case("T01", {"clear_rate": 0.9}, "Trim ClockShield")
    assert res["passed"] is True
    assert res["attempts"] == 1
    assert res["fallback_triggered"] is False
    t = res["traces"][0]
    assert t["gate_status"] == "PASS"
    assert t["reflexion_prompt_injected"] is False
    assert t["release_id"] == CANDIDATE_RELEASE_ID
    assert trace_file.is_file()


def test_phase_a_attempt1_rejected_then_reflexion_self_heals(tmp_path: Path):
    cards_by_id, waves = _load_parent_data()
    trace_file = tmp_path / "traces.jsonl"
    calls = {"n": 0}

    def mock_llm(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            # Attempt 1: 0-cost infinite loop violation!
            return {
                "content": json.dumps({
                    "patch_id": "LLM-BAD-01",
                    "base_release_id": PARENT_RELEASE_ID,
                    "target_entity": "card:CARD_SwiftBlade",
                    "target_parameter": "energy_gain",
                    "old_value": 0,
                    "proposed_value": 1,
                    "reason": "Add +1 energy to 0-cost draw card.",
                    "evidence": {"expert_wr": 0.95},
                    "expected_effect": "Faster cycle",
                    "regression_risk": "High",
                }),
                "prompt_tokens": 110,
                "completion_tokens": 60,
            }
        # Verify Reflexion prompt was injected
        assert any("REJECTED_INFINITE_LOOP_RISK" in m["content"] for m in messages)
        return {
            "content": json.dumps({
                "patch_id": "LLM-HEAL-02",
                "base_release_id": PARENT_RELEASE_ID,
                "target_entity": "card:CARD_ClockShield",
                "target_parameter": "shield",
                "old_value": 8,
                "proposed_value": 7,
                "reason": "Corrected to safe shield adjustment after guardrail feedback.",
                "evidence": {"expert_wr": 0.95},
                "expected_effect": "Safe convergence",
                "regression_risk": "Low",
            }),
            "prompt_tokens": 180,
            "completion_tokens": 70,
        }

    runner = LLMBalanceReflexionRunner(cards_by_id, waves, provider="ollama", trace_path=trace_file, llm_callable=mock_llm)
    res = runner.run_single_case("T02", {"expert_wr": 0.95}, "Tune cycle")
    assert res["passed"] is True
    assert res["attempts"] == 2
    assert res["traces"][0]["gate_status"] == "REJECTED"
    assert res["traces"][0]["rejected_rules"] == ["REJECTED_INFINITE_LOOP_RISK"]
    assert res["traces"][1]["reflexion_prompt_injected"] is True
    assert res["traces"][1]["gate_status"] == "PASS"


def test_phase_a_three_failures_trigger_safe_fallback(tmp_path: Path):
    cards_by_id, waves = _load_parent_data()
    trace_file = tmp_path / "traces.jsonl"

    def mock_llm(messages):
        return {
            "content": json.dumps({
                "patch_id": "LLM-LOOP-FAIL",
                "base_release_id": PARENT_RELEASE_ID,
                "target_entity": "card:CARD_NonExistent",
                "target_parameter": "damage",
                "old_value": 5,
                "proposed_value": 10,
                "reason": "Hallucinated card test.",
                "evidence": {"x": 1},
                "expected_effect": "None",
                "regression_risk": "None",
            }),
            "prompt_tokens": 90,
            "completion_tokens": 40,
        }

    runner = LLMBalanceReflexionRunner(cards_by_id, waves, provider="ollama", trace_path=trace_file, llm_callable=mock_llm)
    res = runner.run_single_case("T03", {"x": 1}, "Hallucination")
    assert res["passed"] is False
    assert res["attempts"] == 3
    assert res["fallback_triggered"] is True
    assert all(t["release_id"] is None for t in res["traces"])


def test_phase_a_timeout_graceful_fallback(tmp_path: Path):
    cards_by_id, waves = _load_parent_data()
    trace_file = tmp_path / "traces.jsonl"

    def mock_timeout(messages):
        raise TimeoutError("Simulated LLM request timeout")

    runner = LLMBalanceReflexionRunner(cards_by_id, waves, provider="openai_compatible", trace_path=trace_file, llm_callable=mock_timeout)
    res = runner.run_single_case("T04", {"x": 1}, "Timeout test")
    assert res["passed"] is False
    assert res["fallback_triggered"] is True
    assert res["traces"][0]["rejected_rules"] == ["LLM_TIMEOUT_OR_CONNECTION_ERROR"]


def test_phase_a_telemetry_api_endpoints():
    client = TestClient(app)
    r = client.get("/api/telemetry/balance-traces?limit=10")
    assert r.status_code == 200
    body = r.json()
    assert "count" in body and "traces" in body
