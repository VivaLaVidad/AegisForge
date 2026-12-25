"""Tests for 2026 Game AI Agent 500-Run CRN Balance Auditor, /studio Workbench, and Liaozhai Events."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.core.config import Settings
from apps.forge_backend.main import create_app
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder
from apps.forge_backend.services.balance_auditor import run_liaozhai_balance_audit
from apps.forge_backend.services.card_art_renderer import CARD_CATALOG


def test_liaozhai_events_schema_has_4_events_with_3_choices_each() -> None:
    p = Path(__file__).resolve().parents[1] / "data" / "liaozhai_events.json"
    assert p.is_file()
    data = json.loads(p.read_text(encoding="utf-8"))
    events = data["events"]
    assert len(events) >= 4
    for ev in events:
        assert ev["id"] and ev["title"] and ev["lore"]
        assert len(ev["options"]) == 3
        for opt in ev["options"]:
            assert opt["label"] and opt["effect_desc"] and opt["action"]


def test_liaozhai_systems_24_cards_archetypes_map_and_shop() -> None:
    import importlib.util

    mod_path = Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python" / "aegis_tools" / "liaozhai_systems.py"
    spec = importlib.util.spec_from_file_location("liaozhai_systems", mod_path)
    assert spec is not None and spec.loader is not None
    ls = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ls)

    # 1. 24-card differentiated catalog + PNG assets on disk
    assert len(CARD_CATALOG) == 24
    raw_dir = Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
    for card in CARD_CATALOG:
        assert (raw_dir / f"T_{card['card_id']}.png").is_file()
    cat_map = {c["card_id"]: c for c in CARD_CATALOG}

    # 2. 3 starter archetypes + 6 calamity tiers
    assert len(ls.ARCHETYPES) == 3
    for arch in ls.ARCHETYPES:
        assert arch["hp"] >= 70 and arch["gold"] >= 50
        assert len(arch["deck"]) == 8
        for cid in arch["deck"]:
            assert cid in cat_map, f"Missing starter card {cid}"
    assert len(ls.CALAMITY_TIERS) == 6
    assert ls.CALAMITY_TIERS[0]["hp_mul"] == 1.0
    assert ls.CALAMITY_TIERS[-1]["hp_mul"] > 1.5

    # 3. 10-layer branching Slay-the-Spire Act Map DAG reachability
    layers = ls.generate_10_layer_act_map(seed=2026)
    assert len(layers) == 10
    assert layers[0][0]["type"] == "COMBAT"
    assert layers[-1][0]["type"] == "BOSS"
    id_to_node = {n["id"]: n for row in layers for n in row}
    reachable = {layers[0][0]["id"]}
    for li in range(9):
        for n in layers[li]:
            assert len(n["next_ids"]) >= 1
            for nxt in n["next_ids"]:
                assert nxt in id_to_node
                assert id_to_node[nxt]["layer"] == li + 1
                if n["id"] in reachable:
                    reachable.add(nxt)
    assert len(reachable) == len(id_to_node), "Every node in the 10-layer DAG must be reachable"

    # 4. Single-card +1 refine & Lanruo Black-Market shop generation
    upgraded = ls.make_upgraded_card(cat_map["CARD_EmberSlash"])
    assert upgraded["card_id"] == "CARD_EmberSlash+"
    assert upgraded["damage"] > cat_map["CARD_EmberSlash"]["damage"]
    stock = ls.generate_shop_stock(cat_map, owned_relic_ids=set())
    assert len(stock["cards"]) == 3
    assert stock["relic"] is not None
    assert stock["remove_price"] == 50 and stock["upgrade_price"] == 60


def test_balance_auditor_and_studio_endpoints(tmp_path: Path) -> None:
    rep = run_liaozhai_balance_audit(runs=200, seed=2026)
    assert rep["runs"] == 200
    assert len(rep["wave_telemetry"]) == 5
    assert len(rep["card_telemetry"]) >= 20
    assert len(rep["ai_patch_proposals"]) >= 1
    assert 0.0 <= rep["baseline_win_rate"] <= 1.0
    rep_repeat = run_liaozhai_balance_audit(runs=200, seed=2026)
    assert rep_repeat["baseline_win_rate"] == rep["baseline_win_rate"]
    assert rep_repeat["audit_sha256"] == rep["audit_sha256"]
    assert 0 <= rep["difficulty_curve_score"] <= 100
    assert len(rep["audit_sha256"]) == 16

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'studio.db').as_posix()}",
        ue5_adapter_mode="mock",
    )
    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    with TestClient(app) as client:
        r_audit = client.post("/api/v1/agent/balance-audit", json={"runs": 100, "seed": 2026})
        assert r_audit.status_code == 200
        body = r_audit.json()
        assert body["runs"] == 100
        assert len(body["wave_telemetry"]) == 5

        r_studio = client.get("/studio")
        assert r_studio.status_code == 200
        assert "500" in r_studio.text and "CRN" in r_studio.text
