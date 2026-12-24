"""Unit tests for Phase D4 StudioInk 16:9 zero-overlap 6-card hand, semantic wrapping, and UE assets."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_PY = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE_PY) not in sys.path:
    sys.path.insert(0, str(UE_PY))

from aegis_tools.rift_game.presentation import layout_hand_cards, wrap_semantic_phrases  # noqa: E402


def test_d4_six_cards_have_zero_horizontal_overlap_at_16x9() -> None:
    for vw, vh in ((1600.0, 900.0), (1920.0, 1080.0)):
        cards = layout_hand_cards(6, vw, vh)
        assert len(cards) == 6
        for i in range(5):
            gap = cards[i + 1]["x"] - (cards[i]["x"] + cards[i]["w"])
            assert gap >= 3.5, f"Card {i} and {i+1} overlap at {vw}x{vh}: gap={gap}"


def test_d4_semantic_phrase_wrapping_never_tears_wuxing_idioms() -> None:
    lines = wrap_semantic_phrases("【火行】克金 · 木生火×1.65", max_units=14, max_lines=2)
    joined = "\n".join(lines)
    assert "木生火×1.65" in joined
    assert not any(ln.endswith("火生") or ln.endswith("木生") for ln in lines)

    lines2 = wrap_semantic_phrases("克水 · 火生土×1.65", max_units=12, max_lines=2)
    assert any("火生土×1.65" in ln for ln in lines2)


def test_d4_studio_ink_26_uassets_imported_with_ui_compression_and_no_mipmaps() -> None:
    studio_dir = REPO_ROOT / "ue5_rift_echoes" / "Content" / "UI" / "StudioInk"
    expected = [
        "T_CardFrame_Metal.uasset",
        "T_CardFrame_Wood.uasset",
        "T_CardFrame_Water.uasset",
        "T_CardFrame_Fire.uasset",
        "T_CardFrame_Earth.uasset",
        "T_CardArt_FeatherMask.uasset",
        "T_UI_WuXing_Astrolabe_Base.uasset",
        "T_UI_WuXing_NodeGlow.uasset",
        "T_UI_TopBar_InkFade.uasset",
        "T_UI_EnemyPlaque_Scroll.uasset",
        "T_UI_Bar_HP_Fill.uasset",
        "T_UI_Bar_Shield_Fill.uasset",
        "T_UI_Btn_Lacquer_Idle.uasset",
        "T_UI_Btn_Lacquer_Hover.uasset",
        "T_UI_Btn_EndTurn_Seal.uasset",
        "T_UI_Energy_Orb_Sculpted.uasset",
        "T_UI_Tooltip_Scroll.uasset",
        "T_Icon_Attack_Sword.uasset",
        "T_Icon_Shield_Buckler.uasset",
        "T_Icon_Draw_Scroll.uasset",
        "T_Icon_Burn_Flame.uasset",
        "T_Icon_Poise_Full.uasset",
        "T_Icon_Poise_Broken.uasset",
        "T_Icon_Relic_Socket.uasset",
        "T_VFX_Water_TidalArc_A.uasset",
        "T_VFX_Water_TidalArc_B.uasset",
    ]
    for fname in expected:
        assert (studio_dir / fname).is_file(), f"Missing StudioInk uasset: {fname}"

    rep_path = REPO_ROOT / "artifacts" / "phase_d4" / "studio_ui_import.json"
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    assert rep["count"] >= 26 and not rep["errors"]
    for item in rep["imported"]:
        assert "TMGS_NO_MIPMAPS" in item["mip_gen_settings"]
        assert item["srgb"] is True


def test_d45_no_break_english_or_tofu_glyph_in_rift_table_ui() -> None:
    src = (
        REPO_ROOT
        / "ue5_rift_echoes"
        / "Plugins"
        / "AegisForgeTools"
        / "Content"
        / "Python"
        / "aegis_tools"
        / "rift_table_game.py"
    ).read_text(encoding="utf-8")
    assert "（BREAK）" not in src
    assert "BREAK 硬直" not in src
    assert "□" not in src
    assert "五行相克破防 · 敌势尽破！" in src
