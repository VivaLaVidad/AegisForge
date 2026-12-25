"""Phase C — Brain Monitor Telemetry APIs, /monitor Page & Mini-AlphaEvolve Safety Tests."""
from __future__ import annotations

from fastapi.testclient import TestClient

from apps.forge_backend.main import app
from scripts.evolve_expert_heuristic import run_evolution, validate_ast_safety


def test_phase_c_monitor_page_and_telemetry_apis():
    client = TestClient(app)

    r_page = client.get("/monitor")
    assert r_page.status_code == 200
    assert "AEGISFORGE" in r_page.text
    assert "Compact / 90s Demo Mode" in r_page.text
    assert "HUMAN_PLAYTESTED:" in r_page.text
    # Ensure zero real API key leakage
    assert "sk-ws-" not in r_page.text

    r_dash = client.get("/api/telemetry/dashboard-summary")
    assert r_dash.status_code == 200
    d = r_dash.json()
    assert str(d["human_playtested"]).startswith("VERIFIED (n=")
    assert "runs_breakdown" in d and "violation_breakdown" in d
    assert "sk-ws-" not in r_dash.text

    r_rel = client.get("/api/telemetry/releases")
    assert r_rel.status_code == 200
    assert len(r_rel.json()["snapshots"]) >= 1

    r_rb = client.post("/api/telemetry/releases/rollback", json={"target_release_id": "rel_m1_copy_aligned_v1"})
    assert r_rb.status_code == 200
    assert r_rb.json()["dry_run"] is True

    r_evo = client.get("/api/telemetry/evolution")
    assert r_evo.status_code == 200
    assert r_evo.json()["available"] is True


def test_phase_c_ast_sandbox_and_mock_evolution(tmp_path):
    ok_imp, msg_imp = validate_ast_safety("import os\ndef score_card_play(state, card, history): return 1")
    assert not ok_imp

    ok_syn, _ = validate_ast_safety("def score_card_play(state, card, history): return (")
    assert not ok_syn

    ok_dunder, _ = validate_ast_safety("def score_card_play(state, card, history): return card.__class__")
    assert not ok_dunder

    ok_while, _ = validate_ast_safety("def score_card_play(state, card, history):\n while True: pass")
    assert not ok_while

    res = run_evolution(provider="mock", generations=2, candidates=2, output_dir=tmp_path)
    assert res["best_metrics"]["fitness"] >= res["baseline_metrics"]["fitness"]
    assert res["best_metrics"]["safe"] is True
