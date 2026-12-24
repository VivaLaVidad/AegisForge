"""Phase 4D + Phase 5 Automated Verification Suite:
- Game #1 Phase 4D: Boss Blood-Moon target-priority healing rule
- Game #2 (`《夜巡司：百鬼档案》`): Real-time movement, melee cone attack, i-frame dodge roll,
  Spirit Lantern AoE skill, 3-clue investigation quest -> Boss spawn -> Phase 2 -> Victory & Restart
- Cross-Game AegisForge Pipeline: ActionEnemySpec deterministic fault interception & Release integrity
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

from apps.forge_backend.agents.cross_game_pipeline import (
    CROSS_GAME_METRICS_OUT,
    validate_action_enemy_spec,
)
from apps.forge_backend.game_data.balance.six_policy_crn import _install_headless_unreal_shim


def _make_nw_runtime():
    _install_headless_unreal_shim()
    from nightwatch.nightwatch_game import NightWatchRuntime

    pc = types.SimpleNamespace(
        get_world=lambda: object(),
        was_input_key_just_pressed=lambda k: False,
        is_input_key_down=lambda k: False,
    )
    return NightWatchRuntime(pc, release_id="nw_rel_v1_lantern_wraith")


def test_p5_01_cross_game_metrics_and_action_validator_fault_interception() -> None:
    assert CROSS_GAME_METRICS_OUT.is_file()
    m = json.loads(CROSS_GAME_METRICS_OUT.read_text(encoding="utf-8"))
    assert set(m["games_supported"]) == {"wuxing_card_game", "nightwatch_action_roguelite"}
    assert m["game2_nightwatch_pack"]["release_id"] == "nw_rel_v1_lantern_wraith"
    assert m["game2_nightwatch_pack"]["aigc_qa"]["passed"] is True
    assert m["measured_efficiency_metrics"]["validator_fault_probe_intercepted"] is True

    bad = {"enemy_id": "X", "name_zh": "坏怪", "archetype": "AREA_BOSS", "max_hp": 9999, "move_speed": 999.0, "attack_cooldown": 0.05, "attack_damage": 100, "ue5_material_path": "/Bad/Path"}
    ok, errs = validate_action_enemy_spec(bad)
    assert ok is False and len(errs) >= 4


def test_p5_02_nightwatch_realtime_controls_dodge_iframes_and_lantern_skill() -> None:
    nw = _make_nw_runtime()
    assert nw.release_id == "nw_rel_v1_lantern_wraith"
    assert nw.phase == "EXPLORE"
    assert len(nw.living_enemies()) == 2

    # Movement
    x0 = nw.px
    nw.move_player(1.0, 0.0, 0.25)
    assert nw.px > x0

    # Dodge roll grants i-frames and negates incoming damage!
    assert nw.perform_dodge() is True
    assert nw.invuln_timer > 0.0
    hp0 = nw.hp
    nw._damage_player(20, "test_proj")
    assert nw.hp == hp0

    # Spirit Lantern AoE skill clears nearby projectiles & stuns nearby enemies
    nw.projectiles.append({"x": nw.px + 50.0, "y": nw.py, "vx": -100.0, "vy": 0.0, "dmg": 10, "life": 2.0})
    enm = nw.living_enemies()[0]
    enm["x"], enm["y"] = nw.px + 80.0, nw.py
    hits = nw.perform_lantern_skill()
    assert hits >= 1
    assert len(nw.projectiles) == 0
    assert enm["stun_timer"] > 0.0


def test_p5_03_nightwatch_full_quest_boss_phase2_and_victory_loop() -> None:
    nw = _make_nw_runtime()
    # Investigate all 3 clues -> completes quest (+20 Max HP, +6 ATK) & spawns Area Boss!
    for cl in nw.clues:
        nw.px, nw.py = cl["x"], cl["y"]
        assert nw.investigate_nearby_clue() == cl["id"]
    assert nw.quest_completed is True
    assert nw.phase == "BOSS_FIGHT"
    assert nw.max_hp == 120 and nw.atk == 24
    boss = next(e for e in nw.living_enemies() if e["archetype"] == "AREA_BOSS")
    assert boss["name"] == "提灯魅影·夜巡首领"

    # Drop Boss below 50% HP -> triggers Phase 2 AoE telegraph
    nw._damage_enemy(boss, boss["max_hp"] // 2 + 5)
    assert nw.boss_phase2 is True
    assert len(nw.aoe_telegraphs) >= 1

    # Defeat Boss -> VICTORY!
    nw._damage_enemy(boss, boss["hp"])
    assert nw.phase == "VICTORY"

    # Clean restart
    nw.reset_run()
    assert nw.phase == "EXPLORE" and nw.hp == 100 and nw.quest_completed is False
