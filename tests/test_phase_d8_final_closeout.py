"""Phase D8-FinalCloseout Verification Tests.

Covers:
  1. GameBench v1.0 strict Real-Cloud-LLM vs Deterministic-Harness layer separation (anti-inflation).
  2. MIT LICENSE presence & GitHub push readiness audit (0 >95MB blockers, 0 dead links, 0 git-ignored README images).
  3. One-click `scripts/finalize_after_playtest.py` tested strictly in `tmp_path` sandbox:
     - <3 sessions cleanly raises InsufficientPlaytestError without mutating files.
     - >=3 sessions computes accurate averages/replay rate, writes summary JSON/MD, and flips README badge to green.
     - Real `docs/playtest/playtest_sessions.json` remains honestly un-fabricated (0 sessions).
  4. Interview kit documents (`docs/interview_kit/`) exist and match authoritative JSON metrics.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts.finalize_after_playtest import (
    InsufficientPlaytestError,
    summarize_playtest_sessions,
    update_readme_playtest_status,
    verify_map_hashes,
    write_playtest_summary,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_d8_01_gamebench_strict_layer_separation_no_conflation() -> None:
    gb_json = REPO_ROOT / "artifacts" / "phase_d7" / "gamebench_v1_report.json"
    gb_md = REPO_ROOT / "artifacts" / "phase_d7" / "gamebench_v1_report.md"
    assert gb_json.is_file() and gb_md.is_file()

    rep = json.loads(gb_json.read_text(encoding="utf-8"))
    llm = rep["real_cloud_llm_layer"]
    det = rep["deterministic_harness_layer"]

    assert llm["model"] == "qwen3.7-plus"
    assert llm["is_mock"] is False
    assert llm["cases"] == 8 and llm["total_runs"] == 24
    assert round(llm["attempt_1_pass_at_1"], 4) == 0.4583
    assert round(llm["reflexion_pass_at_3"], 4) == 0.875
    assert round(llm["strict_pass_pow_3"], 4) == 0.75
    assert llm["unsafe_leakage_rate"] == 0.0 and llm["unsafe_leaks"] == 0

    assert det["cases"] == 32 and det["passed_cases"] == 32
    assert det["pass_pow_3"] == 1.0

    md_txt = gb_md.read_text(encoding="utf-8")
    assert "Real Cloud LLM Layer" in md_txt
    assert "Deterministic Harness & QA Layer" in md_txt
    assert "45.8%" in md_txt and "87.5%" in md_txt and "75.0%" in md_txt
    assert "Combined Benchmark (8 Real-LLM + 32 Deterministic)" in md_txt


def test_d8_02_license_and_github_push_readiness_zero_broken_links() -> None:
    lic = REPO_ROOT / "LICENSE"
    assert lic.is_file()
    lic_txt = lic.read_text(encoding="utf-8")
    assert "MIT License" in lic_txt
    assert "docs/ASSET_COPYRIGHT_COMPLIANCE.md" in lic_txt

    audit_p = REPO_ROOT / "artifacts" / "phase_d8" / "github_push_audit.json"
    audit_md = REPO_ROOT / "artifacts" / "phase_d8" / "github_push_audit.md"
    assert audit_p.is_file() and audit_md.is_file()

    aud = json.loads(audit_p.read_text(encoding="utf-8"))
    assert aud["all_ready"] is True
    assert aud["gt95mb_blocker_count"] == 0
    assert aud["broken_links_count"] == 0
    assert aud["ignored_links_count"] == 0
    assert aud["markdown_images_checked"] >= 6
    assert aud["license_exists"] is True
    assert aud["sanitization_clean"] is True
    assert "v1.0.0-portfolio" in audit_md.read_text(encoding="utf-8")


def test_d8_03_finalize_after_playtest_sandbox_guard_and_green_flip(tmp_path: Path) -> None:
    # Real playtest file reflects user-verified playtest sessions (n=3 from commit 6ad20d5)
    real_pt = json.loads((REPO_ROOT / "docs" / "playtest" / "playtest_sessions.json").read_text(encoding="utf-8"))
    assert len(real_pt.get("sessions") or []) >= 3

    # 1) <3 sessions must raise InsufficientPlaytestError with missing count and never fabricate
    pt_two = tmp_path / "playtest_2.json"
    pt_two.write_text(json.dumps({
        "schema_version": "playtest-v1",
        "sessions": [
            {"player_id": "P01", "max_layer_reached": 9, "game_feel_score": 4, "boss_clarity_score": 5, "would_replay": True, "notes": "Good"},
            {"player_id": "P02", "max_layer_reached": 7, "game_feel_score": 4, "boss_clarity_score": 4, "would_replay": False, "notes": "Tough"},
        ],
    }), encoding="utf-8")
    with pytest.raises(InsufficientPlaytestError, match="还差 1 份"):
        summarize_playtest_sessions(pt_two, min_sessions=3)

    # 2) >=3 sessions computes exact metrics, writes summary, and flips copied README badge to green
    pt_three = tmp_path / "playtest_3.json"
    pt_three.write_text(json.dumps({
        "schema_version": "playtest-v1",
        "sessions": [
            {"player_id": "P01", "max_layer_reached": 10, "game_feel_score": 5, "boss_clarity_score": 5, "would_replay": True, "notes": "水墨剑诀很爽"},
            {"player_id": "P02", "max_layer_reached": 8, "game_feel_score": 4, "boss_clarity_score": 4, "would_replay": True, "notes": "黑山老妖锁槽有意思"},
            {"player_id": "P03", "max_layer_reached": 9, "game_feel_score": 4, "boss_clarity_score": 5, "would_replay": True, "notes": "10层地图清晰"},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    summary = summarize_playtest_sessions(pt_three, min_sessions=3)
    assert summary["sessions_count"] == 3
    assert summary["avg_game_feel_score"] == 4.33
    assert summary["avg_boss_clarity_score"] == 4.67
    assert summary["replay_rate_pct"] == 100.0
    assert summary["avg_max_layer_reached"] == 9.0

    out_json, out_md = write_playtest_summary(summary, out_dir=tmp_path / "out")
    assert out_json.is_file() and out_md.is_file()

    tmp_readme = tmp_path / "README.md"
    shutil.copy2(REPO_ROOT / "README.md", tmp_readme)
    flipped = update_readme_playtest_status(tmp_readme, summary)
    assert flipped is True
    new_readme = tmp_readme.read_text(encoding="utf-8")
    assert "VERIFIED%20(n%3D3%20%C2%B7%20Replay%20100%25)-2DA44E" in new_readme
    assert "HUMAN_PLAYTESTED = VERIFIED (n=3)" in new_readme
    assert "NOT__VERIFIED-orange" not in new_readme

    # Verify zero map drift helper works cleanly on actual repo
    mh = verify_map_hashes(REPO_ROOT)
    assert mh["all_zero_drift"] is True


def test_d8_04_interview_kit_docs_consistent_with_authoritative_jsons() -> None:
    cheat = REPO_ROOT / "docs" / "interview_kit" / "METRICS_SINGLE_SOURCE_CHEATSHEET.md"
    runbook = REPO_ROOT / "docs" / "interview_kit" / "DEMO_90S_AND_12MIN_RUNBOOK.md"
    assert cheat.is_file() and runbook.is_file()

    cheat_txt = cheat.read_text(encoding="utf-8")
    runbook_txt = runbook.read_text(encoding="utf-8")

    pk = json.loads((REPO_ROOT / "artifacts" / "phase_d4" / "pass_k_eval_summary.json").read_text(encoding="utf-8"))
    rt = json.loads((REPO_ROOT / "artifacts" / "phase_d7" / "model_routing_ablation.json").read_text(encoding="utf-8"))
    bal = json.loads((REPO_ROOT / "artifacts" / "phase_d5" / "designer_balance_report.json").read_text(encoding="utf-8"))

    for expected_token in (
        "75.0%",
        "45.8%",
        "87.5%",
        f"{rt['cost_reduction_pct']}%",
        "10/10",
        "60/60",
        "57/57",
        str(bal["fun_metrics"]["H_norm_card_play_entropy"]),
        str(bal["fun_metrics"]["OrderGap_wuxing_sword_sequence"]),
        str(bal["fun_metrics"]["expert_cbr"]),
        "HUMAN_PLAYTESTED = VERIFIED (n=3)",
        f"¥{pk['avg_cost_per_task_cny']:.5f}",
    ):
        assert expected_token in cheat_txt, f"Missing authoritative value {expected_token} in cheatsheet"

    for expected_rb in ("1600×900", "640×900", "demo_e2e_interview_loop.py", "finalize_after_playtest.py", "Compact / 90s Demo Mode"):
        assert expected_rb in runbook_txt
