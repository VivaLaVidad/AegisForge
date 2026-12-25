"""Phase D5-Overnight-Master Comprehensive Regression Tests (65% / 25% / 10% Toolchain & UI Polish).

Covers:
  - Stage 1: 48 StudioInk 4x assets imported cleanly (`TC_EDITOR_ICON`, `TMGS_NO_MIPMAPS`, `SRGB=True`)
  - C.1: UE 5.9 Rule-Driven Asset Validator + Reviewed Fix/Revert Dry-Run Drill + HTML report
  - C.2: Deterministic SSIM Visual Regression Gate (>= 91.7% Recall, <= 10% FPR, < 150 ms/frame)
  - C.3: OpenEvolve-style `# EVOLVE-BLOCK` + 4D Pareto Archive + Anti-SSR-Drop Evaluator
  - C.4: ComfyUI API Workflow Normalization (idempotent) + Zero-LLM PNG QA Gate (4/4 synthetic defects caught)
  - C.5: 400-game CRN Designer Balance Report (4×5 Sword Heatmap, Card Pool Ecology, SpireBench)
  - Brain Monitor APIs: `/api/telemetry/designer-balance`, `/api/telemetry/qa-gates`, `/api/telemetry/dashboard-summary`
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.main import app
from scripts.asset_qa_validator import run_synthetic_defect_selftest
from scripts.evolve_expert_heuristic import (
    BASELINE_SOURCE,
    EVOLVE_END_MARKER,
    EVOLVE_START_MARKER,
    MOCK_CANDIDATE_GEN1,
    evaluate_heuristic,
    extract_evolve_block,
    run_evolution,
    update_pareto_archive,
)
from scripts.normalize_comfy_workflow import normalize_file
from scripts.ue_asset_validator import (
    ReviewedAssetFixer,
    evaluate_asset_record,
    load_rules,
    run_controlled_fix_revert_drill,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_d5_stage1_48_studio_ink_assets_imported_and_ui_audit_clean():
    imp = json.loads((REPO_ROOT / "artifacts" / "phase_d4" / "studio_ui_import.json").read_text(encoding="utf-8-sig"))
    assert imp["count"] >= 57
    assert imp["errors"] == []
    names = {Path(x["asset"]).name for x in imp["imported"]}
    for must_have in (
        "T_UI_Btn_Lacquer_ReadyGlow",
        "T_UI_Btn_Lacquer_Disabled",
        "T_UI_Keycap_BronzeSeal",
        "T_UI_SwordTotem_Backdrop",
        "T_UI_SwordSlot_Socket",
        "T_UI_SwordSlot_LockedSeal",
        "T_Icon_Skill_Anvil",
        "T_Icon_Nav_Map",
        "T_UI_Map_ScrollBackdrop",
        "T_Icon_Map_Combat",
        "T_Icon_Map_Elite",
        "T_Icon_Map_Event",
        "T_Icon_Map_Shop",
        "T_Icon_Map_Forge",
        "T_Icon_Map_Boss",
        "T_UI_Map_NodeRing_Active",
        "T_UI_Map_NodeRing_Cleared",
    ):
        assert must_have in names
    for item in imp["imported"]:
        assert "TC_EDITOR_ICON" in item["compression_settings"]
        assert "TMGS_NO_MIPMAPS" in item["mip_gen_settings"]
        assert item["srgb"] is True


def test_d5_c1_ue_asset_validator_rules_and_revert_drill(tmp_path):
    rules = load_rules()
    bad_rec = {
        "package_name": "/Game/UI/StudioInk/BadName",
        "asset_name": "BadName",
        "asset_class": "Texture2D",
        "compression_settings": "TC_DEFAULT",
        "mip_gen_settings": "TMGS_FROM_TEXTURE_GROUP",
        "srgb": False,
        "width": 512,
        "height": 512,
        "est_vram_mb": 1.0,
        "broken_dependencies": [],
        "is_dirty": False,
    }
    viols = evaluate_asset_record(bad_rec, rules)
    codes = {v["rule"] for v in viols}
    assert {"NAMING_PREFIX", "UI_TEXTURE_COMPRESSION", "UI_TEXTURE_MIPGEN", "UI_TEXTURE_SRGB"} <= codes

    plan = ReviewedAssetFixer.build_fix_plan(viols)
    assert len(plan) == 3
    drill = run_controlled_fix_revert_drill(rules, journal_path=tmp_path / "journal.json")
    assert drill["drill_passed"] is True

    rep_path = REPO_ROOT / "artifacts" / "phase_d5" / "ue_asset_validation.json"
    html_path = REPO_ROOT / "artifacts" / "phase_d5" / "ue_asset_validation.html"
    assert rep_path.is_file() and html_path.is_file()
    rep = json.loads(rep_path.read_text(encoding="utf-8-sig"))
    assert rep["summary"]["all_passed"] is True
    assert rep["summary"]["studio_ink_count"] >= 57
    assert rep["summary"]["error_count"] == 0


def test_d5_c2_visual_regression_gate_sla():
    rep_path = REPO_ROOT / "artifacts" / "phase_d5" / "visual_regression_benchmark.json"
    assert rep_path.is_file()
    rep = json.loads(rep_path.read_text(encoding="utf-8-sig"))
    s = rep["summary"]
    assert s["fault_cases_total"] == 12
    assert s["recall"] >= 0.916
    assert s["false_positive_rate"] <= 0.10
    assert s["avg_frame_latency_ms"] < 150.0
    assert s["meets_sla"] is True


def test_d5_c3_openevolve_block_and_pareto_archive(tmp_path):
    assert EVOLVE_START_MARKER in BASELINE_SOURCE
    assert EVOLVE_END_MARKER in BASELINE_SOURCE
    blk = extract_evolve_block(BASELINE_SOURCE)
    assert "def score_card_play" not in blk and "cost" in blk

    b_m = evaluate_heuristic(BASELINE_SOURCE)
    m_m = evaluate_heuristic(MOCK_CANDIDATE_GEN1)
    assert b_m["safe"] and m_m["safe"]
    assert m_m["fitness"] > b_m["fitness"]
    assert m_m["sword_forge_score"] > 0.0 and b_m["sword_forge_score"] > 0.0

    arch = update_pareto_archive([], {"candidate_id": "base", "generation": 0, "code": BASELINE_SOURCE, "metrics": b_m})
    arch = update_pareto_archive(arch, {"candidate_id": "cand1", "generation": 1, "code": MOCK_CANDIDATE_GEN1, "metrics": m_m})
    assert len(arch) >= 1 and any(x["candidate_id"] == "cand1" for x in arch)

    res = run_evolution(provider="mock", generations=2, candidates=2, output_dir=tmp_path)
    assert "pareto_archive" in res and len(res["pareto_archive"]) >= 1
    assert "evolve_block_diff" in res


def test_d5_c4_comfy_workflows_idempotent_and_png_qa_gate():
    wf_dir = REPO_ROOT / "pipelines" / "comfy_workflows"
    wfs = sorted(wf_dir.glob("*.api.json"))
    assert len(wfs) >= 2
    for wf in wfs:
        r = normalize_file(wf, write=False)
        assert r["ok"] is True and r["idempotent"] is True

    cloud_cfg = json.loads((wf_dir / "comfy_mcp_cloud_config.example.json").read_text(encoding="utf-8"))
    assert "Comfy-Org/comfy-mcp" in cloud_cfg["reference"]
    assert "artokun/comfyui-mcp" in cloud_cfg["forbidden_unofficial_servers"]

    selftest = run_synthetic_defect_selftest()
    assert selftest["all_caught"] is True and selftest["caught_defects"] == 4

    qa_rep = json.loads((REPO_ROOT / "artifacts" / "phase_d5" / "asset_qa_report.json").read_text(encoding="utf-8-sig"))
    assert qa_rep["summary"]["all_passed"] is True
    assert qa_rep["summary"]["total_assets"] >= 57


def test_d5_c5_designer_balance_400_games_and_monitor_endpoints():
    bal_path = REPO_ROOT / "artifacts" / "phase_d5" / "designer_balance_report.json"
    assert bal_path.is_file()
    bal = json.loads(bal_path.read_text(encoding="utf-8-sig"))
    assert bal["total_games"] == 400
    assert bal["skill_gradient"]["monotonic_skill_ordering"] is True
    assert len(bal["sword_forge_heatmap"]["cells"]) == 20
    assert 0.5 <= bal["fun_metrics"]["H_norm_card_play_entropy"] <= 1.0

    client = TestClient(app)
    r_db = client.get("/api/telemetry/designer-balance")
    assert r_db.status_code == 200 and r_db.json()["available"] is True

    r_qa = client.get("/api/telemetry/qa-gates")
    assert r_qa.status_code == 200 and r_qa.json()["available"] is True
    qa_j = r_qa.json()
    assert qa_j["ue_asset_validation"]["summary"]["all_passed"] is True
    assert qa_j["asset_qa"]["summary"]["all_passed"] is True
    assert qa_j["visual_regression"]["summary"]["meets_sla"] is True


def test_d5_1_seal_rebalanced_400_crn_bounds_and_fc006():
    """Assert Phase D5.1-Seal 400-game CRN solves power inflation and records FC-006."""
    bal = json.loads((REPO_ROOT / "artifacts" / "phase_d5" / "designer_balance_report.json").read_text(encoding="utf-8-sig"))
    ps = bal["policy_stats"]
    rnd_wr = ps["random_bot"]["win_rate"]
    bas_wr = ps["basic_bot"]["win_rate"]
    exp_wr = ps["expert_bot"]["win_rate"]
    exp_pre_boss_hp = ps["expert_bot"]["median_pre_boss_hp_ratio"]
    exp_cbr = ps["expert_bot"]["cbr"]
    exp_ults = ps["expert_bot"]["avg_ultimates_per_run"]

    assert rnd_wr < 0.05, f"random_bot win_rate too high: {rnd_wr}"
    assert 0.18 <= bas_wr <= 0.38, f"basic_bot win_rate out of [0.18, 0.38]: {bas_wr}"
    assert 0.70 <= exp_wr <= 0.88, f"expert_bot win_rate out of [0.70, 0.88]: {exp_wr}"
    assert 0.50 <= exp_pre_boss_hp <= 0.82, f"Pre-Boss Median HP out of [0.50, 0.82]: {exp_pre_boss_hp}"
    assert exp_cbr >= 0.22, f"Expert CBR below 0.22: {exp_cbr}"
    assert 2.0 <= exp_ults <= 4.0, f"Expert avg_ultimates_per_run out of [2.0, 4.0]: {exp_ults}"
    assert bal["fun_metrics"]["OrderGap_wuxing_sword_sequence"] >= 0.18
    assert 0.75 <= bal["fun_metrics"]["H_norm_card_play_entropy"] <= 0.92
    assert bal["card_pool_ecology"]["dead_card_rate"] == 0.0
    assert bal["card_pool_ecology"]["op_autopick_rate"] == 0.0

    fc = json.loads((REPO_ROOT / "failure_cases" / "cases.json").read_text(encoding="utf-8-sig"))
    assert fc["total_cases"] >= 6
    ids = {c["case_id"] for c in fc["cases"]}
    assert "FC-006" in ids
    assert (REPO_ROOT / "failure_cases" / "FC-006.md").is_file()


def test_d5_1_seal_monitor_cross_page_metrics_identical_and_six_ui_glitches_guarded():
    """Assert Brain Monitor Page 1 == Page 2 metrics and all 6 PIE UI/typography glitches are guarded."""
    import re
    import sys

    ue_py = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
    if str(ue_py) not in sys.path:
        sys.path.insert(0, str(ue_py))
    from aegis_tools.rift_game.presentation import fit_lines, short_relic_badge

    client = TestClient(app)
    p1 = client.get("/api/telemetry/fun-metrics").json()["summary"]["fun_proxy_metrics"]
    p2 = client.get("/api/telemetry/designer-balance").json()["data"]["fun_metrics"]
    assert round(p1["H_norm_shannon_entropy"], 4) == round(p2["H_norm_card_play_entropy"], 4)
    assert round(p1["OrderGap_wuxing_sequence"], 4) == round(p2["OrderGap_wuxing_sword_sequence"], 4)
    assert round(p1["CBR_clutch_comeback_rate"], 4) == round(p2["expert_cbr"], 4)
    assert round(p1["SSR_synergy_spike_ratio"], 4) == round(p2["expert_ssr"], 4)

    # 1) Relic badge sanitizer strips all bracket characters
    for raw in ("【剑意通明】", "太极护心镜 (每战开局+10护盾)", "[幽冥火种]", "【天雷符箓】"):
        b = short_relic_badge(raw)
        assert not any(ch in b for ch in "【】[]()（）"), f"Bracket leaked in badge: {b}"

    # 2) Kinsoku line-wrap never leaves leading orphan ':' / '：' or trailing '(' / '[' / '【'
    for sample in (
        "焚天炎斩：每打第 3 张牌触发全体业火炎斩，全体敌人受 5 伤并叠加 +3 层灼烧。",
        "离火护体: 受击时引爆业火反制，反弹 4 层灼烧并削弱敌方下回合攻势。",
    ):
        for w_px in (220.0, 260.0, 310.0, 360.0):
            wrapped = fit_lines(sample, w_px, 1.0, glyph_width=19.5, max_lines=3)
            for ln in wrapped:
                assert not re.match(r"^[：:，,。.）)】\]]", ln), f"Leading orphan punctuation: {ln!r}"
                assert not re.search(r"[(（\[【]$", ln), f"Trailing dangling bracket: {ln!r}"

    # 3) Static source guards on rift_table_game.py
    rtg_src = (ue_py / "aegis_tools" / "rift_table_game.py").read_text(encoding="utf-8")
    assert "已破防 · 眩晕 (×1.5)" not in rtg_src
    assert "已破防 · 眩晕 ×1.5" in rtg_src
    assert 'status_cmd == "TEMPER" and float(self.temper_mult) > 1.05' in rtg_src


def test_d5_2_reward_card_picker_and_scroll_map_geometry_and_audit():
    """Phase D5.2 regression: unified draw_studio_card, 3-card reward geometry, 10-layer scroll map & 7/7 16:9 audit."""
    import sys

    ue_py = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
    if str(ue_py) not in sys.path:
        sys.path.insert(0, str(ue_py))
    from aegis_tools.rift_game.presentation import layout_act_map_nodes, layout_reward_cards
    from aegis_tools.liaozhai_systems import generate_10_layer_act_map

    # 1) 3-card reward geometry at 16:9 (1600x900 & 1920x1080): zero overlap, >=36px idle gap, >=24px hovered gap
    for vw, vh in ((1600.0, 900.0), (1920.0, 1080.0)):
        idle = layout_reward_cards(3, vw, vh, hover_idx=None)
        assert len(idle) == 3
        for i in range(2):
            gap = idle[i + 1]["x"] - (idle[i]["x"] + idle[i]["w"])
            assert gap >= 36.0, f"Idle reward gap too small at {vw}x{vh}: {gap}"
        hov = layout_reward_cards(3, vw, vh, hover_idx=1)
        for i in range(2):
            gap_h = hov[i + 1]["x"] - (hov[i]["x"] + hov[i]["w"])
            assert gap_h >= 24.0, f"Hovered reward gap too small at {vw}x{vh}: {gap_h}"

    # 2) 10-layer scroll map geometry: zero pairwise overlap, 100% inside scroll bounds, 1.35x Boss seal
    act_map = generate_10_layer_act_map()
    sx, sy, sw, sh = 40.0, 60.0, 1520.0, 810.0
    geom = layout_act_map_nodes(act_map, sx, sy, sw, sh)
    assert len(geom) >= 15
    items = list(geom.values())
    for i, a in enumerate(items):
        assert sx <= a["x"] and a["x"] + a["w"] <= sx + sw
        assert sy <= a["y"] and a["y"] + a["h"] <= sy + sh
        for b in items[i + 1 :]:
            overlap = (
                a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]
            )
            assert not overlap, f"Map nodes overlap: {a} vs {b}"
    boss_nodes = [g for g in items if g["type"] == "BOSS"]
    normal_nodes = [g for g in items if g["type"] != "BOSS"]
    assert boss_nodes and normal_nodes and boss_nodes[0]["r"] > normal_nodes[0]["r"] * 1.25

    # 3) Unified `draw_studio_card` + `_draw_lanruo_scroll_map` source verification
    rtg_src = (ue_py / "aegis_tools" / "rift_table_game.py").read_text(encoding="utf-8")
    assert "def draw_studio_card(" in rtg_src
    assert "def resolve_card_art_texture(" in rtg_src
    assert "def _draw_lanruo_scroll_map(" in rtg_src
    assert rtg_src.count("self.draw_studio_card(") >= 5  # Hand + Reward + Shop + DeckPick + PileViewer

    # 4) Live 7/7 16:9 PIE audit artifact check
    audit = json.loads((REPO_ROOT / "artifacts" / "phase_d5" / "ui_audit_report.json").read_text(encoding="utf-8-sig"))
    assert len(audit["screenshots"]) == 7
    assert audit["all_screenshots_present"] is True
    assert audit["all_16x9_1600x900"] is True
    assert audit["all_zero_purple_border_pass"] is True
    assert audit["reward_3card_audit"]["cards_count"] == 3
    assert audit["reward_3card_audit"]["all_art_loaded"] is True
    assert audit["reward_3card_audit"]["all_frame_loaded"] is True
    assert audit["reward_3card_audit"]["zero_overlap"] is True
    assert audit["reward_3card_audit"]["min_gap_px"] >= 24.0
    assert audit["map_nodes_audit"]["zero_overlap"] is True
    assert audit["log_audit"]["real_runtime_error_count"] == 0
