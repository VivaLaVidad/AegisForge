"""Unit tests for Phase D5 Stage 1 (Checkpoint A Brain Monitor fixes + Checkpoint B Sword Forge & All-5 VFX)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.main import app  # noqa: E402
from apps.liaozhai_combat_kernel.sword_forge import (  # noqa: E402
    SPIRIT_ELEMENTS,
    SWORD_SLOTS,
    SWORD_SPIRIT_MATRIX,
    SwordForgeState,
    get_slot_effect_info,
)


def test_d5_checkpoint_a_monitor_h_norm_and_runs_breakdown_24() -> None:
    client = TestClient(app)

    rf = client.get("/api/telemetry/fun-metrics")
    assert rf.status_code == 200
    h_norm = rf.json()["summary"]["fun_proxy_metrics"]["H_norm_shannon_entropy"]
    assert isinstance(h_norm, float) and 0.1 < h_norm <= 1.0

    rd = client.get("/api/telemetry/dashboard-summary?dataset=qwen37_plus_24")
    assert rd.status_code == 200
    body = rd.json()
    assert body["unique_runs_count"] == 24
    assert sum(int(v) for v in body["runs_breakdown"].values()) == 24


def test_d5_sword_forge_20_orthogonal_combinations_defined() -> None:
    seen_names: set[str] = set()
    for elem in SPIRIT_ELEMENTS:
        for slot in SWORD_SLOTS:
            info = get_slot_effect_info(slot, elem)
            assert info["name"] and info["name"] != "空剑槽"
            assert len(info["desc"]) >= 12
            seen_names.add(info["name"])
    assert len(SWORD_SPIRIT_MATRIX) == 5
    assert len(seen_names) == 20


def test_d5_sword_forge_same_spirit_different_slot_behaviors() -> None:
    # FIRE in BLADE (every 3rd card AoE 5 dmg + 3 burn) vs FIRE in TASSEL (leftover energy -> burn)
    sf_blade = SwordForgeState()
    sf_blade.slot_spirit("BLADE", "FIRE")
    enm = {"hp": 40, "shield": 0, "burn_stacks": 0, "statuses": [], "stagger": 2, "atk": 12}
    hero = {"hp": 70, "max_hp": 80, "shield": 0}
    card = {"element": "METAL", "cost": 1, "damage": 4, "shield": 0}
    for _ in range(3):
        sf_blade.on_card_played(card, enm, [enm], hero)
    assert enm["hp"] == 35 and enm["burn_stacks"] == 3

    sf_tassel = SwordForgeState()
    sf_tassel.slot_spirit("TASSEL", "FIRE")
    enm2 = {"hp": 40, "shield": 0, "burn_stacks": 0, "statuses": [], "stagger": 2, "atk": 12}
    sf_tassel.on_turn_end(2, [enm2], hero)
    assert enm2["burn_stacks"] == 8

    # FIRE in GUARD: enemy hit rebounds 4 burn & weakens atk by 3
    sf_guard = SwordForgeState()
    sf_guard.slot_spirit("GUARD", "FIRE")
    enm3 = {"hp": 40, "shield": 0, "burn_stacks": 0, "statuses": [], "stagger": 2, "atk": 15}
    sf_guard.on_hero_hit(enm3, 8, hero)
    assert enm3["burn_stacks"] == 4 and enm3["atk"] == 12


def test_d5_boss_slot_lock_purification_and_dynamic_sword_ultimate() -> None:
    sf = SwordForgeState()
    sf.slot_spirit("BLADE", "FIRE")
    sf.slot_spirit("GUARD", "METAL")
    sf.slot_spirit("SPINE", "WOOD")
    sf.slot_spirit("TASSEL", "WATER")

    lock_info = sf.lock_slot("GUARD", counter_element="WOOD")
    assert lock_info is not None and "GUARD" in sf.locked_slots
    assert sf.active_spirit("GUARD") is None

    # Playing non-counter without Sheng does NOT purify
    assert sf.try_purify_slot("METAL", is_sheng=False) == []
    assert "GUARD" in sf.locked_slots

    # Playing counter element WOOD purifies & grants +25 Sword Intent
    purified = sf.try_purify_slot("WOOD", is_sheng=False)
    assert len(purified) == 1 and "GUARD" not in sf.locked_slots
    assert sf.sword_intent == 25

    # Charge to 100% and cast dynamic Four-Element Ultimate 【混元诛邪剑阵】
    sf.add_intent(80)
    assert sf.is_ultimate_ready()
    art = sf.get_ultimate_art()
    assert art["name"] == "混元诛邪剑阵"

    boss = {"hp": 100, "shield": 8, "burn_stacks": 0, "statuses": [], "stagger": 3, "broken": False}
    hero = {"hp": 60, "max_hp": 80, "shield": 0}
    res = sf.cast_sword_ultimate([boss], hero)
    assert res["cast"] is True
    assert boss["hp"] == 80 and boss["broken"] is True
    assert hero["shield"] == 14 and hero["hp"] == 68
    assert sf.sword_intent == 0


def test_d5_all_five_element_vfx_assets_imported_into_studio_ink() -> None:
    studio_dir = REPO_ROOT / "ue5_rift_echoes" / "Content" / "UI" / "StudioInk"
    for fname in (
        "T_VFX_Water_TidalArc_A.uasset",
        "T_VFX_Water_TidalArc_B.uasset",
        "T_VFX_Metal_CrossSlash.uasset",
        "T_VFX_Fire_InkPillar.uasset",
        "T_VFX_Wood_JadeVines.uasset",
        "T_VFX_Earth_BaguaWall.uasset",
        "T_VFX_Ultimate_InkFlash.uasset",
    ):
        assert (studio_dir / fname).is_file(), f"Missing 4x VFX asset: {fname}"
    rep = json.loads((REPO_ROOT / "artifacts" / "phase_d4" / "studio_ui_import.json").read_text(encoding="utf-8"))
    assert rep["count"] >= 31 and not rep["errors"]
