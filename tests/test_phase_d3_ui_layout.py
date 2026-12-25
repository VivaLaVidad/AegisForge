"""Unit tests for Phase D3 responsive Song-ink UI layout, anti-collision enemy plaques, and assets."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_PY = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE_PY) not in sys.path:
    sys.path.insert(0, str(UE_PY))

from aegis_tools.rift_game.presentation import (  # noqa: E402
    layout_enemy_plaques,
    layout_hand_cards,
    short_relic_badge,
    ui_scale,
)


def test_d3_ui_scale_tracks_viewport_height_proportionally() -> None:
    assert abs(ui_scale(1080.0) - 1.0) < 1e-6
    assert abs(ui_scale(900.0) - (900.0 / 1080.0)) < 1e-6
    assert ui_scale(720.0) >= 0.66
    assert ui_scale(1440.0) > ui_scale(1080.0) > ui_scale(900.0)


def test_d3_dual_boss_plaques_never_overlap_or_clip_right_edge() -> None:
    # Simulate Wave 5 Black Mountain Boss + Painted Skin General projected close to the right edge
    w = 1600.0
    plaque_w = 290.0
    lefts = layout_enemy_plaques([1320.0, 1540.0], plaque_w=plaque_w, viewport_w=w, min_gap=14.0, margin_ratio=0.025)
    assert len(lefts) == 2
    assert lefts[0] >= w * 0.025 - 1e-3
    assert lefts[1] + plaque_w <= w * 0.975 + 1e-3
    assert (lefts[1] - (lefts[0] + plaque_w)) >= 13.9


def test_d3_three_enemy_plaques_separate_cleanly_at_1920x1080() -> None:
    w = 1920.0
    plaque_w = 300.0
    lefts = layout_enemy_plaques([1100.0, 1140.0, 1850.0], plaque_w=plaque_w, viewport_w=w, min_gap=14.0, margin_ratio=0.025)
    for i in range(len(lefts)):
        assert lefts[i] >= w * 0.025 - 1e-3
        assert lefts[i] + plaque_w <= w * 0.975 + 1e-3
    for i in range(len(lefts) - 1):
        assert lefts[i + 1] - (lefts[i] + plaque_w) >= 13.9


def test_d3_hand_cards_scale_to_27_5_pct_height_and_clear_side_consoles() -> None:
    for vw, vh in ((1600.0, 900.0), (1920.0, 1080.0)):
        s = ui_scale(vh)
        # 5-card hand fills 31.5% viewport height with 1.18x hover magnification (Phase D4.5 spec)
        cards5 = layout_hand_cards(5, vw, vh, hover_idx=2, selected_idx=None)
        assert len(cards5) == 5
        assert abs(cards5[0]["h"] - vh * 0.315) < 1.5
        assert abs(cards5[2]["h"] - vh * 0.315 * 1.18) < 2.0
        assert cards5[2]["y"] < cards5[0]["y"]
        # 6-card hand stays >= 27.5% viewport height with zero overlap and zero console collision
        cards6 = layout_hand_cards(6, vw, vh, hover_idx=2, selected_idx=None)
        assert len(cards6) == 6
        assert vh * 0.270 <= cards6[0]["h"] <= vh * 0.295
        assert abs(cards6[2]["h"] - cards6[0]["h"] * 1.18) < 2.0
        assert cards6[2]["y"] < cards6[0]["y"]
        for c in cards5 + cards6:
            assert c["x"] >= 0.0
            assert c["x"] + c["w"] <= vw
            assert c["y"] + c["h"] <= vh - 5.5 * s


def test_d3_short_relic_badge_condenses_long_descriptions() -> None:
    assert short_relic_badge("太极护心镜 (每战开局+10护盾)") == "太极护心"
    assert short_relic_badge("幽冥火种 (敌方回合末自动+2灼烧)") == "幽冥火种"
    assert short_relic_badge("◆ 裂隙回响 · 双重施法") == "裂隙回响"


def test_d3_ink_ui_uassets_exist_on_disk() -> None:
    ink_dir = REPO_ROOT / "ue5_rift_echoes" / "Content" / "UI" / "InkStyle"
    expected = [
        "T_InkPanel_Dark.uasset",
        "T_InkBtn_Idle.uasset",
        "T_InkBtn_Accent.uasset",
        "T_InkBtn_Crimson.uasset",
        "T_InkEnergy_Orb.uasset",
        "T_InkTooltip_Scroll.uasset",
    ]
    for fname in expected:
        assert (ink_dir / fname).is_file(), f"Missing D3 UI uasset: {fname}"
